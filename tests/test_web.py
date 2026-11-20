"""Local HTTP integration tests; compile with only C++17/POSIX and vendored JSON."""
import http.client
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import tempfile
import unittest
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
CORE = Path(os.environ.get('PA_VAULT_BIN', ROOT/'build/pa-vault'))

class WebTests(unittest.TestCase):
    def test_fresh_browser_initializes_default_before_listing_analyses(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('Node is required for browser bootstrap execution')
        html = (ROOT / 'web/index.html').read_text()
        bootstrap = html[html.rfind('(async()=>'):].split('</script>')[0]
        harness = r'''
let session, analyses, analysis, current = null;
const location = {hash:''};
function setRoute() {}
async function api(path) {
  if (path === '/api/session') return {token:'test'};
  if (path === '/api/analyses') return current ? [current] : [];
  if (path === '/api/analysis-current') return current ||= {id:'default-analysis'};
  throw Error('Unexpected bootstrap call: '+path);
}
function analysisOptions() {
  if (!analyses.some(a => a.id === analysis.id))
    throw Error('Active analysis is missing from fresh selector');
}
async function loadAnalysis() {}
function notice(message) { console.error(message); process.exitCode=1; }
function $() { return {}; }
'''
        result = subprocess.run([node, '-e', harness + bootstrap], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='pa-web-', dir=os.environ.get('TMPDIR'))
        cls.base = Path(cls.temp.name)
        cls.binary = cls.base / 'pa-vault-web'
        source = ROOT / 'src/web.cpp'
        assert source.exists(), 'Local HTTP server has not been implemented'
        subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror', str(source), '-o', str(cls.binary), '-pthread'], check=True)
        cls.vault = cls.base / 'vault'
        (cls.vault / 'objects').mkdir(parents=True)
        (cls.vault / 'objects/view.cfg').write_text('configuration')
        (cls.vault / 'private.txt').write_text('private')
        (cls.base / 'outside.txt').write_text('outside')
        (cls.vault / 'objects/escape.cfg').symlink_to(cls.base / 'outside.txt')
        os.mkfifo(cls.vault / 'objects/pipe.dat')
        cli = cls.base / 'cli'
        cli.write_text('''#!/usr/bin/env python3
import json, sys
from pathlib import Path
a=sys.argv[3:]; root=Path(sys.argv[2]); state=root/'state.json'
e=json.loads(state.read_text()) if state.exists() else {'id':'e1','title':'Evidence one','notes':'','recommendations':'','tags':[],'views':[{'id':'v1','kind':'timeline','cfg':{'path':'objects/view.cfg'},'artifacts':[{'path':'objects/escape.cfg'},{'path':'objects/pipe.dat'}]}]}
(root/'last-argv.json').write_text(json.dumps(a))
if a[0]=='analysis': out={'id':a[2] if a[1]=='use' else 'a1','title':'Analysis','code_name':'solver','programming_model':'MPI','execution_environment':'cluster','notes':''}
elif a[0]=='list' and '--type' in a and a[a.index('--type')+1]=='analysis': out=[{'id':'a1','title':'Analysis'}]
elif a[0]=='recommendation': out={'id':'r1','analysis_id':'a1','title':'Recommendation','evidence_ids':['e1']}
elif a[0]=='delete': out={'deleted':a[1]}
elif a[0]=='list': out=[] if '--type' in a else [e]
elif a[0]=='search':
 (root/'search-argv.json').write_text(json.dumps(a)); out=[e] if a[1] in e['title'] else []
elif a[0]=='compare':
 v=e['views'][0]; out={'evidence_id':e['id'],'comparable':True,'issues':[],'rows':[{'view_id':v['id'],'label':v.get('label','trace.prv'),'trace':'trace.prv','value':123.125,'unit':v.get('unit','bytes'),'metric':v.get('metric','transfer'),'status':'parsed','diagnostic':''}]}
elif a[0]=='show':
 if a[1]!='e1': print(json.dumps({'error':'Not found'}),file=sys.stderr); sys.exit(1)
 out=e
elif a[0]=='edit':
 for k,v in zip(a[2::2],a[3::2]): e[k[2:]]=v.split(',') if k=='--tags' and v else ([] if k=='--tags' else v)
 state.write_text(json.dumps(e)); out=e
elif a[0]=='edit-view':
 for k,v in zip(a[2::2],a[3::2]): e['views'][0][k[2:]]=v
 state.write_text(json.dumps(e)); out=e
elif a[0]=='regenerate': out=e
else: sys.exit(2)
print(json.dumps(out))
''')
        cli.chmod(0o700)
        cls.proc = subprocess.Popen([str(cls.binary),'--vault',str(cls.vault),'--cli',str(cli),'--port','0'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=ROOT)
        ready,_,_=select.select([cls.proc.stdout],[],[],8)
        assert ready, 'server did not announce its port'
        cls.url=cls.proc.stdout.readline().strip()
        cls.port=int(cls.url.rsplit(':',1)[1].rstrip('/'))

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls,'proc'):
            cls.proc.terminate(); cls.proc.communicate(timeout=5)
        cls.temp.cleanup()

    def req(self,path,method='GET',body=None,headers=None):
        c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=5)
        c.request(method,path,body=body,headers=headers or {})
        r=c.getresponse(); result=(r.status,r.read(),dict(r.getheaders())); c.close(); return result

    def test_analysis_and_recommendation_routes_and_scope(self):
        token=json.loads(self.req('/api/session')[1])['token']
        headers={'Origin':f'http://127.0.0.1:{self.port}','X-CSRF-Token':token,'Content-Type':'application/x-www-form-urlencoded'}
        def post(route, fields):
            status,body,_=self.req('/api/'+route,'POST',urlencode(fields),headers)
            self.assertEqual(status,200,body)
            return json.loads((self.vault/'last-argv.json').read_text())
        self.assertEqual(self.req('/api/analyses')[0],200)
        self.assertEqual(self.req('/api/analysis-current')[0],200)
        fields={'title':'Study','code-name':'solver','programming-model':'MPI','execution-environment':'cluster','notes':'notes'}
        args=post('analysis-create',fields)
        self.assertEqual(args[:2],['analysis','create'])
        for key,value in fields.items(): self.assertEqual(args[args.index('--'+key)+1],value)
        self.assertEqual(post('analysis-use',{'id':'a1'}),['analysis','use','a1'])
        args=post('analysis-edit',{'id':'a1',**fields});self.assertEqual(args[:4],['edit','a1','--type','analysis'])
        for route in ['/api/list?type=hint&analysis=a1','/api/list?type=group&analysis=a1','/api/search?q=Evidence&analysis=a1','/api/show?id=e1&analysis=a1','/api/compare?id=e1&analysis=a1','/api/recommendations?analysis=a1']:
            self.assertEqual(self.req(route)[0],200,route)
            args=json.loads((self.vault/'last-argv.json').read_text());self.assertEqual(args[-2:],['--analysis','a1'])
        args=post('recommendation-create',{'analysis':'a1','title':'Improve','notes':'why','evidences':'e1,e2'})
        self.assertEqual(args[:2],['recommendation','create'])
        self.assertEqual(args[args.index('--evidences')+1],'e1,e2')
        args=post('recommendation-edit',{'id':'r1','analysis':'a1','title':'Revised','notes':'','evidences':''})
        self.assertEqual(args[:4],['edit','r1','--type','recommendation'])
        self.assertEqual(post('recommendation-delete',{'id':'r1','analysis':'a1'}),['delete','r1','--type','recommendation','--analysis','a1'])
        for route,fields in [('analysis-create',{'title':'x','cores':'4'}),('analysis-use',{'id':'--vault'}),('analysis-edit',{'id':'a1','compiler-flags':'x'}),('recommendation-create',{'title':'x','analysis':'--vault'}),('recommendation-edit',{'id':'r1','evidences':'e1,--vault'}),('recommendation-delete',{'id':'r1','title':'x'})]:
            self.assertEqual(self.req('/api/'+route,'POST',urlencode(fields),headers)[0],400,(route,fields))
        for route in ['analysis-create','analysis-use','analysis-edit','recommendation-create','recommendation-edit','recommendation-delete']:
            self.assertEqual(self.req('/api/'+route,'POST','id=a1')[0],403)
        for route in ['/api/analyses?command=x','/api/analysis-current?id=x','/api/list?bad=x','/api/show?id=e1&bad=x','/api/recommendations?analysis=--vault']:
            self.assertEqual(self.req(route)[0],400,route)

    def test_move_security_and_allowlist(self):
        token=json.loads(self.req('/api/session')[1])['token']
        valid={'Origin':f'http://127.0.0.1:{self.port}','X-CSRF-Token':token,'Content-Type':'application/x-www-form-urlencoded'}
        body='id=e1&group=g1&analysis=a1'
        self.assertEqual(self.req('/api/move?'+body)[0],405)
        for headers in [{}, {**valid,'X-CSRF-Token':'wrong'}, {**valid,'Origin':'http://evil.example'},
                        {k:v for k,v in valid.items() if k!='Origin'}, {**valid,'Sec-Fetch-Site':'cross-site'}]:
            self.assertEqual(self.req('/api/move','POST',body,headers)[0],403)
        for fields in [{'id':'e1'}, {'group':'g1'}, {'id':'e1','group':'g1','title':'never create'},
                       *({'id':'e1','group':'g1',key:value} for key in ['id','group','hint','analysis']
                         for value in ['', '--vault', '../x', 'x\n', 'x'*201])]:
            self.assertEqual(self.req('/api/move','POST',urlencode(fields),valid)[0],400,fields)
        self.assertEqual(self.req('/api/move','POST',body+'&group=g2',valid)[0],400)
        self.assertEqual(self.req('/api/move?analysis=a2','POST',body,valid)[0],400)
        self.assertEqual(self.req('/api/move','POST',body,{**valid,'Content-Type':'application/json'})[0],400)

    @unittest.skipUnless(CORE.exists(), 'build core CLI to run real integration')
    def test_real_core_move_explicit_destinations_and_scope(self):
        with tempfile.TemporaryDirectory(prefix='pa-web-move-',dir=os.environ.get('TMPDIR')) as tmp:
            root=Path(tmp);vault=root/'vault'
            def command(*args):
                p=subprocess.run([str(CORE),'--vault',str(vault),*map(str,args)],capture_output=True,text=True)
                self.assertEqual(p.returncode,0,p.stderr);return json.loads(p.stdout)
            first=command('analysis','create','--title','First')
            trace=root/'trace.prv';trace.write_text('fixture');cfg=root/'view.cfg';cfg.write_text('fixture')
            def capture(a,h,g):
                return command('capture','--analysis',a['id'],'--title','Finding','--hint',h,'--group',g,'--trace',trace,'--cfg',cfg)
            original=capture(first,'Source','Old');dest=capture(first,'Destination','New')
            second=command('analysis','create','--title','Second');foreign=capture(second,'Destination','New')
            p=subprocess.Popen([str(self.binary),'--vault',str(vault),'--cli',str(CORE),'--port','0'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,cwd=ROOT)
            old=self.port
            try:
                ready,_,_=select.select([p.stdout],[],[],8);self.assertTrue(ready)
                self.port=int(p.stdout.readline().strip().rsplit(':',1)[1].rstrip('/'))
                token=json.loads(self.req('/api/session')[1])['token']
                headers={'Origin':f'http://127.0.0.1:{self.port}','X-CSRF-Token':token,'Content-Type':'application/x-www-form-urlencoded'}
                groups=command('list','--type','group','--analysis',first['id'])
                hint=next(g['hint_id'] for g in groups if g['id']==dest['group_id'])
                fields={'id':original['id'],'group':dest['group_id'],'hint':hint,'analysis':first['id']}
                status,body,_=self.req('/api/move','POST',urlencode(fields),headers)
                self.assertEqual(status,200,body)
                moved=json.loads(body);self.assertEqual(moved['group_id'],dest['group_id']);self.assertEqual(moved['views'],original['views'])
                self.assertEqual(command('show',original['id'],'--analysis',first['id']),moved)
                for changes in [{'analysis':second['id']},{'group':foreign['group_id']},{'group':'New'}, {'hint':foreign.get('hint_id','missing')}, {'hint':'Destination'}]:
                    before=command('history',original['id'],'--analysis',first['id'])
                    status,body,_=self.req('/api/move','POST',urlencode({**fields,**changes}),headers)
                    self.assertEqual(status,422,body)
                    self.assertEqual(command('show',original['id'],'--analysis',first['id']),moved)
                    self.assertEqual(command('history',original['id'],'--analysis',first['id']),before)
                fields.pop('hint');fields['group']=original['group_id']
                status,body,_=self.req('/api/move','POST',urlencode(fields),headers)
                self.assertEqual(status,200,body);self.assertEqual(json.loads(body)['group_id'],original['group_id'])
                self.assertEqual(command('list','--type','group','--analysis',first['id']),groups)
                self.assertEqual(command('analysis','current')['id'],second['id'])
            finally:
                self.port=old;p.terminate();p.communicate(timeout=5)

    @unittest.skipUnless(shutil.which('node'), 'Node needed for production DOM execution')
    def test_move_dom_destination_dirty_confirmation_and_refresh(self):
        from test_ui_layout import HARNESS
        script=(ROOT/'web/index.html').read_text().split('<script nonce="__TOKEN__">')[1].split('</script>')[0].split("$('#searchForm').onsubmit")[0]
        checks=r'''
(async()=>{
analysis={id:'a1',title:'Study'};
hints=[{id:'h1',title:'Source'},{id:'h2',title:'Destination'},{id:'empty',title:'Empty'},{id:'foreign',analysis_id:'a2',title:'Foreign'}];
groups=[{id:'g1',hint_id:'h1',title:'Old'},{id:'g2',hint_id:'h2',title:'New'},{id:'foreign-g',hint_id:'h2',analysis_id:'a2',title:'Foreign'}];
const original={id:'e1',analysis_id:'a1',group_id:'g1',title:'Finding',views:[]};evidence=allEvidence=[original];renderEvidence(original);
const panel=walk(nodes['#main']).find(n=>n.className==='move-evidence');assert.ok(panel,'Move evidence action missing');
const hint=walk(panel).find(n=>n.id==='move-hint'),group=walk(panel).find(n=>n.id==='move-group');
const submit=walk(panel).find(n=>n.tagName==='button'&&n.type==='submit'),form=walk(panel).find(n=>n.tagName==='form');
assert.equal(hint.value,'h1');assert.equal(group.value,'g1');assert.ok(submit.disabled,'same destination is a no-op');
assert.ok(!walk(hint).some(n=>n.value==='foreign'));
hint.value='empty';hint.onchange();assert.ok(submit.disabled);assert.ok(panel.textContent.includes('No groups in this hint'));assert.equal(walk(group).filter(n=>n.tagName==='option'&&n.value).length,0);
hint.value='h2';hint.onchange();assert.deepEqual(walk(group).filter(n=>n.tagName==='option'&&n.value).map(n=>n.value),['g2']);
group.value='g2';group.onchange();assert.equal(submit.disabled,false);
const title=document.querySelector('#title');title.value='Unsaved title';walk(nodes['#main']).find(n=>n.id==='editor').oninput();
let calls=[],finish;global.fetch=(path,options)=>{calls.push({path,options});return new Promise(resolve=>finish=resolve)};
let confirmations=0;global.confirm=message=>{confirmations++;assert.ok(message.includes('Discard unsaved'));return false};
await form.onsubmit({preventDefault(){}});assert.equal(calls.length,0);assert.equal(title.value,'Unsaved title');assert.equal(dirty,true);
global.confirm=()=>true;const pending=form.onsubmit({preventDefault(){}});assert.equal(submit.disabled,true);await form.onsubmit({preventDefault(){}});assert.equal(calls.length,1,'duplicate move sent');
assert.equal(calls[0].path,'/api/move');assert.deepEqual(Object.fromEntries(new URLSearchParams(calls[0].options.body)),{id:'e1',group:'g2',hint:'h2',analysis:'a1'});
finish({ok:false,json:async()=>({error:'Destination disappeared'})});await pending;assert.equal(dirty,true);assert.equal(title.value,'Unsaved title');assert.equal(submit.disabled,false);assert.ok(nodes['#globalStatus'].textContent.includes('Destination disappeared'));
const moved={...original,group_id:'g2'};global.fetch=async(path,options)=>{
 calls.push({path,options});return {ok:true,json:async()=>path==='/api/move'?moved:path.includes('type=hint')?hints:path.includes('type=group')?groups:[moved]};
};await form.onsubmit({preventDefault(){}});assert.equal(selected.group_id,'g2');assert.equal(dirty,false);
assert.ok(walk(nodes['#main']).find(n=>n.className==='crumb').textContent.includes('Destination / New'));
assert.equal(allEvidence[0].group_id,'g2');assert.equal(evidence[0].group_id,'g2');
showLibrary();assert.ok(nodes['#main'].textContent.includes('Destination'));assert.ok(nodes['#main'].textContent.includes('New'));
// A response from the old inspector must not replace a newer scope/selection.
renderEvidence(moved);const stalePanel=walk(nodes['#main']).find(n=>n.className==='move-evidence');
const staleHint=walk(stalePanel).find(n=>n.id==='move-hint'),staleGroup=walk(stalePanel).find(n=>n.id==='move-group');
staleHint.value='h1';staleHint.onchange();staleGroup.value='g1';staleGroup.onchange();
let resolveMove;global.fetch=()=>new Promise(resolve=>resolveMove=resolve);
const stalePending=walk(stalePanel).find(n=>n.tagName==='form').onsubmit({preventDefault(){}});
scopeVersion++;selected=null;nodes['#main'].replaceChildren(make('p','New scope'));
resolveMove({ok:true,json:async()=>original});await stalePending;
assert.equal(selected,null);assert.equal(nodes['#main'].textContent,'New scope');assert.equal(busy,false);
})().catch(err=>{console.error(err);process.exitCode=1});
'''
        result=subprocess.run(['node'],input=HARNESS+script+checks,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_existing_routes_forward_explicit_scope(self):
        token=json.loads(self.req('/api/session')[1])['token']
        headers={'Origin':f'http://127.0.0.1:{self.port}','X-CSRF-Token':token,'Content-Type':'application/x-www-form-urlencoded'}
        for route,fields in [('edit',{'id':'e1','notes':'scoped'}),('edit-view',{'id':'v1','label':'scoped'}),('regenerate',{'id':'e1'})]:
            status,body,_=self.req('/api/'+route,'POST',urlencode({**fields,'analysis':'a1'}),headers)
            self.assertEqual(status,200,body)
            self.assertEqual(json.loads((self.vault/'last-argv.json').read_text())[-2:],['--analysis','a1'])
            self.assertEqual(self.req('/api/'+route,'POST',urlencode({**fields,'analysis':'--vault'}),headers)[0],400)
        self.assertEqual(self.req('/api/asset?'+urlencode({'id':'e1','path':'objects/view.cfg','analysis':'a1'}))[0],200)
        self.assertEqual(json.loads((self.vault/'last-argv.json').read_text()),['show','e1','--analysis','a1'])
        for route in ['edit','edit-view']:
            self.assertEqual(self.req('/api/'+route,'POST','id=e1&analysis=a1',headers)[0],400)
        self.assertEqual(self.req('/api/recommendation-create?analysis=a1','POST','title=x',headers)[0],400)

    def test_list_and_index(self):
        status,body,headers=self.req('/')
        self.assertEqual(status,200)
        self.assertIn(b'PA Vault',body)
        self.assertIn('Content-Security-Policy',headers)
        status,body,_=self.req('/api/list')
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body)[0]['id'],'e1')

    def test_session_search_edit_regenerate_and_hierarchy(self):
        status,body,_=self.req('/api/session')
        token=json.loads(body)['token']
        self.assertEqual(len(token),64)
        valid={'Origin':f'http://127.0.0.1:{self.port}','X-CSRF-Token':token,'Content-Type':'application/x-www-form-urlencoded'}
        self.assertEqual(self.req('/api/edit','POST','id=e1&notes=blocked',{**valid,'X-CSRF-Token':'wrong'})[0],403)
        self.assertEqual(self.req('/api/edit','POST','id=e1&notes=blocked',{**valid,'Origin':'https://evil.example'})[0],403)
        self.assertEqual(self.req('/api/edit','POST','id=e1&notes=blocked',{'X-CSRF-Token':token,'Content-Type':'application/x-www-form-urlencoded'})[0],403)
        self.assertEqual(self.req('/api/list?type=hint')[0],200)
        self.assertEqual(self.req('/api/list?type=group')[0],200)
        self.assertEqual(self.req('/api/search?q=Evidence')[0],200)
        text='literal ; $(touch /should-not-exist) & <script> Unicode α'
        headers={'Origin':f'http://127.0.0.1:{self.port}','X-CSRF-Token':token,'Content-Type':'application/x-www-form-urlencoded'}
        status,body,_=self.req('/api/edit','POST',urlencode({'id':'e1','notes':text,'recommendations':'Try fewer ranks','title':'Evidence one','tags':'mpi,scaling'}),headers)
        self.assertEqual(status,200,body)
        self.assertEqual(json.loads(body)['notes'],text)
        status,body,_=self.req('/api/show?id=e1')
        self.assertEqual(json.loads(body)['tags'],['mpi','scaling'])
        self.assertEqual(self.req('/api/regenerate','POST','id=e1',headers)[0],200)
        self.assertEqual(self.req('/api/regenerate','POST','id=e1&paramedir=/bin/sh',headers)[0],400)
        self.assertEqual(self.req('/api/show?id=missing')[0],422)

    def test_rejects_cross_site_and_unsafe_routes(self):
        self.assertEqual(self.req('/api/list',headers={'Host':'evil.example'})[0],403)
        self.assertEqual(self.req('/api/list',headers={'Origin':'https://evil.example'})[0],403)
        self.assertEqual(self.req('/api/list',headers={'Sec-Fetch-Site':'cross-site'})[0],403)
        self.assertEqual(self.req('/api/edit','POST','id=e1')[0],403)
        self.assertEqual(self.req('/api/execute?command=delete')[0],404)
        self.assertEqual(self.req('/api/show?id=--vault')[0],400)
        self.assertEqual(self.req('/api/show?id=e1&id=e2')[0],400)
        self.assertEqual(self.req('/api/show?id=%00')[0],400)
        self.assertEqual(self.req('/api/show?id=%ZZ')[0],400)

    def test_managed_assets_only(self):
        status,body,headers=self.req('/api/asset?id=e1&path=objects%2Fview.cfg')
        self.assertEqual(status,200,body)
        self.assertEqual(body,b'configuration')
        self.assertIn('text/plain',headers['Content-Type'])
        for path in ['private.txt','objects/escape.cfg','../outside.txt','/etc/passwd','objects/../private.txt','vault.sqlite3']:
            self.assertEqual(self.req('/api/asset?'+urlencode({'id':'e1','path':path}))[0],403,path)

    def test_rejects_non_regular_managed_file(self):
        self.assertEqual(self.req('/api/asset?id=e1&path=objects%2Fpipe.dat')[0],403)

    def test_numerical_route_allowlists(self):
        token=json.loads(self.req('/api/session')[1])['token']
        valid={'Origin':f'http://127.0.0.1:{self.port}','X-CSRF-Token':token,'Content-Type':'application/x-www-form-urlencoded'}
        self.assertEqual(self.req('/api/compare?id=e1&command=delete')[0],400)
        self.assertEqual(self.req('/api/compare?id=--vault')[0],400)
        self.assertEqual(self.req('/api/edit-view','POST','id=v1&label=x',valid)[0],200)
        for fields in ['id=v1','id=v1&trace=/etc/passwd','id=v1&result=scalar','id=--vault&label=x','id=v1&label=x&label=y']:
            self.assertEqual(self.req('/api/edit-view','POST',fields,valid)[0],400,fields)
        self.assertEqual(self.req('/api/edit-view','POST','id=v1&unit=bytes')[0],403)
        for query in ['q=&min-value=nan','q=&min-value=inf','q=&max-value=1junk','q=&min-value=3&max-value=2','q=&unit=bytes&command=delete','q=x&min-value=']:
            self.assertEqual(self.req('/api/search?'+query)[0],400,query)

    @unittest.skipUnless(shutil.which('node'), 'Node is optional for the DOM rendering regression test')
    def test_numerical_ui_renders_safe_labeled_results(self):
        script=(ROOT/'web/index.html').read_text().split('<script nonce="__TOKEN__">')[1].split('</script>')[0]
        script=script.split("$('#searchForm').onsubmit")[0]
        harness=r'''
const assert=require('node:assert/strict');
class Element {
 constructor(tag){this.tagName=tag;this.children=[];this.value='';this.attributes={};this.classList={toggle(){}};}
 set textContent(value){this.text=String(value);this.children=[];}
 get textContent(){return (this.text||'')+this.children.map(c=>c.textContent).join(' ');}
 set innerHTML(value){throw Error('Unsafe HTML assignment');}
 append(...nodes){this.children.push(...nodes);}
 replaceChildren(...nodes){this.text='';this.children=nodes;}
 setAttribute(k,v){this.attributes[k]=v;}
}
const nodes={};global.document={createElement:t=>new Element(t),createElementNS:(ns,t)=>new Element(t),querySelector:s=>{function find(n){if('#'+n.id===s)return n;for(const c of n.children){const match=find(c);if(match)return match}}for(const n of Object.values(nodes)){const match=find(n);if(match)return match}return nodes[s]||(nodes[s]=new Element('div'))}};
global.window={addEventListener(){}};
'''
        checks=r'''
const e={id:'e1',title:'Authored fixture',views:[{id:'v1',kind:'histogram',presentation:'table',label:'<script>label</script>',trace:{path:'trace.prv'},cfg:{path:'objects/view.cfg'},artifacts:[],unit:'bytes',metric:'transfer',numerical:{status:'parsed',tables:[{columns:['Host → device'],rows:[{label:'GPU <0>',values:[123.125]}],statistic:'Sum',plane:'plane 0',unit:'bytes',source_artifact:'objects/data.csv'}],scalar:{value:123.125,unit:'bytes',source_artifact:'objects/data.csv'}}},{id:'v2',artifacts:[]}]};
renderEvidence(e);
renderComparison(e,{comparable:false,issues:['Incompatible units','Incompatible metrics'],rows:[{view_id:'v1',label:'<script>label</script>',value:123.125,unit:'bytes',metric:'transfer',trace:'trace.prv',status:'parsed'},{view_id:'v2',label:'Old capture',value:null,status:'missing',diagnostic:'No scalar available'}]});
const text=nodes['#main'].textContent;
for(const s of ['123.125','GPU <0>','Host → device','Sum','plane 0','bytes','transfer','Incompatible units','Incompatible metrics','No scalar available','Configuration','No structured numerical data'])assert.ok(text.includes(s),s+' missing: '+text);
function walk(n){return [n,...n.children.flatMap(walk)]}
const all=walk(nodes['#main']);assert.ok(all.some(n=>n.tagName==='th'&&n.textContent==='GPU <0>'&&n.attributes.scope==='row'));
assert.ok(all.some(n=>n.tagName==='a'&&n.href.includes('objects%2Fdata.csv')));
assert.ok(all.some(n=>n.tagName==='input'&&n.value==='<script>label</script>'));
assert.ok(all.filter(n=>n.tagName==='table').length>=2);
const exact='9007199254740993';const card=new Element('article');
renderNumerical(e,{presentation:'table',numerical:{status:'parsed',scalar:{value:9007199254740992,value_text:exact},tables:[{columns:['Large'],rows:[{label:'Bytes',values:[9007199254740992],value_texts:[exact]}]}]}},card);
assert.ok(card.textContent.includes(exact));assert.ok(!card.textContent.includes('9007199254740992'));
renderComparison(e,{comparable:true,rows:[{view_id:'v1',value:9007199254740992,value_text:exact}]});
assert.ok(document.querySelector('#comparison').textContent.includes(exact));
const distribution={id:'vh',presentation:'histogram',unit:'ms',metric:'CPU time',numerical:{status:'parsed',tables:[{columns:['[10, 20)','[0, 10)','[20, 1000) <unsafe>'],rows:[{label:'Thread <0>',values:[3,7,0],value_texts:['3.000','7','0']},{label:'Thread 1',values:[1,null,-2]}],statistic:'Time',plane:'Selected plane',unit:'seconds'}]}};
const hist=new Element('article');renderNumerical(e,distribution,hist);
assert.equal(walk(hist).filter(n=>n.tagName==='table').length,0,'histogram must not render a table');
assert.equal(walk(hist).filter(n=>n.tagName==='svg').length,1,'SVG histogram missing');
for(const s of ['Interval-bin distribution','ordered bins','CPU time','ms','Selected plane','Time'])assert.ok(hist.textContent.includes(s),s);
let bars=walk(hist).filter(n=>n.tagName==='rect');assert.equal(bars.length,3);
assert.ok(bars[0].textContent.includes('[10, 20)'));assert.ok(bars[1].textContent.includes('[0, 10)'));
assert.ok(bars[0].textContent.includes('3.000'));assert.ok(bars[0].textContent.includes('Thread <0>'));
assert.equal(bars[0].attributes.width,bars[2].attributes.width,'equal visual bins, not invented numeric edges');
assert.ok(walk(hist).some(n=>n.tagName==='text'&&n.textContent.startsWith('[20, 1000) <unsafe>')),'full bin label');
const rowSelect=walk(hist).find(n=>n.tagName==='select');assert.ok(rowSelect,'object selector missing');rowSelect.value='1';rowSelect.onchange();
bars=walk(hist).filter(n=>n.tagName==='rect');assert.equal(bars.length,2,'null cells must not become zero');assert.ok(bars[1].textContent.includes('-2'));
assert.ok(!hist.textContent.includes('NaN'));assert.ok(!hist.textContent.includes('Infinity'));
const manyBins={...distribution,numerical:{status:'parsed',tables:[{columns:Array.from({length:300},(_,i)=>'['+i+', '+(i+1)+')'),rows:[{label:'Thread 0',values:Array.from({length:300},(_,i)=>i)}]}]}};
const overview=new Element('article');renderNumerical(e,manyBins,overview);
const overviewSVG=walk(overview).find(n=>n.tagName==='svg');
assert.ok(Number(overviewSVG.attributes.width)<=1100,'histogram overview must not require scrolling through tens of thousands of pixels');
assert.equal(walk(overview).filter(n=>n.tagName==='rect').length,300,'all bins must remain plotted');
const legacy=new Element('article');renderNumerical(e,{numerical:distribution.numerical},legacy);
assert.ok(legacy.textContent.includes('Interpretation unset'));assert.equal(walk(legacy).filter(n=>['table','svg'].includes(n.tagName)).length,0);
const categorical=new Element('article');renderNumerical(e,{presentation:'table',numerical:distribution.numerical},categorical);
assert.ok(categorical.textContent.includes('Categorical table'));assert.equal(walk(categorical).filter(n=>n.tagName==='table').length,1);
const scalar=new Element('article');renderNumerical(e,{result_mode:'scalar',numerical:{status:'parsed',scalar:{value:5},tables:distribution.numerical.tables}},scalar);
assert.ok(scalar.textContent.includes('5'));assert.ok(!scalar.textContent.includes('Interpretation unset'));assert.equal(walk(scalar).filter(n=>n.tagName==='table').length,0);
renderEvidence({id:'only-histogram',views:[distribution]});
refreshComparison(selected);
assert.equal(document.querySelector('#comparison').hidden,true,'pure histogram evidence must not show an irrelevant scalar table');
assert.equal(walk(document.querySelector('#comparison')).filter(n=>n.tagName==='table').length,0);
renderEvidence({id:'e1',views:[distribution,{id:'legacy',numerical:distribution.numerical}]});
const presentation=document.querySelector('#view-0-presentation');assert.equal(presentation.tagName,'select');assert.equal(presentation.value,'histogram');
assert.equal(document.querySelector('#view-1-presentation').value,'');
let posted;global.fetch=async(path,options)=>{posted={path,options};return {ok:false,json:async()=>({error:'expected fixture stop'})}};
presentation.value='table';const viewEditor=walk(nodes['#main']).find(n=>n.className==='view-editor');viewEditor.onsubmit({preventDefault(){}});
assert.equal(posted.path,'/api/edit-view');assert.equal(new URLSearchParams(posted.options.body).get('presentation'),'table');

'''
        result=subprocess.run(['node'],input=harness+script+checks,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

    @unittest.skipUnless(shutil.which('node'), 'Node is optional for browser logic tests')
    def test_analysis_ui_scoping_editors_links_and_stale_requests(self):
        script=(ROOT/'web/index.html').read_text().split('<script nonce="__TOKEN__">')[1].split('</script>')[0].split("$('#searchForm').onsubmit")[0]
        harness=r'''
const assert=require('node:assert/strict');
class Element {
 constructor(tag){this.tagName=tag;this.children=[];this.value='';this.attributes={};this.classList={toggle(){}};}
 set textContent(v){this.text=String(v);this.children=[];}
 get textContent(){return (this.text||'')+this.children.map(c=>c.textContent).join(' ');}
 set innerHTML(v){throw Error('Unsafe HTML');}
 append(...nodes){this.children.push(...nodes);}
 replaceChildren(...nodes){this.text='';this.children=nodes;}
 setAttribute(k,v){this.attributes[k]=v;}
}
const nodes={};global.document={createElement:t=>new Element(t),querySelector:s=>nodes[s]||(nodes[s]=new Element('div'))};global.window={addEventListener(){}};
function walk(n){return [n,...n.children.flatMap(walk)]}
'''
        checks=r'''
(async()=>{
analysis={id:'a1',title:'Study <one>',code_name:'solver',programming_model:'MPI',execution_environment:'cluster',notes:'Study notes'};
analyses=[analysis,{id:'a2',title:'Other'}];
allEvidence=[{id:'e1',analysis_id:'a1',title:'Local one'},{id:'e2',analysis_id:'a1',title:'Local two'},{id:'foreign',analysis_id:'a2',title:'Foreign'}];
recommendations=[{id:'r1',title:'Improve <literal>',notes:'Reason',evidence_ids:['e1','e2']}];
renderOverview();for(const value of ['solver','MPI','cluster','Study notes','Improve <literal>'])assert.ok(nodes['#main'].textContent.includes(value),value);
renderEvidence({id:'e1',title:'Local one',recommendations:'Old advice',views:[]});
assert.ok(nodes['#main'].textContent.includes('Linked recommendations'));assert.ok(nodes['#main'].textContent.includes('Improve <literal>'));assert.ok(nodes['#main'].textContent.includes('Old advice'));
assert.ok(!walk(nodes['#main']).some(n=>n.id==='recommendations'),'legacy field must not be editable');
recommendationEditor(recommendations[0]);
let boxes=walk(nodes['#main']).filter(n=>n.type==='checkbox');assert.deepEqual(boxes.map(n=>n.value),['e1','e2']);assert.ok(boxes.every(n=>n.checked));
let posted;global.fetch=async(path,options)=>{posted={path,options};return {ok:false,json:async()=>({error:'fixture stop'})}};
boxes[0].checked=false;walk(nodes['#main']).find(n=>n.tagName==='form').onsubmit({preventDefault(){}});
assert.equal(posted.path,'/api/recommendation-edit');let fields=new URLSearchParams(posted.options.body);assert.equal(fields.get('analysis'),'a1');assert.equal(fields.get('evidences'),'e2');
await new Promise(resolve=>setImmediate(resolve));
analysisEditor(analysis);let inputs=walk(nodes['#main']).filter(n=>n.name);assert.deepEqual(inputs.map(n=>n.name),['title','code-name','programming-model','execution-environment','notes']);
const form=walk(nodes['#main']).find(n=>n.tagName==='form');form.oninput();assert.equal(dirty,true);
global.confirm=()=>false;await switchAnalysis('a2');assert.equal(analysis.id,'a1');assert.equal(dirty,true);
dirty=false;let resolveOld;global.fetch=(path,options)=>new Promise(resolve=>{resolveOld=resolve;assert.equal(new URL('http://local'+path).searchParams.get('analysis'),'a1');assert.ok(options.signal)});
const pending=openEvidence('e1').catch(e=>e);const previous=scopeController.signal;resetScope();analysis={id:'a2',title:'Other'};
assert.ok(previous.aborted);assert.equal(selected,null);assert.equal(nodes['#query'].value,'');assert.equal(nodes['#groupFilter'].value,'');
resolveOld({ok:true,json:async()=>({id:'e1',title:'Stale evidence'})});const result=await pending;assert.equal(result.name,'AbortError');assert.equal(selected,null);assert.ok(!nodes['#main'].textContent.includes('Stale evidence'));
let calls=[];global.fetch=async(path,options)=>{calls.push({path,options});return {ok:true,json:async()=>path.startsWith('/api/analysis-use')?{id:'a1',title:'Study'}:[]}};
await switchAnalysis('a1');assert.equal(analysis.id,'a1');assert.equal(calls[0].path,'/api/analysis-use');assert.equal(new URLSearchParams(calls[0].options.body).get('id'),'a1');
for(const call of calls.slice(1))assert.equal(new URL('http://local'+call.path).searchParams.get('analysis'),'a1');
assert.ok(calls.some(c=>c.path.includes('/api/recommendations?analysis=a1')));
evidence=[{id:'e1',title:'Old row'}];renderList();let resolveRow;global.fetch=()=>new Promise(resolve=>{resolveRow=resolve});walk(nodes['#items']).find(n=>n.className==='row').onclick();resetScope();notice('Current analysis ready');resolveRow({ok:true,json:async()=>({id:'e1'})});await new Promise(resolve=>setImmediate(resolve));assert.equal(nodes['#globalStatus'].textContent,'Current analysis ready','stale request must not overwrite current status');
})().catch(e=>{console.error(e);process.exitCode=1});
'''
        result=subprocess.run(['node'],input=harness+script+checks,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_presentation_edit_allowlist_and_roundtrip(self):
        token=json.loads(self.req('/api/session')[1])['token']
        headers={'Origin':f'http://127.0.0.1:{self.port}','X-CSRF-Token':token,'Content-Type':'application/x-www-form-urlencoded'}
        for presentation in ['table','histogram']:
            status,body,_=self.req('/api/edit-view','POST',urlencode({'id':'v1','presentation':presentation}),headers)
            self.assertEqual(status,200,body)
            self.assertEqual(json.loads(self.req('/api/show?id=e1')[1])['views'][0]['presentation'],presentation)
        for invalid in ['', 'auto', 'scalar', 'TABLE', '--vault', 'histogram; echo bad']:
            self.assertEqual(self.req('/api/edit-view','POST',urlencode({'id':'v1','presentation':invalid}),headers)[0],400,invalid)
        self.assertEqual(self.req('/api/edit-view','POST','id=v1&presentation=table')[0],403)
        self.assertEqual(self.req('/api/edit-view','POST','id=v1&presentation=table&presentation=histogram',headers)[0],400)

    def test_numerical_schema_and_filter_data_flow(self):
        token=json.loads(self.req('/api/session')[1])['token']
        headers={'Origin':f'http://127.0.0.1:{self.port}','X-CSRF-Token':token,'Content-Type':'application/x-www-form-urlencoded'}
        label='<script>literal ; $(no shell)</script>'
        status,body,_=self.req('/api/edit-view','POST',urlencode({'id':'v1','label':label,'unit':'bytes','metric':'transfer'}),headers)
        self.assertEqual(status,200,body)
        self.assertEqual(json.loads(self.req('/api/show?id=e1')[1])['views'][0]['label'],label)
        status,body,_=self.req('/api/compare?id=e1');self.assertEqual(status,200,body)
        self.assertEqual(json.loads(body)['rows'][0]['label'],label)
        self.assertEqual(json.loads(body)['rows'][0]['value'],123.125)
        query={'q':'','min-value':'-1.5','max-value':'1e6','unit':'bytes'}
        self.assertEqual(self.req('/api/search?'+urlencode(query))[0],200)
        self.assertEqual(json.loads((self.vault/'search-argv.json').read_text()),['search','','--min-value','-1.5','--max-value','1e6','--unit','bytes'])
        self.assertEqual(self.req('/api/edit-view','POST','id=v1&label=&unit=&metric=',headers)[0],200)
        self.assertEqual(json.loads(self.req('/api/show?id=e1')[1])['views'][0]['unit'],'')

    def test_rejects_option_injection_search(self):
        self.assertEqual(self.req('/api/search?q=--vault')[0],400)

    def test_timeout_requests_graceful_cli_cleanup(self):
        with tempfile.TemporaryDirectory(prefix='pa-web-cancel-',dir=os.environ.get('TMPDIR')) as tmp:
            root=Path(tmp); vault=root/'vault'; vault.mkdir()
            cleanup=root/'cleanup'; cli=root/'cli'
            cli.write_text('#!/usr/bin/env python3\nimport signal,time,sys\nfrom pathlib import Path\n'
                           'def stop(*args):\n Path('+repr(str(cleanup))+').write_text("cleaned")\n sys.exit(0)\n'
                           'signal.signal(signal.SIGTERM,stop)\ntime.sleep(30)\n')
            cli.chmod(0o700)
            process=subprocess.Popen([str(self.binary),'--vault',str(vault),'--cli',str(cli),
                                      '--port','0','--cli-timeout','1'],stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE,text=True,cwd=ROOT)
            old=self.port
            try:
                ready,_,_=select.select([process.stdout],[],[],8)
                self.assertTrue(ready,'server did not start')
                line=process.stdout.readline().strip()
                self.assertTrue(line, 'server must support a bounded CLI timeout')
                self.port=int(line.rsplit(':',1)[1].rstrip('/'))
                status,body,_=self.req('/api/list')
                self.assertEqual(status,504,body)
                self.assertTrue(cleanup.exists(),'timeout must give CLI a chance to clean its children and staging')
            finally:
                self.port=old;process.terminate();process.communicate(timeout=5)

    @unittest.skipUnless(CORE.exists(), 'build core CLI to run real integration')
    def test_web_deadline_cancels_renderer_and_rolls_back_real_core(self):
        with tempfile.TemporaryDirectory(prefix='pa-web-core-cancel-',dir=os.environ.get('TMPDIR')) as tmp:
            root=Path(tmp); vault=root/'vault'; renderer_pid=root/'renderer.pid'
            def command(*args):
                p=subprocess.run([str(CORE),'--vault',str(vault),*map(str,args)],capture_output=True,text=True)
                self.assertEqual(p.returncode,0,p.stderr)
                return json.loads(p.stdout)
            trace=root/'trace.prv'; trace.write_text('trace fixture')
            cfg=root/'view.cfg'; cfg.write_text('cfg fixture')
            evidence=command('capture','--title','Cancel me','--trace',trace,'--cfg',cfg)
            history=command('history',evidence['id']); objects=set((vault/'objects').rglob('*'))
            tool=root/'renderer'
            tool.write_text('#!/usr/bin/env python3\nimport os,sys,time\nfrom pathlib import Path\n'
                            'if sys.argv[1:]==["--version"]: print("fixture renderer");sys.exit(0)\n'
                            'Path('+repr(str(renderer_pid))+').write_text(str(os.getpid()))\ntime.sleep(30)\n')
            tool.chmod(0o700)
            process=subprocess.Popen([str(self.binary),'--vault',str(vault),'--cli',str(CORE),'--port','0','--cli-timeout','1'],
                                     stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,cwd=ROOT,
                                     env={**os.environ,'PARAMEDIR':str(tool)})
            old=self.port
            try:
                ready,_,_=select.select([process.stdout],[],[],8);self.assertTrue(ready)
                self.port=int(process.stdout.readline().strip().rsplit(':',1)[1].rstrip('/'))
                token=json.loads(self.req('/api/session')[1])['token']
                headers={'Origin':f'http://127.0.0.1:{self.port}','X-CSRF-Token':token,'Content-Type':'application/x-www-form-urlencoded'}
                self.assertEqual(self.req('/api/regenerate','POST',urlencode({'id':evidence['id']}),headers)[0],504)
                self.assertTrue(renderer_pid.exists(),'test must reach the renderer before cancellation')
                pid=int(renderer_pid.read_text())
                self.assertFalse(Path(f'/proc/{pid}').exists(),'renderer must be terminated and reaped')
                self.assertEqual(command('show',evidence['id']),evidence)
                self.assertEqual(command('history',evidence['id']),history)
                self.assertEqual(set((vault/'objects').rglob('*')),objects)
                self.assertEqual(list((vault/'staging').iterdir()),[])
            finally:
                self.port=old;process.terminate();process.communicate(timeout=5)
                if renderer_pid.exists():
                    try: os.kill(int(renderer_pid.read_text()),9)
                    except ProcessLookupError: pass

    @unittest.skipUnless(CORE.exists(), 'build core CLI to run real integration')
    def test_real_core_two_analysis_scope_and_many_to_many_recommendations(self):
        with tempfile.TemporaryDirectory(prefix='pa-web-analyses-',dir=os.environ.get('TMPDIR')) as tmp:
            root=Path(tmp);vault=root/'vault'
            def command(*args):
                p=subprocess.run([str(CORE),'--vault',str(vault),*map(str,args)],capture_output=True,text=True)
                self.assertEqual(p.returncode,0,p.stderr);return json.loads(p.stdout)
            first=command('analysis','create','--title','First','--code-name','solver','--programming-model','MPI','--execution-environment','cluster','--notes','study')
            trace=root/'trace.prv';trace.write_text('Authored fixture');cfg=root/'view.cfg';cfg.write_text('Authored configuration')
            def capture(analysis,title):
                return command('capture','--analysis',analysis['id'],'--title',title,'--hint','Same hint','--group','Same group','--trace',trace,'--cfg',cfg)
            e1=capture(first,'Shared finding');e2=capture(first,'Second finding')
            second=command('analysis','create','--title','Second')
            e3=capture(second,'Shared finding')
            process=subprocess.Popen([str(self.binary),'--vault',str(vault),'--cli',str(CORE),'--port','0'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,cwd=ROOT)
            old=self.port
            try:
                ready,_,_=select.select([process.stdout],[],[],8);self.assertTrue(ready)
                self.port=int(process.stdout.readline().strip().rsplit(':',1)[1].rstrip('/'))
                token=json.loads(self.req('/api/session')[1])['token']
                headers={'Origin':f'http://127.0.0.1:{self.port}','X-CSRF-Token':token,'Content-Type':'application/x-www-form-urlencoded'}
                def get(route,fields):
                    status,body,_=self.req('/api/'+route+'?'+urlencode(fields));self.assertEqual(status,200,body);return json.loads(body)
                def post(route,fields,expected=200):
                    status,body,_=self.req('/api/'+route,'POST',urlencode(fields),headers);self.assertEqual(status,expected,body);return json.loads(body)
                self.assertEqual({e['id'] for e in get('list',{'analysis':first['id']})},{e1['id'],e2['id']})
                self.assertEqual([e['id'] for e in get('search',{'analysis':second['id'],'q':'Shared'})],[e3['id']])
                for kind in ['hint','group']:
                    a=get('list',{'type':kind,'analysis':first['id']});b=get('list',{'type':kind,'analysis':second['id']})
                    self.assertEqual(len(a),1);self.assertEqual(len(b),1);self.assertNotEqual(a[0]['id'],b[0]['id'])
                post('analysis-use',{'id':first['id']});self.assertEqual(json.loads(self.req('/api/analysis-current')[1])['id'],first['id'])
                self.assertEqual(len(json.loads(self.req('/api/list')[1])),2)
                post('analysis-edit',{'id':first['id'],'title':'Revised first','code-name':'new solver','programming-model':'MPI+OpenMP','execution-environment':'GPU cluster','notes':'revised'})
                self.assertEqual(json.loads(self.req('/api/analysis-current')[1])['code_name'],'new solver')
                rec=post('recommendation-create',{'analysis':first['id'],'title':'Improve communication','notes':'finding','evidences':e1['id']+','+e2['id']})
                self.assertEqual(set(rec['evidence_ids']),{e1['id'],e2['id']})
                rec2=post('recommendation-create',{'analysis':first['id'],'title':'Another action','evidences':e1['id']})
                self.assertEqual(len(get('recommendations',{'analysis':first['id']})),2)
                self.assertEqual(get('recommendations',{'analysis':second['id']}),[])
                post('recommendation-create',{'analysis':first['id'],'title':'Wrong link','evidences':e3['id']},422)
                post('recommendation-edit',{'id':rec['id'],'analysis':first['id'],'evidences':e3['id']},422)
                post('recommendation-edit',{'id':rec['id'],'analysis':second['id'],'title':'Wrong scope'},422)
                status,_,_=self.req('/api/show?'+urlencode({'id':e3['id'],'analysis':first['id']}));self.assertEqual(status,422)
                edited=post('recommendation-edit',{'id':rec['id'],'analysis':first['id'],'title':'Revised action','notes':'updated','evidences':e2['id']})
                self.assertEqual(edited['evidence_ids'],[e2['id']])
                post('recommendation-delete',{'id':rec['id'],'analysis':second['id']},422)
                post('recommendation-delete',{'id':rec['id'],'analysis':first['id']})
                self.assertEqual([r['id'] for r in get('recommendations',{'analysis':first['id']})],[rec2['id']])
                self.assertEqual(len(get('list',{'analysis':first['id']})),2)
            finally:
                self.port=old;process.terminate();process.communicate(timeout=5)

    @unittest.skipUnless(CORE.exists(), 'build core CLI to run real integration')
    def test_real_core_presentation_roundtrip(self):
        with tempfile.TemporaryDirectory(prefix='pa-web-presentation-',dir=os.environ.get('TMPDIR')) as tmp:
            root=Path(tmp);vault=root/'vault'
            trace=root/'trace.prv';trace.write_text('Authored trace fixture')
            cfg=root/'view.cfg';cfg.write_text('Authored configuration fixture')
            data=root/'data.csv';data.write_text('# unit: ms\nObject,"[10, 20)","[0, 10)"\nThread 0,3,7\nThread 1,2,4\n')
            args=[str(CORE),'--vault',str(vault),'capture','--title','Presentation fixture','--trace',str(trace),'--cfg',str(cfg),'--data',str(data),'--result','table','--presentation','histogram','--kind','histogram']
            result=subprocess.run(args,capture_output=True,text=True)
            if result.returncode and ('Unknown option' in result.stderr or 'Unknown flag' in result.stderr):
                self.skipTest('core binary predates explicit presentation support')
            self.assertEqual(result.returncode,0,result.stderr)
            e=json.loads(result.stdout);view=e['views'][0]
            self.assertEqual(view['presentation'],'histogram')
            self.assertEqual(view['numerical']['status'],'parsed')
            self.assertEqual(view['numerical']['tables'][0]['columns'],['[10, 20)','[0, 10)'])
            process=subprocess.Popen([str(self.binary),'--vault',str(vault),'--cli',str(CORE),'--port','0'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,cwd=ROOT)
            old=self.port
            try:
                ready,_,_=select.select([process.stdout],[],[],8);self.assertTrue(ready)
                self.port=int(process.stdout.readline().strip().rsplit(':',1)[1].rstrip('/'))
                token=json.loads(self.req('/api/session')[1])['token']
                headers={'Origin':f'http://127.0.0.1:{self.port}','X-CSRF-Token':token,'Content-Type':'application/x-www-form-urlencoded'}
                status,body,_=self.req('/api/edit-view','POST',urlencode({'id':view['id'],'presentation':'table'}),headers)
                self.assertEqual(status,200,body)
                updated=json.loads(self.req('/api/show?'+urlencode({'id':e['id']}))[1])['views'][0]
                self.assertEqual(updated['presentation'],'table')
                self.assertEqual(updated['numerical'],view['numerical'])
                self.assertEqual(updated['result_mode'],'table')
            finally:
                self.port=old;process.terminate();process.communicate(timeout=5)

    @unittest.skipUnless(CORE.exists(), 'build core CLI to run real integration')
    def test_real_core_numerical_compare_edit_and_filter(self):
        with tempfile.TemporaryDirectory(prefix='pa-web-numeric-',dir=os.environ.get('TMPDIR')) as tmp:
            root=Path(tmp);vault=root/'vault'
            trace=root/'trace.prv';trace.write_text('Authored fixture, not a measurement')
            cfg=root/'view.cfg';cfg.write_text('Authored configuration fixture')
            data=root/'data.csv';data.write_text('# unit: bytes\n# statistic: Sum\n# plane: GPU\nObject,Device-to-host\nGPU 0,9007199254740993\n')
            def command(*args):
                p=subprocess.run([str(CORE),'--vault',str(vault),*map(str,args)],capture_output=True,text=True)
                self.assertEqual(p.returncode,0,p.stderr);return json.loads(p.stdout)
            result=subprocess.run([str(CORE),'--vault',str(vault),'capture','--title','Authored numerical fixture','--trace',str(trace),'--cfg',str(cfg),'--data',str(data),'--result','scalar','--kind','histogram'],capture_output=True,text=True)
            if result.returncode and ('Unknown option' in result.stderr or 'Unknown flag' in result.stderr):
                self.skipTest('core binary predates numerical capture support')
            self.assertEqual(result.returncode,0,result.stderr)
            e=json.loads(result.stdout);view=e['views'][0]
            process=subprocess.Popen([str(self.binary),'--vault',str(vault),'--cli',str(CORE),'--port','0'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,cwd=ROOT)
            old=self.port
            try:
                ready,_,_=select.select([process.stdout],[],[],8);self.assertTrue(ready)
                self.port=int(process.stdout.readline().strip().rsplit(':',1)[1].rstrip('/'))
                token=json.loads(self.req('/api/session')[1])['token']
                headers={'Origin':f'http://127.0.0.1:{self.port}','X-CSRF-Token':token,'Content-Type':'application/x-www-form-urlencoded'}
                status,body,_=self.req('/api/edit-view','POST',urlencode({'id':view['id'],'label':'Experiment α','unit':'bytes','metric':'transfer'}),headers)
                self.assertEqual(status,200,body)
                edited=command('show',e['id'])['views'][0];self.assertEqual(edited['label'],'Experiment α')
                self.assertEqual(edited['numerical']['scalar']['value'],9007199254740993)
                status,body,_=self.req('/api/compare?'+urlencode({'id':e['id']}));self.assertEqual(status,200,body)
                row=json.loads(body)['rows'][0];self.assertEqual(row['label'],'Experiment α');self.assertEqual(row['value'],9007199254740993)
                query=urlencode({'q':'','min-value':'9e15','max-value':'1e16','unit':'bytes'})
                self.assertEqual(json.loads(self.req('/api/search?'+query)[1])[0]['id'],e['id'])
                self.assertEqual(json.loads(self.req('/api/search?'+urlencode({'q':'','unit':'seconds'}))[1]),[])
                source=edited['numerical']['scalar']['source_artifact']
                self.assertEqual(self.req('/api/asset?'+urlencode({'id':e['id'],'path':source}))[1],data.read_bytes())
            finally:
                self.port=old;process.terminate();process.communicate(timeout=5)

    @unittest.skipUnless(CORE.exists(), 'build core CLI to run real integration')
    def test_real_core_capture_edit_asset_and_regenerate(self):
        with tempfile.TemporaryDirectory(prefix='pa-web-real-',dir=os.environ.get('TMPDIR')) as tmp:
            root=Path(tmp); vault=root/'vault'; core=CORE
            def command(*args):
                p=subprocess.run([str(core),'--vault',str(vault),*map(str,args)],capture_output=True,text=True)
                self.assertEqual(p.returncode,0,p.stderr)
                return json.loads(p.stdout)
            command('init')
            trace=root/'trace.prv'; trace.write_text('trace fixture')
            cfg=root/'analysis.cfg'; cfg.write_text('configuration fixture')
            evidence=command('capture','--title','MPI scaling','--trace',trace,'--cfg',cfg,'--hint','Scalability','--group','Communication')
            tool=root/'paramedir'; tool.write_text('#!/usr/bin/env python3\nimport sys\nfrom pathlib import Path\nif sys.argv[1:]==["--version"]:\n print("fixture paramedir 1")\nelse:\n Path(sys.argv[3]).write_text("regenerated output")\n'); tool.chmod(0o700)
            p=subprocess.Popen([str(self.binary),'--vault',str(vault),'--cli',str(core),'--port','0'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,cwd=ROOT,env={**os.environ,'PARAMEDIR':str(tool)})
            old=self.port
            try:
                ready,_,_=select.select([p.stdout],[],[],8); self.assertTrue(ready)
                self.port=int(p.stdout.readline().strip().rsplit(':',1)[1].rstrip('/'))
                status,body,_=self.req('/api/list'); self.assertEqual(json.loads(body)[0]['id'],evidence['id'])
                self.assertEqual(len(json.loads(self.req('/api/list?type=hint')[1])),1)
                token=json.loads(self.req('/api/session')[1])['token']
                headers={'Origin':f'http://127.0.0.1:{self.port}','X-CSRF-Token':token,'Content-Type':'application/x-www-form-urlencoded'}
                status,body,_=self.req('/api/edit','POST',urlencode({'id':evidence['id'],'notes':'MPI dominated','recommendations':'Reduce ranks','tags':'mpi,scale'}),headers)
                self.assertEqual(status,200,body)
                self.assertEqual(command('show',evidence['id'])['notes'],'MPI dominated')
                asset=evidence['views'][0]['cfg']['path']
                self.assertEqual(self.req('/api/asset?'+urlencode({'id':evidence['id'],'path':asset}))[1],b'configuration fixture')
                status,body,_=self.req('/api/regenerate','POST',urlencode({'id':evidence['id']}),headers)
                self.assertEqual(status,200,body)
                regenerated=json.loads(body)
                output=regenerated['views'][0]['artifacts'][0]['path']
                self.assertEqual(self.req('/api/asset?'+urlencode({'id':evidence['id'],'path':output}))[1],b'regenerated output')
                self.assertEqual(command('show',evidence['id']),regenerated)
            finally:
                self.port=old; p.terminate(); p.communicate(timeout=5)

if __name__=='__main__': unittest.main()
