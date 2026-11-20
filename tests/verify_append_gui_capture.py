"""Start/drive a private native append acceptance session (authored data).

Requires --reference matching SDK/build; never touches analyst HOME/display.
The start process owns and cleans up both GUI and Xvfb on --stop.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import select
import subprocess
import struct
import time
from numerical_fixture import make_transfer_fixture

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build-custom/append-native/gui'
STATE = OUT / 'session.json'
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--reference', type=Path)
p.add_argument('--start', action='store_true')
p.add_argument('--action', nargs=argparse.REMAINDER)
p.add_argument('--stop', action='store_true')
p.add_argument('--verify', action='store_true')
p.add_argument('--checkpoint', action='store_true', help='save first histogram readback before the second append')
p.add_argument('--check-cancel', action='store_true', help='verify cancellation before any capture')
a = p.parse_args()
if a.start:
    assert a.reference, '--reference required'
    reference = a.reference.resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    home = OUT / 'home'; home.mkdir(exist_ok=True)
    tmp = OUT / 'tmp'; tmp.mkdir(exist_ok=True)
    sdk = reference / '.deps/paraver/root/usr'
    prefix = ROOT / 'build-custom/install'
    env = dict(os.environ, HOME=str(home), TMPDIR=str(tmp), PARAVER_HOME=str(prefix), GDK_BACKEND='x11', PA_VAULT_HOME=str(OUT / 'vault'))
    env.pop('WAYLAND_DISPLAY', None)
    env['PATH'] = str(ROOT / 'build') + ':' + str(prefix / 'bin') + ':' + env['PATH']
    env['LD_LIBRARY_PATH'] = ':'.join(map(str, [prefix / 'lib/paraver-kernel', sdk / 'lib/x86_64-linux-gnu', sdk / 'lib/x86_64-linux-gnu/sdl2-classic']))
    rd, wr = os.pipe()
    xvfb = subprocess.Popen([str(sdk / 'bin/Xvfb'), '-displayfd', str(wr), '-screen', '0', '1280x900x24', '-nolisten', 'tcp', '-noreset'], env=env, pass_fds=(wr,), stdout=(OUT / 'xvfb.log').open('w'), stderr=subprocess.STDOUT)
    os.close(wr)
    assert select.select([rd], [], [], 10)[0]
    env['DISPLAY'] = ':' + os.read(rd, 64).decode().strip(); os.close(rd)
    try:
        subprocess.run([str(reference / 'build-custom/verification/profile-setup')], env=env, check=True)
        trace, histogram = make_transfer_fixture(OUT / 'authored-transfer')
        template = (ROOT / 'wxparaver-4.12.0/src/paraver-cfgs/CUDA/cuda_kernel.cfg').read_text()
        timeline = OUT / 'timeline.cfg'
        timeline.write_text(template.replace('CUDA kernel execution', 'Transfer direction').replace('CUDA kernel', 'Transfer direction').replace('63000006', '63000001'))
        def cli(*args):
            r = subprocess.run([str(ROOT / 'build/pa-vault'), '--vault', env['PA_VAULT_HOME'], *args], env=env, text=True, capture_output=True, check=True)
            return json.loads(r.stdout)
        analysis = cli('analysis', 'create', '--title', 'Native append acceptance', '--code-name', 'Authored transfer fixture')
        target = cli('create', '--title', 'Existing comparative evidence', '--hint', 'Transfer behavior', '--group', 'Direction effect', '--notes', 'Preserve notes and title', '--tags', 'native,append')
        # Keep another analysis active: every native append must pin this target's analysis.
        active = cli('analysis', 'create', '--title', 'Other active analysis')
        (OUT / 'initial-export.json').write_text(json.dumps(cli('export', '--analysis', analysis['id']), indent=2))
        gui = subprocess.Popen([str(ROOT / 'scripts/paraver-evidence.sh'), str(trace), str(timeline), str(histogram)], env=env, stdout=(OUT / 'gui.log').open('w'), stderr=subprocess.STDOUT)
        state = {'out':str(OUT), 'env':{k:env[k] for k in ['HOME','TMPDIR','PARAVER_HOME','GDK_BACKEND','PA_VAULT_HOME','PATH','LD_LIBRARY_PATH','DISPLAY']}, 'sdk':str(sdk), 'target':target, 'analysis':analysis, 'active':active, 'gui_pid':gui.pid, 'xvfb_pid':xvfb.pid, 'actions':[]}
        STATE.write_text(json.dumps(state, indent=2))
        print(STATE, flush=True)
        try:
            while gui.poll() is None and not (OUT / 'stop').exists():time.sleep(.2)
        finally:
            if gui.poll() is None:gui.terminate()
            gui.wait(timeout=10)
    finally:
        xvfb.terminate(); xvfb.wait(timeout=10)
else:
    state = json.loads(STATE.read_text())
    env = dict(os.environ, **state['env']); env.pop('WAYLAND_DISPLAY', None)
    if a.action:
        result = subprocess.run([state['sdk'] + '/bin/xdotool', *a.action], env=env, text=True, capture_output=True, timeout=20)
        time.sleep(.8)
        snapshot = OUT / ('step-%02d.png' % len(state['actions']))
        subprocess.run(['import', '-display', env['DISPLAY'], '-window', 'root', str(snapshot)], env=env, check=True)
        entry = {'argv':a.action, 'returncode':result.returncode, 'stdout':result.stdout, 'stderr':result.stderr, 'screenshot':str(snapshot)}
        state['actions'].append(entry); STATE.write_text(json.dumps(state, indent=2)); print(json.dumps(entry, indent=2))
    if a.stop:(OUT / 'stop').touch()
    if a.verify or a.checkpoint or a.check_cancel:
        vault = Path(env['PA_VAULT_HOME'])
        def cli(*args):
            r = subprocess.run([str(ROOT / 'build/pa-vault'), '--vault', str(vault), *args], env=env, text=True, capture_output=True, check=True)
            return json.loads(r.stdout)
        target = cli('show', state['target']['id'], '--analysis', state['analysis']['id'])
        if a.checkpoint:
            assert len(target['views']) == 1 and target['views'][0]['kind'] == 'histogram'
            (OUT / 'histogram-readback.json').write_text(json.dumps(target, indent=2))
            print('Saved first histogram checkpoint')
        if a.check_cancel:
            snapshot = cli('export', '--analysis', state['analysis']['id'])
            assert snapshot == json.loads((OUT / 'initial-export.json').read_text())
            assert not list((vault / 'objects').rglob('*'))
            assert not list(Path(env['TMPDIR']).glob('*capture*'))
            (OUT / 'cancel-readback.json').write_text(json.dumps(snapshot, indent=2))
            print('Cancellation preserved the complete export and left no assets or staging exports')
    if a.verify:
        for key in ('id','title','analysis_id','group_id','notes','tags','recommendations','created_at'):
            assert target[key] == state['target'][key], key
        assert [v['kind'] for v in target['views']] == ['histogram','timeline']
        assert target['views'][0] == json.loads((OUT / 'histogram-readback.json').read_text())['views'][0]
        histogram = target['views'][0]
        assert histogram['result_mode'] == 'table' and histogram['presentation'] == 'table'
        table = histogram['numerical']['tables'][0]
        assert table['columns'] == ['Device-to-host','Host-to-device']
        assert table['rows'][0]['values'] == [4096,2048]
        records = cli('list', '--type', 'evidence', '--analysis', state['analysis']['id'])
        assert len(records) == 2
        saved = next(x for x in records if x['id'] != target['id'])
        assert saved['title'] == 'Save workflow regression'
        assert len(saved['views']) == 1 and saved['views'][0]['kind'] == 'timeline'
        assert cli('analysis', 'current')['id'] == state['active']['id']
        assert cli('list', '--type', 'evidence', '--analysis', state['active']['id']) == []
        assets = []
        for evidence in (target,saved):
            for view in evidence['views']:
                cfg = (vault / view['cfg']['path']).read_bytes()
                assert b'window_name' in cfg
                for asset in [view['cfg'], *view['artifacts']]:
                    data = (vault / asset['path']).read_bytes()
                    assert len(data) == asset['size']
                    assert hashlib.sha256(data).hexdigest() == asset['hash']
                    descriptor = dict(asset)
                    if asset['path'].endswith('.png'):
                        assert data.startswith(b'\x89PNG\r\n\x1a\n')
                        descriptor['dimensions'] = struct.unpack('>II', data[16:24])
                        assert min(descriptor['dimensions']) > 10
                    assets.append(descriptor)
                assert view['legend']['status'] == 'available'
        assert not list(Path(env['TMPDIR']).glob('*capture*'))
        assert cli('verify')['ok']
        report = {'native_binary':str((ROOT / 'build-custom/install/bin/wxparaver.bin').resolve()),
                  'home':env['HOME'], 'display':env['DISPLAY'], 'target':target,
                  'save_regression':saved, 'verified_assets':assets,
                  'active_analysis_unchanged':True, 'cancellation_readback':str(OUT / 'cancel-readback.json'),
                  'verify':cli('verify')}
        (OUT / 'acceptance.json').write_text(json.dumps(report, indent=2))
        print('Verified actual native append + Save regression:', OUT / 'acceptance.json')
