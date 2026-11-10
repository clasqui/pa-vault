import json, os, pathlib, subprocess, tempfile, unittest, shutil
from numerical_fixture import make_transfer_fixture
ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = os.environ.get('PA_VAULT_BIN', str(ROOT/'build/pa-vault'))
class Numerical(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR')); self.root=pathlib.Path(self.tmp.name); self.v=self.root/'vault'
        self.trace=self.root/'tiny.prv'; self.trace.write_text('authored trace')
        self.cfg=self.root/'input.cfg'; self.cfg.write_text('configuration')
    def tearDown(self): self.tmp.cleanup()
    def cli(self,*args,ok=True):
        p=subprocess.run([BIN,'--vault',str(self.v),*map(str,args)],capture_output=True,text=True)
        self.assertEqual(p.returncode==0,ok,p.stderr or p.stdout)
        return json.loads(p.stdout if ok else p.stderr)
    def capture(self,text=None,*args,ok=True):
        opts=[]
        if text is not None:
            data=self.root/'table.csv'; data.write_text(text); opts=['--data',data]
            scalar='--result' in args and args[args.index('--result')+1]=='scalar'
            if '--presentation' not in args and not scalar: opts+=['--presentation','table']
        return self.cli('capture','--title','Numerical','--trace',self.trace,'--cfg',self.cfg,'--kind','histogram',*opts,*args,ok=ok)
    def test_real_histogram_export(self):
        if not shutil.which('paramedir'): self.skipTest('paramedir missing')
        self.trace.write_text('#Paraver (01/01/2026 at 00:00):1000_ns:0:1:1(1:1)\n2:0:1:1:1:100:63100000:14\n2:0:1:1:1:800:63100000:0\n')
        self.trace.with_suffix('.pcf').write_text('DEFAULT_OPTIONS\n\nLEVEL THREAD\nUNITS NANOSEC\n\nEVENT_TYPE\n0 63100000 CUDA library call\nVALUES\n0 End\n14 Test call\n')
        cfg=ROOT/'wxparaver-4.12-carm/src/paraver-cfgs/CUDA/CUDA_profile.cfg'
        out=self.root/'real'; p=subprocess.run(['paramedir',str(self.trace),str(cfg),str(out)],capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr)
        raw=out.with_suffix('.csv').read_text(); self.assertIn('Num. Cells',raw)
        e=self.capture(raw,'--result','scalar'); n=e['views'][0]['numerical']; t=n['tables'][0]
        self.assertEqual(n['status'],'parsed'); self.assertEqual(n['scalar']['value'],70)
        self.assertEqual(t['columns'],['Test call']); self.assertEqual(t['rows'][0]['label'],'THREAD 1.1.1')
        self.assertEqual(len(t['summary_rows']),7)
        self.assertEqual((self.v/n['scalar']['source_artifact']).read_text(),raw)
        self.assertTrue(self.cli('verify')['ok'])
    def test_labeled_csv_precision_units_and_invalid_scalar_rollback(self):
        raw='# unit: bytes\n# metric: transferred\nDevice,"Host, transfer"\n"GPU, 0",9007199254740993\n'
        e=self.capture(raw,'--result','scalar'); n=e['views'][0]['numerical']; t=n['tables'][0]
        self.assertEqual(n['scalar']['value'],9007199254740993)
        self.assertEqual(n['scalar']['value_text'],'9007199254740993')
        self.assertEqual(n['scalar']['unit'],'bytes'); self.assertEqual(t['statistic'],'transferred')
        self.assertEqual(t['rows'][0]['value_texts'],['9007199254740993'])
        self.assertEqual(n['scalar']['row_label'],'GPU, 0'); self.assertEqual(t['columns'],['Host, transfer'])
        before=self.cli('export'); objects=sorted(p.relative_to(self.v).as_posix() for p in (self.v/'objects').rglob('*'))
        for raw in ['row,value\nGPU,NaN\n','row,a,b\nGPU,1,2\n','row,value\nGPU,1oops\n','row,value\nGPU,\n','garbage','row,value\nGPU,1\nBAD']:
            with self.subTest(raw=raw):
                self.capture(raw,'--result','scalar',ok=False)
                self.assertEqual(self.cli('export'),before)
                self.assertEqual(sorted(p.relative_to(self.v).as_posix() for p in (self.v/'objects').rglob('*')),objects)
        e=self.capture('unrecognized numerical format'); n=e['views'][0]['numerical']
        self.assertEqual(n['status'],'unsupported'); self.assertTrue(n['diagnostic']); self.assertIsNone(n['scalar'])
    def test_multitrace_compare_edit_search_and_old_records(self):
        e=self.capture('# unit: bytes\n# metric: transfer\nrow,value\nGPU,4096\n','--label','Run A','--result','scalar')
        self.trace=self.root/'second.prv'; self.trace.write_text('second authored trace')
        e=self.capture('# unit: bytes\n# metric: transfer\nrow,value\nGPU,8192\n','--evidence',e['id'],'--label','Run B','--result','scalar')
        comparison=self.cli('compare',e['id']); self.assertTrue(comparison['comparable'])
        self.assertEqual([r['value'] for r in comparison['rows']],[4096,8192]); self.assertEqual(comparison['rows'][1]['label'],'Run B')
        self.assertEqual(self.cli('search','','--min-value','8192','--max-value','8192','--unit','bytes')[0]['id'],e['id'])
        self.assertEqual(self.cli('search','','--min-value','5000','--max-value','7000'),[])
        self.assertEqual(self.cli('search','absent','--min-value','1'),[])
        before=len(self.cli('history',e['id'])); v=e['views'][1]
        edited=self.cli('edit-view',v['id'],'--unit','ms','--metric','latency','--label','Renamed')
        self.assertEqual(edited['views'][1]['numerical']['scalar']['unit'],'ms')
        self.assertEqual(edited['views'][1]['numerical']['tables'][0]['unit'],'ms')
        comparison=self.cli('compare',e['id']); self.assertFalse(comparison['comparable']); self.assertTrue(comparison['issues'])
        self.assertEqual(len(self.cli('history',e['id'])),before+1)
        edited=self.cli('edit-view',v['id'],'--unit','','--metric','','--label','')
        comparison=self.cli('compare',e['id']); self.assertTrue(comparison['comparable']); self.assertEqual(comparison['rows'][1]['label'],'second.prv')
        self.assertEqual(edited['views'][1]['numerical']['scalar']['unit'],'bytes')
        for args in [('NaN','2'),('1','inf'),('3','2'),('1oops','2')]:
            self.cli('search','','--min-value',args[0],'--max-value',args[1],ok=False)
        e=self.capture(None,'--evidence',e['id']); c=self.cli('compare',e['id']); self.assertFalse(c['comparable'])
        self.assertEqual(len(c['rows']),3); self.assertIsNone(c['rows'][2]['value']); self.assertEqual(c['rows'][2]['status'],'missing')
    def test_real_regeneration_preserves_assets_metadata_and_rolls_back_scalar(self):
        if not shutil.which('paramedir'): self.skipTest('paramedir missing')
        self.trace,self.cfg=make_transfer_fixture(self.root/'real',scalar=True)
        image=self.root/'snapshot.png'; image.write_bytes(b'authored image bytes')
        e=self.capture('row,value\nGPU,2\n','--result','scalar','--label','Experiment','--unit','bytes','--metric','Transfer size','--artifact',image)
        old=e['views'][0]; generated=self.cli('regenerate',e['id']); v=generated['views'][0]
        self.assertEqual(v['numerical']['scalar']['value'],4096)
        self.assertEqual(v['label'],'Experiment'); self.assertEqual(v['metric'],'Transfer size'); self.assertEqual(v['numerical']['tables'][0]['unit'],'bytes')
        self.assertTrue(all(a in v['artifacts'] for a in old['artifacts']))
        original_assets={a['path']:(self.v/a['path']).read_bytes() for a in v['artifacts']}
        # Two genuine result columns must reject scalar regeneration atomically.
        _,bad_cfg=make_transfer_fixture(self.root/'bad',scalar=False)
        self.trace=self.root/'another.prv'; self.trace.write_bytes((self.root/'real/transfers.prv').read_bytes())
        self.trace.with_suffix('.pcf').write_bytes((self.root/'real/transfers.pcf').read_bytes())
        self.cfg=bad_cfg
        pending=self.capture(None,'--evidence',e['id'],'--result','scalar')
        self.assertEqual(pending['views'][1]['numerical']['status'],'missing')
        self.cli('edit-view',pending['views'][1]['id'],'--label','Pending')
        before=self.cli('export'); objects=sorted(p.relative_to(self.v).as_posix() for p in (self.v/'objects').rglob('*'))
        self.cli('regenerate',e['id'],ok=False)
        self.assertEqual(self.cli('export'),before)
        self.assertEqual(sorted(p.relative_to(self.v).as_posix() for p in (self.v/'objects').rglob('*')),objects)
        for p,data in original_assets.items(): self.assertEqual((self.v/p).read_bytes(),data)
        self.assertTrue(self.cli('verify')['ok'])
    def test_actual_all_and_selected_planes_keep_nonfinite_summaries_separate(self):
        if not shutil.which('paramedir'): self.skipTest('paramedir missing')
        trace,cfg=make_transfer_fixture(self.root/'planes')
        cfg.write_text(cfg.read_text()+'Analyzer2D.3D_ControlWindow: 1\nAnalyzer2D.3D_Minimum: 1.000000000000\nAnalyzer2D.3D_Maximum: 2.000000000000\nAnalyzer2D.3D_Delta: 1.000000000000\nAnalyzer2D.3D_FixedValue: 1.000000000000\n')
        for selected in [False,True]:
            out=self.root/('selected' if selected else 'all')
            result=subprocess.run(['paramedir','-npr',*(['-p'] if selected else []),str(trace),str(cfg),str(out)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            raw=out.with_suffix('.csv').read_text(); self.assertIn('-nan',raw)
            n=self.capture(raw)['views'][0]['numerical']
            self.assertEqual(n['status'],'parsed',n['diagnostic']); self.assertEqual(len(n['tables']),1 if selected else 2)
            self.assertEqual(n['tables'][0]['plane'],'Device-to-host')
            self.assertEqual(n['tables'][0]['rows'][0]['values'],[4096,0])
            summary=n['tables'][0]['summary_rows'][-1]
            self.assertIsNone(summary['values'][1]); self.assertEqual(summary['value_texts'][1],'-nan')
    def test_timeline_and_legends_are_not_histogram_and_unknown_metadata_warns(self):
        data=self.root/'data.csv'; data.write_text('row,value\nGPU,1\n')
        e=self.cli('capture','--title','Timeline','--trace',self.trace,'--cfg',self.cfg,'--data',data,'--presentation','table')
        self.assertEqual(e['views'][0]['numerical']['status'],'unsupported'); self.assertIsNone(e['views'][0]['numerical']['scalar'])
        e=self.capture('row,value\nGPU,1\n')
        c=self.cli('compare',e['id']); self.assertFalse(c['comparable']); self.assertTrue(c['issues'])
    def test_presentation_is_explicit_and_editable_not_inferred(self):
        data=self.root/'matrix.tsv'; data.write_text('row,value\nGPU,1\n')
        base=['capture','--title','Explicit matrix','--trace',self.trace,'--cfg',self.cfg,'--kind','histogram']
        for options in [('--data',data),('--result','table'),('--data',data,'--presentation','guessed'),('--data',data,'--result','scalar','--presentation','table')]:
            self.cli(*base,*options,ok=False)
        self.assertEqual(self.cli('list'),[])
        scalar=self.cli(*base,'--data',data,'--result','scalar')
        self.assertNotIn('presentation',scalar['views'][0])
        auto=self.cli(*base,'--data',data,'--presentation','histogram')
        self.assertIsNone(auto['views'][0]['numerical']['scalar'])
        e=self.cli(*base,'--data',data,'--result','table','--presentation','histogram')
        self.assertEqual(e['views'][0]['presentation'],'histogram'); self.assertIsNone(e['views'][0]['numerical']['scalar'])
        e=self.cli('edit-view',e['views'][0]['id'],'--presentation','table')
        self.assertEqual(e['views'][0]['presentation'],'table')
        self.cli('edit-view',e['views'][0]['id'],'--presentation','',ok=False)
        self.assertEqual(self.cli('show',e['id']),e)
    def test_exact_fixed_integer_numeric_grammar_and_legacy_views(self):
        e=self.capture('row,value\nGPU,9007199254740993.0000000000\n','--unit','bytes','--metric','Transfer size','--result','scalar')
        self.assertEqual(e['views'][0]['numerical']['scalar']['value'],9007199254740993)
        for text in ['0x10','1e500','+nan','-inf']:
            self.capture('row,value\nGPU,'+text+'\n','--result','scalar',ok=False)
        # Genuine old schema-v1 views have none of the additive numerical keys.
        import sqlite3
        for v in e['views']:
            for key in ['numerical','result_mode','label','unit','metric']: v.pop(key,None)
        with sqlite3.connect(self.v/'vault.sqlite3') as db:
            db.execute('UPDATE records SET body=? WHERE id=?',(json.dumps(e),e['id']))
        c=self.cli('compare',e['id']); self.assertFalse(c['comparable']); self.assertEqual(c['rows'][0]['status'],'missing')
        self.assertEqual(self.cli('search','Numerical')[0]['id'],e['id'])
        self.cli('edit-view',e['views'][0]['id'],'--label','Legacy')
        self.assertTrue(self.cli('verify')['ok'])
    def test_integer_spellings_and_quoted_tabs_do_not_lose_information(self):
        for token in ['09007199254740993','9007199254740993e0','900719925474099300e-2','9.007199254740993e15','+9007199254740993.000']:
            e=self.capture('row,value\nGPU,'+token+'\n','--result','scalar','--unit','bytes','--metric','Transfer size')
            self.assertEqual(e['views'][0]['numerical']['scalar']['value'],9007199254740993,token)
            matches=self.cli('search','','--min-value','9007199254740993','--max-value','9007199254740993')
            self.assertIn(e['id'],[item['id'] for item in matches],token)
    def test_exact_integer_boundaries_and_bounded_exponents(self):
        cases = [
            ('+0009007199254740993',9007199254740993),
            ('-09007199254740993.000',-9007199254740993),
            ('9.223372036854775807e18',9223372036854775807),
            ('-922337203685477580800e-2',-9223372036854775808),
            ('018446744073709551615.000',18446744073709551615),
            ('+1.8446744073709551615e19',18446744073709551615),
            ('.001e3',1), ('1000.e-3',1),
            ('-0.000e'+'9'*100,0),
            ('1.25',1.25), ('12e-1',1.2), ('1.5e1',15),
        ]
        for token, expected in cases:
            with self.subTest(token=token):
                n=self.capture('row,value\nGPU,'+token+'\n','--result','scalar')['views'][0]['numerical']
                self.assertEqual(n['scalar']['value'],expected)
                self.assertIsInstance(n['scalar']['value'],type(expected))
                self.assertEqual(n['scalar']['value_text'],token)
                self.assertEqual(n['tables'][0]['rows'][0]['value_texts'],[token])
        for token in ['1e'+'9'*100,'1e-'+'9'*100,'1e+','1.2.3','NaN','Infinity']:
            with self.subTest(token=token):
                self.capture('row,value\nGPU,'+token+'\n','--result','scalar',ok=False)
    def test_quoted_tabs_do_not_select_tsv(self):
        e=self.capture('row,"byte\tvalue"\nGPU,16\n','--result','scalar')
        self.assertEqual(e['views'][0]['numerical']['scalar']['column_label'],'byte\tvalue')
        self.assertEqual(e['views'][0]['numerical']['scalar']['value'],16)
    def test_multiple_planes_summary_and_explicit_table(self):
        raw='[0, 1)\n\tTransfer\t\nTHREAD 1.1.1\t1.234567890123456789\t\n\nNum. Cells\t1.00\t\nTotal\t1.234567890123456789\t\n\n[1, 2)\n\tTransfer\t\nTHREAD 1.1.1\t2.00\t\n\nTotal\t2.00\t\n\n'
        n=self.capture(raw)['views'][0]['numerical']
        self.assertEqual(n['status'],'parsed'); self.assertEqual(len(n['tables']),2); self.assertIsNone(n['scalar'])
        self.assertEqual(n['tables'][0]['plane'],'[0, 1)'); self.assertEqual(n['tables'][1]['plane'],'[1, 2)')
        self.assertEqual(n['tables'][0]['rows'][0]['value_texts'],['1.234567890123456789'])
        self.capture(raw,'--result','scalar',ok=False)
        n=self.capture('row,value\nTotal,12\n','--result','table')['views'][0]['numerical']
        self.assertEqual(n['tables'][0]['rows'][0]['label'],'Total'); self.assertIsNone(n['scalar'])
if __name__=='__main__': unittest.main()
