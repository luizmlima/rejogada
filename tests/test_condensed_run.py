"""Selective second round and final report, with the measurement itself replaced."""
from contextlib import contextmanager
import importlib.util
import json
from pathlib import Path
import sys
import time

import pytest

pytest.importorskip('playwright')
ROOT = Path(__file__).parents[1]
SPEC = importlib.util.spec_from_file_location('condensado', ROOT / 'infrastructure' / 'scripts' / 'relatorio-condensado.py')
condensed = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(condensed)
bench = condensed.comparativo


def cell(version, users, opening):
    summary = {'media': 40, 'max': 80}
    part = {'bytes': 1000, 'requisicoes': 10, 'por_tipo': {}, 'duplicadas': {'bloco_pedido': 0, 'miniaturas': 0}, 'origem': {'pedidos': 4}}
    return {'usuarios': users, 'duracao_s': 100, 'partes': {'normal': part, 'intenso': part}, 'canceladas': {}, 'falhas': {}, 'tempos': {'abertura_ms': bench.percentiles([opening])},
            'quadros_video_arraste': 0, 'tarefas_longas': 0, 'exportacoes': {'pagamento_ate_pronto_s': bench.percentiles([5]), 'render_s': None, 'fila_s': bench.percentiles([.2])},
            'servidor': {'uploads_r2': 0, 'vaapi_fallbacks': 0, 'cpu_api_s': 1, 'arquivos_gerados': {}, 'codificacoes': {}}, 'host': {'cpu_pct': summary, 'ram_mib': summary, 'cameras_gravando': {'media': 4, 'max': 4, 'min': 4}},
            'temperatura_limite': False, 'reducoes_por_calor': 0, 'reduzido_por_calor_ms': 0, 'cameras_estados': {'recording': 4}, 'espera_cameras_s': 60, 'rastro': [], 'erros': [], 'amostras': {'abertura_ms': [opening], 'exportacao_s': [5]}}


@pytest.fixture
def compare(monkeypatch, tmp_path):
    ran, opening = [], {'atual': 1000}

    class Browser:
        async def close(self): pass

    class Playwright:
        chromium = property(lambda self: self)
        async def launch(self, **_): return Browser()
        async def __aenter__(self): return self
        async def __aexit__(self, *_): pass

    @contextmanager
    def services(*_):
        yield {'started': time.monotonic()}

    async def measure(_browser, _pw, _service, _storage, version, _seeded, users, *_):
        ran.append((version['label'], users))
        return cell(version['label'], users, opening['atual'] if (version['label'], users) == ('atual', 16) else 1000)
    for name, value in {'async_playwright': Playwright, 'services': services, 'measure': measure, 'source_media': lambda *_: (None, None), 'seed': lambda *_: None,
                        'export': lambda label, revision, settings, work: {'label': label, 'tree': work, 'commit': revision, 'settings': settings}}.items():
        monkeypatch.setattr(bench, name, value)
    monkeypatch.setattr(bench.base_bench, 'manifest_stats', lambda *_: {c: (0, 3700) for c in bench.COURTS})
    monkeypatch.setattr(bench.shutil, 'disk_usage', lambda *_: type('Disk', (), {'free': 2**40}))

    def run(name, *extra):
        ran.clear()
        monkeypatch.setattr(sys, 'argv', ['x', '--version', 'referencia=a', '--version', 'anterior=b', '--version', 'atual=c', '--users', '8', '16', '--skip', '8:quente',
                                          '--rounds', '1', '--pause', '0', '--report', str(tmp_path / name), *extra])
        return bench.main(), list(ran)
    return run, opening, tmp_path


def test_only_the_abnormal_load_is_measured_again_and_the_rounds_are_joined(compare):
    run, opening, folder = compare
    opening['atual'] = 1500
    _, ran = run('3-carga')
    assert ran == [(v, u) for v in ('referencia', 'anterior', 'atual') for u in (8, 16, 16)]
    again = ('--repeat-of', str(folder / '3-carga'))
    failed, ran = run('3-carga-repeticao', *again)
    # Reversed order, without the intermediate version, and the cold pass before the warm one.
    assert ran == [('atual', 16)] * 2 + [('referencia', 16)] * 2 and failed
    result = json.loads((folder / '3-carga-repeticao' / 'resultado.json').read_text())
    assert [c['rodada'] for c in result['celulas']] == [1] * 9 + [2] * 4 and len(result['versoes']) == 3
    text, clean = condensed.report(folder)
    assert not clean and '1 meta(s) fora, 0 inconclusiva(s)' in text and 'segunda rodada: repetido' in text and text.count('medição incompleta') == 2


def test_nothing_is_repeated_without_a_reason_or_without_time(compare):
    run, opening, folder = compare
    run('3-carga')
    assert run('3-carga-repeticao', '--repeat-of', str(folder / '3-carga'))[1] == []
    opening['atual'] = 1500
    run('1-quatro-original')
    assert run('1-quatro-original-repeticao', '--repeat-of', str(folder / '1-quatro-original'), '--finish-by', str(int(time.time()) + 300))[1] == []
    assert 'sem tempo antes do prazo' in condensed.report(folder)[0]


def test_an_interrupted_stage_keeps_what_was_measured_and_approves_nothing(tmp_path):
    (tmp_path / '3-carga').mkdir()
    (tmp_path / '3-carga' / 'parcial.json').write_text(json.dumps([cell('referencia', 8, 1000) | {'versao': 'referencia', 'cache': 'frio', 'rodada': 1}]))
    text, clean = condensed.report(tmp_path)
    assert not clean and 'execução ficou incompleta' in text and '| carga · 8 frio | referencia | 1 |' in text
