#!/usr/bin/env python3
"""One report from everything the physical run finished, also when it was interrupted."""
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
import comparativo  # noqa: E402

LOADS = (('compras', '16 pessoas, cache frio, uma compra a cada 25 s (validação rápida)'), ('8-frio', '8 pessoas, cache frio, 30 compras por hora (controle)'), ('16-frio', '16 pessoas, cache frio, 30 compras por hora'),
         ('16-parcial', '16 pessoas, cache parcial, 30 compras por hora (comercial)'), ('16-preparado', '16 pessoas, tudo preparado, 30 compras por hora'),
         ('16-extremo', '16 pessoas, cache frio, 8 compras por minuto (extremo)'))


def load(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def number(value, digits=1):
    return '—' if value is None else f'{value:.{digits}f}'.replace('.', ',')


def cells(folder, name):
    """Every finished round of a load, in order."""
    found = []
    for path in sorted(folder.glob(f'{name}-r[0-9]')):
        result = load(path / 'resultado.json')
        found += result['celulas'] if result else load(path / 'parcial.json') or []
    return found


def table(found):
    versions = list(dict.fromkeys(c['versao'] for c in found))
    groups = {v: [c for c in found if c['versao'] == v] for v in versions}

    def joined(group, name, scale=1000):
        """From the raw samples of all rounds, not an average of percentiles."""
        values = [v / scale for c in group for v in c['amostras'].get(name, [])]
        return ' / '.join(number((comparativo.percentiles([1000 * v for v in values]) or {}).get(p) and comparativo.percentiles([1000 * v for v in values])[p] / 1000) for p in ('p50', 'p95', 'p99')) if values else '—'
    total = lambda group, f: sum(f(c) for c in group)
    worst = lambda group, path: max((v for c in group if (v := comparativo._get(c, path)) is not None), default=None)
    mean = lambda group, path: (lambda v: sum(v) / len(v) if v else None)([v for c in group if (v := comparativo._get(c, path)) is not None])
    per = lambda group, f: ' · '.join(f(c) for c in group)

    def status(group):
        codes = Counter()
        for c in group:
            for kind, answers in c['servidor']['http']['respostas'].items():
                for code, n in answers.items():
                    if code in ('429', '503') or code >= '500':
                        codes[f'{kind} {code}'] += n
        return ', '.join(f'{k}: {n}' for k, n in sorted(codes.items())) or '0'

    def errors(group):
        kinds = Counter()
        for c in group:
            for e in c['erros']:
                kinds['compra' if e.startswith('compra') else 'alça' if 'a alça' in e else 'página' if e.startswith('página') else 'visita'] += 1
        return ', '.join(f'{k}: {n}' for k, n in kinds.items()) or '0'
    origin = lambda group, key: total(group, lambda c: sum(p['origem'].get(key, 0) for p in c['partes'].values()))
    core = lambda name: lambda g: number(mean(g, ('host', name, 'media')), 0) + ' / ' + number(worst(g, ('host', name, 'max')), 0)
    rows = (
        ('**Concluíram a visita, por rodada**', lambda g: per(g, lambda c: f"{sum(p['terminou'] for p in c['visitantes'])} de {c['usuarios']}")),
        ('Pessoas com alguma falha', lambda g: per(g, lambda c: str(sum(bool(p['erros']) for p in c['visitantes'])))),
        ('Erros por operação', errors),
        ('Respostas 429 e 5xx do servidor', status),
        ('Cache observado', lambda g: per(g, lambda c: f"{c['cache_observado']['situacao']} ({c['cache_observado']['gerados_no_pedido']} gerados na hora; {c['cache_observado']['trechos_pedidos']} trechos diferentes recebidos)")),
        ('Cancelados pela página / pedidos de novo depois de recebidos', lambda g: f"{origin(g, 'pedidos_cancelados') + origin(g, 'videos_cancelados')} / {origin(g, 'repetidos_apos_receber')}"),
        ('Duração da rodada (min)', lambda g: per(g, lambda c: number(c['duracao_s'] / 60))),
        ('Abertura do player (s) p50 / p95 / p99', lambda g: joined(g, 'abertura_ms')),
        ('Salto na barra (s)', lambda g: joined(g, 'salto_ms')),
        ('Alça solta → imagem do ponto, ajuste (s)', lambda g: joined(g, 'alca_ms')),
        ('Alça solta → imagem do ponto, arraste rápido (s)', lambda g: joined(g, 'rapida_ms')),
        ('Bloco pronto depois do pedido (s)', lambda g: joined(g, 'pedido_bloco_ms')),
        ('Fila do bloco no servidor, pior p95 (s)', lambda g: number(worst(g, ('servidor', 'http', 'fila_bloco_s', 'p95')))),
        ('Codificação do bloco, média / pior p95 (s)', lambda g: f"{number(mean(g, ('servidor', 'http', 'codificacao_bloco_s', 'media')))} / {number(worst(g, ('servidor', 'http', 'codificacao_bloco_s', 'p95')))}"),
        ('Transferência do bloco, média / pior p95 (s)', lambda g: f"{number(mean(g, ('servidor', 'http', 'transferencia_previa_s', 'media')))} / {number(worst(g, ('servidor', 'http', 'transferencia_previa_s', 'p95')))}"),
        ('Travadas: pessoas / vezes / segundos', lambda g: f"{total(g, lambda c: c['travadas']['pessoas'])} / {total(g, lambda c: c['travadas']['vezes'])} / {number(total(g, lambda c: c['travadas']['segundos']))}"),
        ('Compras entregues / pedidas', lambda g: f"{total(g, lambda c: len(c['compras']))} / {total(g, lambda c: c['ritmo_exportacao']['programadas'])}"),
        ('Compra: paga → pronta (s)', lambda g: joined(g, 'exportacao_s', 1)),
        ('Compra: pronta → baixada, média (s)', lambda g: number((lambda v: sum(v) / len(v) if v else None)([b['download_s'] for c in g for b in c['compras'] if 'download_s' in b]))),
        ('Exportações por minuto', lambda g: number(60 * total(g, lambda c: comparativo._get(c, ('servidor', 'codificacoes', 'exportacao', 's', 'n')) or 0) / total(g, lambda c: c['duracao_s']))),
        ('CPU da máquina, média / máxima (%)', core('cpu_pct')),
        ('CPU do produto por vídeo gerado (s)', lambda g: number(total(g, lambda c: c['servidor']['cpu_api_s']) / made) if (made := total(g, lambda c: sum(k['s']['n'] for k in c['servidor']['codificacoes'].values()))) else '—'),
        ('Motor de vídeo da GPU, média / máximo (%)', core('gpu_video_pct')), ('GPU refeita na CPU', lambda g: str(total(g, lambda c: c['servidor']['vaapi_fallbacks']))),
        ('Temperatura, média / máxima (°C)', core('temperatura_c')), ('Reduzida por calor (ms)', lambda g: number(worst(g, ('reduzido_por_calor_ms',)), 0)),
        ('Memória da máquina, média / máxima (MiB)', core('ram_mib')), ('Mínimo de câmeras gravando', lambda g: number(min((v for c in g if (v := comparativo._get(c, ('host', 'cameras_gravando', 'min'))) is not None), default=None), 0)),
        ('Banda de vídeo, média / pior 5 s (Mbps)', lambda g: f"{number(mean(g, ('servidor', 'banda', 'mbps', 'media')))} / {number(worst(g, ('servidor', 'banda', 'maximo_5s_mbps')))}"),
        ('CPU do próprio teste no servidor (% da máquina)', lambda g: number(mean(g, ('teste_pct',)), 0)), ('Navegadores no servidor', lambda g: number(worst(g, ('host', 'navegadores_no_servidor', 'max')), 0)),
        ('Atraso do navegador, pior p95 (ms)', lambda g: number(worst(g, ('tempos', 'atraso_navegador_ms', 'p95')), 0)))
    for c in found:  # the test tree includes the services it started
        host = lambda name: (c['host'].get(name) or {}).get('media', 0)
        c['teste_pct'] = (host('teste_cpu_pct_um_nucleo') - host('api_cpu_pct_um_nucleo') - host('gravador_cpu_pct_um_nucleo')) / c['nucleos']
    text = ['| Medida | ' + ' | '.join(f'{v} ({len(groups[v])} rodada(s))' for v in versions) + ' |', '|---|' + '---:|' * len(versions)]
    for name, value in rows:
        text.append(f'| {name} | ' + ' | '.join(value(groups[v]) for v in versions) + ' |')
    return text


def recovery(folder):
    text = []
    for path in sorted(folder.glob('recuperacao*/recuperacao.json')):
        for label, r in (load(path) or {}).items():
            memory = r['memoria_api_mib']
            text += [f'- **{label}**: {r["pessoas_concluidas"]} de {r["pessoas"]} concluíram; {r["compras_entregues"]} de {r["compras_pedidas"]} compras entregues; {len(r["erros"])} erro(s).',
                     f'  - Filas vazias {number(r["filas_vazias_apos_s"], 0)} s depois da última pessoa; pedidos ainda abertos no fim: {sum((r["abertos_no_fim"] or {}).values())}.',
                     f'  - Preparo retomado após {number(r["preparo_retomado_apos_s"], 0)} s; {number(r["preparados_depois"], 0)} blocos (recentes e de 48 h) nos {r["observado_depois_s"]} s seguintes.',
                     f'  - Segunda prévia no fim: {"não existe nesta versão" if not r["segunda_previa_no_fim"] else "disponível" if r["segunda_previa_no_fim"]["open"] else "fechada por não render"}.',
                     f'  - Memória da API (MiB): {number(memory["antes"], 0)} antes, {number(memory["maxima"], 0)} no máximo, {number(memory["depois_inicio"], 0)} → {number(memory["depois_fim"], 0)} no período calmo.',
                     f'  - Mínimo de câmeras gravando: {number(r["cameras_min"], 0)}.', *(f'  - {e}' for e in r['erros'])]
    return text


def losses(folder):
    """Failures that are never acceptable, whatever the load."""
    found = []
    for name, title in LOADS:
        for c in cells(folder, name):
            where = f"{title.split(' (')[0]}, {c['versao']}, {c['rodada']}ª rodada"
            missing = c['ritmo_exportacao']['programadas'] - len(c['compras'])
            if missing:
                found.append(f'{where}: {missing} compra(s) não entregue(s).')
            if (cameras := (c['host'].get('cameras_gravando') or {}).get('min')) is not None and cameras < 4:
                found.append(f'{where}: no pior momento, {cameras:.0f} de 4 câmeras gravando.')
            done = sum(p['terminou'] for p in c['visitantes'])
            if done < c['usuarios'] and name in ('8-frio', '16-preparado', '16-parcial'):
                found.append(f'{where}: {done} de {c["usuarios"]} pessoas concluíram.')
            if name == '16-preparado' and c['cache_observado']['situacao'] != 'totalmente preparado':
                found.append(f'{where}: ainda houve geração de blocos; esta rodada NÃO vale como totalmente preparada.')
            if c['host'].get('navegadores_no_servidor') and c['host']['navegadores_no_servidor']['max']:
                found.append(f'{where}: havia navegador rodando no servidor (limitação do ambiente).')
            if (late := (c['tempos'].get('atraso_navegador_ms') or {}).get('p95')) and late > 50:
                found.append(f'{where}: o notebook atrasou {late:.0f} ms (p95); os tempos podem estar piores do que o real (limitação do ambiente).')
    return found


def report(folder):
    text = ['# Medição física', '', '> Servidor físico, com câmeras, vídeo e pagamentos sintéticos. Não substitui a validação com câmeras, R2, pagamento e iPhone reais. Os 50 Mbps são hipótese.', '']
    remote = load(folder / 'navegador.json')
    if remote:
        text += [f"Navegadores: Chromium {remote['versao']} em outra máquina ({remote['nucleos']} núcleos), {remote['mbps']:.0f} Mbps e {remote['ida_e_volta_ms']:.0f} ms pelo túnel antes do teste." + (f" **{remote['aviso'][0].upper()}{remote['aviso'][1:]}.**" if remote.get('aviso') else ''), '']
    text += ['## Pontos de atenção', '', *([f'- {p}' for p in losses(folder)] or ['- Nenhum entre as medições concluídas.']), '']
    absent = []
    for name, title in LOADS:
        found = cells(folder, name)
        if not found:
            absent.append(title.split(' (')[0])
            continue
        text += [f'## {title}', '', *table(found), '']
        detail = [f"- {c['versao']}, {c['rodada']}ª: {e}" for c in found for e in c['erros']]
        text += [*detail, ''] if detail else []
    if found := recovery(folder):
        text += ['## Recuperação após sobrecarga', '', *found, '']
    else:
        absent.append('Recuperação após sobrecarga')
    for name, title in (('capacidade', 'Capacidade por operação'), ('preparo', 'Preparo das 48 h'), ('banda', 'Banda'), ('r2', 'R2 real')):
        path = folder / name / 'relatorio.md'
        if path.is_file():
            text += [f'## {title}', '', path.read_text().replace('\n## ', '\n### ').partition('\n')[2].strip(), '']
        elif (folder / name / 'parcial.json').is_file():
            text += [f'## {title}', '', f'Interrompido; veja `{name}/parcial.json`.', '']
        else:
            absent.append(title)
    text += [f'Não medido nesta execução: {"; ".join(absent)}.', ''] if absent else []
    for name, title in (('etapas.tsv', 'Etapas'), ('servicos.tsv', 'Serviços da arena')):
        if (folder / name).is_file():
            lines = [line.split('\t') for line in (folder / name).read_text().splitlines()]
            text += [f'## {title}', '', '| ' + ' | '.join(lines[0]) + ' |', '|' + '---|' * len(lines[0]), *('| ' + ' | '.join(line) + ' |' for line in lines[1:]), '']
    text += ['## Limitações da metodologia', '',
             '- Os blocos "preparados" são cópias de duas codificações reais, porque todo minuto sintético é o mesmo vídeo. As miniaturas continuam sendo geradas.',
             '- As páginas chegam ao servidor pelo túnel SSH, na rede local: a banda medida é a que a aplicação libera, não a do link da internet.',
             '- O programa que comanda os navegadores e o túnel usa parte da CPU do servidor; a linha "CPU do próprio teste" mostra quanto (sem o serviço de SSH).',
             '- As compras têm horário fixo, igual nas duas versões, e são baixadas dentro do servidor. No cenário extremo não são baixadas: só o processamento é medido, e a banda tem etapa própria.',
             '- O roteiro das pessoas é fixo, mas uma versão pode pedir blocos diferentes para o mesmo gesto. Isso faz parte do que mudou.',
             '- Sem R2: nas cargas, os vídeos usam 28 Mbps, o caso em que o R2 está enviando.', '']
    return '\n'.join(text)


def main():
    folder = Path(sys.argv[1])
    text = report(folder)
    (folder / 'relatorio-final.md').write_text(text)
    print(text)


if __name__ == '__main__':
    main()
