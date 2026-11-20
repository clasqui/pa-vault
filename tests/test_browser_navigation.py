"""Execute the production browser script: graph and addressable navigation."""
import shutil
import subprocess
import unittest
from test_ui_layout import HARNESS, ROOT

BROWSER = r'''
let url=new URL('http://localhost/'), historyEntries=[url.href], listeners={};
global.location=url;
global.history={pushState(s,t,value){url=new URL(value,url);global.location=url;historyEntries.push(url.href)},replaceState(s,t,value){url=new URL(value,url);global.location=url;historyEntries[historyEntries.length-1]=url.href}};
window.addEventListener=(name,fn)=>listeners[name]=fn;
Object.defineProperty(global,'navigator',{value:{clipboard:{writeText:async text=>{global.copied=text}}},configurable:true});
const seed=()=>{analysis={id:'a1',title:'First'};analyses=[analysis,{id:'a2',title:'Second'}];evidence=allEvidence=[{id:'one',analysis_id:'a1',title:'One <literal>',leads_to:['two','three'],views:[]},{id:'two',analysis_id:'a1',title:'Two',leads_to:['one','three'],views:[]},{id:'three',analysis_id:'a1',title:'Three',views:[]},{id:'loose',analysis_id:'a1',title:'Unlinked',views:[]}]};
const button=text=>walk(nodes['#main']).find(n=>n.tagName==='button'&&n.textContent===text);
'''

class BrowserNavigationTests(unittest.TestCase):
    def run_js(self, checks):
        if not shutil.which('node'):
            self.skipTest('Node required')
        script=(ROOT/'web/index.html').read_text().split('<script nonce="__TOKEN__">')[1].split('</script>')[0]
        script=script.split("$('#searchForm').onsubmit")[0]
        result=subprocess.run(['node'],input=HARNESS+BROWSER+script+checks,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_graph_is_complete_bounded_and_clickable(self):
        self.run_js(r'''
seed();document.querySelector('#groupFilter').value='does-not-match';evidence=[];
showConnections();const graph=walk(nodes['#main']);
assert.equal(graph.filter(n=>n.className==='connection-node').length,4);
assert.equal(graph.filter(n=>n.className==='connection-edge').length,4);
assert.match(nodes['#main'].textContent,/Unlinked/);assert.match(nodes['#main'].textContent,/One <literal>/);
let opened;openEvidence=async id=>opened=id;
graph.find(n=>n.tagName==='button'&&n.textContent==='One <literal>').onclick();assert.equal(opened,'one');
dirty=true;global.confirm=()=>false;showConnections();assert.equal(dirty,true);
''')

    def test_spatial_graph_has_directed_edges_and_keyboard_nodes(self):
        self.run_js(r'''
seed();allEvidence.push({id:'foreign',analysis_id:'a2',title:'Hidden'});renderConnections();
const graph=walk(nodes['#main']),svg=graph.find(n=>n.tagName==='svg');assert.ok(svg,'Connections needs a spatial SVG graph');
const vertices=walk(svg).filter(n=>n.attributes.class==='connection-vertex'),edges=walk(svg).filter(n=>n.attributes.class==='connection-arrow');
assert.equal(vertices.length,4);assert.equal(edges.length,4);
assert.deepEqual(edges.map(n=>[n.attributes['data-source'],n.attributes['data-target']]).sort(),[['one','three'],['one','two'],['two','one'],['two','three']]);
assert.ok(edges.every(n=>n.attributes['marker-end']==='url(#connection-arrowhead)'&&n.attributes.d));
assert.equal(walk(svg).filter(n=>n.tagName==='marker').length,1);
assert.equal(new Set(vertices.map(n=>n.attributes.transform)).size,4);
assert.ok(vertices.every(n=>n.attributes.tabindex==='0'&&n.attributes.role==='button'&&n.attributes['aria-label']));
assert.ok(walk(svg).some(n=>n.tagName==='text'&&n.textContent==='One <literal>'));
let opened;openEvidence=async id=>opened=id;
const one=vertices.find(n=>n.attributes['data-evidence-id']==='one');one.onclick();assert.equal(opened,'one');
let prevented=0;for(const key of ['Enter',' ']){opened=null;one.onkeydown({key,preventDefault(){prevented++}});assert.equal(opened,'one')};assert.equal(prevented,2);
opened=null;one.onkeydown({key:'Tab',preventDefault(){throw Error('must not capture Tab')}});assert.equal(opened,null);
const positions=vertices.map(n=>[n.attributes['data-evidence-id'],n.attributes.transform]);allEvidence.reverse();renderConnections();
assert.deepEqual(walk(nodes['#main']).filter(n=>n.attributes.class==='connection-vertex').map(n=>[n.attributes['data-evidence-id'],n.attributes.transform]),positions);
assert.equal(graph.filter(n=>n.className==='connection-node').length,4,'Retain detailed accessible adjacency cards');
''')

    def test_permalink_scope_reload_history_and_invalid_ids(self):
        self.run_js(r'''
(async()=>{
seed();let requests=[];global.fetch=async(path,options)=>{requests.push(path);const u=new URL(path,'http://localhost');return {ok:true,json:async()=>u.pathname==='/api/show'?{id:u.searchParams.get('id'),analysis_id:u.searchParams.get('analysis'),title:'Loaded',views:[]}:[]}};
await openEvidence('one');assert.match(location.hash,/analysis=a1/);assert.match(location.hash,/evidence=one/);
const anchor=walk(nodes['#main']).find(n=>n.id==='evidencePermalink');assert.ok(anchor.href.includes('evidence=one'));
await button('Copy permalink').onclick();assert.equal(copied,anchor.href);
location.hash='#analysis=a2&evidence=other';await restoreRoute();assert.equal(analysis.id,'a2');assert.equal(selected.id,'other');assert.ok(requests.includes('/api/show?id=other&analysis=a2'));assert.ok(!requests.includes('/api/analysis-use'));
dirty=true;global.confirm=()=>false;location.hash='#analysis=a1&evidence=one';await restoreRoute();assert.equal(analysis.id,'a2');assert.match(location.hash,/analysis=a2/);
global.confirm=()=>true;dirty=false;location.hash='#analysis=missing&evidence=one';await restoreRoute();assert.match(nodes['#globalStatus'].textContent,/unavailable/i);assert.equal(selected,null);
location.hash='#analysis=a1&evidence=..%2Fbad';await restoreRoute();assert.match(nodes['#globalStatus'].textContent,/invalid/i);
})().catch(e=>{console.error(e);process.exitCode=1});
''')

    def test_analysis_selection_updates_address(self):
        self.run_js(r'''
(async()=>{
seed();setRoute('evidence','one');global.fetch=async(path,options)=>({ok:true,json:async()=>path==='/api/analysis-use'?{id:'a2',title:'Second'}:[]});
await switchAnalysis('a2');assert.equal(analysis.id,'a2');assert.match(location.hash,/analysis=a2/);assert.match(location.hash,/view=library/);
})().catch(e=>{console.error(e);process.exitCode=1});
''')

    def test_full_production_bootstrap_reload_back_forward(self):
        script=(ROOT/'web/index.html').read_text().split('<script nonce="__TOKEN__">')[1].split('</script>')[0]
        fixture=r'''
location.hash='#analysis=a2&evidence=other';
let calls=[];global.fetch=async(path,options)=>{calls.push(path);const u=new URL(path,'http://localhost');let data=[];
if(u.pathname==='/api/session')data={token:'token'};
if(u.pathname==='/api/analysis-current')data={id:'a1',title:'Current'};
if(u.pathname==='/api/analyses')data=[{id:'a1',title:'Current'},{id:'a2',title:'Linked'}];
if(u.pathname==='/api/show')data={id:u.searchParams.get('id'),analysis_id:u.searchParams.get('analysis'),title:u.searchParams.get('id'),views:[]};
return {ok:true,json:async()=>data}};
'''
        checks=r'''
(async()=>{
await new Promise(r=>setImmediate(r));assert.equal(analysis.id,'a2');assert.equal(selected.id,'other');
await openEvidence('next');assert.match(location.hash,/evidence=next/);
location.hash='#analysis=a2&evidence=other';await listeners.popstate();assert.equal(selected.id,'other');
location.hash='#analysis=a2&evidence=next';await listeners.popstate();assert.equal(selected.id,'next');
assert.ok(!calls.includes('/api/analysis-use'));
navigator.clipboard.writeText=async()=>{throw Error('denied')};await button('Copy permalink').onclick();assert.match(nodes['#globalStatus'].textContent,/visible/);assert.ok(walk(nodes['#main']).find(n=>n.id==='evidencePermalink'));
})().catch(e=>{console.error(e);process.exitCode=1});
'''
        result=subprocess.run(['node'],input=HARNESS+BROWSER+fixture+script+checks,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_late_route_response_does_not_replace_library(self):
        self.run_js(r'''
(async()=>{
seed();let finish;global.fetch=()=>new Promise(r=>finish=r);
location.hash='#analysis=a1&evidence=one';const pending=restoreRoute();showLibrary();
finish({ok:false,json:async()=>({error:'deleted'})});await pending;
assert.equal(selected,null);assert.equal(libraryVisible,true);assert.equal(nodes['#globalStatus'].textContent,'');assert.match(location.hash,/view=library/);
})().catch(e=>{console.error(e);process.exitCode=1});
''')

    def test_late_analysis_load_cannot_replace_connections(self):
        self.run_js(r'''
(async()=>{
seed();let finishes=[];global.fetch=()=>new Promise(r=>finishes.push(r));
location.hash='#analysis=a2&evidence=other';const pending=restoreRoute();showConnections();
for(const finish of finishes)finish({ok:true,json:async()=>[]});await pending;
assert.equal(libraryVisible,false);assert.match(nodes['#main'].textContent,/Connections/);assert.match(location.hash,/view=connections/);
})().catch(e=>{console.error(e);process.exitCode=1});
''')

    def test_link_success_and_unlink_success_refresh_graph(self):
        self.run_js(r'''
(async()=>{
seed();allEvidence.push({id:'foreign',analysis_id:'a2',title:'Foreign'});renderEvidence(allEvidence[0]);
assert.ok(!document.querySelector('#connectionTarget').children.some(n=>n.value==='foreign'));
let posted=[];global.fetch=async(path,options)=>{posted.push(path);return {ok:true,json:async()=>({...allEvidence[0],leads_to:path==='/api/link'?['two','three','loose']:['three','loose']})}};
document.querySelector('#connectionTarget').value='loose';await document.querySelector('#connectionForm').onsubmit({preventDefault(){}});
assert.deepEqual(selected.leads_to,['two','three','loose']);assert.equal(dirty,false);
await button('Remove link to Two').onclick();assert.deepEqual(selected.leads_to,['three','loose']);assert.deepEqual(posted,['/api/link','/api/unlink']);
showConnections();assert.equal(walk(nodes['#main']).filter(n=>n.className==='connection-node').length,4);
})().catch(e=>{console.error(e);process.exitCode=1});
''')

    def test_link_requests_dirty_failure_and_stale_response(self):
        self.run_js(r'''
(async()=>{
seed();session='token';renderEvidence(allEvidence[0]);
const target=document.querySelector('#connectionTarget');assert.ok(target);assert.ok(!target.children.some(n=>n.value==='one'));assert.ok(!target.children.some(n=>n.value==='two'));
target.value='loose';dirty=true;global.confirm=()=>false;let requests=[];global.fetch=async(path,options)=>{requests.push({path,options});return {ok:false,json:async()=>({error:'Rejected'})}};
await document.querySelector('#connectionForm').onsubmit({preventDefault(){}});assert.equal(requests.length,0);
global.confirm=()=>true;await document.querySelector('#connectionForm').onsubmit({preventDefault(){}});assert.equal(dirty,true);assert.equal(selected.id,'one');assert.match(nodes['#globalStatus'].textContent,/Rejected/);
assert.equal(requests[0].path,'/api/link');assert.deepEqual([...new URLSearchParams(requests[0].options.body)],[['id','one'],['to','loose'],['analysis','a1']]);
let finish;global.fetch=(path,options)=>new Promise(r=>finish=r);const pending=button('Remove link to Two').onclick();await button('Remove link to Two').onclick();renderEvidence({id:'new',title:'New',views:[]});notice('New status');finish({ok:true,json:async()=>({...allEvidence[0],leads_to:['three']})});await pending;
assert.equal(selected.id,'new');assert.equal(nodes['#globalStatus'].textContent,'New status');
})().catch(e=>{console.error(e);process.exitCode=1});
''')

if __name__=='__main__': unittest.main()
