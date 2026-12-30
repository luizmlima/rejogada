import argparse
import importlib.util
from pathlib import Path

import pytest

pytest.importorskip('playwright')
SPEC = importlib.util.spec_from_file_location('comparativo', Path(__file__).parents[1] / 'infrastructure' / 'playwright' / 'comparativo.py')
comparativo = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(comparativo)


def row(**changes):
    base = {'bytes_normal': 1000, 'duplicadas': {'bloco_pedido': 1, 'miniaturas': 0, 'quadro': 0}, 'host': {'cpu_pct': 40}, 'cameras_min': 4, 'erros': [],
            'tempos': {'abertura_ms': {'n': 20, 'p50': 1000, 'p95': 1500}, 'exportacao_s': {'n': 30, 'p50': 2, 'p95': 4}}}
    return base | changes


def states(new):
    return {name: state for name, _, _, state in comparativo.verdicts('a', 'b', {'a': {(4, 'frio'): row()}, 'b': {(4, 'frio'): new}})}


def test_targets_accept_equal_results_and_reject_regressions():
    assert set(states(row()).values()) == {'OK'}
    worse = states(row(bytes_normal=1030, host={'cpu_pct': 46}, cameras_min=3, erros=['x'], duplicadas={'bloco_pedido': 2, 'miniaturas': 1, 'quadro': 0},
                       tempos={'abertura_ms': {'n': 20, 'p50': 1060, 'p95': 1500}, 'exportacao_s': {'n': 30, 'p50': 2, 'p95': 4.3}}))
    assert set(worse.values()) == {'FORA'}


def test_few_samples_are_inconclusive_and_missing_data_is_not_an_approval():
    few = states(row(cameras_min=None, tempos={'abertura_ms': {'n': 20, 'p50': 1000, 'p95': 1500}, 'exportacao_s': {'n': 5, 'p50': 2, 'p95': 9}}))
    assert few['Exportação (p95)'] == 'INCONCLUSIVO' and few['Câmeras gravando durante o teste'] == 'SEM DADOS'
    assert states(row(tempos={}))['Abertura do player (p50)'] == 'SEM DADOS'


def test_version_argument():
    assert comparativo.version_argument('nova=HEAD,HOLD_MS=300') == ('nova', 'HEAD', {'HOLD_MS': '300'})
    for bad in ('semcommit=', 'a=--output', '../x=HEAD', 'a=HEAD,HOLD'):
        with pytest.raises(argparse.ArgumentTypeError):
            comparativo.version_argument(bad)
