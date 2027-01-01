#!/usr/bin/env python3
"""One final report from the stages of the condensed run, complete or interrupted."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'infrastructure' / 'playwright')]
import comparativo

STAGES = (('1-quatro-original', '4 pessoas, cenário original'), ('2-quatro-equivalente', '4 pessoas, cenário equivalente'), ('3-carga', '8 e 16 pessoas'))
PENDING = ('Repetibilidade: uma meta aprovada com uma só rodada não mostra a variação entre rodadas.',
           'Cenário equivalente com 8 e 16 pessoas: aqui ele só foi medido com 4.',
           'Estabilidade prolongada: sessão longa, memória ao longo de horas e aquecimento contínuo.',
           '8 pessoas com cache quente, celular lento em 4G e 16 pessoas no mesmo Wi-Fi.',
           'Gravações de 23 e 36 horas com 16 pessoas (aprovadas antes com até 4).',
           'R2 real, câmeras reais, pagamento real e Safari em iPhone físico.')


def number(value, digits=0):
    return '—' if value is None else f'{value:,.{digits}f}'.replace(',', ' ').replace('.', ',')


def read(folder, stage):
    """(result, situation). The repetition already contains the first round."""
    again, note = folder / f'{stage}-repeticao', None
    if (again / 'repeticao.json').is_file():
        note = json.loads((again / 'repeticao.json').read_text())
    for source in (again, folder / stage):
        if (source / 'resultado.json').is_file():
            return json.loads((source / 'resultado.json').read_text()), note, True
    partial = folder / stage / 'parcial.json'
    return ({'celulas': json.loads(partial.read_text())} if partial.is_file() else None), note, False


def report(folder):
    targets, loads, waste, notes, final = [], [], [], [], {'FORA': 0, 'INCONCLUSIVO': 0, 'SEM DADOS': 0}
    for stage, title in STAGES:
        result, note, complete = read(folder, stage)
        if not complete:
            notes.append(f'**{title}: medição incompleta.**' + (' Só os cenários abaixo terminaram; sem comparação de metas.' if result else ' Nenhum cenário terminou.'))
        if note and note['repetir']:
            finished = (folder / f'{stage}-repeticao' / 'resultado.json').is_file()
            how = note['motivo'] if note['motivo'] != 'repetido' or finished else 'repetição interrompida; vale só a primeira rodada'
            notes.append(f'{title}, segunda rodada: {how}. ' + '; '.join(f'{load}: {", ".join(why)}' for load, why in note['repetir'].items()) + '.')
        elif complete and note is None:
            notes.append(f'{title}: a análise de repetição não chegou a rodar.')
        if not result or not result['celulas']:
            continue
        cells = result['celulas']
        labels = list(dict.fromkeys(c['versao'] for c in cells))
        rows = comparativo.tabulate(cells, labels)
        if complete:
            last = result['versoes'][-1]['label']
            for name, limit, worst, state in result['metas'][last]:
                targets.append(f'| {title} | {name} | {limit} | {worst} | {state} |')
                if state in final:
                    final[state] += 1
        for load in sorted({load for label in labels for load in rows[label]}):
            for label in labels:
                if load not in rows[label]:
                    continue
                row = rows[label][load]
                own = [c for c in cells if (c['versao'], c['usuarios'], c['cache']) == (label, *load)]
                time = lambda name, points=('p50', 'p95'), scale=1000: ' / '.join(number(None if (v := comparativo._get(row, ('tempos', name, p))) is None else v / scale, 1) for p in points)
                queue = [v for c in own if (v := comparativo._get(c, ('exportacoes', 'fila_s', 'p95'))) is not None]
                failures = ', '.join(f'{k}: {n}' for k, n in row['falhas'].items()) or '0'
                average = lambda name, digits=0: number(row['host'].get(name), digits)
                loads.append(f"| {title.split(', ')[-1] if load[0] == 4 else 'carga'} · {load[0]} {load[1]} | {label} | {len(own)} | {time('abertura_ms')} | {time('pedido_bloco_ms')} | {time('exportacao_s', scale=1)} | {number(max(queue, default=None), 1)} | "
                             f"{failures} | {sum('Timeout' in e for e in row['erros'])} / {len(row['erros'])} | {average('cpu_pct')} / {number(row['picos']['cpu_pct'])} | {average('gpu_video_pct')} / {number(row['picos']['gpu_video_pct'])} | "
                             f"{average('gpu_ocupada_pct')} | {average('ram_mib')} | {average('temperatura_c')} / {number(row['temperatura_max_c'])} | {number(row['reduzido_por_calor_ms'])} | {sum(c['servidor']['vaapi_fallbacks'] for c in own)} | {number(row['cameras_min'])} |")
                origin = {k: sum(row['origem'][p].get(k, 0) for p in ('normal', 'intenso')) for k in ('pedidos', 'pedidos_recusados', 'pedidos_cancelados', 'videos_cancelados', 'repetidos_apos_cancelar', 'repetidos_apos_receber', 'bytes_repetidos', 'bytes_cancelados', 'bytes_novos_alca')}
                waste.append(f"| {title.split(', ')[-1] if load[0] == 4 else 'carga'} · {load[0]} {load[1]} | {label} | {number(origin['pedidos'], 1)} | {number(origin['pedidos_cancelados'], 1)} / {number(origin['videos_cancelados'], 1)} | {number(origin['pedidos_recusados'], 1) if all('visitantes' in c for c in own) else 'não separado'} | {number(origin['repetidos_apos_cancelar'], 1)} | {number(origin['repetidos_apos_receber'], 1)} | "
                             f"{number(origin['bytes_repetidos'] / 1e6, 2)} | {number(origin['bytes_cancelados'] / 1e6, 2)} | {number(origin['bytes_novos_alca'] / 1e6, 2)} |")
    incomplete = any(not read(folder, stage)[2] for stage, _ in STAGES)
    clean = not incomplete and not any(final.values())
    text = ['# Homologação condensada', '', '> Servidor físico, com câmeras, vídeo e pagamentos sintéticos. Não substitui a validação com câmeras, R2, pagamento e iPhone reais.', '',
            '**' + ('Todas as metas medidas foram atendidas.' if clean else f"{final['FORA']} meta(s) fora, {final['INCONCLUSIVO']} inconclusiva(s), {final['SEM DADOS']} sem dados" + (', e a execução ficou incompleta.' if incomplete else '.')) + '**', '',
            'No cenário original, o tráfego a mais vem do bloco que a alça carrega (coluna "pela alça"); a comparação de mesmo trabalho é a do cenário equivalente. As metas não mudam por isso.', '']
    text += [f'- {n}' for n in notes] + ['', '## Metas da versão atual em relação à referência', '', '| Medição | Meta | Limite | Pior resultado | Situação |', '|---|---|---|---|---|', *targets,
             '', '## Requisições repetidas e canceladas', '', 'Por rodada, somando todas as pessoas. "Não separado": medição antiga, em que recusas do servidor (503 e 429) aparecem como canceladas.', '',
             '| Carga | Versão | Pedidos | Cancelados: na fila / já baixando | Recusados pelo servidor | Repetidos após cancelar | Repetidos após receber | Baixado de novo (MB) | Perdido em cancelamento (MB) | Vídeo pela alça (MB) |', '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|', *waste,
             '', '## Desempenho e máquina', '', 'Tempos em segundos, p50 / p95. CPU, motor de vídeo e temperatura: média / máximo.', '',
             '| Carga | Versão | Rodadas | Abertura | Bloco pronto | Exportação | Fila da exportação p95 | Falhas HTTP | Timeouts / erros | CPU % | Motor de vídeo % | GPU fora do repouso % | RAM MiB | °C | CPU reduzida por calor (ms) | GPU → CPU | Câmeras, mínimo |',
             '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|', *loads, '']
    for name, title in (('servicos.tsv', 'Serviços da arena'), ('etapas.tsv', 'Etapas')):
        if (folder / name).is_file():
            lines = [line.split('\t') for line in (folder / name).read_text().splitlines()]
            text += [f'## {title}', '', '| ' + ' | '.join(lines[0]) + ' |', '|' + '---|' * len(lines[0]), *('| ' + ' | '.join(line) + ' |' for line in lines[1:]), '']
    text += ['## O que continua pendente', '', *(f'- {p}' for p in PENDING), '']
    return '\n'.join(text), clean


def main():
    folder = Path(sys.argv[1])
    text, clean = report(folder)
    (folder / 'relatorio-final.md').write_text(text)
    print(text)
    return 0 if clean else 1


if __name__ == '__main__':
    sys.exit(main())
