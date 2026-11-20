"""Directed reasoning links through the real CLI; no renderer required."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = Path(os.environ.get('PA_VAULT_BIN', ROOT / 'build/pa-vault'))


class EvidenceLinks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='pa-links-', dir=os.environ.get('TMPDIR'))
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.vault = self.root / 'vault'
        self.analysis = self.cli('analysis', 'create', '--title', 'Investigation')['id']

    def cli(self, *args, ok=True):
        p = subprocess.run([str(CLI), '--vault', str(self.vault), *map(str, args)],
                           capture_output=True, text=True, timeout=20)
        if not ok:
            self.assertNotEqual(p.returncode, 0, p.stdout)
            return json.loads(p.stderr or p.stdout)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def evidence(self, title):
        return self.cli('create', '--title', title)

    def test_link_returns_source_and_records_only_source_revision(self):
        source, target = self.evidence('Observation'), self.evidence('Explanation')
        original = self.cli('show', source['id'])
        target_history = self.cli('history', target['id'])
        linked = self.cli('link', source['id'], '--to', target['id'])
        self.assertEqual(linked['leads_to'], [target['id']])
        self.assertEqual({k:v for k,v in linked.items() if k not in ('leads_to','updated_at')},
                         {k:v for k,v in original.items() if k not in ('leads_to','updated_at')})
        self.assertEqual(self.cli('show', source['id']), linked)
        self.assertEqual(self.cli('history', source['id'])[-1]['operation'], 'link')
        self.assertEqual(self.cli('history', target['id']), target_history)
        self.assertEqual(next(e for e in self.cli('list') if e['id']==source['id']), linked)


    def test_branching_multi_parent_cycles_and_idempotent_changes(self):
        a, b, c = [self.evidence(t)['id'] for t in ('A', 'B', 'C')]
        for source, target in ((a,b), (a,c), (b,c), (c,a)):
            self.cli('link', source, '--to', target)
        self.assertEqual(self.cli('show', a)['leads_to'], [b,c])
        before = self.cli('export')
        self.cli('link', a, '--to', b)
        self.cli('unlink', b, '--to', a)
        self.assertEqual(self.cli('export'), before)
        self.assertEqual(self.cli('unlink', a, '--to', b)['leads_to'], [c])
        self.assertEqual(self.cli('history', a)[-1]['operation'], 'unlink')
        self.assertTrue(self.cli('verify')['ok'])

    def test_invalid_endpoints_rollback_even_for_absent_unlink(self):
        a, b = self.evidence('A')['id'], self.evidence('B')['id']
        deleted = self.evidence('deleted')['id']
        self.cli('delete', deleted)
        other = self.cli('analysis', 'create', '--title', 'Other')['id']
        foreign = self.evidence('Foreign')['id']
        self.cli('analysis', 'use', self.analysis)
        hint = self.cli('hint', 'create', '--title', 'Hint')['id']
        before = self.cli('export')
        for command in ('link','unlink'):
            for source,target in ((a,a), (a,'missing'), (a,foreign), (foreign,a),
                                  (a,deleted), (deleted,a), (a,hint), (hint,a)):
                self.cli(command, source, '--to', target, ok=False)
                self.assertEqual(self.cli('export'), before)
            self.cli(command, a, '--to', b, '--analysis', other, ok=False)
            for args in ((command,a), (command,a,'--to',''),
                         (command,a,'--to',b,'--to',b), (command,a,'--to',b,'extra')):
                self.cli(*args, ok=False)
        self.assertEqual(self.cli('export'), before)

    def test_deletion_rejects_incoming_and_outgoing_links_until_unlinked(self):
        a, b = self.evidence('A')['id'], self.evidence('B')['id']
        self.cli('link', a, '--to', b)
        before = self.cli('export')
        for eid in (a,b):
            self.cli('delete', eid, ok=False)
            self.assertEqual(self.cli('export'), before)
        self.cli('unlink', a, '--to', b)
        self.cli('delete', b)
        self.assertEqual(self.cli('history', a)[-2]['snapshot']['leads_to'], [b])
        self.assertTrue(self.cli('verify')['ok'])

    def test_verify_detects_invalid_live_and_historical_reasoning_edges(self):
        a, b = self.evidence('A')['id'], self.evidence('B')['id']
        for table in ('records','revisions'):
            for invalid in ([a], [b,b], ['missing'], 'not an array', [42]):
                with sqlite3.connect(self.vault/'vault.sqlite3') as db:
                    db.execute(f"UPDATE {table} SET body=json_set(body,'$.leads_to',json(?)) WHERE id=?",
                               (json.dumps(invalid),a))
                result = self.cli('verify', ok=False)
                self.assertFalse(result['ok'])
                self.assertTrue(result['issues'])
            with sqlite3.connect(self.vault/'vault.sqlite3') as db:
                db.execute(f"UPDATE {table} SET body=json_set(body,'$.leads_to',json('[]')) WHERE id=?", (a,))

    def test_links_survive_hierarchy_moves_view_append_and_edits_without_asset_changes(self):
        trace, cfg, image = [self.root/name for name in ('trace.prv','view.cfg','image.png')]
        trace.write_text('Authored trace fixture')
        cfg.write_text('Authored CFG fixture')
        image.write_bytes(b'Captured artifact fixture')
        source = self.cli('capture','--title','Source','--trace',trace,'--cfg',cfg,'--artifact',image)
        target = self.evidence('Target')['id']
        recommendation = self.cli('recommendation','create','--title','Conclusion','--evidences',source['id'])
        objects = {str(p.relative_to(self.vault)):p.read_bytes() for p in (self.vault/'objects').rglob('*') if p.is_file()}
        linked = self.cli('link',source['id'],'--to',target)
        self.assertEqual(linked['views'],source['views'])
        self.assertEqual(self.cli('show',recommendation['id'],'--type','recommendation'),recommendation)
        self.assertEqual({str(p.relative_to(self.vault)):p.read_bytes() for p in (self.vault/'objects').rglob('*') if p.is_file()},objects)
        hint = self.cli('hint','create','--title','New hint')['id']
        group = self.cli('group','create','--title','New group','--hint',hint)['id']
        moved = self.cli('move',source['id'],'--group',group)
        self.assertEqual(moved['leads_to'],[target])
        self.assertEqual(moved['views'],source['views'])
        appended = self.cli('capture','--title','Append','--evidence',source['id'],'--trace',trace,'--cfg',cfg)
        self.assertEqual(appended['leads_to'],[target])
        edited = self.cli('edit',source['id'],'--notes','Notes retained')
        self.assertEqual(edited['leads_to'],[target])
        self.assertEqual(self.cli('history',source['id'])[1]['snapshot'],linked)
        self.assertTrue(self.cli('verify')['ok'])

    def test_concurrent_branch_additions_do_not_lose_edges(self):
        source = self.evidence('Source')['id']
        targets = [self.evidence(str(i))['id'] for i in range(5)]
        processes = [subprocess.Popen([str(CLI),'--vault',str(self.vault),'link',source,'--to',target],
                                      stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for target in targets]
        for proc in processes:
            out,err = proc.communicate(timeout=20)
            self.assertEqual(proc.returncode,0,err)
        self.assertCountEqual(self.cli('show',source)['leads_to'],targets)
        self.assertEqual(len(self.cli('history',source)),1+len(targets))

    def test_legacy_missing_links_are_read_as_empty_without_rewriting_history(self):
        eid = self.evidence('Legacy')['id']
        with sqlite3.connect(self.vault/'vault.sqlite3') as db:
            for table in ('records','revisions'):
                db.execute(f"UPDATE {table} SET body=json_remove(body,'$.leads_to') WHERE id=?", (eid,))
            before = db.iterdump()
            before = '\n'.join(before)
        self.assertEqual(self.cli('show', eid)['leads_to'], [])
        self.assertEqual(self.cli('list')[0]['leads_to'], [])
        self.assertEqual(self.cli('history', eid)[0]['snapshot']['leads_to'], [])
        exported = self.cli('export', '--output', self.root/'export.json')
        self.assertEqual(exported['evidence'][0]['leads_to'], [])
        self.assertEqual(json.loads((self.root/'export.json').read_text()), exported)
        with sqlite3.connect(self.vault/'vault.sqlite3') as db:
            self.assertEqual('\n'.join(db.iterdump()), before)


if __name__ == '__main__':
    unittest.main()
