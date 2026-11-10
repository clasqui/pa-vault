"""Immutable legend artifact and response-only read model contracts."""
import copy
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest

BIN = os.environ.get('PA_VAULT_BIN', str(Path(__file__).resolve().parents[1] / 'build/pa-vault'))
DOCUMENT = {'version': 1, 'producer': {'name': 'GUI'}, 'legends': [
    {'role': 'semantic', 'kind': 'categorical', 'title': 'State <literal>',
     'entries': [{'value': '0009007199254740993', 'label': 'Running & waiting', 'color': '#aB01fF'}]},
    {'role': 'control', 'kind': 'gradient', 'title': 'Duration', 'min': '0.000',
     'max': '1e+099', 'scale': 'linear', 'diagnostic': '',
     'entries': [{'value': '0.000', 'label': 'Low', 'color': '#000000', 'position': 0},
                 {'value': '1e+099', 'label': 'High', 'color': '#ffffff', 'position': 1}]}]}


class LegendCLI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.vault = self.root / 'vault'
        self.trace = self.root / 'trace.prv'
        self.trace.write_text('trace')
        self.cfg = self.root / 'input.cfg'
        self.cfg.write_text('#ParaverCFG\nwindow_name Not a legend\n')
        self.legend = self.root / 'colors.json'
        self.legend.write_text(json.dumps(DOCUMENT))

    def cli(self, *args, ok=True):
        p = subprocess.run([BIN, '--vault', str(self.vault), *map(str, args)],
                           capture_output=True, text=True, timeout=10)
        self.assertEqual(p.returncode == 0, ok, p.stderr or p.stdout)
        return json.loads(p.stdout if ok else p.stderr)

    def capture(self, *args, **kw):
        return self.cli('capture', '--title', 'Legend evidence', '--trace', self.trace,
                        '--cfg', self.cfg, *args, **kw)

    def snapshot(self):
        with closing(sqlite3.connect(self.vault / 'vault.sqlite3')) as db:
            return (db.execute('PRAGMA user_version').fetchone(),
                    db.execute('SELECT * FROM records ORDER BY id').fetchall(),
                    db.execute('SELECT * FROM revisions ORDER BY seq').fetchall())

    def test_import_is_immutable_exact_and_response_only_everywhere(self):
        evidence = self.capture('--legend', self.legend)
        view = evidence['views'][0]
        f = next(f for f in view['artifacts'] if f.get('role') == 'legend')
        raw = self.legend.read_bytes()
        self.assertEqual((self.vault / f['path']).read_bytes(), raw)
        self.assertEqual(f['hash'], hashlib.sha256(raw).hexdigest())
        model = view['legend']
        self.assertEqual(model['status'], 'available')
        self.assertEqual(model['legends'], DOCUMENT['legends'])
        self.assertEqual(model['source_artifact'], f)
        self.assertEqual(model['diagnostic'], '')
        self.assertEqual(view['numerical']['status'], 'missing')
        self.legend.unlink()
        before = self.snapshot()
        self.assertEqual(before[0], (2,))
        for row in before[1]:
            self.assertNotIn('"legend":', row[2])
        for row in before[2]:
            self.assertNotIn('"legend":', row[3])
        results = [self.cli('show', evidence['id']), self.cli('list')[0],
                   self.cli('search', 'Legend')[0],
                   self.cli('history', evidence['id'])[0]['snapshot']]
        out = self.root / 'export.json'
        exported = self.cli('export', '--output', out)
        self.assertEqual(exported, json.loads(out.read_text()))
        results += exported['evidence']
        results += [r['snapshot'] for r in exported['revisions'] if r['id'] == evidence['id']]
        for result in results:
            self.assertEqual(result['views'][0]['legend'], model)
        self.assertEqual(self.snapshot(), before)
        self.cli('edit-view', view['id'], '--legend', self.root / 'replacement', ok=False)
        self.assertTrue(self.cli('verify')['ok'])

    def test_invalid_explicit_import_rejects_without_records_or_objects(self):
        evidence = self.capture('--legend', self.legend)
        baseline = self.snapshot()
        objects = {str(p.relative_to(self.vault)): p.read_bytes()
                   for p in (self.vault / 'objects').rglob('*') if p.is_file()}
        cases = [b'{', b'[]', b'{"version":true,"legends":[]}',
                 b'{"version":1,"version":2,"legends":[]}', b'\xff',
                 b'{"version":1,"legends":[]}', b' ' * (4 * 1024 * 1024 + 1)]
        def changed(path, value):
            doc = copy.deepcopy(DOCUMENT)
            target = doc
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            return json.dumps(doc).encode()
        for path, values in [
            (['version'], [0, 2, '1', 1.0]),
            (['legends'], [{}, [DOCUMENT['legends'][0]] * 33]),
            (['legends', 0, 'role'], ['data', None]),
            (['legends', 0, 'kind'], ['table', None]),
            (['legends', 0, 'title'], [0, 'x\x00y', 'x' * 4097]),
            (['legends', 0, 'entries'], [None, [DOCUMENT['legends'][0]['entries'][0]] * 16385]),
            (['legends', 0, 'entries', 0, 'value'], [9007199254740993, None]),
            (['legends', 0, 'entries', 0, 'label'], [False, 'a\x1bb']),
            (['legends', 0, 'entries', 0, 'color'], ['red', '#fff', '#gg0000', '#123456;url(x)', 0]),
            (['legends', 1, 'entries', 0, 'position'], ['0', -0.01, 1.01, True]),
            (['legends', 1, 'min'], [0]),
            (['legends', 1, 'max'], [None]),
            (['legends', 1, 'scale'], [False]),
            (['legends', 1, 'diagnostic'], ['\x7f'])]:
            cases += [changed(path, value) for value in values]
        deep = copy.deepcopy(DOCUMENT)
        deep['extra'] = '[' * 40 + '0' + ']' * 40
        cases.append(json.dumps(DOCUMENT)[:-1].encode() + b',"extra":' + deep['extra'].encode() + b'}')
        for i, raw in enumerate(cases):
            with self.subTest(case=i):
                self.legend.write_bytes(raw)
                self.capture('--legend', self.legend, '--evidence', evidence['id'], ok=False)
                self.assertEqual(self.snapshot(), baseline)
                self.assertEqual({str(p.relative_to(self.vault)): p.read_bytes()
                                  for p in (self.vault / 'objects').rglob('*') if p.is_file()}, objects)
        self.capture('--legend', '', ok=False)
        self.capture('--legend', self.root / 'missing.json', ok=False)
        self.capture('--legend', self.root, ok=False)
        self.assertEqual(self.snapshot(), baseline)

    def test_optional_positions_empty_samples_and_extra_metadata_are_supported(self):
        doc = copy.deepcopy(DOCUMENT)
        doc['legends'][0]['extra'] = {'future': [True, None, 'metadata']}
        del doc['legends'][1]['entries'][0]['position']
        del doc['legends'][1]['entries'][1]['position']
        doc['legends'].append({'role': 'semantic', 'kind': 'categorical', 'title': '',
                               'entries': [], 'diagnostic': 'No visible samples'})
        self.legend.write_text(json.dumps(doc))
        evidence = self.capture('--legend', self.legend)
        model = evidence['views'][0]['legend']
        self.assertEqual(model['status'], 'available')
        self.assertEqual(model['legends'][1], doc['legends'][1])
        self.assertEqual(model['legends'][2], doc['legends'][2])
        self.assertNotIn('extra', model['legends'][0])
        before = self.snapshot()
        self.legend.write_text('{"version":2,"legends":[]}')
        self.capture('--legend', self.legend, '--hint', 'New hint', '--group', 'New group', ok=False)
        self.assertEqual(self.snapshot(), before)
        self.cli('delete', evidence['id'])
        historical = self.cli('history', evidence['id'])
        for revision in historical:
            self.assertEqual(revision['snapshot']['views'][0]['legend'], model)

    def test_native_exporter_diagnostic_array_survives_import(self):
        doc = copy.deepcopy(DOCUMENT)
        diagnostics = ['Native legend color samples; interpolation between samples is approximate.',
                       'Constant range: normalized positions are undefined.']
        doc['legends'][1]['diagnostics'] = diagnostics
        self.legend.write_text(json.dumps(doc))
        evidence = self.capture('--legend', self.legend)
        self.assertEqual(evidence['views'][0]['legend']['legends'][1]['diagnostics'], diagnostics)

    def test_damaged_or_unsafe_managed_legend_is_unavailable_not_fatal(self):
        for problem in ('missing', 'tampered', 'fifo', 'oversized', 'absolute',
                        'traversal', 'symlink', 'invalid-json', 'duplicate'):
            with self.subTest(problem=problem):
                self.vault = self.root / ('vault-' + problem)
                evidence = self.capture('--legend', self.legend)
                view = evidence['views'][0]
                f = view['artifacts'][0]
                saved = self.vault / f['path']
                if problem == 'missing':
                    saved.unlink()
                elif problem == 'tampered':
                    saved.write_bytes(b'x' * f['size'])
                elif problem == 'fifo':
                    saved.unlink()
                    os.mkfifo(saved)
                elif problem == 'oversized':
                    with saved.open('wb') as stream:
                        stream.truncate(4 * 1024 * 1024 + 1)
                elif problem == 'invalid-json':
                    saved.write_bytes(b'\xff')
                    f.update(size=1, hash=hashlib.sha256(b'\xff').hexdigest())
                elif problem == 'duplicate':
                    view['artifacts'].append(copy.deepcopy(f))
                else:
                    outside = self.root / 'secret.json'
                    outside.write_text(json.dumps(DOCUMENT).replace('State <literal>', 'SECRET OUTSIDE'))
                    f.update(size=outside.stat().st_size, hash=hashlib.sha256(outside.read_bytes()).hexdigest())
                    if problem == 'absolute':
                        f['path'] = str(outside)
                    elif problem == 'traversal':
                        f['path'] = 'objects/../../secret.json'
                    else:
                        saved.unlink()
                        saved.symlink_to(outside)
                view['legend'] = {'status': 'available', 'legends': ['INJECTED']}
                with closing(sqlite3.connect(self.vault / 'vault.sqlite3')) as db:
                    db.execute('UPDATE records SET body=? WHERE id=?', (json.dumps(evidence), evidence['id']))
                    db.commit()
                before = self.snapshot()
                model = self.cli('show', evidence['id'])['views'][0]['legend']
                self.assertEqual(model['status'], 'unavailable')
                self.assertEqual(model['legends'], [])
                self.assertTrue(model['diagnostic'])
                self.assertNotIn('SECRET OUTSIDE', json.dumps(model))
                self.assertNotIn('INJECTED', json.dumps(model))
                if problem == 'oversized':
                    self.assertIn('size limit', model['diagnostic'])
                self.assertEqual(self.snapshot(), before)

    def test_legacy_missing_and_paramedir_label_exports_are_not_inferred(self):
        labels = self.root / 'legend.csv'
        labels.write_text('value,label\n1,Running\n')
        evidence = self.capture('--artifact', labels)
        self.assertEqual(evidence['views'][0]['legend']['status'], 'missing')
        self.assertEqual(evidence['views'][0]['legend']['legends'], [])
        self.assertTrue(self.cli('verify')['ok'])

    def test_regeneration_preserves_import_and_tags_label_csv_without_parsing_table(self):
        evidence = self.capture('--legend', self.legend, '--kind', 'histogram')
        first = evidence['views'][0]
        renderer = self.root / 'paramedir'
        renderer.write_text('#!/usr/bin/env python3\nimport pathlib,sys\n'
                            'if "--version" in sys.argv: print("fixture 1")\n'
                            'else: pathlib.Path(sys.argv[3] + ".legend.csv").write_text("value,label\\n1,Running\\n")\n')
        renderer.chmod(0o700)
        regenerated = self.cli('regenerate', evidence['id'], '--paramedir', renderer)['views'][0]
        self.assertEqual(regenerated['legend'], first['legend'])
        generated = [f for f in regenerated['artifacts'] if f.get('generated')]
        self.assertEqual(len(generated), 1)
        self.assertEqual(generated[0]['role'], 'legend-labels')
        self.assertEqual(regenerated['numerical']['tables'], [])
        self.assertNotEqual(regenerated['numerical']['status'], 'parsed')


if __name__ == '__main__':
    unittest.main()
