#!/usr/bin/env python3
"""What each version really did under load, from the raw data of comparativo.py.

Totals of runs that did different amounts of work are not comparable. This report
counts who finished, what was refused by the server, and the cost per unit of work.
It also reads results recorded before the harness could tell a refusal from a
cancellation: there, the time of the answer decides, and the report says so.
"""
from collections import Counter
import json
from pathlib import Path
import sys

STEPS = 'Etapas: tentadas / concluídas'


def number(value, digits=1):
    return '—' if value is None else f'{value:,.{digits}f}'.replace(',', ' ').replace('.', ',')


def outcome(item):
    """'recusado' on arrival, 'fila' after a full minute in the queue, or what the browser said."""
    state, status, ms = item['estado'], item.get('http', 0), item.get('ms', 0)
    if state == 'recusado' or status >= 400 or (state == 'cancelado' and not status):
        if 59_900 <= ms <= 60_600:
            return 'fila'
        # A visitor does not cancel within 100 ms; an aborted answer without body does that.
        if state == 'recusado' or status >= 400 or (ms <= 100 and not item.get('bytes')):
            return 'recusado'
    return state


def delivered(cell):
    """Blocks received by somebody. Visitors 0, 4, 8 and 12 use the same court."""
    return {(v % 4, *i['faixa']) for v, items in enumerate(cell['rastro']) for i in items if i['tipo'] == 'pedido' and i['faixa'] and i['estado'] == 'entregue'}


def analyse(cell, before=frozenset()):
    """`before`: blocks already prepared when this load began."""
    trace = [(v, i) for v, items in enumerate(cell['rastro']) for i in items]
    asked = [(v, i) for v, i in trace if i['tipo'] == 'pedido' and i['faixa']]
    results, ready, again = Counter(outcome(i) for _, i in asked), dict.fromkeys(before, -1), Counter()
    for v, i in asked:  # visitors start 0.35 s apart
        if i['estado'] == 'entregue':
            key, at = (v % 4, *i['faixa']), .35 * v + i['inicio'] + i['ms'] / 1000
            ready[key] = min(at, ready.get(key, at))
    for items in cell['rastro']:
        last = {}
        for i in (i for i in items if i['tipo'] == 'pedido' and i['faixa']):
            span = tuple(i['faixa'])
            if last.get(span) in ('recusado', 'fila', 'cancelado'):
                again[last[span]] += 1
            last[span] = outcome(i)
    people = cell.get('visitantes')
    if people:
        finished, failing = sum(p['terminou'] for p in people), sum(bool(p['erros']) for p in people)
        steps = Counter(tentadas=sum(len(p['etapas']) for p in people), concluidas=sum(s['concluida'] for p in people for s in p['etapas']))
    else:
        finished, failing, steps = cell['usuarios'] - sum(e.startswith('visitante') for e in cell['erros']), None, None
    minutes, encodes = cell['duracao_s'] / 60, cell['servidor']['codificacoes']
    spent = lambda k: encodes[k]['s']['n'] * encodes[k]['s']['media'] if k in encodes else 0
    count = lambda k: encodes[k]['s']['n'] if k in encodes else 0
    host, cores = cell['host'], cell.get('nucleos', 8)
    share = lambda k: (host.get(k) or {}).get('media', 0) / cores
    blocks = delivered(cell)
    sent = sum(p['bytes'] for p in cell['partes'].values())
    produced = count('previa') + count('previa_antecipada') + count('exportacao')
    return {
        'Pessoas que terminaram o roteiro': f"{finished} de {cell['usuarios']}",
        'Pessoas com algum erro': '—' if failing is None else str(failing),
        STEPS: '—' if steps is None else f"{steps['tentadas']} / {steps['concluidas']}",
        'Erros registrados': str(len(cell['erros'])),
        'Pedidos de bloco': str(len(asked)),
        'Recusados na chegada (503)': str(results['recusado']),
        '… de bloco que já estava pronto': str(sum(outcome(i) == 'recusado' and ready.get((v % 4, *i['faixa']), 1e12) < .35 * v + i['inicio'] for v, i in asked)),
        'Devolvidos após 60 s de fila (429)': str(results['fila']),
        'Cancelados pela página': str(results['cancelado']),
        'Pedidos de novo: após recusa / fila / cancelamento': ' / '.join(str(again[k]) for k in ('recusado', 'fila', 'cancelado')),
        'Downloads recusados por falta de vaga': str(sum(i['tipo'] == 'video' and outcome(i) == 'recusado' for _, i in trace)),
        'Duração (min)': number(minutes),
        'Trechos distintos entregues, por minuto': f'{len(blocks)} · {number(len(blocks) / minutes)}',
        'Trechos que ninguém tinha recebido antes': str(len(blocks - before)),
        'Exportações, por minuto': f"{count('exportacao')} · {number(count('exportacao') / minutes)}",
        'Vagas de vídeo ocupadas: exportação / prévia (%)': f"{number(100 * spent('exportacao') / (120 * minutes), 0)} / {number(100 * (spent('previa') + spent('previa_antecipada')) / (120 * minutes), 0)}",
        'Uma prévia nova a cada (s) / tempo de codificação (s)': f"{number(60 * minutes / count('previa'))} / {number(encodes['previa']['s']['media'])}" if count('previa') else '—',
        'CPU do produto por vídeo gerado (s)': number(cell['servidor']['cpu_api_s'] / produced) if produced else '—',
        'CPU da máquina: total / API e FFmpeg / gravação / teste e sistema (%)': ' / '.join(number(x, 0) for x in (share('cpu_pct') * cores, share('api_cpu_pct_um_nucleo'), share('gravador_cpu_pct_um_nucleo'), share('cpu_pct') * cores - share('api_cpu_pct_um_nucleo') - share('gravador_cpu_pct_um_nucleo'))),
        'Tráfego por pessoa que terminou (MB)': number(sent / 1e6 / finished) if finished else '—',
        'Tráfego por minuto de vídeo recebido (MB)': number(sent / 1e6 / (seconds / 60), 2) if (seconds := sum(p['origem'].get('segundos_distintos', 0) for p in cell['partes'].values())) else '—',
    }


def markdown(cells, title):
    text = [f'# {title}', '', 'Cada coluna é uma rodada. Os totais dependem de quanto trabalho a rodada fez; compare as linhas "por minuto" e "por pessoa".', '']
    if any('visitantes' not in c for c in cells):
        text += ['Medição anterior à identificação de recusas: aqui, "recusado" é a resposta em até 100 ms sem corpo e "fila" é a devolvida entre 59,9 e 60,6 s.', '']
    groups = {}
    for cell in cells:
        groups.setdefault((cell['usuarios'], cell['cache']), []).append(cell)
    for (users, state), found in sorted(groups.items()):
        found = sorted(found, key=lambda c: c['rodada'])
        cold = {(c['versao'], c['rodada']): delivered(c) for c in groups.get((users, 'frio'), []) if state == 'quente'}
        rows = [analyse(c, cold.get((c['versao'], c['rodada']), frozenset())) for c in found]
        text += [f'## {users} pessoas, cache {state}', '', '| Medida | ' + ' | '.join(f"{c['versao']} · {c['rodada']}ª" for c in found) + ' |', '|---|' + '---:|' * len(found)]
        text += [f'| {name} | ' + ' | '.join(r[name] for r in rows) + ' |' for name in rows[0]] + ['']
        problems = [(c, e) for c in found if c.get('visitantes') for p in c['visitantes'] for e in p['erros']]
        text += [f"- {c['versao']}, {c['rodada']}ª: {e}" for c, e in problems] + ([''] if problems else [])
    return '\n'.join(text)


def main():
    if len(sys.argv) < 2 or not all(Path(p).is_file() for p in sys.argv[1:]):
        sys.exit('Uso: python infrastructure/scripts/analisar-carga.py <resultado.json> [...]')
    for path in map(Path, sys.argv[1:]):  # each file is one scenario
        print(markdown(json.loads(path.read_text())['celulas'], f'Trabalho realizado sob carga: {path.parent.name if path.name == "resultado.json" else path.stem}'))


if __name__ == '__main__':
    main()
