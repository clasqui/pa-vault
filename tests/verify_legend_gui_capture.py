"""Disposable native legend capture harness. Authored data, not research results.
Run --start in a background process, then --action JSON for explicit X11 input.
Every screenshot/action, CLI read, and real wx probe is retained under out.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import select
import subprocess
import tempfile
import time
from numerical_fixture import ROOT, make_transfer_fixture

BASE = ROOT / 'build-custom/legend-verification'
SDK = ROOT / '.deps/paraver/root/usr'
PREFIX = ROOT / 'build-custom/install'
STATE = BASE / 'gui-session.json'


def run(argv, env, **kwargs):
    return subprocess.run(list(map(str, argv)), env=env, capture_output=True, text=True, timeout=120, **kwargs)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--start', action='store_true')
    parser.add_argument('--action')
    parser.add_argument('--probe', action='store_true')
    parser.add_argument('--verify', action='store_true')
    parser.add_argument('--stop', action='store_true')
    args = parser.parse_args()
    if args.start:
        out = Path(tempfile.mkdtemp(prefix='native-gui-', dir=BASE))
        home = out / 'home'
        home.mkdir()
        (out / 'tmp').mkdir()
        env = dict(os.environ, HOME=str(home), TMPDIR=str(out / 'tmp'), PARAVER_HOME=str(PREFIX), GDK_BACKEND='x11', PA_VAULT_HOME=str(out / 'vault'))
        env.pop('WAYLAND_DISPLAY', None)
        env['PATH'] = str(ROOT / 'build') + ':' + str(PREFIX / 'bin') + ':' + env['PATH']
        env['LD_LIBRARY_PATH'] = ':'.join(map(str, [PREFIX / 'lib/paraver-kernel', SDK / 'lib/x86_64-linux-gnu', SDK / 'lib/x86_64-linux-gnu/sdl2-classic']))
        rd, wr = os.pipe()
        log = (out / 'xvfb.log').open('w')
        xvfb = subprocess.Popen([str(SDK / 'bin/Xvfb'), '-displayfd', str(wr), '-screen', '0', '1280x900x24', '-nolisten', 'tcp', '-ac', '-noreset'], env=env, pass_fds=(wr,), stdout=log, stderr=subprocess.STDOUT)
        os.close(wr)
        assert select.select([rd], [], [], 10)[0]
        env['DISPLAY'] = ':' + os.read(rd, 64).decode().strip()
        os.close(rd)
        assert run([ROOT / 'build-custom/verification/profile-setup'], env).returncode == 0
        trace, histogram = make_transfer_fixture(out / 'authored-transfer')
        template = (ROOT / 'wxparaver-4.12-carm/src/paraver-cfgs/CUDA/cuda_kernel.cfg').read_text()
        timeline = out / 'timeline.cfg'
        timeline.write_text(template.replace('CUDA kernel execution', 'Transfer direction').replace('CUDA kernel', 'Transfer direction').replace('63000006', '63000001'))
        analysis = run([ROOT / 'build/pa-vault', '--vault', out / 'vault', 'analysis', 'create', '--title', 'Disposable native legend acceptance', '--code-name', 'Authored transfer fixture'], env)
        assert analysis.returncode == 0, analysis.stderr
        gui_log = (out / 'gui.log').open('w')
        gui = subprocess.Popen([str(ROOT / 'scripts/paraver-evidence.sh'), str(trace), str(timeline), str(histogram)], env=env, stdout=gui_log, stderr=subprocess.STDOUT)
        state = {'out': str(out), 'env': {k:env[k] for k in ['HOME','TMPDIR','PARAVER_HOME','GDK_BACKEND','PA_VAULT_HOME','PATH','LD_LIBRARY_PATH','DISPLAY']}, 'gui_pid':gui.pid, 'xvfb_pid':xvfb.pid, 'analysis':json.loads(analysis.stdout), 'fixture':'authored, not measured', 'actions':[]}
        STATE.write_text(json.dumps(state, indent=2))
        print(STATE, flush=True)
        try:
            while not (out / 'stop').exists() and gui.poll() is None:
                time.sleep(.2)
        finally:
            gui.terminate()
            gui.wait(timeout=10)
            xvfb.terminate()
            xvfb.wait(timeout=10)
        return
    state = json.loads(STATE.read_text())
    out = Path(state['out'])
    env = dict(os.environ, **state['env'])
    env.pop('WAYLAND_DISPLAY', None)
    if args.action:
        action = json.loads(args.action)
        result = run([SDK / 'bin/xdotool', *action], env)
        time.sleep(.8)
        screenshot = out / ('step-%02d.png' % len(state['actions']))
        snap = run(['import', '-display', env['DISPLAY'], '-window', 'root', screenshot], env)
        state['actions'].append({'argv':action,'returncode':result.returncode,'stdout':result.stdout,'stderr':result.stderr,'screenshot':str(screenshot),'screenshot_exit':snap.returncode})
        STATE.write_text(json.dumps(state, indent=2))
        print(json.dumps(state['actions'][-1], indent=2))
    if args.probe:
        env['PA_VAULT_LEGEND_PROBE_OUTPUT'] = str(out / 'real-wx-kernel-probe.json')
        result = run(['/usr/bin/python3', '-m', 'pytest', '-q', 'tests/test_paraver_legend_capture.py::test_real_scale_generator_exports_authoritative_code_and_gradient_colors'], env)
        (out / 'real-wx-kernel-probe.log').write_text(result.stdout + result.stderr)
        state['probe'] = {'display':env['DISPLAY'], 'exit_code':result.returncode, 'stdout':result.stdout, 'stderr':result.stderr}
        STATE.write_text(json.dumps(state, indent=2))
        print(json.dumps(state['probe'], indent=2))
    if args.verify:
        def cli(*argv):
            result = run([ROOT / 'build/pa-vault', '--vault', out / 'vault', *argv], env)
            assert result.returncode == 0, result.stderr
            return json.loads(result.stdout)
        records = cli('list', '--type', 'evidence')
        (out / 'cli-evidence-list.json').write_text(json.dumps(records, indent=2))
        print(json.dumps(records, indent=2))
        report = {'fixture':state['fixture'], 'display':env['DISPLAY'], 'home':env['HOME'], 'vault':env['PA_VAULT_HOME'], 'probe':state.get('probe'), 'records':[]}
        for record in records:
            evidence = cli('show', record['id'])
            (out / ('cli-read-' + record['id'] + '.json')).write_text(json.dumps(evidence, indent=2))
            report['records'].append(evidence)
        report['vault_verify'] = cli('verify')
        (out / 'report.json').write_text(json.dumps(report, indent=2))
        print('Report:', out / 'report.json')
    if args.stop:
        (out / 'stop').touch()

if __name__ == '__main__':
    main()
