"""Verify an actual GUI capture of numerical_fixture's authored transfers.

Run only against the disposable vault created for the custom-build smoke test.
This does not automate the GUI or claim any measured application performance.
"""
import hashlib
import json
from pathlib import Path
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
VAULT = ROOT / 'build-custom/verification/vault'
CLI = ROOT / 'build/pa-vault'
RENDERER = ROOT / 'build-custom/install/bin/paramedir'


def cli(*args):
    result = subprocess.run([str(CLI), '--vault', str(VAULT), *args],
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def check(evidence):
    assert len(evidence['views']) == 1
    view = evidence['views'][0]
    assert view['result_mode'] == view['presentation'] == 'table'
    assert view['numerical']['status'] == 'parsed'
    table, = view['numerical']['tables']
    assert table['columns'] == ['Device-to-host', 'Host-to-device']
    assert table['rows'][0]['values'] == [4096, 2048]
    cfg = VAULT / view['cfg']['path']
    assert cfg.is_file() and '< NEW ANALYZER2D >' in cfg.read_text()
    images = [VAULT / a['path'] for a in view['artifacts'] if a['path'].endswith('.png')]
    assert len(images) == 1
    image = images[0].read_bytes()
    assert image[:8] == b'\x89PNG\r\n\x1a\n'
    width, height = struct.unpack('>II', image[16:24])
    assert width > 100 and height > 100
    return hashlib.sha256(cfg.read_bytes()).hexdigest(), hashlib.sha256(image).hexdigest()


if __name__ == '__main__':
    evidence, = cli('list')
    before = check(evidence)
    assert cli('verify')['ok']
    generated = cli('regenerate', evidence['id'], '--paramedir', str(RENDERER))
    assert check(generated) == before, 'Regeneration changed the CFG or saved snapshot'
    assert cli('show', evidence['id']) == generated
    assert cli('verify')['ok']
    print(json.dumps({'evidence_id': evidence['id'], 'direct_gui_capture': True,
                      'cfg_and_png_verified': True, 'presentation': 'table',
                      'columns': generated['views'][0]['numerical']['tables'][0]['columns'],
                      'values': generated['views'][0]['numerical']['tables'][0]['rows'][0]['values'],
                      'custom_paramedir_regeneration': True,
                      'renderer_version': generated['views'][0]['provenance']['version']}, indent=2))
