"""A refusal is not a cancellation, in new and in old recordings of the load tests."""
import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('analisar_carga', Path(__file__).parents[1] / 'infrastructure' / 'scripts' / 'analisar-carga.py')
analysis = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(analysis)


def ask(at, start, state, ms, **more):
    return {'tipo': 'pedido', 'faixa': [start, start + 30], 'estado': state, 'inicio': at, 'ms': ms, **more}


def test_refusals_queue_and_cancellations_are_told_apart():
    old = lambda state, ms, **more: analysis.outcome(ask(0, 0, state, ms, **more))
    assert old('cancelado', 9) == old('recusado', 9) == 'recusado'
    assert old('cancelado', 60_020) == 'fila' and old('cancelado', 23_800) == 'cancelado'
    # The status recorded by the current harness decides; time is only for old results.
    assert old('cancelado', 40, http=200) == 'cancelado' and old('recusado', 300, http=503) == 'recusado'
    assert old('cancelado', 50, bytes=65536) == 'cancelado' and old('entregue', 20) == 'entregue'


def cell(state, traces, people=None):
    encodes = {'previa': {'s': {'n': 3, 'media': 6}}, 'exportacao': {'s': {'n': 6, 'media': 10}}}
    result = {'usuarios': 2, 'cache': state, 'rodada': 1, 'versao': 'atual', 'duracao_s': 120, 'nucleos': 8, 'rastro': traces, 'erros': ['visitante 1: TimeoutError'],
              'servidor': {'codificacoes': encodes, 'cpu_api_s': 90}, 'partes': {'normal': {'bytes': 6_000_000, 'origem': {'segundos_distintos': 90}}},
              'host': {'cpu_pct': {'media': 80}, 'api_cpu_pct_um_nucleo': {'media': 400}, 'gravador_cpu_pct_um_nucleo': {'media': 8}}}
    return result | ({'visitantes': people} if people else {})


def test_normalised_work_and_who_finished():
    cold = cell('frio', [[ask(0, 0, 'entregue', 5000)], [ask(0, 30, 'entregue', 9000)]])
    warm = cell('quente', [[ask(0, 0, 'cancelado', 8), ask(6, 0, 'entregue', 20)], [ask(0, 60, 'cancelado', 60_010), ask(66, 60, 'entregue', 10)]],
                [{'indice': 0, 'terminou': True, 'erros': [], 'etapas': [{'concluida': True}] * 3}, {'indice': 1, 'terminou': False, 'erros': ['visitante 1: x'], 'etapas': [{'concluida': False}]}])
    result = analysis.analyse(warm, analysis.delivered(cold))
    assert result['Pessoas que terminaram o roteiro'] == '1 de 2' and result['Pessoas com algum erro'] == '1'
    assert result[analysis.STEPS] == '4 / 3'
    assert result['Recusados na chegada (503)'] == result['… de bloco que já estava pronto'] == result['Devolvidos após 60 s de fila (429)'] == '1'
    assert result['Pedidos de novo: após recusa / fila / cancelamento'] == '1 / 1 / 0'
    assert result['Trechos que ninguém tinha recebido antes'] == '1'
    assert result['Exportações, por minuto'] == '6 · 3,0'
    assert result['CPU da máquina: total / API e FFmpeg / gravação / teste e sistema (%)'] == '80 / 50 / 1 / 29'
    text = analysis.markdown([cold, warm], 'x')
    assert '## 2 pessoas, cache quente' in text and '- atual, 1ª: visitante 1: x' in text
