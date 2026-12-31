import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('verificar', Path(__file__).parents[1] / 'infrastructure' / 'scripts' / 'verificar-configuracao.py')
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)


def test_only_known_plain_settings_are_ever_read():
    names = check.DEFAULTS.keys() | check.APPROVED.keys()
    raw = b'\0'.join([b'ARENA_VIDEO_ENCODER=vaapi', b'ARENA_MP_ACCESS_TOKEN=segredo', b'ARENA_R2_SECRET_ACCESS_KEY=segredo', b'ARENA_VAAPI_DEVICE=a b?c=segredo', b''])
    assert check.selected(raw, names) == {'ARENA_VIDEO_ENCODER': 'vaapi', 'ARENA_VAAPI_DEVICE': '(valor oculto)'}
    assert not any(word in name for name in names for word in ('TOKEN', 'SECRET', 'KEY', 'MP_', 'R2'))


def test_a_missing_encoder_is_reported_because_the_code_then_uses_the_cpu():
    bench = {'ARENA_VIDEO_ENCODER': 'vaapi'}
    state = lambda live, name: next(row[3] for row in check.compare(live, bench) if row[0] == name)
    assert state({}, 'ARENA_VIDEO_ENCODER') == 'DIFERENTE'
    assert state({'ARENA_VIDEO_ENCODER': 'vaapi-strict'}, 'ARENA_VIDEO_ENCODER') == 'igual'
    assert state({}, 'ARENA_PREVIEW_CACHE_MAX_MIB') == 'DIFERENTE'
    assert state({'ARENA_PREVIEW_CACHE_MAX_MIB': '18432'}, 'ARENA_PREVIEW_CACHE_MAX_MIB') == 'igual'
