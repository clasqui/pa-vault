"""End-to-end contracts for the derived, read-only CFG response model."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest

BIN = os.environ.get('PA_VAULT_BIN', str(Path(__file__).resolve().parents[1] / 'build/pa-vault'))
CFG = '''#ParaverCFG
ConfigFile.Version: 3.4
ConfigFile.NumWindows: 1
window_name Saved timeline
window_type single
window_id 1
window_level thread
window_units Nanoseconds
window_begin_time 100
window_stop_time 800
window_selected_functions { 1, {thread, State As Is} }
'''


class CfgMetadataCLI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.vault = self.root / 'vault'
        self.trace = self.root / 'trace.prv'
        self.trace.write_text('#Paraver (01/01/2026 at 00:00):1000_ns:1(1):1:1(1:1)\n')
        self.cfg = self.root / 'input.cfg'
        self.cfg.write_text(CFG)

    def cli(self, *args, ok=True):
        result = subprocess.run([BIN, '--vault', str(self.vault), *map(str, args)],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode == 0, ok, result.stderr or result.stdout)
        return json.loads(result.stdout if ok else result.stderr)

    def capture(self, *args):
        return self.cli('capture', '--title', 'Metadata evidence', '--trace', self.trace,
                        '--cfg', self.cfg, *args)

    def assert_metadata(self, view):
        self.assertIn('cfg_metadata', view)
        meta = view['cfg_metadata']
        self.assertEqual(meta['parser_version'], 1)
        self.assertEqual(meta['source_cfg_hash'], view['cfg']['hash'])
        self.assertEqual(meta['source_cfg_path'], view['cfg']['path'])
        for key in ('status', 'diagnostics', 'summary', 'windows', 'histograms'):
            self.assertIn(key, meta)
        return meta

    def sql_snapshot(self):
        with sqlite3.connect(self.vault / 'vault.sqlite3') as db:
            return (db.execute('PRAGMA user_version').fetchone(),
                    db.execute('SELECT * FROM records ORDER BY id').fetchall(),
                    db.execute('SELECT * FROM revisions ORDER BY seq').fetchall())

    def test_capture_and_read_responses_derive_metadata_without_storing_it(self):
        evidence = self.capture()
        meta = self.assert_metadata(evidence['views'][0])
        self.assertNotEqual(meta['status'], 'unavailable', meta)
        self.assertIn('Saved timeline', json.dumps(meta))
        self.cfg.unlink()  # Must read the saved copy, not the original input.
        before = self.sql_snapshot()
        self.assertEqual(before[0], (2,))
        for row in before[1]:
            self.assertNotIn('cfg_metadata', row[2])
        for row in before[2]:
            self.assertNotIn('cfg_metadata', row[3])
        results = [self.cli('show', evidence['id']), self.cli('list')[0],
                   self.cli('search', 'Metadata')[0],
                   self.cli('history', evidence['id'])[0]['snapshot']]
        output = self.root / 'export.json'
        exported = self.cli('export', '--output', output)
        self.assertEqual(exported, json.loads(output.read_text()))
        results += [exported['evidence'][0]]
        results += [r['snapshot'] for r in exported['revisions'] if r['id'] == evidence['id']]
        for item in results:
            self.assertEqual(self.assert_metadata(item['views'][0]), meta)
        self.assertEqual(self.sql_snapshot(), before)

    def test_mutation_responses_and_retained_history_are_enriched(self):
        evidence = self.cli('create', '--title', 'Empty evidence')
        self.assertEqual(evidence['views'], [])
        evidence = self.capture('--evidence', evidence['id'])
        first = evidence['views'][0]
        meta = self.assert_metadata(first)
        self.cfg.write_text(CFG.replace('Saved timeline', 'Second timeline'))
        evidence = self.capture('--evidence', evidence['id'])
        for view in evidence['views']:
            self.assert_metadata(view)
        second = evidence['views'][1]
        responses = [self.cli('edit', evidence['id'], '--notes', 'Edited'),
                     self.cli('edit-view', first['id'], '--label', 'Annotated'),
                     self.cli('relink', first['id'], '--trace', self.trace)]
        renderer = self.root / 'paramedir'
        renderer.write_text('#!/usr/bin/env python3\nimport pathlib,sys\n'
                            'if "--version" in sys.argv: print("fixture 1")\n'
                            'else: pathlib.Path(sys.argv[3]).write_text("timeline export")\n')
        renderer.chmod(0o700)
        responses.append(self.cli('regenerate', evidence['id'], '--paramedir', renderer))
        responses.append(self.cli('remove-view', second['id']))
        for response in responses:
            for view in response['views']:
                self.assert_metadata(view)
        self.cli('delete', evidence['id'])
        snapshots = [r['snapshot'] for r in self.cli('history', evidence['id'])]
        exported = self.cli('export')
        snapshots += [r['snapshot'] for r in exported['revisions'] if r['id'] == evidence['id']]
        self.assertTrue(any(len(s['views']) == 2 for s in snapshots))
        for snapshot in snapshots:
            for view in snapshot['views']:
                derived = self.assert_metadata(view)
                if view['id'] == first['id']:
                    self.assertEqual(derived, meta)
                else:
                    self.assertIn('Second timeline', json.dumps(derived))
        for row in self.sql_snapshot()[2]:
            self.assertNotIn('cfg_metadata', row[3])

    def test_unavailable_metadata_never_hides_evidence_or_reads_unsafe_cfg(self):
        for problem in ('missing', 'tampered', 'fifo', 'oversized', 'absolute',
                        'traversal', 'symlink'):
            with self.subTest(problem=problem):
                self.vault = self.root / ('vault-' + problem)
                evidence = self.capture()
                view = evidence['views'][0]
                saved = self.vault / view['cfg']['path']
                if problem == 'missing':
                    saved.unlink()
                elif problem == 'tampered':
                    saved.write_text('x' * view['cfg']['size'])
                elif problem == 'fifo':
                    saved.unlink()
                    os.mkfifo(saved)
                elif problem == 'oversized':
                    with saved.open('wb') as stream:
                        stream.truncate(16 * 1024 * 1024 + 1)
                else:
                    outside = self.root / 'outside.cfg'
                    outside.write_text(CFG.replace('Saved timeline', 'SECRET OUTSIDE'))
                    view['cfg'].update(hash=hashlib.sha256(outside.read_bytes()).hexdigest(),
                                       size=outside.stat().st_size)
                    if problem == 'absolute':
                        view['cfg']['path'] = str(outside)
                    elif problem == 'traversal':
                        view['cfg']['path'] = 'objects/../../outside.cfg'
                    else:
                        saved.unlink()
                        saved.symlink_to(outside)
                view['cfg_metadata'] = {'status': 'parsed', 'summary': 'INJECTED'}
                with sqlite3.connect(self.vault / 'vault.sqlite3') as db:
                    db.execute('UPDATE records SET body=? WHERE id=?',
                               (json.dumps(evidence), evidence['id']))
                before = self.sql_snapshot()
                response = self.cli('show', evidence['id'])
                meta = self.assert_metadata(response['views'][0])
                self.assertEqual(meta['status'], 'unavailable', meta)
                self.assertTrue(meta['diagnostics'])
                self.assertNotIn('SECRET OUTSIDE', json.dumps(meta))
                self.assertNotIn('INJECTED', json.dumps(meta))
                self.assertEqual(self.sql_snapshot(), before)

    def test_stored_metadata_is_overwritten_and_metadata_cannot_be_edited(self):
        evidence = self.capture()
        expected = self.assert_metadata(evidence['views'][0])
        evidence['views'][0]['cfg_metadata'] = {'status': 'invented'}
        with sqlite3.connect(self.vault / 'vault.sqlite3') as db:
            db.execute('UPDATE records SET body=? WHERE id=?',
                       (json.dumps(evidence), evidence['id']))
        before = self.sql_snapshot()
        self.assertEqual(self.cli('show', evidence['id'])['views'][0]['cfg_metadata'], expected)
        self.cli('edit-view', evidence['views'][0]['id'], '--cfg-metadata', '{}', ok=False)
        self.cli('edit', evidence['id'], '--cfg_metadata', '{}', ok=False)
        self.assertEqual(self.sql_snapshot(), before)

    def test_gzip_and_ms_trace_headers_preserve_units(self):
        import gzip
        for unit in ('ns', 'ms'):
            with self.subTest(unit=unit):
                self.vault = self.root / ('vault-gzip-' + unit)
                self.trace = self.root / ('trace-' + unit + '.prv.gz')
                with gzip.open(self.trace, 'wt') as stream:
                    stream.write('#Paraver (01/01/2026 at 00:00):1000_' + unit + ':1(1):1:1(1:1)\n')
                evidence = self.capture()
                meta = self.assert_metadata(evidence['views'][0])
                self.assertEqual(meta['summary']['time_range']['unit'], unit, meta)
                self.assertEqual(meta['summary']['time_range']['start'], 100, meta)
                self.assertEqual(meta['summary']['time_range']['end'], 800, meta)

    def test_relative_times_do_not_use_a_changed_trace(self):
        self.cfg.write_text(CFG.replace('window_begin_time 100', 'window_begin_time_relative 0.1')
                           .replace('window_stop_time 800', 'window_end_time_relative 0.8'))
        evidence = self.capture()
        meta = self.assert_metadata(evidence['views'][0])
        self.assertEqual(meta['summary']['time_range']['status'], 'estimated', meta)
        self.assertEqual(meta['summary']['time_range']['trace_time_source'], 'header_declared')
        self.assertEqual(meta['summary']['time_range']['start'], 100)
        self.assertEqual(meta['summary']['time_range']['end'], 800)
        before = self.sql_snapshot()
        self.trace.write_text('#Paraver (01/01/2026 at 00:00):2000000_ns:1(1):1:1(1:1)\n')
        changed = self.cli('show', evidence['id'])['views'][0]['cfg_metadata']
        self.assertNotEqual(changed['summary']['time_range']['status'], 'resolved', changed)
        self.assertTrue(changed['diagnostics'])
        self.assertEqual(self.sql_snapshot(), before)

    def test_history_uses_snapshot_descriptor_not_the_current_view_cfg(self):
        evidence = self.capture()
        original = self.assert_metadata(evidence['views'][0])
        self.cfg.write_text(CFG.replace('Saved timeline', 'Replacement CFG'))
        replacement = self.capture()['views'][0]['cfg']
        evidence['views'][0]['cfg'] = replacement
        with sqlite3.connect(self.vault / 'vault.sqlite3') as db:
            db.execute('UPDATE records SET body=? WHERE id=?',
                       (json.dumps(evidence), evidence['id']))
        before = self.sql_snapshot()
        current = self.cli('show', evidence['id'])['views'][0]['cfg_metadata']
        self.assertIn('Replacement CFG', json.dumps(current))
        history = self.cli('history', evidence['id'])
        self.assertEqual(history[0]['snapshot']['views'][0]['cfg_metadata'], original)
        exported = self.cli('export')
        historical = [r['snapshot'] for r in exported['revisions'] if r['id'] == evidence['id']]
        self.assertEqual(historical[0]['views'][0]['cfg_metadata'], original)
        self.assertEqual(self.sql_snapshot(), before)

    def test_future_trace_timestamp_does_not_overflow_nanosecond_fingerprinting(self):
        from datetime import datetime, timezone
        future = int(datetime(2300, 1, 1, tzinfo=timezone.utc).timestamp()) * 1_000_000_000
        os.utime(self.trace, ns=(future, future))
        if self.trace.stat().st_mtime_ns != future:
            self.skipTest('Filesystem cannot represent the authored year-2300 timestamp')
        evidence = self.capture()
        meta = self.assert_metadata(evidence['views'][0])
        self.assertEqual(meta['summary']['time_range']['unit'], 'ns')
        self.assertEqual(self.cli('show', evidence['id']), evidence)

    def test_invalid_utf8_cfg_never_breaks_json_or_the_capture_response(self):
        self.cfg.write_bytes(CFG.replace('Saved timeline', 'Invalid NAME').encode().replace(b'NAME', b'\xff'))
        evidence = self.capture()
        meta = self.assert_metadata(evidence['views'][0])
        self.assertEqual(meta['status'], 'unavailable')
        self.assertIn('UTF-8', ' '.join(meta['diagnostics']))
        self.assertEqual(self.cli('show', evidence['id']), evidence)
        self.assertTrue(self.cli('verify')['ok'])

    def test_fake_cfg_still_imports_and_has_best_effort_diagnostics(self):
        self.cfg.write_text('cfg')
        evidence = self.capture()
        meta = self.assert_metadata(evidence['views'][0])
        self.assertIn(meta['status'], ('unavailable', 'partial'))
        self.assertTrue(meta['diagnostics'])


if __name__ == '__main__':
    unittest.main()
