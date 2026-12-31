import argparse
import importlib.util
from pathlib import Path

import pytest

pytest.importorskip('playwright')
SPEC = importlib.util.spec_from_file_location('comparativo', Path(__file__).parents[1] / 'infrastructure' / 'playwright' / 'comparativo.py')
comparativo = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(comparativo)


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


def test_only_loads_past_a_target_or_inconclusive_are_repeated():
    cells = [{'versao': v, 'usuarios': u, 'cache': 'frio', 'falhas': {}, 'servidor': {'vaapi_fallbacks': 0}} for v in 'ab' for u in (8, 16)]
    rows = {'a': {(8, 'frio'): row(), (16, 'frio'): row()}, 'b': {(8, 'frio'): row(), (16, 'frio'): row(opening=(1200,))}}
    assert comparativo.unsettled('a', 'b', rows, cells, 'original') == {(16, 'frio'): ['Abertura do player (p50)']}
    cells[2]['falhas'] = {'503': 1}
    assert set(comparativo.unsettled('a', 'b', rows, cells, 'original')) == {(8, 'frio'), (16, 'frio')}
    # The traffic explained by the handle is reported, but only repeated when the work is the same.
    rows = {'a': {(4, 'frio'): row()}, 'b': {(4, 'frio'): row(traffic=(1200,))}}
    assert comparativo.unsettled('a', 'b', rows, [], 'original') == {}
    assert len(comparativo.unsettled('a', 'b', rows, [], 'equivalente')[4, 'frio']) == 2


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
    spec = importlib.util.spec_from_file_location('bateria', Path(__file__).parents[1] / 'infrastructure' / 'scripts' / 'relatorio-bateria.py')
    battery = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(battery)
    (tmp_path / 'banda').mkdir()
    (tmp_path / 'banda' / 'parcial.json').write_text('[]')
    (tmp_path / '16-frio-r1').mkdir()  # interrupted before its first round ended
    (tmp_path / 'etapas.tsv').write_text('etapa\tresultado\tsegundos\n16-frio-r2\tNÃO COUBE NO TEMPO\t0\n')
    text = battery.report(tmp_path)
    assert 'Interrompido; veja `banda/parcial.json`' in text and 'NÃO COUBE' in text and text.count('Não medido.') == 8
