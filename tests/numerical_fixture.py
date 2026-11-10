"""Authored tiny Paraver traces for numerical-evidence acceptance tests.

These are synthetic test inputs, not measured application performance. One
transfer of each direction makes per-column Average value equal the bytes of
that transfer. The CFG derives its timeline grammar from the supplied CUDA CFG.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def make_transfer_fixture(directory, *, factor=1, scalar=False):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    trace = directory / 'transfers.prv'
    trace.write_text(
        '#Paraver (01/01/2026 at 00:00):1000_ns:0:1:1(1:1)\n'
        f'2:0:1:1:1:100:63000001:1:63000002:{4096*factor}\n'
        '2:0:1:1:1:300:63000001:0:63000002:0\n'
        f'2:0:1:1:1:500:63000001:2:63000002:{2048*factor}\n'
        '2:0:1:1:1:800:63000001:0:63000002:0\n')
    trace.with_suffix('.pcf').write_text(
        'DEFAULT_OPTIONS\n\nLEVEL THREAD\nUNITS NANOSEC\n\n'
        'EVENT_TYPE\n0 63000001 Transfer direction\nVALUES\n0 End\n'
        '1 Device-to-host\n2 Host-to-device\n\n'
        'EVENT_TYPE\n0 63000002 Transfer bytes\n')
    template = (ROOT / 'wxparaver-4.12-carm/src/paraver-cfgs/CUDA/cuda_kernel.cfg').read_text()
    prefix, timeline = template.split('################################################################################', 1)
    timeline = '################################################################################' + timeline
    control = (timeline.replace('CUDA kernel execution', 'Transfer direction')
               .replace('CUDA kernel', 'Transfer direction').replace('63000006', '63000001')
               .replace('window_open true', 'window_open false'))
    data = (timeline.replace('CUDA kernel execution', 'Transfer bytes')
            .replace('CUDA kernel', 'Transfer bytes').replace('63000006', '63000002')
            .replace('window_id 1', 'window_id 2')
            .replace('window_open true', 'window_open false'))
    # Restrict the scalar fixture to the first real control bin rather than
    # accepting a summary or automatically picking the first of two cells.
    maximum = '1.000000000000' if scalar else '2.000000000000'
    histogram = f'''
< NEW ANALYZER2D >
Analyzer2D.Name: Transfer bytes fixture
Analyzer2D.ControlWindow: 1
Analyzer2D.DataWindow: 2
Analyzer2D.Accumulator: Semantic
Analyzer2D.Statistic: Average value
Analyzer2D.CalculateAll: True
Analyzer2D.HideCols: False
Analyzer2D.HorizVert: Horizontal
Analyzer2D.Color: True
Analyzer2D.SemanticColor: True
Analyzer2D.Zoom: Disabled
Analyzer2D.SortCols: False
Analyzer2D.SortCriteria: Total
Analyzer2D.SortReverse: False
Analyzer2D.AnalysisLimits: Alltrace
Analyzer2D.ComputeYScale: False
Analyzer2D.Minimum: 1.000000000000
Analyzer2D.Maximum: {maximum}
Analyzer2D.Delta: 1.000000000000
Analyzer2D.ComputeGradient: True
Analyzer2D.Objects: 0
Analyzer2D.ShowOnlyTotals: False
Analyzer2D.ShortHeaderLabels: True
'''
    cfg = directory / ('scalar.cfg' if scalar else 'table.cfg')
    cfg.write_text(prefix.replace('ConfigFile.NumWindows: 1', 'ConfigFile.NumWindows: 2')
                   + control + '\n' + data + '\n' + histogram)
    return trace, cfg
