"""Real CLI + explicitly authored process probes; not GUI-load tests."""
import json
import os
import pathlib
import signal
import sqlite3
import subprocess
import tempfile
import time
import unittest

BIN = os.environ.get('PEDRI_BIN', str(pathlib.Path(__file__).resolve().parents[1] / 'build/pedri'))

class OpenParaver(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='pa open ')
        self.root = pathlib.Path(self.tmp.name)
        self.v = self.root / 'vault'
        self.pids = []
        self.trace = self.root / 'trace ; $(touch INJECTED).prv'
        self.trace.write_text('trace reference')
        self.cfg = self.root / 'view ; strange.txt'
        self.cfg.write_bytes(b'#ParaverCFG\nConfigFile.Version: 3.4\nConfigFile.NumWindows: 1\n')
        self.record = self.root / 'probe.json'
        self.probe = self.make_probe('probe ; executable', "import json,os,sys\nfrom pathlib import Path\nPath(" + repr(str(self.record)) + ").write_text(json.dumps({'argv':sys.argv,'pid':os.getpid()}))\n")
        self.e = self.capture()

    def tearDown(self):
        for pid in self.pids:
            try: os.kill(pid, signal.SIGKILL)
            except ProcessLookupError: pass
        self.tmp.cleanup()

    def make_probe(self, name, body):
        p = self.root / name
        p.write_text('#!/usr/bin/python3\n' + body)
        p.chmod(0o700)
        return p

    def cli(self, *args, ok=True, env=None, **kwargs):
        p = subprocess.run([BIN, '--vault', str(self.v), *map(str,args)], capture_output=True, text=True, timeout=4, env=env, **kwargs)
        self.assertEqual(p.returncode == 0, ok, p.stderr or p.stdout)
        return json.loads(p.stdout if ok else p.stderr or p.stdout)

    def capture(self, trace=None, evidence=None):
        args = ['capture','--title','E','--trace',trace or self.trace,'--cfg',self.cfg]
        if evidence: args += ['--evidence',evidence]
        return self.cli(*args)

    def launch(self, *args, **kw):
        return self.cli('open', self.e['id'], '--paraver', self.probe, *args, **kw)

    def test_open_literal_argv_stages_cfg_and_leaves_database_unchanged(self):
        before = (self.v/'vault.sqlite3').read_bytes()
        assets = {p:p.read_bytes() for p in (self.v/'objects').rglob('*') if p.is_file()}
        out = self.launch()
        self.assertIn(out['status'], ['launched','dispatched'])
        self.assertEqual(out['evidence_id'],self.e['id'])
        self.assertEqual(out['view_ids'],[self.e['views'][0]['id']])
        self.assertEqual(out['argv'][:2],[str(self.probe),str(self.trace)])
        staged = pathlib.Path(out['argv'][2])
        self.assertEqual(staged.suffix,'.cfg')
        self.assertEqual(staged.read_bytes(),self.cfg.read_bytes())
        self.assertEqual(staged.parent,pathlib.Path(out['launch_directory']))
        self.assertEqual(staged.parent.parent,self.v/'launches')
        self.assertEqual(pathlib.Path(out['log_path']).stat().st_mode & 0o777,0o600)
        recorded = json.loads(self.record.read_text())
        self.assertEqual(recorded['argv'],out['argv'])
        self.assertEqual(recorded['pid'],out['pid'])
        self.assertEqual((self.v/'vault.sqlite3').read_bytes(),before)
        self.assertEqual({p:p.read_bytes() for p in assets},assets)
        self.assertFalse((staged.parent/'INJECTED').exists())

    def test_groups_repeated_trace_in_first_appearance_order_and_selects_one_view(self):
        b = self.root/'B trace.prv'; b.write_text('B')
        self.capture(b,self.e['id'])
        self.e = self.capture(self.trace,self.e['id'])
        out = self.launch()
        self.assertEqual(out['argv'][1],str(self.trace))
        self.assertEqual(out['argv'][4],str(b))
        self.assertEqual(len(out['argv']),6)
        self.assertEqual(out['view_ids'],[self.e['views'][i]['id'] for i in [0,2,1]])
        selected = self.launch('--view',self.e['views'][1]['id'])
        self.assertEqual(selected['view_ids'],[self.e['views'][1]['id']])
        self.assertEqual(selected['argv'][1],str(b))
        self.assertEqual(len(selected['argv']),3)

    def test_preflight_all_views_before_any_process_or_launch_files(self):
        b=self.root/'B.prv'; b.write_text('second')
        self.e=self.capture(b,self.e['id'])
        before=(self.v/'vault.sqlite3').read_bytes()
        b.write_text('changed')
        error=self.launch(ok=False)
        self.assertIn('relink',str(error).lower())
        self.assertFalse(self.record.exists())
        self.assertFalse((self.v/'launches').exists())
        self.assertEqual((self.v/'vault.sqlite3').read_bytes(),before)
        # An explicit valid view does not validate unrelated unselected views.
        self.launch('--view',self.e['views'][0]['id'])

    def test_rejects_foreign_or_missing_views_and_empty_evidence_without_launch(self):
        other=self.capture()
        for view in ['missing',other['views'][0]['id']]:
            self.launch('--view',view,ok=False)
        empty=self.cli('create','--title','Empty')
        error=self.cli('open',empty['id'],'--paraver',self.probe,ok=False)
        self.assertIn('no views',str(error).lower())
        self.assertFalse(self.record.exists())
        self.assertFalse((self.v/'launches').exists())

    def test_corrupt_cfg_is_rejected_before_launch(self):
        self.e=self.capture(evidence=self.e['id'])
        cfg=self.v/self.e['views'][1]['cfg']['path']
        cfg.write_text('corrupt')
        error=self.launch(ok=False)
        self.assertIn('checksum',str(error).lower())
        self.assertFalse(self.record.exists())
        self.assertFalse((self.v/'launches').exists())

    def test_launch_base_symlink_is_rejected(self):
        outside=self.root/'outside'; outside.mkdir()
        (self.v/'launches').symlink_to(outside,target_is_directory=True)
        self.launch(ok=False)
        self.assertFalse(self.record.exists())
        self.assertEqual(list(outside.iterdir()),[])

    def test_executable_environment_and_explicit_precedence(self):
        bad=self.make_probe('bad probe','import sys\nsys.exit(29)\n')
        env=dict(os.environ)
        env.pop('PEDRI_PARAVER', None)
        env['PA_VAULT_PARAVER']=str(self.probe)  # Intentional legacy fallback coverage.
        out=self.cli('open',self.e['id'],env=env)
        self.assertEqual(out['argv'][0],str(self.probe))
        env['PEDRI_PARAVER']=str(self.probe)
        env['PA_VAULT_PARAVER']=str(bad)
        out=self.cli('open',self.e['id'],env=env)
        self.assertEqual(out['argv'][0],str(self.probe))
        env['PEDRI_PARAVER']=str(bad)
        out=self.launch(env=env)
        self.assertEqual(out['argv'][0],str(self.probe))

    def test_relative_executable_resolves_before_chdir(self):
        out=self.cli('open',self.e['id'],'--paraver','./'+self.probe.name,cwd=self.root)
        self.assertEqual(out['argv'][0],str(self.probe))

    def test_detached_keepalive_redirects_stdio_and_closes_unrelated_fds(self):
        details=self.root/'details.json'; finished=self.root/'finished'
        self.probe=self.make_probe('keepalive',
            "import os,sys,json,time\nfrom pathlib import Path\n"
            "fds={}\nfor name in os.listdir('/proc/self/fd'):\n try: fds[name]=os.readlink('/proc/self/fd/'+name)\n except FileNotFoundError: pass\n"
            + "Path("+repr(str(details))+").write_text(json.dumps({'fds':fds,'sid':os.getsid(0),'pgid':os.getpgrp(),'stdin':sys.stdin.read()}))\n"
            "print('stdout marker',flush=True)\nprint('stderr marker',file=sys.stderr,flush=True)\ntime.sleep(.8)\n"
            + "Path("+repr(str(finished))+").write_text('still running')\ntime.sleep(10)\n")
        extra=os.open(self.root/'unrelated-secret',os.O_CREAT|os.O_WRONLY,0o600)
        try:
            started=time.monotonic()
            out=self.launch(pass_fds=(extra,),start_new_session=True)
            self.pids.append(out['pid'])
            self.assertLess(time.monotonic()-started,.75)
        finally: os.close(extra)
        self.assertEqual(out['status'],'launched')
        info=json.loads(details.read_text())
        self.assertEqual(info['stdin'],'')
        self.assertEqual(info['fds']['0'],'/dev/null')
        self.assertEqual(info['fds']['1'],out['log_path'])
        self.assertEqual(info['fds']['2'],out['log_path'])
        self.assertFalse(any('unrelated-secret' in value for value in info['fds'].values()))
        self.assertNotEqual(info['sid'],os.getsid(0))
        log=pathlib.Path(out['log_path']).read_text()
        self.assertIn('stdout marker',log); self.assertIn('stderr marker',log)
        deadline=time.monotonic()+2
        while not finished.exists() and time.monotonic()<deadline: time.sleep(.01)
        self.assertEqual(finished.read_text(),'still running')
        os.kill(out['pid'],0)

    def test_exec_failure_and_early_nonzero_have_exact_persistent_log(self):
        for executable in [self.root/'missing executable',self.make_probe('fails',"import sys\nprint('display unavailable',file=sys.stderr)\nsys.exit(23)\n")]:
            error=self.cli('open',self.e['id'],'--paraver',executable,ok=False)['error']
            self.assertIn('launch failed',error.lower())
            log=pathlib.Path(error.split('; log: ',1)[1])
            self.assertTrue(log.is_file())
            if executable.exists():
                self.assertIn('23',error); self.assertIn('display unavailable',log.read_text())
            else: self.assertIn('No such file',error)

    def test_scope_unknown_options_missing_trace_and_managed_path_validation(self):
        aid=self.e['analysis_id']
        other=self.cli('analysis','create','--title','Other')
        before=(self.v/'vault.sqlite3').read_bytes()
        self.launch(ok=False)
        self.launch('--analysis','missing',ok=False)
        self.launch('--nonsense','x',ok=False)
        self.assertFalse((self.v/'launches').exists())
        out=self.launch('--analysis',aid)
        self.assertEqual((self.v/'vault.sqlite3').read_bytes(),before)
        self.assertEqual(self.cli('analysis','current')['id'],other['id'])
        self.record.unlink()
        self.trace.unlink()
        self.assertIn('relink',str(self.launch('--analysis',aid,ok=False)).lower())
        self.trace.write_text('trace reference')
        self.cli('relink',self.e['views'][0]['id'],'--trace',self.trace,'--analysis',aid)
        cfg=self.v/self.e['views'][0]['cfg']['path']
        cfg.unlink(); cfg.symlink_to(self.cfg)
        self.assertIn('unsafe',str(self.launch('--analysis',aid,ok=False)).lower())
        self.assertFalse(self.record.exists())

    def test_same_size_trace_mtime_change_is_rejected(self):
        st=self.trace.stat()
        os.utime(self.trace,ns=(st.st_atime_ns,st.st_mtime_ns+1000000))
        self.assertIn('relink',str(self.launch(ok=False)).lower())
        self.assertFalse(self.record.exists())
        self.assertFalse((self.v/'launches').exists())

    def test_managed_cfg_nonregular_or_traversal_is_rejected(self):
        cfg=self.v/self.e['views'][0]['cfg']['path']
        content=cfg.read_bytes(); cfg.unlink(); cfg.mkdir()
        self.launch(ok=False)
        cfg.rmdir(); cfg.write_bytes(content)
        db=sqlite3.connect(self.v/'vault.sqlite3')
        evidence=json.loads(db.execute('SELECT body FROM records WHERE id=?',(self.e['id'],)).fetchone()[0])
        evidence['views'][0]['cfg']['path']='objects/../../'+self.cfg.name
        db.execute('UPDATE records SET body=? WHERE id=?',(json.dumps(evidence),self.e['id']))
        db.commit(); db.close()
        self.assertIn('unsafe',str(self.launch(ok=False)).lower())
        self.assertFalse(self.record.exists())
        self.assertFalse((self.v/'launches').exists())

    def test_detached_process_survives_original_cli_group_deadline(self):
        details=self.root/'group.json'
        self.probe=self.make_probe('group probe',
            'import os,time,json\nfrom pathlib import Path\n'
            + 'Path('+repr(str(details))+').write_text(json.dumps({"pid":os.getpid(),"pgid":os.getpgrp()}))\ntime.sleep(10)\n')
        process=subprocess.Popen([BIN,'--vault',str(self.v),'open',self.e['id'],'--paraver',str(self.probe)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
        try:
            stdout,stderr=process.communicate(timeout=2)
            self.assertEqual(process.returncode,0,stderr)
            out=json.loads(stdout); self.pids.append(out['pid'])
            self.assertNotEqual(json.loads(details.read_text())['pgid'],process.pid)
            try: os.killpg(process.pid,signal.SIGTERM)
            except ProcessLookupError: pass
            os.kill(out['pid'],0)
        finally:
            if process.poll() is None: process.kill(); process.communicate()

if __name__ == '__main__': unittest.main()
