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
