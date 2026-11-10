"""Inspect native timeline export with an authored tiny trace, not measurements."""
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build-custom/legend-verification/native-export'
OUT.mkdir(parents=True, exist_ok=True)
trace = OUT / 'tiny.prv'
trace.write_text('#Paraver (01/01/2026 at 00:00):1000_ns:0:1:1(1:1)\n'
                 '2:0:1:1:1:100:63000006:14\n'
                 '2:0:1:1:1:800:63000006:0\n')
trace.with_suffix('.pcf').write_text('DEFAULT_OPTIONS\n\nLEVEL THREAD\nUNITS NANOSEC\n'
                                   '\nEVENT_TYPE\n0 63000006 CUDA kernel execution\n'
                                   'VALUES\n0 End\n14 Test kernel\n')
exe = ROOT / 'build-custom/install/bin/paramedir'
cfg = ROOT / 'wxparaver-4.12.0/src/paraver-cfgs/CUDA/cuda_kernel.cfg'
version = subprocess.run([str(exe), '--version'], capture_output=True, text=True, check=True)
argv = [str(exe), str(trace), str(cfg), str(OUT / 'timeline')]
result = subprocess.run(argv, capture_output=True, text=True, timeout=60)
exports = {p.name: p.read_text() for p in OUT.glob('timeline*') if p.is_file()}
report = {'fixture': 'authored, not measured', 'version': version.stdout.strip(),
          'argv': argv, 'exit_code': result.returncode, 'stdout': result.stdout,
          'stderr': result.stderr, 'exports': exports}
(OUT / 'report.json').write_text(json.dumps(report, indent=2))
print(json.dumps(report, indent=2))
assert result.returncode == 0, result.stderr
assert any('legend.csv' in name for name in exports), exports
