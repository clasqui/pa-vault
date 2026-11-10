"""Opt-in read-only acceptance with the user's LaceLitho CFGs/traces.

PA_VAULT_LACELITHO_DIR points to GPU_PA. Originals are never edited; renderer
outputs and the test vault are confined to a temporary directory.
"""
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = Path(os.environ.get('PA_VAULT_BIN', ROOT/'build/pa-vault'))
INPUT = os.environ.get('PA_VAULT_LACELITHO_DIR')
PARAMEDIR = shutil.which(os.environ.get('PARAMEDIR','paramedir'))


@unittest.skipUnless(INPUT and PARAMEDIR, 'Set PA_VAULT_LACELITHO_DIR and install paramedir')
class LaceLithoInputs(unittest.TestCase):
    def test_actual_cfg_table_and_multi_trace_scalar_comparison(self):
        source = Path(INPUT)
        configs = [source/'pct_time_gc.cfg',source/'duration-2dh.cfg']
        before = {p:hashlib.sha256(p.read_bytes()).hexdigest() for p in configs}
        traces = [source/f'traces/scale/foa/ffls-{n}-15s-tasks-2threads.foa.prv' for n in [1024,2048]]
        trace_stats = {p:(p.stat().st_size,p.stat().st_mtime_ns) for p in traces}
        with tempfile.TemporaryDirectory(prefix='pa-lacelitho-acceptance-',dir=os.environ.get('TMPDIR')) as tmp:
            root=Path(tmp);vault=root/'vault'
            def command(*args):
                p=subprocess.run([str(CLI),'--vault',str(vault),*map(str,args)],capture_output=True,text=True,timeout=90)
                self.assertEqual(p.returncode,0,p.stderr)
                return json.loads(p.stdout)
            def render(trace,cfg,name):
                out=root/name;out.mkdir()
                p=subprocess.run([PARAMEDIR,'-npr',str(trace),str(cfg),str(out/'data')],cwd=out,
                                 capture_output=True,text=True,timeout=90)
                self.assertEqual(p.returncode,0,p.stderr)
                output=out/'data.csv'
                self.assertTrue(output.is_file(),p.stdout)
                return output
            evidence=None;expected=[]
            for label,trace in zip(['1024','2048'],traces):
                data=render(trace,configs[0],label)
                rows=list(csv.reader(data.read_text().splitlines(),delimiter='\t'))
                expected.append(float(rows[1][1]))
                args=['capture','--title','LaceLitho GC percentage','--trace',trace,'--cfg',configs[0],
                      '--kind','histogram','--data',data,'--result','scalar','--label',label,
                      '--unit','%','--metric','GC fraction of window time']
                if evidence:args += ['--evidence',evidence['id']]
                evidence=command(*args)
            comparison=command('compare',evidence['id'])
            self.assertTrue(comparison['comparable'],comparison['issues'])
            self.assertEqual([row['value'] for row in comparison['rows']],expected)
            self.assertEqual([row['label'] for row in comparison['rows']],['1024','2048'])
            data=render(traces[0],configs[1],'duration')
            table_evidence=command('capture','--title','LaceLitho kernel duration distribution',
                                   '--trace',traces[0],'--cfg',configs[1],'--kind','histogram',
                                   '--data',data,'--result','table','--presentation','histogram',
                                   '--unit','count','--metric','# Bursts')
            self.assertEqual(table_evidence['views'][0]['presentation'],'histogram')
            numerical=table_evidence['views'][0]['numerical']
            self.assertTrue(numerical['tables'],numerical)
            table=numerical['tables'][0]
            self.assertGreater(len(table['columns']),1)
            self.assertTrue(table['rows'])
            self.assertIn('..',table['columns'][0],'Paraver bin labels must survive delimiter detection')
            self.assertEqual((vault/table['source_artifact']).read_bytes(),data.read_bytes())
            self.assertTrue(command('verify')['ok'])
        self.assertEqual({p:hashlib.sha256(p.read_bytes()).hexdigest() for p in configs},before)
        self.assertEqual({p:(p.stat().st_size,p.stat().st_mtime_ns) for p in traces},trace_stats)


if __name__=='__main__':unittest.main()
