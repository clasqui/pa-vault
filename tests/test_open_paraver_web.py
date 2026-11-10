"""Open routing/DOM contracts. Fake CLI acknowledgements are not GUI proof."""
import json
import select
import shutil
import subprocess
import unittest
from urllib.parse import urlencode

import test_web
from test_ui_layout import HARNESS, ROOT


class OpenParaverWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_web.WebTests.setUpClass.__func__(cls)
        # A process-routing probe, deliberately not a Paraver GUI substitute.
        (cls.base / 'cli').write_text('''#!/usr/bin/env python3
import json, sys
from pathlib import Path
root=Path(sys.argv[2]); args=sys.argv[3:]
(root/'last-argv.json').write_text(json.dumps(args))
if args[0]!='open': sys.exit(2)
if args[1]=='missing':
 print(json.dumps({'error':'Evidence not owned by analysis'})); sys.exit(1)
print(json.dumps({'status':'dispatched','evidence_id':args[1],'view_ids':[args[args.index('--view')+1]] if '--view' in args else ['v1','v2'],'pid':123,'argv':['paraver','saved.cfg'],'log_path':'objects/launch <literal>.log','launch_directory':'objects/launch'}))
''')

    tearDownClass = classmethod(test_web.WebTests.tearDownClass.__func__)
    req = test_web.WebTests.req

    def headers(self):
        token = json.loads(self.req('/api/session')[1])['token']
        return {'Origin': f'http://127.0.0.1:{self.port}', 'X-CSRF-Token': token,
                'Content-Type': 'application/x-www-form-urlencoded'}

    def post(self, fields, headers=None):
        return self.req('/api/open-paraver', 'POST', urlencode(fields), headers or self.headers())

    def test_routes_saved_evidence_and_optional_view_with_scope(self):
        for fields, expected in [
            ({'id':'e1','analysis':'a1'}, ['open','e1','--analysis','a1']),
            ({'id':'e1','view':'v2','analysis':'a2'}, ['open','e1','--view','v2','--analysis','a2'])]:
            status, body, _ = self.post(fields)
            self.assertEqual(status, 200, body)
            self.assertEqual(json.loads((self.vault/'last-argv.json').read_text()), expected)
            self.assertEqual(json.loads(body)['status'], 'dispatched')

    def test_server_controlled_launcher_is_one_literal_argument(self):
        executable = str(self.base / 'Paraver install ; literal' / 'wxparaver')
        proc = subprocess.Popen([str(self.binary),'--vault',str(self.vault),'--cli',str(self.base/'cli'),
                                 '--port','0','--paraver',executable],
                                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,cwd=ROOT)
        original_port = self.port
        try:
            ready, _, _ = select.select([proc.stdout],[],[],8)
            self.assertTrue(ready,'server did not announce its port')
            url = proc.stdout.readline().strip()
            self.assertTrue(url.startswith('http://127.0.0.1:'),url or proc.stderr.read())
            self.port = int(url.rsplit(':',1)[1].rstrip('/'))
            status, body, _ = self.post({'id':'e1','view':'v2','analysis':'a1'})
            self.assertEqual(status,200,body)
            self.assertEqual(json.loads((self.vault/'last-argv.json').read_text()),
                             ['open','e1','--view','v2','--analysis','a1','--paraver',executable])
        finally:
            self.port = original_port
            proc.terminate(); proc.communicate(timeout=5)

    def test_security_allowlist_ids_and_backend_errors(self):
        valid = self.headers()
        for headers in [{}, {**valid,'X-CSRF-Token':'wrong'},
                        {**valid,'Origin':'https://evil.example'},
                        {k:v for k,v in valid.items() if k!='Origin'},
                        {**valid,'Sec-Fetch-Site':'cross-site'}]:
            self.assertEqual(self.req('/api/open-paraver','POST','id=e1',headers)[0],403)
        self.assertEqual(self.req('/api/open-paraver?id=e1')[0],405)
        for key in ['paraver','executable','path','argv','command','--paraver']:
            self.assertEqual(self.post({'id':'e1',key:'/bin/sh ; touch pwn'})[0],400,key)
        for key in ['id','view','analysis']:
            for value in ['', '--vault', '../escape', '/tmp/x', 'a b', 'a;sh', 'a\\n', 'a\\\\b', '<tag>', 'x'*201]:
                self.assertEqual(self.post({'id':'e1',key:value})[0],400,(key,value))
        self.assertEqual(self.req('/api/open-paraver','POST','id=e1&id=e2',valid)[0],400)
        self.assertEqual(self.req('/api/open-paraver?view=v1','POST','id=e1',valid)[0],400)
        status, body, _ = self.post({'id':'missing','analysis':'a2'})
        self.assertEqual(status,422,body)
        self.assertEqual(json.loads(body),{'error':'Evidence not owned by analysis'})


class OpenParaverDOMTests(unittest.TestCase):
    def run_js(self, checks):
        if not shutil.which('node'):
            self.skipTest('Node needed for production DOM execution')
        script = (ROOT/'web/index.html').read_text().split('<script nonce="__TOKEN__">')[1].split('</script>')[0]
        script = script.split("$('#searchForm').onsubmit")[0]
        result = subprocess.run(['node'],input=HARNESS+script+checks,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_late_launch_ack_or_error_cannot_overwrite_new_inspector_or_scope(self):
        self.run_js(r'''
(async()=>{
for(const mode of ['selected','openVersion','scope','analysis','same-evidence-rerender']){
 for(const ok of [true,false]){
  analysis={id:'a1'};const original={id:'e1',views:[{id:'v1',cfg:{path:'v.cfg'},trace:{path:'t.prv'}}]};renderEvidence(original);
  const button=walk(nodes['#main']).find(n=>n.textContent==='Open in Paraver');
  let finish;global.fetch=()=>new Promise(resolve=>finish=resolve);const pending=button.onclick();
  if(mode==='selected')renderEvidence({id:'e2',title:'Different evidence',views:[]});
  if(mode==='openVersion')openVersion++;
  if(mode==='scope'){resetScope();analysis={id:'a2'}}
  if(mode==='analysis')analysis={id:'a2'};
  if(mode==='same-evidence-rerender')renderEvidence(original);
  const current=selected,main=nodes['#main'].textContent;notice('New inspector status');
  finish({ok,json:async()=>ok?{status:'launched',log_path:'old.log'}:{error:'old error'}});await pending;
  assert.equal(nodes['#globalStatus'].textContent,'New inspector status',mode+' stale '+ok+' status');
  assert.equal(selected,current);assert.equal(nodes['#main'].textContent,main);
 }
}
})().catch(err=>{console.error(err);process.exitCode=1});
''')

    def test_zero_views_and_missing_trace_or_cfg_disable_launch(self):
        self.run_js(r'''
let requests=0;global.fetch=()=>{requests++;throw Error('disabled action sent request')};
for(const e of [{id:'notes'}, {id:'empty',views:[]}]){
 renderEvidence(e);const open=walk(nodes['#main']).find(n=>n.textContent==='Open in Paraver');
 assert.equal(open.disabled,true,'notes-only evidence must not launch');open.onclick();
}
renderEvidence({id:'e1',views:[{id:'cfg',cfg:{path:'objects/v.cfg'}},{id:'trace',trace:{path:'t.prv'}},{id:'valid',cfg:{path:'objects/v.cfg'},trace:{path:'t.prv'}}]});
const buttons=walk(nodes['#main']).filter(n=>n.textContent==='Open this view in Paraver');
assert.equal(buttons.length,3);assert.deepEqual(buttons.map(b=>b.disabled),[true,true,false]);buttons[0].onclick();buttons[1].onclick();assert.equal(requests,0);
''')

    def test_per_view_request_scope_and_error_restore_dirty_editor(self):
        self.run_js(r'''
(async()=>{
analysis={id:'a2'};renderEvidence({id:'e2',views:[{id:'v2',kind:'timeline',trace:{path:'t.prv'},cfg:{path:'objects/v.cfg'}}]});
const all=walk(nodes['#main']), view=all.find(n=>n.textContent==='Open this view in Paraver'), whole=all.find(n=>n.textContent==='Open in Paraver');
assert.ok(view,'per-view launch missing');const label=document.querySelector('#view-0-label');label.value='unsaved';all.find(n=>n.className==='view-editor').oninput();
let posted,finish;global.fetch=(path,options)=>{posted={path,options};return new Promise(resolve=>finish=resolve)};
const pending=view.onclick();assert.equal(view.disabled,true);assert.equal(whole.disabled,true);await whole.onclick();
assert.deepEqual([...new URLSearchParams(posted.options.body)],[['id','e2'],['view','v2'],['analysis','a2']]);
finish({ok:false,json:async()=>({error:'CFG hash mismatch <literal>'})});await pending;
assert.equal(view.disabled,false);assert.equal(whole.disabled,false);assert.equal(dirty,true);assert.equal(label.value,'unsaved');
assert.equal(nodes['#globalStatus'].textContent,'CFG hash mismatch <literal>');
})().catch(err=>{console.error(err);process.exitCode=1});
''')

    def test_whole_evidence_launch_preserves_dirty_forms_and_prevents_double_click(self):
        self.run_js(r'''
(async()=>{
analysis={id:'a1',title:'Analysis'};session='token';
const e={id:'e1',title:'Saved evidence',notes:'Saved notes',views:[{id:'v1',kind:'timeline',trace:{path:'trace.prv'},cfg:{path:'objects/view.cfg'},artifacts:[]}]};
renderEvidence(e);
const all=walk(nodes['#main']), open=all.find(n=>n.tagName==='button'&&n.textContent==='Open in Paraver');
assert.ok(open,'whole-evidence toolbar button missing');assert.equal(open.disabled,false);
const editor=document.querySelector('#editor'), notes=document.querySelector('#notes'), label=document.querySelector('#view-0-label');
notes.value='Unsaved <notes>';editor.oninput();label.value='Unsaved label';all.find(n=>n.className==='view-editor').oninput();
let posted=[],finish;global.fetch=(path,options)=>{posted.push({path,options});return new Promise(resolve=>finish=resolve)};
const pending=open.onclick();assert.equal(open.disabled,true);await open.onclick();assert.equal(posted.length,1);
assert.equal(posted[0].path,'/api/open-paraver');assert.equal(posted[0].options.method,'POST');
assert.equal(posted[0].options.headers['X-CSRF-Token'],'token');
assert.deepEqual([...new URLSearchParams(posted[0].options.body)],[['id','e1'],['analysis','a1']]);
finish({ok:true,json:async()=>({status:'dispatched',log_path:'objects/<literal>.log'})});await pending;
assert.equal(open.disabled,false);assert.equal(selected,e);assert.equal(dirty,true);
assert.equal(document.querySelector('#editor'),editor);assert.equal(notes.value,'Unsaved <notes>');assert.equal(label.value,'Unsaved label');
assert.match(nodes['#main'].textContent,/saved CFG/i);assert.match(nodes['#main'].textContent,/unsaved/i);assert.match(nodes['#main'].textContent,/server.*host/i);
assert.match(nodes['#globalStatus'].textContent,/Launch requested/);assert.match(nodes['#globalStatus'].textContent,/objects\/<literal>\.log/);
assert.match(nodes['#globalStatus'].textContent,/not.*confirm/i);
})().catch(err=>{console.error(err);process.exitCode=1});
''')


if __name__ == '__main__':
    unittest.main()
