import argparse
from pathlib import Path
import sys

import pytest

pytest.importorskip('playwright')
sys.path.insert(0, str(Path(__file__).parents[1] / 'infrastructure' / 'benchmarks'))
import comparativo
import relatorio


def row(traffic=(1000, 1000), opening=(1000, 1010), export=(4, 4.1), cpu=(40, 41), **changes):
    mean = lambda v: sum(v) / len(v)
    base = {'bytes_normal': mean(traffic), 'bytes_homologado': mean(traffic), 'duplicadas': {'bloco_pedido': 1, 'miniaturas': 0}, 'host': {'cpu_pct': mean(cpu)}, 'cameras_min': 4, 'erros': [],
            'tempos': {'abertura_ms': {'p50': mean(opening)}, 'exportacao_s': {'p95': mean(export)}},
            'rodadas': {'bytes_normal': traffic, 'bytes_homologado': traffic, 'abertura_ms': opening, 'exportacao_s': export, 'cpu_pct': cpu}}
    return base | changes


def states(new, old=None):
    return {name: state for name, _, _, state in comparativo.verdicts('a', 'b', {'a': {(4, 'frio'): old or row()}, 'b': {(4, 'frio'): new}})}


def test_targets_accept_equal_results_and_reject_regressions():
    assert set(states(row()).values()) == {'OK'}
    worse = states(row((1030, 1030), (1060, 1070), (4.4, 4.5), (47, 48), cameras_min=3, erros=['x'], duplicadas={'bloco_pedido': 2, 'miniaturas': 1}))
    assert set(worse.values()) == {'FORA'}


def test_a_difference_within_the_noise_is_inconclusive_never_an_approval():
    assert states(row(opening=(1000, 1400)))['Abertura do player (p50)'] == 'INCONCLUSIVO'
    assert states(row(opening=(1200, 1210)), row(opening=(900, 1300)))['Abertura do player (p50)'] == 'INCONCLUSIVO'
    # One round says nothing about the noise.
    assert states(row(export=(9,)))['Exportação (p95)'] == 'INCONCLUSIVO'
    # A failure the reference also has is not an approval either.
    assert states(row(erros=['x']), row(erros=['x']))['Erros funcionais'] == 'INCONCLUSIVO'


def test_missing_data_is_not_an_approval():
    missing = states(row(cameras_min=None, tempos={}))
    assert missing['Câmeras gravando durante o teste'] == missing['Abertura do player (p50)'] == missing['Exportação (p95)'] == 'SEM DADOS'


def test_version_argument():
    assert comparativo.version_argument('nova=HEAD,HOLD_MS=300') == ('nova', 'HEAD', {'HOLD_MS': '300'})
    for bad in ('semcommit=', 'a=--output', '../x=HEAD', 'a=HEAD,HOLD'):
        with pytest.raises(argparse.ArgumentTypeError):
            comparativo.version_argument(bad)


def test_traffic_separates_new_video_from_waste():
    ask = lambda a, b, state='entregue', action='reproduzir': {'tipo': 'pedido', 'faixa': (a, b), 'estado': state, 'acao': action}
    got = lambda a, b, size, state='entregue', action='reproduzir': {'tipo': 'video', 'faixa': (a, b), 'estado': state, 'acao': action, 'bytes': size}
    result = comparativo.traffic([
        ask(0, 30), got(0, 30, 300),
        ask(30, 60), got(30, 60, 100, 'cancelado'),            # paused halfway: those bytes were spent
        ask(30, 60, action='alca'), got(30, 60, 300, action='alca'),  # and the handle needed it again
        ask(60, 90, 'cancelado'), ask(60, 67), got(60, 67, 70),  # another range: not the same block
        ask(0, 30), got(0, 30, 300),                           # already received
        ask(90, 120, 'recusado'), ask(90, 120), got(90, 120, 300)])  # told to wait: not a repetition
    assert result == {'pedidos': 8, 'pedidos_cancelados': 1, 'pedidos_recusados': 1, 'videos_cancelados': 1, 'repetidos_apos_cancelar': 1, 'repetidos_apos_receber': 1,
                      'bytes_novos_demais': 670, 'bytes_novos_alca': 300, 'bytes_repetidos': 300, 'bytes_cancelados': 100, 'segundos_distintos': 97}


def test_a_heartbeat_written_during_the_reading_is_not_an_outage(tmp_path):
    from datetime import UTC, datetime, timedelta
    from recorder.health import publish
    everyone = dict.fromkeys(comparativo.COURTS, 'recording')
    publish(tmp_path, everyone, datetime.now(UTC) + timedelta(milliseconds=200))
    assert comparativo.camera_states(tmp_path) == everyone
    publish(tmp_path, everyone, datetime.now(UTC) - timedelta(seconds=60))  # really stopped
    assert set(comparativo.camera_states(tmp_path).values()) == {'offline'}


def test_a_load_is_only_fully_prepared_if_nobody_waited_for_an_encode():
    ask = lambda spent, total: {'tipo': 'pedido', 'status': 200, 'codificando_s': spent, 's': total, 'primeiro_s': total, 'bytes': 300}
    trace = [[{'tipo': 'pedido', 'faixa': (n * 30, n * 30 + 30), 'estado': 'entregue'} for n in range(4)]]
    seen = lambda *lines: comparativo.cache_seen({'servidor': {'http': comparativo.http_summary(list(lines))}, 'rastro': trace})['situacao']
    ready = ask(0, .01)
    assert seen(ready, ready, ready, ready) == 'totalmente preparado'
    assert seen(ready, ready, ready, ask(0, 4)) == 'parcialmente preparado'  # waited for somebody else's
    assert seen(ready, ready, ask(4, 9), ask(4, 5)) == 'parcialmente preparado'
    assert seen(*[ask(4, 5)] * 4) == 'frio'
    refused = {'tipo': 'pedido', 'status': 503, 'codificando_s': 0, 's': 0, 'primeiro_s': 0, 'bytes': 40}
    assert comparativo.http_summary([ready, refused, refused])['respostas'] == {'pedido': {'200': 1, '503': 2}}


def test_the_final_report_uses_whatever_was_finished(tmp_path):
    (tmp_path / 'banda').mkdir()
    (tmp_path / 'banda' / 'parcial.json').write_text('[]')
    (tmp_path / '16-frio-r1').mkdir()  # interrupted before its first round ended
    (tmp_path / 'etapas.tsv').write_text('etapa\tresultado\tsegundos\n16-frio-r2\tNÃO COUBE NO TEMPO\t0\n')
    text = relatorio.report(tmp_path)
    assert 'Interrompido; veja `banda/parcial.json`' in text and 'NÃO COUBE' in text
    assert 'Não medido nesta execução: 16 pessoas, cache frio, uma compra a cada 25 s' in text and 'Preparo das 48 h' in text.split('Não medido')[1]


def test_every_kind_of_block_prepared_in_advance_counts():
    """Physical run of 31/12/2026: the older ones stood still at 8 while 20 recent steps
    were made, and the preparation was reported as stopped."""
    assert comparativo.prepared({'preparation': {'recent': 25, 'backlog': 8, 'pairs': 20}}) == 53
    assert comparativo.prepared({'preparation': {'recent': 5, 'backlog': 8}}) == 13
    assert comparativo.prepared({}) is None
