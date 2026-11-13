import json, os, pathlib, sqlite3, subprocess, tempfile, time, unittest
BIN = os.environ.get('PA_VAULT_BIN', str(pathlib.Path(__file__).resolve().parents[1]/'build/pa-vault'))
class Analysis(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=pathlib.Path(self.tmp.name); self.v=self.root/'vault'
    def tearDown(self): self.tmp.cleanup()
    def cli(self,*args,ok=True):
        p=subprocess.run([BIN,'--vault',str(self.v),*map(str,args)],capture_output=True,text=True)
        self.assertEqual(p.returncode == 0,ok,p.stderr or p.stdout)
        return json.loads(p.stdout if ok else (p.stderr or p.stdout))
    def analysis(self,title='A'):
        return self.cli('analysis','create','--title',title,'--code-name','solver','--programming-model','MPI','--execution-environment','cluster','--notes','context')
    def test_analysis_selection_metadata_and_scope(self):
        a=self.analysis(); self.assertEqual(self.cli('analysis','current'),a)
        self.assertEqual(a['code_name'],'solver'); self.assertEqual(a['programming_model'],'MPI')
        self.assertEqual(a['execution_environment'],'cluster'); self.assertEqual(a['notes'],'context')
        e=self.cli('create','--title','First'); self.assertEqual(e['analysis_id'],a['id'])
        b=self.analysis('B'); self.assertEqual(self.cli('list'),[])
        self.assertEqual(len(self.cli('list','--type','analysis')),2)
        self.cli('show',e['id'],ok=False)
        self.cli('history',e['id'],ok=False)
        self.assertEqual(self.cli('show',e['id'],'--analysis',a['id']),e)
        self.cli('analysis','use',a['id']); self.assertEqual(self.cli('analysis','current'),a)
        self.assertEqual(self.cli('list'),[e]); self.assertEqual(self.cli('list','--analysis',b['id']),[])
        a=self.cli('edit',a['id'],'--type','analysis','--code-name','new')
        self.assertEqual(a['code_name'],'new')
        self.cli('delete',a['id'],'--type','analysis',ok=False)
        self.cli('delete',b['id'],'--type','analysis')
        self.assertEqual(len(self.cli('list','--type','analysis')),1)
    def test_analysis_with_deleted_child_history_cannot_be_deleted(self):
        a=self.analysis(); h=self.cli('hint','create','--title','H')
        self.cli('delete',h['id'],'--type','hint')
        before=self.cli('export')
        self.cli('delete',a['id'],'--type','analysis',ok=False)
        self.assertEqual(self.cli('export'),before)
        b=self.analysis('B')
        history=self.cli('history',h['id'],'--type','hint','--analysis',a['id'])
        self.assertEqual([r['operation'] for r in history],['create','delete'])
        self.assertTrue(self.cli('verify','--analysis',a['id'])['ok'])
    def test_deleted_evidence_recommendation_and_managed_history_retained(self):
        a=self.analysis(); trace=self.root/'t.prv'; cfg=self.root/'v.cfg'
        trace.write_text('trace'); cfg.write_bytes(b'cfg bytes')
        e=self.cli('capture','--title','E','--trace',trace,'--cfg',cfg)
        r=self.cli('recommendation','create','--title','R','--evidences',e['id'])
        g=self.cli('list','--type','group')[0]; h=self.cli('list','--type','hint')[0]
        for o,kind in [(r,'recommendation'),(e,'evidence'),(g,'group'),(h,'hint')]:
            self.cli('delete',o['id'],'--type',kind)
        assets={p:p.read_bytes() for p in (self.v/'objects').rglob('*') if p.is_file()}
        before=self.cli('export')
        self.cli('delete',a['id'],'--type','analysis',ok=False)
        self.assertEqual(self.cli('export'),before)
        self.assertEqual({p:p.read_bytes() for p in assets},assets)
        self.assertEqual(len(self.cli('history',e['id'])),2)
        self.assertTrue(self.cli('verify')['ok'])
    def test_recommendations_atomic_links_history_and_deletion(self):
        a=self.analysis(); e=self.cli('create','--title','E'); f=self.cli('create','--title','F')
        r=self.cli('recommendation','create','--title','Tune','--notes','why','--evidences',e['id']+','+f['id'])
        self.assertEqual(r['analysis_id'],a['id']); self.assertEqual(r['type'],'recommendation')
        self.assertEqual(r['evidence_ids'],[e['id'],f['id']])
        self.cli('delete',e['id'],ok=False)
        for links in ('',e['id']+',missing',e['id']+','+e['id']):
            self.cli('edit',r['id'],'--type','recommendation','--evidences',links,ok=False)
            self.assertEqual(self.cli('show',r['id'],'--type','recommendation'),r)
        b=self.analysis('B'); foreign=self.cli('create','--title','Other')
        self.cli('edit',r['id'],'--type','recommendation','--analysis',a['id'],'--evidences',foreign['id'],ok=False)
        self.cli('analysis','use',a['id'])
        r=self.cli('edit',r['id'],'--type','recommendation','--evidences',f['id'])
        self.assertEqual(r['evidence_ids'],[f['id']])
        self.assertEqual(len(self.cli('history',r['id'],'--type','recommendation')),2)
        self.cli('delete',e['id']); self.cli('delete',r['id'],'--type','recommendation'); self.cli('delete',f['id'])
    def test_legacy_recommendations_option_creates_linked_record(self):
        e=self.cli('create','--title','E','--recommendations','Tune')
        r=self.cli('list','--type','recommendation')[0]
        self.assertEqual(r['notes'],'Tune'); self.assertEqual(r['evidence_ids'],[e['id']])
        self.cli('edit',e['id'],'--recommendations','Tune again')
        rows=self.cli('list','--type','recommendation'); self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['notes'],'Tune again')
    def test_scoped_search_export_and_foreign_parent_rejection(self):
        a=self.analysis(); e=self.cli('create','--title','E','--hint','Same','--group','Same')
        h=self.cli('list','--type','hint')[0]; g=self.cli('list','--type','group')[0]
        self.cli('recommendation','create','--title','Unique advice','--evidences',e['id'])
        self.assertEqual(self.cli('search','Unique advice'),[e])
        b=self.analysis('B'); before=self.cli('export')
        for args in [('create','--title','bad','--hint',h['id']),('create','--title','bad','--group',g['id']),('group','create','--title','bad','--hint',h['id'])]:
            self.cli(*args,ok=False); self.assertEqual(self.cli('export'),before)
        self.assertEqual(self.cli('search','Unique advice'),[])
        self.cli('create','--title','B','--hint','Same','--group','Same')
        out=self.cli('export','--analysis',a['id'])
        self.assertEqual(out['schema_version'],2); self.assertEqual(out['analyses'],[a])
        self.assertEqual(out['evidence'],[e]); self.assertEqual(len(out['recommendations']),1)
        for rev in out['revisions']:
            self.assertTrue(rev['snapshot'].get('analysis_id')==a['id'] or rev['snapshot']['id']==a['id'])
        self.cli('hint','create','--title','Duplicate'); self.cli('hint','create','--title','Duplicate')
        self.cli('create','--title','ambiguous','--hint','Duplicate',ok=False)
    def test_analysis_listing_does_not_create_default_and_active_deletion(self):
        self.cli('init'); self.assertEqual(self.cli('list','--type','analysis'),[])
        a=self.analysis(); self.cli('delete',a['id'],'--type','analysis')
        self.assertEqual(self.cli('list','--type','analysis'),[])
        e=self.cli('create','--title','Lazy'); current=self.cli('analysis','current')
        self.assertEqual(current['title'],'Default analysis'); self.assertEqual(e['analysis_id'],current['id'])
    def test_capture_append_validates_all_legacy_destinations_after_move(self):
        self.analysis(); trace=self.root/'t.prv'; cfg=self.root/'v.cfg'
        trace.write_text('trace'); cfg.write_bytes(b'first cfg')
        args=['--title','E','--trace',trace,'--cfg',cfg]
        e=self.cli('capture',*args,'--hint','Original','--group','Original group')
        oldg=self.cli('show',e['group_id'],'--type','group')
        oldh=self.cli('show',oldg['hint_id'],'--type','hint')
        h=self.cli('hint','create','--title','Destination')
        g=self.cli('group','create','--title','Destination group','--hint',h['id'])
        self.cli('move',e['id'],'--group',g['id'])
        cfg.write_bytes(b'new bytes must not be imported on reject')
        before=self.cli('export'); db=(self.v/'vault.sqlite3').read_bytes()
        assets={p:p.read_bytes() for p in (self.v/'objects').rglob('*') if p.is_file()}
        for options in (['--hint',oldh['id']],['--group',oldg['id']],
                        ['--hint',oldh['title']],['--group',oldg['title']],
                        ['--hint',oldh['id'],'--group',g['id']],
                        ['--hint',h['id'],'--group',oldg['id']],
                        ['--hint','Never create'],['--group','Never create'],
                        ['--hint',''],['--group','']):
            with self.subTest(options=options):
                self.cli('capture',*args,'--evidence',e['id'],*options,ok=False)
                self.assertEqual(self.cli('export'),before)
                self.assertEqual((self.v/'vault.sqlite3').read_bytes(),db)
                self.assertEqual({p:p.read_bytes() for p in (self.v/'objects').rglob('*') if p.is_file()},assets)
        for options in (['--hint',h['id']],['--group',g['id']],
                        ['--hint',h['title'],'--group',g['title']],[]):
            e=self.cli('capture',*args,'--evidence',e['id'],*options)
            self.assertEqual(e['group_id'],g['id'])
        self.assertEqual(len(e['views']),5)

    def test_capture_id_only_destinations_are_strict_and_atomic(self):
        a=self.analysis(); trace=self.root/'t.prv'; cfg=self.root/'v.cfg'
        trace.write_text('trace'); cfg.write_bytes(b'cfg')
        args=['--title','E','--trace',trace,'--cfg',cfg]
        h=self.cli('hint','create','--title','H')
        g=self.cli('group','create','--title','G','--hint',h['id'])
        deletedh=self.cli('hint','create','--title','Deleted')
        deletedg=self.cli('group','create','--title','Deleted group','--hint',deletedh['id'])
        self.cli('delete',deletedg['id'],'--type','group'); self.cli('delete',deletedh['id'],'--type','hint')
        # Even titles exactly matching deleted IDs must not be accepted.
        self.cli('hint','create','--title',deletedh['id'])
        self.cli('group','create','--title',deletedg['id'],'--hint',h['id'])
        e=self.cli('capture',*args,'--hint-id',h['id'],'--group-id',g['id'])
        self.assertEqual(e['group_id'],g['id'])
        otherh=self.cli('hint','create','--title','Other')
        otherg=self.cli('group','create','--title','Other','--hint',otherh['id'])
        b=self.analysis('B'); foreign=self.cli('create','--title','Foreign')
        fh=self.cli('show',foreign['group_id'],'--type','group')['hint_id']
        cases=[['--hint-id',deletedh['id']],['--group-id',deletedg['id']],
               ['--hint-id',otherh['id'],'--group-id',g['id']],
               ['--hint-id',h['id'],'--group-id',otherg['id']],
               ['--hint','Other','--group-id',g['id']],
               ['--hint-id',h['id'],'--group',otherg['id']],
               ['--hint-id','H'],['--group-id','G'],['--hint-id',''],['--group-id',''],
               ['--hint-id',g['id']],['--group-id',h['id']],
               ['--hint-id',fh],['--group-id',foreign['group_id']],
               ['--hint-id',h['id'],'--hint',h['id']],
               ['--group-id',g['id'],'--group',g['id']],
               ['--hint-id',deletedh['id'],'--group-id',g['id']]]
        cfg.write_bytes(b'new import')
        before=self.cli('export','--analysis',a['id']); db=(self.v/'vault.sqlite3').read_bytes()
        assets={p:p.read_bytes() for p in (self.v/'objects').rglob('*') if p.is_file()}
        for append in ([],['--evidence',e['id']]):
            for options in cases:
                with self.subTest(append=append,options=options):
                    error=self.cli('capture',*args,*append,*options,'--analysis',a['id'],ok=False)
                    self.assertNotIn('Unknown or incompatible option',error['error'])
                    self.assertEqual(self.cli('export','--analysis',a['id']),before)
                    self.assertEqual((self.v/'vault.sqlite3').read_bytes(),db)
                    self.assertEqual({p:p.read_bytes() for p in (self.v/'objects').rglob('*') if p.is_file()},assets)
        for options in (['--group-id',g['id']],['--hint-id',h['id'],'--group','G'],
                        ['--hint','H','--group-id',g['id']]):
            captured=self.cli('capture',*args,*options,'--analysis',a['id'])
            self.assertEqual(captured['group_id'],g['id'])
        movedg=self.cli('group','create','--title','Moved','--hint',h['id'],'--analysis',a['id'])
        self.cli('move',e['id'],'--group',movedg['id'],'--analysis',a['id'])
        before=self.cli('export','--analysis',a['id']); db=(self.v/'vault.sqlite3').read_bytes()
        self.cli('capture',*args,'--evidence',e['id'],'--hint-id',h['id'],'--group-id',g['id'],'--analysis',a['id'],ok=False)
        self.assertEqual(self.cli('export','--analysis',a['id']),before)
        self.assertEqual((self.v/'vault.sqlite3').read_bytes(),db)
        self.assertEqual(self.cli('analysis','current')['id'],b['id'])

    def test_group_create_hint_id_never_recreates_deleted_hint(self):
        a=self.analysis(); h=self.cli('hint','create','--title','H')
        deleted=self.cli('hint','create','--title','Deleted'); self.cli('delete',deleted['id'],'--type','hint')
        self.cli('hint','create','--title',deleted['id'])
        g=self.cli('group','create','--title','G','--hint-id',h['id'])
        self.assertEqual(g['hint_id'],h['id'])
        b=self.analysis('B'); foreign=self.cli('hint','create','--title','Foreign')
        before=self.cli('export','--analysis',a['id']); db=(self.v/'vault.sqlite3').read_bytes()
        for options in (['--hint-id',deleted['id']],['--hint-id','H'],['--hint-id',''],
                        ['--hint-id',g['id']],['--hint-id',foreign['id']],
                        ['--hint-id',h['id'],'--hint',h['id']]):
            with self.subTest(options=options):
                error=self.cli('group','create','--title','Reject',*options,'--analysis',a['id'],ok=False)
                self.assertNotIn('Unknown or incompatible option',error['error'])
                self.assertEqual(self.cli('export','--analysis',a['id']),before)
                self.assertEqual((self.v/'vault.sqlite3').read_bytes(),db)
        self.assertEqual(self.cli('analysis','current')['id'],b['id'])

    def test_group_id_can_be_used_without_repeating_its_hint(self):
        h=self.cli('hint','create','--title','H')
        g=self.cli('group','create','--title','G','--hint',h['id'])
        e=self.cli('create','--title','E','--group',g['id'])
        self.assertEqual(e['group_id'],g['id']); self.assertEqual(len(self.cli('list','--type','hint')),1)
    def test_move_preserves_evidence_views_assets_recommendations_and_history(self):
        a=self.analysis(); trace=self.root/'t.prv'; cfg=self.root/'v.cfg'; art=self.root/'v.png'
        trace.write_text('trace'); cfg.write_bytes(b'cfg'); art.write_bytes(b'png')
        e=self.cli('capture','--title','E','--trace',trace,'--cfg',cfg,'--artifact',art,
                   '--notes','notes','--tags','x,y','--recommendations','Advice')
        e=self.cli('capture','--evidence',e['id'],'--title','second','--trace',trace,'--cfg',cfg)
        h=self.cli('hint','create','--title','Destination')
        g=self.cli('group','create','--title','Destination','--hint',h['id'])
        before=self.cli('export'); assets={p:p.read_bytes() for p in (self.v/'objects').rglob('*') if p.is_file()}
        moved=self.cli('move',e['id'],'--group',g['id'])
        expected=dict(e,group_id=g['id'],updated_at=moved['updated_at'])
        self.assertEqual(moved,expected)
        self.assertEqual(self.cli('show',e['id']),expected)
        after=self.cli('export')
        for kind in ('analyses','hints','groups','recommendations'):
            self.assertEqual(after[kind],before[kind])
        self.assertEqual(after['revisions'][:-1],before['revisions'])
        self.assertEqual(after['revisions'][-1]['operation'],'move')
        self.assertEqual(after['revisions'][-1]['snapshot'],moved)
        self.assertEqual({p:p.read_bytes() for p in (self.v/'objects').rglob('*') if p.is_file()},assets)
        self.assertTrue(self.cli('verify')['ok'])
    def test_move_rejects_invalid_destinations_atomically(self):
        a=self.analysis(); e=self.cli('create','--title','E')
        h=self.cli('hint','create','--title','H'); other=self.cli('hint','create','--title','Other')
        g=self.cli('group','create','--title','G','--hint',h['id'])
        b=self.analysis('B'); foreign=self.cli('create','--title','F')
        fh=self.cli('list','--type','hint')[0]
        cases=[(e['id'],[]), (e['id'],['--group','']),
               ('missing',['--group',g['id']]), (foreign['id'],['--group',g['id']]),
               (e['id'],['--group','missing']), (e['id'],['--group','G']),
               (e['id'],['--group',h['id']]), (e['id'],['--group',foreign['group_id']]),
               (e['id'],['--group',g['id'],'--hint','missing']),
               (e['id'],['--group',g['id'],'--hint','']),
               (e['id'],['--group',g['id'],'--hint',other['id']]),
               (e['id'],['--group',g['id'],'--hint',fh['id']]),
               (e['id'],['--group',g['id'],'--hint',g['id']])]
        before=(self.v/'vault.sqlite3').read_bytes()
        for id,options in cases:
            with self.subTest(id=id,options=options):
                self.cli('move',id,*options,'--analysis',a['id'],ok=False)
                self.assertEqual((self.v/'vault.sqlite3').read_bytes(),before)
        moved=self.cli('move',e['id'],'--group',g['id'],'--hint',h['id'],'--analysis',a['id'])
        self.assertEqual(moved['group_id'],g['id'])
        self.assertEqual(self.cli('analysis','current')['id'],b['id'])
    def test_move_same_group_is_noop_but_still_validates_hint(self):
        e=self.cli('create','--title','E'); g=self.cli('show',e['group_id'],'--type','group')
        before=(self.v/'vault.sqlite3').read_bytes()
        for options in ([],['--hint',g['hint_id']]):
            self.assertEqual(self.cli('move',e['id'],'--group',g['id'],*options),e)
            self.assertEqual((self.v/'vault.sqlite3').read_bytes(),before)
        self.cli('move',e['id'],'--group',g['id'],'--hint','missing',ok=False)
        self.assertEqual((self.v/'vault.sqlite3').read_bytes(),before)
    def test_move_never_creates_default_analysis(self):
        self.cli('init'); before=(self.v/'vault.sqlite3').read_bytes()
        self.cli('move','missing','--group','missing',ok=False)
        self.assertEqual((self.v/'vault.sqlite3').read_bytes(),before)
        self.assertEqual(self.cli('list','--type','analysis'),[])
    def test_move_requires_group_before_opening_vault(self):
        for options in ([],['--group',''],['--group','g','--notes','no'],['--group','g','--type','evidence']):
            self.cli('move','missing',*options,ok=False)
            self.assertFalse(self.v.exists())
    def test_move_rolls_back_when_revision_write_fails(self):
        e=self.cli('create','--title','E'); g=self.cli('group','create','--title','G')
        db=sqlite3.connect(self.v/'vault.sqlite3')
        db.execute("CREATE TRIGGER fail_move BEFORE INSERT ON revisions WHEN NEW.operation='move' BEGIN SELECT RAISE(ABORT,'injected revision failure'); END")
        db.commit(); db.close()
        before=(self.v/'vault.sqlite3').read_bytes()
        error=self.cli('move',e['id'],'--group',g['id'],ok=False)
        self.assertIn('injected revision failure',error['error'])
        self.assertEqual((self.v/'vault.sqlite3').read_bytes(),before)
        self.assertEqual(self.cli('show',e['id']),e)
    def test_move_rejects_damaged_group_parent_without_explicit_hint(self):
        a=self.analysis(); e=self.cli('create','--title','E'); g=self.cli('group','create','--title','G')
        b=self.analysis('B'); foreign=self.cli('hint','create','--title','Foreign')
        for hint in ('missing',foreign['id']):
            db=sqlite3.connect(self.v/'vault.sqlite3'); g['hint_id']=hint
            db.execute('UPDATE records SET body=? WHERE id=?',(json.dumps(g),g['id'])); db.commit(); db.close()
            before=(self.v/'vault.sqlite3').read_bytes()
            self.cli('move',e['id'],'--group',g['id'],'--analysis',a['id'],ok=False)
            self.assertEqual((self.v/'vault.sqlite3').read_bytes(),before)
    def legacy(self,broken=False):
        self.v.mkdir(); db=sqlite3.connect(self.v/'vault.sqlite3')
        db.executescript('CREATE TABLE records(id TEXT PRIMARY KEY,type TEXT NOT NULL,body TEXT NOT NULL); CREATE TABLE revisions(seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT NOT NULL,operation TEXT NOT NULL,body TEXT NOT NULL,at TEXT NOT NULL); PRAGMA user_version=1;')
        records=[('h','hint',{'id':'h','title':'H','justification':''}),('g','group',{'id':'g','title':'G','hint_id':'h'}),('e','evidence',{'id':'e','title':'E','group_id':'g','notes':'old','recommendations':'legacy advice','tags':[],'views':[]})]
        for id,kind,o in records:
            db.execute('INSERT INTO records VALUES(?,?,?)',(id,kind,json.dumps(o)))
            db.execute('INSERT INTO revisions(id,operation,body,at) VALUES(?,?,?,?)',(id,'create',json.dumps(o),'old timestamp'))
        dead=dict(records[-1][2],id='deleted',recommendations='historical advice')
        db.execute('INSERT INTO revisions(id,operation,body,at) VALUES(?,?,?,?)',('deleted','delete',json.dumps(dead),'old timestamp'))
        if broken: db.execute("UPDATE revisions SET body='{' WHERE id='deleted'")
        db.commit(); db.close(); return records
    def concurrent_behind_writer(self, *args):
        # The CLI's only startup sleep is SQLite's busy handler. Observe both
        # processes sleeping there, not merely a timing guess before unlock.
        db=sqlite3.connect(self.v/'vault.sqlite3'); db.execute('BEGIN IMMEDIATE')
        processes=[]
        try:
            processes=[subprocess.Popen([BIN,'--vault',str(self.v),*args],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for _ in range(2)]
            deadline=time.monotonic()+3
            waiting=set()
            while len(waiting)<2 and time.monotonic()<deadline:
                for i,p in enumerate(processes):
                    self.assertIsNone(p.poll(), 'CLI exited before the writer lock was released')
                    if 'nanosleep' in pathlib.Path(f'/proc/{p.pid}/wchan').read_text(): waiting.add(i)
                time.sleep(.005)
            self.assertEqual(waiting,{0,1}, 'Both CLIs must reach the SQLite writer-lock wait')
            db.rollback()
            outputs=[]
            for p in processes:
                out,err=p.communicate(timeout=8)
                self.assertEqual(p.returncode,0,err or out); outputs.append(json.loads(out))
            return outputs
        finally:
            db.rollback(); db.close()
            for p in processes:
                if p.poll() is None: p.kill()
                p.communicate()
    def test_concurrent_default_analysis_created_only_once(self):
        self.cli('init')
        outputs=self.concurrent_behind_writer('analysis','current')
        self.assertEqual(outputs[0]['id'],outputs[1]['id'])
        self.assertEqual(self.cli('list','--type','analysis'),[outputs[0]])
    def test_concurrent_legacy_open_migrates_only_once(self):
        self.legacy()
        self.concurrent_behind_writer('list','--type','analysis')
        analyses=self.cli('list','--type','analysis')
        self.assertEqual(len(analyses),1,analyses)
        a=analyses[0]; self.assertEqual(a['title'],'Imported analysis'); self.assertNotIn('analysis_id',a)
        self.assertEqual(self.cli('show','h','--type','hint')['analysis_id'],a['id'])
        history=self.cli('history',a['id'],'--type','analysis')
        self.assertEqual(len(history),1); self.assertEqual(history[0]['snapshot']['type'],'analysis')
        self.assertNotIn('analysis_id',history[0]['snapshot'])
        self.assertTrue(self.cli('verify')['ok'])
    def test_migrate_legacy_current_and_deleted_history_idempotently(self):
        old=self.legacy(); a=self.cli('analysis','current'); self.assertEqual(a['title'],'Imported analysis')
        self.assertEqual(self.cli('list','--type','analysis'),[a])
        e=self.cli('show','e'); self.assertEqual(e['recommendations'],'legacy advice')
        self.assertEqual(e['analysis_id'],a['id']); self.assertEqual(e['views'],[])
        recs=self.cli('list','--type','recommendation'); self.assertEqual(len(recs),1)
        self.assertEqual(recs[0]['title'],'Imported recommendation'); self.assertEqual(recs[0]['notes'],'legacy advice'); self.assertEqual(recs[0]['evidence_ids'],['e'])
        hist=self.cli('history','deleted'); self.assertEqual(hist[0]['snapshot']['analysis_id'],a['id']); self.assertEqual(hist[0]['at'],'old timestamp')
        before=self.cli('export'); self.assertEqual(self.cli('export'),before)
        self.assertTrue(self.cli('verify')['ok'])
        db=sqlite3.connect(self.v/'vault.sqlite3'); self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],2); db.close()
    def test_migration_failure_rolls_back_and_future_schema_unchanged(self):
        self.legacy(broken=True); path=self.v/'vault.sqlite3'; before=path.read_bytes()
        self.cli('list',ok=False); self.assertEqual(path.read_bytes(),before)
        db=sqlite3.connect(path); db.execute('PRAGMA user_version=99'); db.close(); before=path.read_bytes()
        self.cli('list',ok=False); self.assertEqual(path.read_bytes(),before)
    def test_invalid_explicit_analysis_never_imports_or_creates_default(self):
        self.cli('init'); before=self.v.joinpath('vault.sqlite3').read_bytes()
        self.cli('capture','--analysis','missing','--title','bad','--trace','missing','--cfg','missing',ok=False)
        self.assertEqual(self.v.joinpath('vault.sqlite3').read_bytes(),before)
        self.assertFalse((self.v/'objects').exists())
    def test_invalid_explicit_analysis_on_new_or_legacy_vault_does_not_write(self):
        self.cli('create','--analysis','missing','--title','bad',ok=False); self.assertFalse(self.v.exists())
        self.legacy(); before=(self.v/'vault.sqlite3').read_bytes()
        self.cli('list','--analysis','missing',ok=False); self.assertEqual((self.v/'vault.sqlite3').read_bytes(),before)
    def test_ambiguous_id_and_title_parent_rejected(self):
        h=self.cli('hint','create','--title','H'); self.cli('hint','create','--title',h['id'])
        self.cli('create','--title','bad','--hint',h['id'],ok=False)
        clean=self.cli('hint','create','--title','Clean')
        g=self.cli('group','create','--title','Group','--hint',clean['id'])
        self.cli('group','create','--title',g['id'],'--hint',clean['id'])
        self.cli('create','--title','bad','--group',g['id'],ok=False)
    def test_migration_preserves_trace_artifacts_and_all_original_revisions(self):
        trace=self.root/'trace.prv'; cfg=self.root/'view.cfg'; art=self.root/'image.png'
        trace.write_text('trace reference'); cfg.write_bytes(b'cfg bytes'); art.write_bytes(b'image bytes')
        e=self.cli('capture','--title','Old','--trace',trace,'--cfg',cfg,'--artifact',art,'--recommendations','Advice')
        self.cli('remove-view',e['views'][0]['id'])
        db=sqlite3.connect(self.v/'vault.sqlite3')
        db.execute("DELETE FROM records WHERE type IN ('analysis','recommendation')")
        db.execute("DELETE FROM revisions WHERE json_extract(body,'$.type') IN ('analysis','recommendation')")
        db.execute('DROP TABLE settings')
        originals=[]
        for seq,body in db.execute('SELECT seq,body FROM revisions').fetchall():
            o=json.loads(body); o.pop('analysis_id'); o.pop('type'); originals.append((seq,o))
            db.execute('UPDATE revisions SET body=? WHERE seq=?',(json.dumps(o),seq))
        for id,body in db.execute('SELECT id,body FROM records').fetchall():
            o=json.loads(body); o.pop('analysis_id'); o.pop('type'); db.execute('UPDATE records SET body=? WHERE id=?',(json.dumps(o),id))
        db.execute('PRAGMA user_version=1'); db.commit(); db.close()
        assets={p:p.read_bytes() for p in (self.v/'objects').rglob('*') if p.is_file()}
        a=self.cli('analysis','current'); self.assertEqual(a['title'],'Imported analysis')
        db=sqlite3.connect(self.v/'vault.sqlite3')
        for seq,o in originals:
            migrated=json.loads(db.execute('SELECT body FROM revisions WHERE seq=?',(seq,)).fetchone()[0])
            self.assertEqual(migrated.pop('analysis_id'),a['id']); migrated.pop('type'); self.assertEqual(migrated,o)
        db.close(); self.assertEqual({p:p.read_bytes() for p in assets},assets)
        self.assertTrue(self.cli('verify')['ok']); next(iter(assets)).unlink(); self.cli('verify',ok=False)
    def test_foreign_evidence_and_view_commands_leave_database_unchanged(self):
        a=self.analysis(); trace=self.root/'t.prv'; cfg=self.root/'v.cfg'; trace.write_text('t'); cfg.write_text('c')
        e=self.cli('capture','--title','E','--trace',trace,'--cfg',cfg); view=e['views'][0]['id']
        b=self.analysis('B'); before=self.cli('export','--analysis',a['id'])
        for args in [('compare',e['id']),('regenerate',e['id']),('edit',e['id'],'--notes','no'),('delete',e['id']),('edit-view',view,'--label','no'),('remove-view',view),('relink',view,'--trace',trace)]:
            self.cli(*args,ok=False); self.assertEqual(self.cli('export','--analysis',a['id']),before)
    def test_foreign_capture_targets_rejected_before_managed_directory_creation(self):
        a=self.analysis(); e=self.cli('create','--title','E'); h=self.cli('list','--type','hint')[0]
        b=self.analysis('B'); trace=self.root/'t.prv'; cfg=self.root/'v.cfg'; trace.write_text('trace'); cfg.write_text('cfg')
        for opt,id in [('evidence',e['id']),('hint',h['id']),('group',e['group_id'])]:
            self.cli('capture','--title','bad','--trace',trace,'--cfg',cfg,'--'+opt,id,ok=False)
            self.assertFalse((self.v/'objects').exists())
        self.assertEqual(self.cli('list'),[])
    def test_verify_detects_analysis_and_historical_ownership_corruption(self):
        a=self.analysis(); e=self.cli('create','--title','E')
        r=self.cli('recommendation','create','--title','R','--evidences',e['id'])
        g=self.cli('list','--type','group')[0]
        h=self.cli('list','--type','hint')[0]
        b=self.analysis('B'); foreign=self.cli('create','--title','Foreign')
        self.cli('delete',r['id'],'--type','recommendation','--analysis',a['id'])
        self.cli('delete',e['id'],'--analysis',a['id'])
        self.assertTrue(self.cli('verify')['ok'])
        cases=[('records',a['id'],{'analysis_id':b['id']}),
               ('revisions',a['id'],{'analysis_id':b['id']}),
               ('revisions',a['id'],{'type':'hint','analysis_id':b['id']}),
               ('revisions',e['id'],{'analysis_id':'missing-analysis'}),
               ('revisions',g['id'],{'hint_id':self.cli('list','--type','hint')[0]['id']}),
               ('revisions',e['id'],{'group_id':foreign['group_id']}),
               ('revisions',r['id'],{'evidence_ids':[foreign['id']]})]
        for table,id,changes in cases:
            with self.subTest(table=table,id=id,changes=changes):
                db=sqlite3.connect(self.v/'vault.sqlite3')
                rowid,body=db.execute(f'SELECT rowid,body FROM {table} WHERE id=? ORDER BY rowid LIMIT 1',(id,)).fetchone()
                o=json.loads(body); o.update(changes)
                db.execute(f'UPDATE {table} SET body=? WHERE rowid=?',(json.dumps(o),rowid)); db.commit(); db.close()
                try:
                    out=self.cli('verify',ok=False)
                    self.assertFalse(out['ok']); self.assertTrue(out['issues'])
                finally:
                    db=sqlite3.connect(self.v/'vault.sqlite3')
                    db.execute(f'UPDATE {table} SET body=? WHERE rowid=?',(body,rowid)); db.commit(); db.close()
        self.assertTrue(self.cli('verify')['ok'])
    def test_verify_reports_cross_analysis_hierarchy_and_recommendation_corruption(self):
        a=self.analysis(); e=self.cli('create','--title','E'); g=e['group_id']
        r=self.cli('recommendation','create','--title','R','--evidences',e['id'])
        b=self.analysis('B'); foreign=self.cli('create','--title','F')
        db=sqlite3.connect(self.v/'vault.sqlite3')
        e['group_id']=foreign['group_id']; r['evidence_ids']=[foreign['id']]
        for o in (e,r): db.execute('UPDATE records SET body=? WHERE id=?',(json.dumps(o),o['id']))
        db.commit(); db.close()
        out=self.cli('verify','--analysis',a['id'],ok=False); self.assertFalse(out['ok']); self.assertIn('analysis',str(out).lower())
if __name__=='__main__': unittest.main()
