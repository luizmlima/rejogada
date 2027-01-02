import importlib.util
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).parents[1]
SPEC = importlib.util.spec_from_file_location('verificar', ROOT / 'infrastructure' / 'scripts' / 'verificar-configuracao.py')
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)
PROFILE = check.profile(check.PROFILE.read_text())
CODE = '\n'.join(p.read_text() for folder in ('backend', 'recorder', 'video_worker') for p in (ROOT / folder).glob('*.py'))


def test_only_known_plain_settings_are_ever_read():
    names = PROFILE.keys() | set(check.RETIRED) | set(check.LOCAL)
    raw = b'\0'.join([b'ARENA_VIDEO_ENCODER=vaapi', b'ARENA_MP_ACCESS_TOKEN=segredo', b'ARENA_R2_SECRET_KEY=segredo', b'ARENA_VAAPI_DEVICE=a b?c=segredo', b''])
    assert check.selected(raw, names) == {'ARENA_VIDEO_ENCODER': 'vaapi', 'ARENA_VAAPI_DEVICE': '(valor oculto)'}
    assert not any(word in name for name in names for word in ('TOKEN', 'SECRET', 'KEY', 'MP_', 'ACCOUNT'))


def test_anything_absent_or_different_is_reported():
    assert {row[3] for row in check.compare(PROFILE, PROFILE)} == {'igual'}
    state = {row[0]: row[3] for row in check.compare(PROFILE | {'ARENA_VIDEO_ENCODER': 'vaapi-strict', 'ARENA_PREVIEW_LANES': '1'}, PROFILE)}
    assert state['ARENA_VIDEO_ENCODER'] == state['ARENA_PREVIEW_LANES'] == 'DIFERENTE'
    assert {row[3] for row in check.compare({}, PROFILE)} == {'DIFERENTE'}


def test_the_code_reads_every_setting_of_the_profile_and_no_retired_one():
    read = set(re.findall(r'ARENA_[A-Z0-9_]+', CODE))
    assert PROFILE.keys() <= read
    assert not read & set(check.RETIRED)


def test_the_api_unit_loads_the_profile_after_the_file_of_the_installation():
    unit = (ROOT / 'infrastructure' / 'systemd' / 'arena-api.service').read_text()
    files = re.findall(r'^EnvironmentFile=(.*)', unit, re.M)
    assert [Path(f).name for f in files] == ['pilot.env', 'homologada.env']
    assert files[1].endswith(str(check.PROFILE.relative_to(ROOT)))


def test_the_profile_reaches_the_export_command(monkeypatch):
    from video_worker.encoding import h264_command, purchase_crf
    assert PROFILE['ARENA_VAAPI_QP'] == '28'
    command = ('ffmpeg', '-i', 'in.ts', '-vf', 'fps=30', '-c:v', 'libx264', '-crf', '26', 'out.mp4')
    for value, crf in ((PROFILE['ARENA_VAAPI_QP'], 26), ('24', 22)):  # changed in local.env, without new code
        monkeypatch.setenv('ARENA_VAAPI_QP', value)
        made = h264_command(command, 'vaapi')
        assert made[made.index('-qp') + 1] == value and purchase_crf() == crf
        assert check.purchase({'ARENA_VAAPI_QP': value}) == f'QP {value} na GPU; CRF {crf} se a CPU precisar refazer'
    for bad in ('alto', '60', '(valor oculto)'):
        assert 'VALOR INVÁLIDO' in check.purchase({'ARENA_VAAPI_QP': bad})
    assert check.purchase({}).startswith('QP 28')


def test_what_the_live_process_has_is_what_is_shown(tmp_path):
    (tmp_path / 'systemctl').write_text('#!/bin/sh\necho $TARGET\n')
    (tmp_path / 'systemctl').chmod(0o755)
    for changed, code in (({}, 0), ({'ARENA_MEDIA_TOTAL_MBPS': '24'}, 1), ({'ARENA_VAAPI_QP': '24'}, 1)):  # an old file read after the profile
        service = subprocess.Popen(['/bin/sleep', '30'], env=PROFILE | changed | {'ARENA_MP_ACCESS_TOKEN': 'segredo'})
        try:
            shown = subprocess.run([sys.executable, check.__file__, '--storage', str(tmp_path)], capture_output=True, text=True,
                                   env=os.environ | {'PATH': f'{tmp_path}:{os.environ["PATH"]}', 'TARGET': str(service.pid)})
        finally:
            service.kill(); service.wait()
        assert shown.returncode == code and 'segredo' not in shown.stdout, shown.stdout + shown.stderr
        assert f"QP {changed.get('ARENA_VAAPI_QP', 28)} na GPU" in shown.stdout
        assert ('lido depois do perfil' in shown.stdout) == bool(changed)
        assert 'segunda a sexta 17:00–00:00; sábado e domingo 15:00–00:00' in shown.stdout
