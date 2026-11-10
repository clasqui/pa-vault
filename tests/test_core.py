import json, os, pathlib, subprocess, tempfile, unittest
BIN = os.environ.get('PA_VAULT_BIN', str(pathlib.Path(__file__).resolve().parents[1]/'build/pa-vault'))
class Core(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=pathlib.Path(self.tmp.name); self.v=self.root/'vault'
    def tearDown(self): self.tmp.cleanup()
    def cli(self,*args,ok=True):
        p=subprocess.run([BIN,'--vault',str(self.v),*map(str,args)],capture_output=True,text=True)
        if ok: self.assertEqual(p.returncode,0,p.stderr)
        else: self.assertNotEqual(p.returncode,0,p.stdout)
        return json.loads(p.stdout if ok else (p.stderr or p.stdout))
    def test_init_persists_database(self):
        r=self.cli('init'); self.assertEqual(r['schema_version'],2)
        self.assertTrue((self.v/'vault.sqlite3').is_file()); self.assertEqual(self.cli('list'),[])
    def test_hierarchy_crud_and_revisions(self):
        h=self.cli('hint','create','--title','Cache','--justification','Measured misses')
        g=self.cli('group','create','--title','Slow phase','--hint',h['id'])
        self.assertEqual(g['hint_id'],h['id'])
        self.assertEqual(self.cli('list','--type','hint')[0]['title'],'Cache')
        self.cli('delete',h['id'],'--type','hint',ok=False)
        self.assertEqual(self.cli('edit',h['id'],'--type','hint','--title','Cache pressure')['title'],'Cache pressure')
        self.assertEqual(len(self.cli('history',h['id'])),2)
        self.cli('delete',g['id'],'--type','group')
        self.cli('delete',h['id'],'--type','hint')
        self.cli('show',h['id'],'--type','hint',ok=False)
        self.assertEqual(len(self.cli('history',h['id'])),3)
    def inputs(self):
        t=self.root/'trace ; literal.prv'; t.write_text('trace reference')
        c=self.root/'input.cfg'; c.write_bytes(b'configuration\x00bytes')
        art=self.root/'image.png'; art.write_bytes(b'PNG bytes')
        return t,c,art
    def test_capture_copies_bytes_and_appends_synced_view(self):
        t,c,art=self.inputs()
        e=self.cli('capture','--title','Hotspot','--trace',t,'--cfg',c,'--artifact',art,'--hint','CPU','--group','Busy','--notes','observed stalls','--tags','cpu,hot')
        v=e['views'][0]
        self.assertEqual((self.v/v['cfg']['path']).read_bytes(),c.read_bytes())
        self.assertEqual((self.v/v['artifacts'][0]['path']).read_bytes(),art.read_bytes())
        self.assertEqual(v['trace']['path'],str(t))
        c.unlink(); art.unlink()
        c2=self.root/'second.cfg'; c2.write_text('second')
        t2=self.root/'different.prv'; t2.write_text('another trace')
        e=self.cli('capture','--title','Other','--trace',t2,'--cfg',c2,'--evidence',e['id'],'--kind','histogram')
        self.assertEqual(len(e['views']),2)
        self.assertEqual(e['views'][1]['kind'],'histogram')
        self.assertEqual(self.cli('show',e['id'])['title'],'Hotspot')
        self.assertEqual(self.cli('search','stalls')[0]['id'],e['id'])
        self.assertEqual(self.cli('search','cpu')[0]['id'],e['id'])
        self.assertEqual(len(self.cli('history',e['id'])),2)
        self.assertEqual(self.cli('edit',e['id'],'--tags','new,tag')['tags'],['new','tag'])
    def test_capture_failure_leaves_no_partial_records(self):
        t,c,art=self.inputs()
        self.cli('capture','--title','No','--trace',t,'--cfg',c,'--artifact',self.root/'absent',ok=False)
        self.assertEqual(self.cli('list'),[])
        self.assertEqual(self.cli('list','--type','hint'),[])
        self.cli('capture','--title','Bad','--trace',t,'--cfg',c,'--kind','invalid',ok=False)
    def test_verify_detects_damage_and_export_is_portable(self):
        t,c,art=self.inputs(); e=self.cli('capture','--title','Check','--trace',t,'--cfg',c,'--artifact',art)
        self.assertTrue(self.cli('verify')['ok'])
        out=self.root/'export.json'; data=self.cli('export','--output',out)
        self.assertEqual(json.loads(out.read_text()),data)
        self.assertEqual(data['evidence'][0]['id'],e['id'])
        import shutil
        moved=self.root/'moved'; shutil.copytree(self.v,moved)
        p=subprocess.run([BIN,'--vault',str(moved),'show',e['id']],capture_output=True,text=True)
        self.assertEqual(json.loads(p.stdout)['id'],e['id'])
        (self.v/e['views'][0]['cfg']['path']).write_text('tamper')
        r=self.cli('verify',ok=False); self.assertFalse(r['ok']); self.assertTrue(r['issues'])
    def test_export_rejects_vault_internal_outputs_without_damage(self):
        t,c,art=self.inputs()
        for name in ('database','cfg','artifact','new-file','directory-alias'):
            with self.subTest(target=name):
                self.v=self.root/('vault-'+name)
                e=self.cli('capture','--title','Protected','--trace',t,'--cfg',c,'--artifact',art)
                targets={'database':self.v/'vault.sqlite3', 'cfg':self.v/e['views'][0]['cfg']['path'],
                         'artifact':self.v/e['views'][0]['artifacts'][0]['path'], 'new-file':self.v/'new.json'}
                if name=='directory-alias':
                    alias=self.root/'vault-alias'; alias.symlink_to(self.v,target_is_directory=True)
                    target=alias/'new.json'
                else: target=targets[name]
                before={p:p.read_bytes() for p in self.v.rglob('*') if p.is_file()}
                self.cli('export','--output',target,ok=False)
                self.assertEqual({p:p.read_bytes() for p in self.v.rglob('*') if p.is_file()},before)
                self.assertEqual(self.cli('show',e['id']),e)
                self.assertTrue(self.cli('verify')['ok'])
    def test_export_rejects_external_aliases_including_revision_only_objects(self):
        t,c,art=self.inputs()
        for kind in ('symlink','hardlink'):
            for name in ('database','cfg','artifact'):
                with self.subTest(kind=kind,target=name):
                    self.v=self.root/('vault-'+kind+'-'+name)
                    e=self.cli('capture','--title','Protected','--trace',t,'--cfg',c,'--artifact',art)
                    self.cli('delete',e['id'])
                    target={'database':self.v/'vault.sqlite3', 'cfg':self.v/e['views'][0]['cfg']['path'],
                            'artifact':self.v/e['views'][0]['artifacts'][0]['path']}[name]
                    alias=self.root/(kind+'-'+name+'.json')
                    if kind=='symlink': alias.symlink_to(target)
                    else: os.link(target,alias)
                    before={p:p.read_bytes() for p in self.v.rglob('*') if p.is_file()}
                    self.cli('export','--output',alias,ok=False)
                    self.assertEqual({p:p.read_bytes() for p in self.v.rglob('*') if p.is_file()},before)
                    self.assertTrue(os.path.samefile(alias,target))
                    self.assertTrue(self.cli('verify')['ok'])
    def test_export_write_failure_preserves_existing_external_target(self):
        import resource, signal
        t,c,art=self.inputs()
        for i in range(60):
            self.cli('capture','--title',str(i),'--trace',t,'--cfg',c,'--artifact',art)
            snapshot=self.cli('export')
            limit=(self.v/'vault.sqlite3').stat().st_size+4096
            if len(json.dumps(snapshot,indent=2).encode()) > limit: break
        else: self.fail('fixture export must exceed database size for write failure injection')
        out=self.root/'export.json'; out.write_bytes(b'previous complete snapshot')
        before=set(self.root.iterdir())
        def limit_output():
            resource.setrlimit(resource.RLIMIT_FSIZE,(limit,limit))
            signal.signal(signal.SIGXFSZ,signal.SIG_IGN)
        p=subprocess.run([BIN,'--vault',str(self.v),'export','--output',str(out)],
                         capture_output=True,text=True,preexec_fn=limit_output)
        self.assertNotEqual(p.returncode,0,p.stdout)
        self.assertIn('Cannot write export',json.loads(p.stderr)['error'])
        self.assertEqual(out.read_bytes(),b'previous complete snapshot')
        self.assertEqual(set(self.root.iterdir()),before,'temporary export leaked')
    def test_export_atomically_replaces_external_target(self):
        self.cli('create','--title','Export success')
        out=self.root/'export.json'; out.write_text('old snapshot')
        old=self.root/'old-link'; os.link(out,old)
        data=self.cli('export','--output',out)
        self.assertEqual(json.loads(out.read_text()),data)
        self.assertEqual(old.read_text(),'old snapshot')
        self.assertFalse(os.path.samefile(old,out))
        self.assertEqual(set(self.root.iterdir()),{self.v,out,old})
    def test_unknown_options_are_rejected_before_mutation(self):
        t,c,art=self.inputs(); e=self.cli('capture','--title','Original','--trace',t,'--cfg',c)
        view=e['views'][0]['id']
        commands=[('init',),('hint','create','--title','H'),('group','create','--title','G'),
                  ('capture','--title','C','--trace',t,'--cfg',c),('create','--title','N'),
                  ('list',),('show',e['id']),('search','Original'),('edit',e['id']),
                  ('delete',e['id']),('history',e['id']),('verify',),('export',),
                  ('regenerate',e['id']),('relink',view,'--trace',t),('remove-view',view)]
        for args in commands:
            with self.subTest(command=args[0]):
                before=self.cli('export'); objects=set((self.v/'objects').rglob('*'))
                error=self.cli(*args,'--note','typo',ok=False)
                self.assertIn('option',error['error'].lower())
                self.assertEqual(self.cli('export'),before)
                self.assertEqual(set((self.v/'objects').rglob('*')),objects)
    def test_duplicate_options_are_rejected(self):
        e=self.cli('create','--title','Original')
        cases=[('edit',e['id'],'--notes','first','--notes','second'),
               ('create','--title','first','--title','second'),
               ('list','--type','hint','--type','evidence'),
               ('init','--json','--json'),('init','--vault',self.v)]
        for args in cases:
            with self.subTest(args=args):
                before=self.cli('export')
                self.assertIn('duplicate',self.cli(*args,ok=False)['error'].lower())
                self.assertEqual(self.cli('export'),before)
    def test_incompatible_options_and_wrong_positionals_are_rejected(self):
        t,c,art=self.inputs(); e=self.cli('capture','--title','Original','--trace',t,'--cfg',c)
        view=e['views'][0]['id']
        cases=[('init','--title','ignored'),('list','--notes','ignored'),('show',e['id'],'--trace',t),
               ('history',e['id'],'--type','invalid'),('create','--title','N','--cfg',c),
               ('capture','--title','N','--trace',t,'--cfg',c,'--output',self.root/'ignored'),
               ('regenerate',e['id'],'--notes','ignored'),('verify','--type','hint'),
               ('export','--title','ignored'),('delete',e['id'],'--notes','ignored'),
               ('relink',view,'--trace',t,'--title','ignored'),('remove-view',view,'--trace',t)]
        commands=[('init',),('hint','create','--title','H'),('group','create','--title','G'),
                  ('capture','--title','C','--trace',t,'--cfg',c),('create','--title','N'),
                  ('list',),('show',e['id']),('search','Original'),('edit',e['id']),
                  ('delete',e['id']),('history',e['id']),('verify',),('export',),
                  ('regenerate',e['id']),('relink',view,'--trace',t),('remove-view',view)]
        cases.extend((*args,'unexpected') for args in commands)
        cases.extend((cmd,) for cmd in ('show','search','edit','delete','history','regenerate','relink','remove-view'))
        cases.extend([('hint','list'),('group','edit'),('hint',),('group',)])
        for args in cases:
            with self.subTest(args=args):
                before=self.cli('export')
                self.cli(*args,ok=False)
                self.assertEqual(self.cli('export'),before)
    def test_global_options_and_literal_values_keep_supported_cli_behavior(self):
        p=subprocess.run([BIN,'--json','--title','Literal','create','--notes','--literal-option-text',
                          '--vault',str(self.v)],capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr)
        e=json.loads(p.stdout)
        self.assertEqual(e['notes'],'--literal-option-text')
        self.assertEqual(self.cli('show','--json',e['id']),e)
        p=subprocess.run([BIN,'hint','--vault',str(self.v),'--json','create','--title','H'],
                         capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(json.loads(p.stdout)['title'],'H')
    def test_verify_rejects_traversal_and_retains_revision_objects(self):
        import sqlite3
        t,c,art=self.inputs(); e=self.cli('capture','--title','Check','--trace',t,'--cfg',c)
        self.cli('delete',e['id']); self.assertTrue(self.cli('verify')['ok'])
        (self.v/e['views'][0]['cfg']['path']).unlink()
        self.assertFalse(self.cli('verify',ok=False)['ok'])
        e['views'][0]['cfg']['path']='../outside'
        db=sqlite3.connect(self.v/'vault.sqlite3'); db.execute('INSERT INTO records VALUES(?,?,?)',(e['id'],'evidence',json.dumps(e))); db.commit();db.close()
        r=self.cli('verify',ok=False)
        self.assertIn('Unsafe',str(r))
    def generator(self, body):
        p=self.root/'paramedir fake ; exact'
        p.write_text('#!/usr/bin/env python3\nimport sys,pathlib,json\nif sys.argv[1:]==["--version"]: print("fixture-paramedir 1.0"); sys.exit(0)\n'+body)
        p.chmod(0o755); return p
    def test_regenerate_discovers_outputs_preserves_argv_and_history(self):
        t,c,art=self.inputs(); e=self.cli('capture','--title','Regenerate','--trace',t,'--cfg',c,'--artifact',art)
        gen=self.generator('assert sys.argv[1] == '+repr(str(t))+'\nassert pathlib.Path(sys.argv[2]).read_bytes() == '+repr(c.read_bytes())+'\npathlib.Path(sys.argv[3]+".csv").write_text("1,2\\n")\npathlib.Path(sys.argv[3]+".second.csv").write_text("3,4\\n")\n')
        r=self.cli('regenerate',e['id'],'--paramedir',gen); v=r['views'][0]
        self.assertEqual(len(v['artifacts']),3)
        self.assertIn('fixture-paramedir',v['provenance']['version'])
        self.assertEqual(v['provenance']['argv'][1],str(t))
        self.assertTrue(self.cli('verify')['ok'])
        before=self.cli('show',e['id']); history=self.cli('history',e['id'])
        gen=self.generator('pathlib.Path(sys.argv[3]+".csv").write_text("broken")\nsys.exit(7)\n')
        self.cli('regenerate',e['id'],'--paramedir',gen,ok=False)
        self.assertEqual(self.cli('show',e['id']),before)
        self.assertEqual(self.cli('history',e['id']),history)
        gen=self.generator('sys.exit(0)\n')
        self.cli('regenerate',e['id'],'--paramedir',gen,ok=False)
        self.assertEqual(self.cli('show',e['id']),before)
    def test_changed_trace_requires_explicit_relink(self):
        t,c,art=self.inputs(); e=self.cli('capture','--title','Trace','--trace',t,'--cfg',c)
        t.write_text('modified trace bytes')
        gen=self.generator('pathlib.Path(sys.argv[3]+".csv").write_text("data")\n')
        self.assertIn('Trace changed',self.cli('regenerate',e['id'],'--paramedir',gen,ok=False)['error'])
        moved=self.root/'moved.prv'; t.rename(moved)
        r=self.cli('relink',e['views'][0]['id'],'--trace',moved)
        self.assertEqual(r['views'][0]['trace']['path'],str(moved))
        self.cli('regenerate',e['id'],'--paramedir',gen)
        self.assertTrue(self.cli('verify')['ok'])
    def test_notes_only_evidence_and_remove_view(self):
        e=self.cli('create','--title','Hypothesis','--notes','No screenshot yet','--recommendations','Investigate','--hint','Latency','--group','Startup','--tags','todo')
        self.assertEqual(e['views'],[]); self.assertEqual(e['tags'],['todo'])
        t,c,art=self.inputs()
        e=self.cli('capture','--title','Append','--trace',t,'--cfg',c,'--evidence',e['id'])
        e=self.cli('remove-view',e['views'][0]['id'])
        self.assertEqual(e['views'],[])
        self.assertTrue(self.cli('verify')['ok'])
    def test_same_group_title_different_hints_not_conflated(self):
        t,c,art=self.inputs()
        a=self.cli('capture','--title','a','--trace',t,'--cfg',c,'--hint','Hint A','--group','Phase')
        b=self.cli('capture','--title','b','--trace',t,'--cfg',c,'--hint','Hint B','--group','Phase')
        self.assertNotEqual(a['group_id'],b['group_id'])
    def test_synced_regeneration_failure_is_atomic(self):
        t,c,art=self.inputs(); e=self.cli('capture','--title','Atomic','--trace',t,'--cfg',c)
        t2=self.root/'other.prv';t2.write_text('other')
        e=self.cli('capture','--title','Append','--trace',t2,'--cfg',c,'--evidence',e['id'])
        gen=self.generator('pathlib.Path(sys.argv[3]+".csv").write_text("data")\nif "other.prv" in sys.argv[1]: sys.exit(9)\n')
        before=set((self.v/'objects').rglob('*')); history=self.cli('history',e['id'])
        self.cli('regenerate',e['id'],'--paramedir',gen,ok=False)
        self.assertEqual(self.cli('show',e['id']),e)
        self.assertEqual(self.cli('history',e['id']),history)
        self.assertEqual(set((self.v/'objects').rglob('*')),before)
    def test_symlinked_object_directory_is_rejected(self):
        self.cli('init'); outside=self.root/'outside';outside.mkdir()
        (self.v/'objects').symlink_to(outside,target_is_directory=True)
        t,c,art=self.inputs()
        self.cli('capture','--title','Unsafe','--trace',t,'--cfg',c,ok=False)
        self.assertEqual(list(outside.iterdir()),[])
    def test_same_size_trace_changes_detected_at_nanosecond_resolution(self):
        t,c,art=self.inputs(); before=t.stat()
        e=self.cli('capture','--title','mtime','--trace',t,'--cfg',c)
        t.write_text('TRACE REFERENCE')
        os.utime(t,ns=(before.st_atime_ns,before.st_mtime_ns+1))
        gen=self.generator('pathlib.Path(sys.argv[3]+".csv").write_text("data")\n')
        self.assertIn('Trace changed',self.cli('regenerate',e['id'],'--paramedir',gen,ok=False)['error'])
    def test_staging_symlink_rejected_and_timeout_retains_evidence(self):
        t,c,art=self.inputs();e=self.cli('capture','--title','staging','--trace',t,'--cfg',c)
        outside=self.root/'outside'; outside.mkdir(); (self.v/'staging').symlink_to(outside,target_is_directory=True)
        gen=self.generator('pathlib.Path(sys.argv[3]+".csv").write_text("data")\n')
        self.cli('regenerate',e['id'],'--paramedir',gen,ok=False)
        self.assertEqual(list(outside.iterdir()),[])
        (self.v/'staging').unlink()
        gen=self.generator('import time\ntime.sleep(30)\n')
        self.assertIn('timed out',self.cli('regenerate',e['id'],'--paramedir',gen,'--timeout','1',ok=False)['error'])
        self.assertEqual(self.cli('show',e['id']),e)
    def test_regenerate_signals_cancel_renderer_and_roll_back(self):
        import signal, time
        t,c,art=self.inputs()
        e=self.cli('capture','--title','Cancelled','--trace',t,'--cfg',c)
        history=self.cli('history',e['id'])
        objects=set((self.v/'objects').rglob('*'))
        for signum in (signal.SIGTERM,signal.SIGINT):
            for phase in ('version','render'):
                with self.subTest(signal=signum,phase=phase):
                    ready=self.root/'renderer.pid'; ready.unlink(missing_ok=True)
                    gen=self.root/'sleeping-paramedir'
                    gen.write_text('#!/usr/bin/env python3\nimport os,pathlib,sys,time\n'
                                   'version=sys.argv[1:]==["--version"]\n'
                                   'if version and '+repr(phase=='render')+': print("fixture 1.0"); sys.exit(0)\n'
                                   'pathlib.Path('+repr(str(ready))+').write_text(str(os.getpid()))\n'
                                   'time.sleep(30)\n')
                    gen.chmod(0o755)
                    p=subprocess.Popen([BIN,'--vault',str(self.v),'regenerate',e['id'],'--paramedir',str(gen)],
                                       stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
                    renderer=None
                    try:
                        deadline=time.monotonic()+5
                        while p.poll() is None and time.monotonic()<deadline:
                            if ready.exists() and ready.stat().st_size: break
                            time.sleep(.01)
                        self.assertTrue(ready.exists(),'renderer never started')
                        renderer=int(ready.read_text())
                        p.send_signal(signum)
                        stdout,stderr=p.communicate(timeout=3)
                        self.assertNotEqual(p.returncode,0,stdout)
                        self.assertFalse(pathlib.Path('/proc',str(renderer)).exists(),'renderer survived cancellation')
                        self.assertIn('cancel',json.loads(stderr)['error'].lower())
                        self.assertEqual(self.cli('show',e['id']),e)
                        self.assertEqual(self.cli('history',e['id']),history)
                        self.assertEqual(set((self.v/'objects').rglob('*')),objects)
                        self.assertEqual(list((self.v/'staging').iterdir()),[])
                        self.assertTrue(self.cli('verify')['ok'])
                    finally:
                        if p.poll() is None: p.kill()
                        p.communicate()
                        if renderer is not None:
                            try: os.killpg(renderer,signal.SIGKILL)
                            except ProcessLookupError: pass
    def test_future_schema_is_not_silently_downgraded(self):
        import sqlite3
        self.cli('init'); db=sqlite3.connect(self.v/'vault.sqlite3'); db.execute('PRAGMA user_version=99');db.close()
        self.cli('list',ok=False)
        db=sqlite3.connect(self.v/'vault.sqlite3'); self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],99);db.close()
    @unittest.skipUnless(os.environ.get('PA_VAULT_SMOKE_TRACE') and os.environ.get('PA_VAULT_SMOKE_CFG'), 'Set PA_VAULT_SMOKE_TRACE/CFG to exercise real paramedir')
    def test_real_paramedir_numeric_export(self):
        e=self.cli('capture','--title','Actual paramedir','--trace',os.environ['PA_VAULT_SMOKE_TRACE'],'--cfg',os.environ['PA_VAULT_SMOKE_CFG'])
        e=self.cli('regenerate',e['id'],'--paramedir',os.environ.get('PA_VAULT_PARAMEDIR','paramedir'))
        v=e['views'][0]; self.assertIn('paraver',v['provenance']['version'].lower())
        self.assertTrue(v['artifacts'])
        tables=[(self.v/f['path']).read_text() for f in v['artifacts'] if f['path'].endswith('data.csv')]
        self.assertTrue(tables,'paramedir did not emit numeric data.csv')
        rows=[r for r in tables[0].splitlines() if r and not r.startswith('#')]
        self.assertTrue(rows)
        for row in rows:
            values=row.split('\t'); self.assertGreaterEqual(len(values),4)
            for value in values[1:]: float(value)
        self.assertTrue(self.cli('verify')['ok'])
if __name__=='__main__': unittest.main()
