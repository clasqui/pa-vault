"""Compare CFG summaries with the actual locally built Paraver CFG loader.

Fixtures are authored inputs. This optional oracle loads traces for verification;
the production metadata reader is intentionally limited to the header.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from numerical_fixture import ROOT, make_transfer_fixture

PREFIX = ROOT / 'build-custom/install'
CLI = Path(os.environ.get('PA_VAULT_BIN', ROOT / 'build/pa-vault'))
KERNEL_AVAILABLE = (PREFIX / 'lib/paraver-kernel/libparaver-api.so').exists() and shutil.which('g++')


@unittest.skipUnless(KERNEL_AVAILABLE, 'Optional matching custom Paraver kernel is not installed')
class MetadataOracleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory(prefix='pa-cfg-oracle-build-', dir=os.environ.get('TMPDIR'))
        cls.addClassCleanup(cls.build.cleanup)
        cls.oracle = Path(cls.build.name) / 'oracle'
        kernel = ROOT / 'wxparaver-4.12.0/src/paraver-kernel'
        sdk = ROOT / '.deps/paraver/root/usr'
        result = subprocess.run(['g++', '-std=c++17', '-O0', str(ROOT / 'tests/cfg_kernel_oracle.cpp'),
            '-I'+str(ROOT/'third_party'), '-I'+str(PREFIX/'include'), '-I'+str(kernel), '-I'+str(kernel/'api'),
            '-I'+str(sdk/'include'), '-L'+str(PREFIX/'lib/paraver-kernel'), '-Wl,--no-as-needed',
            '-lparaver-api', '-lparaver-kernel', '-lz', '-Wl,-rpath,'+str(PREFIX/'lib/paraver-kernel'),
            '-o', str(cls.oracle)], capture_output=True, text=True, timeout=120)
        assert result.returncode == 0, result.stderr

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='pa-cfg-oracle-', dir=os.environ.get('TMPDIR'))
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.vault = self.root / 'vault'
        self.env = dict(os.environ, HOME=str(self.root / 'home'), PARAVER_HOME=str(PREFIX))
        (self.root / 'home/.paraver').mkdir(parents=True)

    def cli(self, *args):
        result = subprocess.run([str(CLI), '--vault', str(self.vault), *map(str, args)],
                                capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def compare(self, trace, cfg, kind, *, allow_header_estimate_difference=False):
        native = subprocess.run([str(self.oracle), str(trace), str(cfg)], env=self.env,
                                capture_output=True, text=True, timeout=120)
        self.assertEqual(native.returncode, 0, native.stderr)
        actual = json.loads(native.stdout)
        e = self.cli('capture', '--title', 'Authored metadata oracle fixture', '--trace', trace,
                     '--cfg', cfg, '--kind', kind)
        metadata = e['views'][0]['cfg_metadata']
        self.assertEqual(metadata['parser_version'], 1)
        for field in ['windows', 'histograms']:
            self.assertEqual(len(metadata[field]), len(actual[field]))
            for parsed, expected in zip(metadata[field], actual[field]):
                self.assertEqual(parsed['name'], expected['name'])
                time = parsed['time_range']
                self.assertIn(time['status'], ['resolved', 'estimated'], metadata)
                if time['status'] == 'estimated':
                    self.assertEqual(time['trace_time_source'], 'header_declared')
                self.assertEqual(time['unit'], actual['time_unit'])
                if not (allow_header_estimate_difference and time['status'] == 'estimated'):
                    for number in ['start', 'end', 'duration']:
                        self.assertAlmostEqual(time[number], expected[number], places=8,
                                               msg=f'{field} {parsed["name"]} {number}: {metadata}')
                if 'event_type_ids' in expected:
                    self.assertEqual(parsed['event_type_filter']['ids'], expected['event_type_ids'])
                    self.assertEqual(parsed['event_type_filter']['operator'], expected['event_type_operator'])
        return metadata, actual

    def timeline(self):
        cfg = (ROOT / 'wxparaver-4.12-carm/src/paraver-cfgs/CUDA/cuda_kernel.cfg').read_text()
        return cfg.replace('CUDA kernel execution', 'Transfer direction').replace('CUDA kernel', 'Transfer direction').replace('63000006', '63000001')

    def test_absolute_ranges_use_trace_units_not_display_units(self):
        for suffix, unit in [('_ns', 'ns'), ('', 'us'), ('_ms', 'ms')]:
            with self.subTest(unit=unit):
                directory = self.root / unit
                trace, _ = make_transfer_fixture(directory)
                trace.write_text(trace.read_text().replace('1000_ns', '1000'+suffix))
                cfg = directory / 'absolute.cfg'
                lines = [line for line in self.timeline().splitlines()
                         if not line.startswith(('window_scale_relative ', 'window_end_time_relative ', 'window_begin_time_relative '))]
                cfg.write_text('\n'.join(lines).replace('window_units Nanoseconds', 'window_units Milliseconds')
                               .replace('window_open true', 'window_begin_time 200\nwindow_stop_time 800\nwindow_open true')+'\n')
                metadata, _ = self.compare(trace, cfg, 'timeline')
                self.assertEqual(metadata['summary']['name'], 'Transfer direction')
                self.assertEqual(metadata['summary']['time_range']['duration'], 600)
                self.assertEqual(metadata['windows'][0]['display_unit'], 'Milliseconds')

    def test_relative_ranges_and_obsolete_end_tag_match_kernel(self):
        trace, _ = make_transfer_fixture(self.root / 'relative')
        cfg = trace.parent / 'relative.cfg'
        cfg.write_text(self.timeline().replace('window_end_time_relative 1.000000000000',
             'window_end_time_relative 0.750000000000\nwindow_end_time 123.000000000000')
             .replace('window_begin_time_relative 0.000000000000', 'window_begin_time_relative 0.250000000000'))
        metadata, _ = self.compare(trace, cfg, 'timeline')
        self.assertEqual(metadata['summary']['time_range']['start'], 250)
        self.assertEqual(metadata['summary']['time_range']['end'], 750)

    def test_histogram_range_is_distinct_from_control_range(self):
        trace, template = make_transfer_fixture(self.root / 'histogram')
        text = template.read_text().replace('window_end_time_relative 1.000000000000',
                                           'window_end_time_relative 0.800000000000', 1)
        text = text.replace('window_begin_time_relative 0.000000000000',
                            'window_begin_time_relative 0.200000000000', 1)
        for limits, begin, end in [('Alltrace', 0, 1000), ('Allwindow', 200, 800)]:
            with self.subTest(limits=limits):
                cfg = trace.parent / (limits+'.cfg')
                cfg.write_text(text.replace('Analyzer2D.AnalysisLimits: Alltrace', 'Analyzer2D.AnalysisLimits: '+limits))
                metadata, _ = self.compare(trace, cfg, 'histogram')
                self.assertEqual(metadata['summary']['time_range']['start'], begin)
                self.assertEqual(metadata['summary']['time_range']['end'], end)
                self.assertEqual(metadata['windows'][0]['time_range']['start'], 200)

    def test_derived_window_retains_parent_configuration(self):
        trace, _ = make_transfer_fixture(self.root / 'derived')
        text = (ROOT / 'wxparaver-4.12-carm/src/paraver-cfgs/CUDA/size_memcopy.cfg').read_text()
        text = text.replace('63100000', '63000001').replace('CUDA library call', 'Transfer direction')
        text = text.replace('CUDA Dynamic memory size', 'Transfer bytes')
        cfg = trace.parent / 'derived.cfg'
        cfg.write_text(text)
        metadata, _ = self.compare(trace, cfg, 'timeline')
        self.assertEqual(metadata['summary']['name'], 'CUDA memcopy size')
        self.assertEqual(metadata['windows'][2]['parents'], [1, 2])
        self.assertEqual({e['id'] for e in metadata['summary']['event_types']}, {63000001, 63000002})

    def test_declared_header_estimate_is_not_claimed_as_loaded_trace_end(self):
        trace, cfg = make_transfer_fixture(self.root / 'extended-end')
        trace.write_text(trace.read_text().replace(':800:63000001:', ':1200:63000001:'))
        metadata, native = self.compare(trace, cfg, 'histogram', allow_header_estimate_difference=True)
        self.assertEqual(native['trace_end'], 1200)
        time = metadata['summary']['time_range']
        self.assertEqual(time['status'], 'estimated')
        self.assertEqual(time['trace_time_source'], 'header_declared')
        self.assertEqual(time['end'], 1000)
        self.assertNotEqual(time['end'], native['histograms'][0]['end'])

    @unittest.skipUnless(os.environ.get('PA_VAULT_LACELITHO_DIR'), 'Original user CFG/trace oracle is opt-in')
    def test_original_user_cfg_matches_actual_kernel_without_modifying_inputs(self):
        folder = Path(os.environ['PA_VAULT_LACELITHO_DIR'])
        cfg = folder / 'pct_time_gc.cfg'
        trace = folder / 'traces/scale/foa/ffls-1024-15s-tasks-2threads.foa.prv'
        before = hashlib.sha256(cfg.read_bytes()).hexdigest(), trace.stat().st_size, trace.stat().st_mtime_ns
        self.compare(trace, cfg, 'histogram', allow_header_estimate_difference=True)
        self.assertEqual(before, (hashlib.sha256(cfg.read_bytes()).hexdigest(), trace.stat().st_size, trace.stat().st_mtime_ns))


if __name__ == '__main__':
    unittest.main()
