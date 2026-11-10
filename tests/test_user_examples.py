"""Acceptance of the user's table and multi-trace scalar workflows.

Uses the REAL installed paramedir on authored test traces; no renderer mocks.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from numerical_fixture import make_transfer_fixture

ROOT = Path(__file__).resolve().parents[1]
CLI = Path(os.environ.get('PA_VAULT_BIN', ROOT/'build/pa-vault'))
PARAMEDIR = shutil.which(os.environ.get('PARAMEDIR', 'paramedir'))


@unittest.skipUnless(PARAMEDIR, 'real paramedir is not installed')
class UserExamples(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='pa-user-examples-',dir=os.environ.get('TMPDIR'))
        self.root = Path(self.tmp.name)
        self.vault = self.root/'vault'

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args, ok=True):
        p = subprocess.run([str(CLI),'--vault',str(self.vault),*map(str,args)],
                           capture_output=True,text=True,timeout=90)
        if ok:
            self.assertEqual(p.returncode,0,p.stderr)
            return json.loads(p.stdout)
        self.assertNotEqual(p.returncode,0,p.stdout)
        return json.loads(p.stderr)

    def test_analyst_selects_interpretation_instead_of_label_heuristics(self):
        trace,cfg=make_transfer_fixture(self.root/'interpretation')
        data=self.root/'bins.tsv'
        data.write_text('\t[0..1)\t[1..2)\nGPU 0\t10\t20\n')
        base=['capture','--title','Explicit interpretation','--trace',trace,'--cfg',cfg,
              '--kind','histogram','--data',data,'--result','table']
        self.cli(*base,ok=False)
        self.assertEqual(self.cli('list'),[])
        table=self.cli(*base,'--presentation','table')
        histogram=self.cli(*base,'--presentation','histogram')
        self.assertEqual(table['views'][0]['presentation'],'table')
        self.assertEqual(histogram['views'][0]['presentation'],'histogram')
        self.assertEqual(table['views'][0]['numerical']['tables'][0]['columns'],['[0..1)','[1..2)'])
        updated=self.cli('edit-view',table['views'][0]['id'],'--presentation','histogram')
        self.assertEqual(updated['views'][0]['presentation'],'histogram')
        self.assertGreaterEqual(len(self.cli('history',table['id'])),2)

    def test_example_one_preserves_labeled_numeric_table_and_cfg(self):
        trace,cfg = make_transfer_fixture(self.root/'table')
        out = self.root/'original-table'
        p = subprocess.run([PARAMEDIR,'-npr',str(trace),str(cfg),str(out)],
                           capture_output=True,text=True,timeout=30)
        self.assertEqual(p.returncode,0,p.stderr)
        data = out.with_suffix('.csv')
        self.assertTrue(data.exists(),p.stdout)
        original = data.read_bytes()
        evidence = self.cli('capture','--title','Bytes by transfer direction','--trace',trace,
                            '--cfg',cfg,'--kind','histogram','--data',data,'--result','table','--presentation','table',
                            '--unit','bytes','--metric','Transfer size')
        view = evidence['views'][0]
        self.assertEqual((self.vault/view['cfg']['path']).read_bytes(),cfg.read_bytes())
        numerical = view['numerical']
        self.assertEqual(numerical['status'],'parsed')
        self.assertEqual(len(numerical['tables']),1)
        table = numerical['tables'][0]
        self.assertEqual(table['columns'],['Device-to-host','Host-to-device'])
        self.assertEqual(len(table['rows']),1,'summary rows are not observations')
        self.assertEqual(table['rows'][0]['values'],[4096,2048])
        self.assertEqual(table['unit'],'bytes')
        self.assertEqual((self.vault/table['source_artifact']).read_bytes(),original)
        self.assertIsNone(numerical.get('scalar'))
        before = self.cli('export')
        self.cli('capture','--title','Not a scalar','--trace',trace,'--cfg',cfg,'--kind','histogram',
                 '--data',data,'--result','scalar',ok=False)
        self.assertEqual(self.cli('export'),before,'invalid scalar must not leave partial evidence')
        self.assertTrue(self.cli('verify')['ok'])

    def test_example_two_regenerates_and_compares_scalar_per_trace(self):
        evidence = None
        for index,factor in enumerate([1,2,4]):
            trace,cfg = make_transfer_fixture(self.root/f'run-{index}',factor=factor,scalar=True)
            args = ['capture','--title','Comparative transfer size','--trace',trace,'--cfg',cfg,
                    '--kind','histogram','--result','scalar','--label',f'Experiment {index}',
                    '--unit','bytes','--metric','Transfer size']
            if evidence:
                args += ['--evidence',evidence['id']]
            evidence = self.cli(*args)
        evidence = self.cli('regenerate',evidence['id'],'--paramedir',PARAMEDIR)
        self.assertEqual(len(evidence['views']),3)
        self.assertEqual([v['numerical']['scalar']['value'] for v in evidence['views']],
                         [4096,8192,16384])
        comparison = self.cli('compare',evidence['id'])
        self.assertTrue(comparison['comparable'],comparison['issues'])
        self.assertEqual([r['label'] for r in comparison['rows']],
                         ['Experiment 0','Experiment 1','Experiment 2'])
        self.assertEqual([r['unit'] for r in comparison['rows']],['bytes']*3)
        view_id = evidence['views'][1]['id']
        self.cli('edit-view',view_id,'--label','Renamed experiment')
        self.assertEqual(self.cli('compare',evidence['id'])['rows'][1]['label'],'Renamed experiment')
        self.assertEqual([e['id'] for e in self.cli('search','','--min-value','8000','--max-value','9000','--unit','bytes')],
                         [evidence['id']])
        self.assertEqual(self.cli('search','','--min-value','20000','--unit','bytes'),[])
        self.cli('edit-view',view_id,'--unit','seconds')
        comparison = self.cli('compare',evidence['id'])
        self.assertFalse(comparison['comparable'],'incompatible units cannot silently compare')
        self.assertTrue(comparison['issues'])
        self.assertTrue(self.cli('verify')['ok'])


if __name__=='__main__':
    unittest.main()
