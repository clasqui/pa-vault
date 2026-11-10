"""Render the production browser code to check compact evidence navigation."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

HARNESS = r'''
const assert=require('node:assert/strict');
class Element {
 constructor(tag){this.tagName=tag;this.children=[];this.value='';this.attributes={};this.dataset={};this.style={};this.classList={toggle(){}};}
 set textContent(value){this.text=String(value);this.children=[];}
 get textContent(){return (this.text||'')+this.children.map(c=>c.textContent).join(' ');}
 set innerHTML(value){throw Error('Unsafe HTML assignment');}
 append(...nodes){this.children.push(...nodes);}
 replaceChildren(...nodes){this.text='';this.children=nodes;}
 setAttribute(k,v){this.attributes[k]=v;}
}
const nodes={};
function walk(n){return [n,...n.children.flatMap(walk)]}
global.document={createElement:t=>new Element(t),createElementNS:(ns,t)=>new Element(t),querySelector:s=>{
 for(const root of Object.values(nodes)){const match=walk(root).find(n=>'#'+n.id===s);if(match)return match;}
 return nodes[s]||(nodes[s]=new Element('div'));
}};
global.window={addEventListener(){}};
global.confirm=()=>true;
'''


class LayoutTests(unittest.TestCase):
    def run_js(self, checks):
        if not shutil.which('node'):
            self.skipTest('Node needed for production DOM execution')
        script = (ROOT / 'web/index.html').read_text().split('<script nonce="__TOKEN__">')[1].split('</script>')[0]
        script = script.split("$('#searchForm').onsubmit")[0]
        result = subprocess.run(['node'], input=HARNESS+script+checks, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_light_theme(self):
        html = (ROOT / 'web/index.html').read_text()
        self.assertRegex(html, r':root\s*\{[^}]*color-scheme:\s*light')
        self.assertNotIn('color-scheme:dark', html)

    def test_timeline_has_no_numerical_result_or_metadata_controls(self):
        self.run_js(r'''
const timeline={id:'timeline',kind:'timeline',label:'Transfer timeline',unit:'old-unit',metric:'old-metric',presentation:'table',artifacts:[],numerical:{status:'missing',diagnostic:'No numerical export yet',scalar:{value:42}}};
renderEvidence({id:'e1',title:'Timeline finding',views:[timeline]});
const all=walk(nodes['#main']);
for(const suffix of ['unit','metric','presentation'])assert.ok(!all.some(n=>n.id==='view-0-'+suffix),'Timeline must not show '+suffix);
assert.ok(!all.some(n=>n.className==='warning'&&n.textContent.includes('No numerical export yet')),'Timeline must not show a numerical-result warning');
refreshComparison(selected);assert.equal(document.querySelector('#comparison').hidden,true,'Timelines do not have scalar comparisons');
let posted;global.fetch=async(path,options)=>{posted={path,options};return {ok:false,json:async()=>({error:'expected fixture stop'})}};
all.find(n=>n.className==='view-editor').onsubmit({preventDefault(){}});
const fields=new URLSearchParams(posted.options.body);
assert.equal(fields.get('id'),'timeline');assert.equal(fields.get('label'),'Transfer timeline');
for(const key of ['unit','metric','presentation'])assert.equal(fields.has(key),false,'Hidden '+key+' must not be cleared on label save');
const histogram={id:'histogram',kind:'histogram',presentation:'table',artifacts:[],numerical:{status:'parsed',tables:[]}};
renderEvidence({id:'mixed',views:[timeline,histogram]});
const mixed=walk(nodes['#main']);
for(const suffix of ['unit','metric','presentation']){
 assert.ok(!mixed.some(n=>n.id==='view-0-'+suffix));
 assert.ok(mixed.some(n=>n.id==='view-1-'+suffix),'Histogram must retain '+suffix);
}
''')

    def test_hierarchy_and_collapsed_evidence_stack(self):
        self.run_js(r'''
analysis={id:'a1',title:'Application analysis'};
hints=[{id:'h1',title:'Communication <literal>',justification:'Poor scaling'},{id:'h2',title:'Computation'}];
groups=[{id:'g1',hint_id:'h1',title:'Data movement'},{id:'g2',hint_id:'h1',title:'Waiting'},{id:'g3',hint_id:'h2',title:'Kernel work'}];
evidence=allEvidence=[{id:'e1',group_id:'g1',title:'Copies',notes:'Serialized copies',views:[{id:'v1',kind:'timeline',artifacts:[{path:'objects/copies.png'}]}]}, {id:'e2',group_id:'g1',title:'Sizes',views:[]}, {id:'e3',group_id:'g2',title:'Waits',views:[]}, {id:'e4',group_id:'g3',title:'Kernels',views:[]}];
renderLibrary();renderList();
const tree=walk(nodes['#items']);
assert.equal(tree.filter(n=>n.className==='hint-node').length,2,'Hints must be visible tree branches');
assert.equal(tree.filter(n=>n.className==='group-node').length,3,'Groups must be nested branches');
const communication=tree.find(n=>n.className==='hint-node'&&n.textContent.includes('Communication <literal>'));
assert.ok(walk(communication).some(n=>n.className==='group-node'&&n.textContent.includes('Data movement')));
assert.ok(!communication.textContent.includes('Kernels'),'Hierarchy must not mix unrelated hints');
let cards=walk(nodes['#main']).filter(n=>n.className==='evidence-summary');
assert.equal(cards.length,4,'Main area must stack all findings, not only one inspector');
assert.ok(cards.every(n=>!n.open),'Evidence details must initially be compact/collapsed');
assert.equal(walk(nodes['#main']).filter(n=>n.tagName==='img').length,0,'Collapsed evidence must not eagerly render large images');
cards[0].open=true;cards[0].ontoggle();cards[1].open=true;cards[1].ontoggle();
assert.ok(cards[0].open&&cards[1].open,'Multiple evidence summaries can stay expanded');
assert.equal(walk(cards[0]).filter(n=>n.tagName==='img').length,1);
let opened;openEvidence=async id=>{opened=id};
walk(cards[0]).find(n=>n.tagName==='button'&&n.textContent==='Open details').onclick();
assert.equal(opened,'e1');
''')

    def test_filter_keeps_inspector_and_dirty_edits_safe(self):
        self.run_js(r'''
analysis={id:'a',title:'Analysis'};hints=[{id:'h',title:'Hint'}];groups=[{id:'g1',hint_id:'h',title:'First'},{id:'g2',hint_id:'h',title:'Second'}];
evidence=allEvidence=[{id:'one',group_id:'g1',title:'One',views:[]},{id:'two',group_id:'g2',title:'Two',views:[]}];
renderLibrary();document.querySelector('#groupFilter').value='g1';renderList();
assert.equal(walk(nodes['#main']).filter(n=>n.className==='evidence-summary').length,1);
renderEvidence(evidence[0]);renderList();
assert.ok(walk(nodes['#main']).some(n=>n.id==='editor'),'Filtering must not replace a full inspector');
dirty=true;global.confirm=()=>false;showLibrary();
assert.ok(walk(nodes['#main']).some(n=>n.id==='editor'),'Back navigation must not discard dirty edits without consent');
global.confirm=()=>true;showLibrary();
assert.equal(walk(nodes['#main']).filter(n=>n.className==='evidence-summary').length,1);
''')


if __name__ == '__main__':
    unittest.main()
