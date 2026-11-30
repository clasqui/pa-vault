"""Optional native acceptance: reopen evidence on private Xvfb, via CLI and HTTP.

Uses the existing matching custom GUI and private SDK. No analyst GUI/profile or
original research input is touched. Authored traces are test data, not findings.
"""
import hashlib
import json
import os
from pathlib import Path
import select
import signal
import sqlite3
import subprocess
import tempfile
import time
from urllib.request import Request, urlopen

from numerical_fixture import ROOT, make_transfer_fixture

BIN = ROOT / 'build/pedri'
WEB = ROOT / 'build/pedri-web'
SDK = ROOT / '.deps/paraver/root/usr'
PREFIX = ROOT / 'build-custom/install'


def main():
    base = ROOT / 'build-custom/open-paraver-verification'
    base.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix='native-', dir=base))
    home, vault = out / 'home', out / 'vault'
    home.mkdir()
    env = dict(os.environ, HOME=str(home), PARAVER_HOME=str(PREFIX), GDK_BACKEND='x11')
    env.pop('WAYLAND_DISPLAY', None)
    env.pop('PEDRI_PARAVER', None)
    env.pop('PA_VAULT_PARAVER', None)  # Clear the legacy fallback to exercise the built-in default.
    env['LD_LIBRARY_PATH'] = ':'.join(map(str, [PREFIX / 'lib/paraver-kernel', SDK / 'lib/x86_64-linux-gnu', SDK / 'lib/x86_64-linux-gnu/sdl2-classic']))
    children, gui_pids = [], []
    xvfb_log = (out / 'xvfb.log').open('w')
    reader, writer = os.pipe()
    xvfb = subprocess.Popen([str(SDK / 'bin/Xvfb'), '-displayfd', str(writer), '-screen', '0', '1280x900x24', '-nolisten', 'tcp', '-ac', '-noreset'],
                            env=env, pass_fds=(writer,), stdout=xvfb_log, stderr=subprocess.STDOUT)
    children.append(xvfb)
    os.close(writer)
    try:
        assert select.select([reader], [], [], 10)[0], 'Private Xvfb did not announce a display'
        number = os.read(reader, 64).decode().strip()
        assert number.isdigit(), 'Invalid private display identifier'
        env['DISPLAY'] = ':' + number
        os.close(reader)
        profile = subprocess.run([str(ROOT / 'build-custom/verification/profile-setup')], env=env, capture_output=True, text=True, timeout=10)
        assert profile.returncode == 0, profile.stderr

        def cli(*args):
            r = subprocess.run([str(BIN), '--vault', str(vault), *map(str, args)], env=env, capture_output=True, text=True, timeout=15)
            assert r.returncode == 0, r.stderr
            return json.loads(r.stdout)

        def sql_state():
            with sqlite3.connect(vault / 'vault.sqlite3') as db:
                return [db.execute('SELECT * FROM '+table+' ORDER BY 1').fetchall() for table in ['records', 'revisions', 'settings']]

        def titles():
            r = subprocess.run([str(SDK / 'bin/xdotool'), 'search', '--onlyvisible', '--name', '.*'], env=env, capture_output=True, text=True, timeout=3)
            names = []
            for window in r.stdout.split():
                name = subprocess.run([str(SDK / 'bin/xdotool'), 'getwindowname', window], env=env, capture_output=True, text=True, timeout=3)
                if name.returncode == 0:
                    names.append(name.stdout.strip())
            return names

        def expect_windows(expected):
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                names = titles()
                if all(any(label in title and trace in title for title in names) for label, trace in expected):
                    return names
                time.sleep(0.1)
            raise AssertionError('Native windows not loaded: '+json.dumps({'expected': expected, 'actual': titles()}))

        def alive(pid):
            try:
                return Path(f'/proc/{pid}/stat').read_text().split(') ', 1)[1][0] != 'Z'
            except (FileNotFoundError, ProcessLookupError):
                return False

        def stop_gui(pid):
            if alive(pid):
                os.kill(pid, signal.SIGTERM)
                deadline = time.monotonic() + 4
                while alive(pid) and time.monotonic() < deadline:
                    time.sleep(0.05)
                if alive(pid):
                    os.kill(pid, signal.SIGKILL)

        traces = []
        histogram = None
        for letter in ['a', 'b']:
            trace, table = make_transfer_fixture(out / ('run '+letter+';literal'), factor=1 if letter == 'a' else 2)
            destination = trace.with_name('trace-'+letter+'.prv')
            trace.with_suffix('.pcf').rename(destination.with_suffix('.pcf'))
            trace.rename(destination)
            traces.append(destination)
            if letter == 'a':
                histogram = table
        template = (ROOT / 'wxparaver-4.12.0/src/paraver-cfgs/CUDA/cuda_kernel.cfg').read_text()
        template = template.replace('CUDA kernel execution', 'Transfer direction').replace('CUDA kernel', 'Transfer direction').replace('63000006', '63000001')
        analysis = cli('analysis', 'create', '--title', 'Native reopen verification', '--code-name', 'Authored transfer fixtures')
        evidence = None
        for index, (name, trace) in enumerate([('Open A first', traces[0]), ('Open B', traces[1]), ('Open A second', traces[0])]):
            cfg = out / (str(index)+'.saved')  # Stage must supply a .cfg suffix to Paraver.
            cfg.write_text(template.replace('window_name Transfer direction', 'window_name '+name))
            args = ['capture', '--title', 'Native open fixture', '--trace', trace, '--cfg', cfg, '--kind', 'timeline']
            if evidence:
                args += ['--evidence', evidence['id']]
            evidence = cli(*args)
        evidence = cli('capture', '--title', 'Additional histogram', '--evidence', evidence['id'], '--trace', traces[0], '--cfg', histogram, '--kind', 'histogram')
        before = sql_state()
        hashes = {str(p.relative_to(vault)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (vault / 'objects').rglob('*') if p.is_file()}
        report = {'analysis_id': analysis['id'], 'evidence_id': evidence['id'], 'display': env['DISPLAY'], 'cases': []}

        launch = cli('open', evidence['id'], '--view', evidence['views'][0]['id'])
        pid = int(launch['pid'])
        gui_pids.append(pid)
        names = expect_windows([('Open A first', 'trace-a')])
        assert not any('Open A second @' in n or 'Open B @' in n for n in names), names
        report['cases'].append({'operation': 'CLI single view', 'launch': launch, 'native_titles': names})
        stop_gui(pid)

        server_log = (out / 'web.log').open('w')
        server = subprocess.Popen([str(WEB), '--vault', str(vault), '--cli', str(BIN), '--port', '0', '--paraver', str(ROOT / 'scripts/paraver-evidence.sh')],
                                  env=env, stdout=subprocess.PIPE, stderr=server_log, text=True)
        children.append(server)
        assert select.select([server.stdout], [], [], 10)[0], 'Web server did not announce its URL'
        url = server.stdout.readline().strip()
        assert url.startswith('http://127.0.0.1:'), url
        origin = url.rstrip('/')
        with urlopen(url+'api/session', timeout=5) as r:
            session = json.load(r)

        def post(fields):
            from urllib.parse import urlencode
            request = Request(url+'api/open-paraver', data=urlencode(fields).encode(), headers={'Origin': origin, 'X-CSRF-Token': session['token'], 'Content-Type': 'application/x-www-form-urlencoded'})
            with urlopen(request, timeout=15) as r:
                return json.load(r)

        launch = post({'id': evidence['id'], 'analysis': analysis['id']})
        pid = int(launch['pid'])
        gui_pids.append(pid)
        names = expect_windows([('Open A first', 'trace-a'), ('Open A second', 'trace-a'), ('Open B', 'trace-b'), ('Transfer bytes fixture', 'trace-a')])
        image = subprocess.run(['import', '-display', env['DISPLAY'], '-window', 'root', str(out / 'all-views.png')], env=env, capture_output=True, text=True, timeout=10)
        assert image.returncode == 0, image.stderr
        report['cases'].append({'operation': 'HTTP all evidence views', 'launch': launch, 'native_titles': names})
        stop_gui(pid)

        launch = post({'id': evidence['id'], 'view': evidence['views'][1]['id'], 'analysis': analysis['id']})
        pid = int(launch['pid'])
        gui_pids.append(pid)
        names = expect_windows([('Open B', 'trace-b')])
        assert not any('Open A first @' in n or 'Open A second @' in n for n in names), names
        report['cases'].append({'operation': 'HTTP selected view', 'launch': launch, 'native_titles': names})
        stop_gui(pid)
        assert sql_state() == before, 'Opening must not change records, revisions, settings'
        assert hashes == {str(p.relative_to(vault)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (vault / 'objects').rglob('*') if p.is_file()}
        assert cli('verify')['ok']
        report['vault_unchanged'] = True
        (out / 'report.json').write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps({'report': str(out / 'report.json'), 'screenshot': str(out / 'all-views.png'), 'native_cases': len(report['cases']), 'vault_unchanged': True}, indent=2))
    finally:
        for pid in gui_pids:
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        for child in reversed(children):
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)
        xvfb_log.close()


if __name__ == '__main__':
    main()
