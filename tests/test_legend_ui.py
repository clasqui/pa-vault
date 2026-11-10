"""Production DOM legend rendering; authored fixtures, not measured captures."""
import unittest
import test_cfg_metadata_ui


class LegendUiTests(unittest.TestCase):
    run_js = test_cfg_metadata_ui.CfgMetadataUiTests.run_js
    def test_categorical_legend_preserves_codes_labels_colors_and_source(self):
        self.run_js(r'''
const raw='<img src=x onerror=alert(1)>';
renderEvidence({id:'e',views:[{id:'v',kind:'timeline',legend:{status:'available',source_artifact:'objects/legend.json',legends:[{role:'semantic',kind:'categorical',title:'MPI calls',entries:[{value:'9007199254740993',label:raw,color:'#123abc'},{value:'0',label:'Idle',color:'#ffffff'}]}]}}]});
const section=walk(nodes['#main']).find(n=>n.className==='view-legend');
assert.ok(section,'Inspector needs a legend next to the snapshot');
assert.ok(section.textContent.includes('MPI calls'));assert.ok(section.textContent.includes(raw));
assert.ok(section.textContent.includes('9007199254740993'));
const swatch=walk(section).find(n=>n.className==='legend-swatch');
assert.equal(swatch.style.backgroundColor,'#123abc');
assert.ok(!walk(section).some(n=>['img','script','input','textarea'].includes(n.tagName)));
assert.ok(walk(section).some(n=>n.tagName==='a'&&n.href.includes('objects%2Flegend.json')));
''')


    def test_gradient_uses_exact_captured_positions_and_discloses_scale(self):
        self.run_js(r'''
const section=renderLegend({id:'e'},{legend:{status:'available',legends:[{role:'semantic',kind:'gradient',title:'Duration',min:'1.000',max:'1000.000',scale:'logarithmic',entries:[{value:'1.000',label:'Minimum',color:'#000000',position:0},{value:'10',label:'Ten',color:'#123abc',position:0.333},{value:'1000.000',label:'Maximum',color:'#ffffff',position:1}]}]}});
const ramp=walk(section).find(n=>n.className==='legend-ramp');assert.ok(ramp);
assert.ok(ramp.style.backgroundImage.includes('#123abc 33.300000000000004%')||ramp.style.backgroundImage.includes('#123abc 33.3%'));
assert.ok(section.textContent.includes('logarithmic'));
assert.ok(section.textContent.includes('1.000'));assert.ok(section.textContent.includes('1000.000'));
assert.equal(ramp.attributes.role,'img');assert.ok(ramp.attributes['aria-label'].includes('Duration'));
const unsupported=renderLegend({id:'e'},{legend:{status:'available',legends:[{kind:'gradient',scale:'unknown',entries:[{value:'0',label:'Zero',color:'#000000'},{value:'1',label:'One',color:'#ffffff'}]}]}});
assert.ok(!walk(unsupported).some(n=>n.className==='legend-ramp'),'Never invent positions from values');
assert.ok(unsupported.textContent.includes('Captured color samples'));
''')


    def test_large_code_lists_search_and_gradient_samples_collapse(self):
        self.run_js(r'''
const entries=Array.from({length:30},(_,i)=>({value:String(i),label:'Event '+i,color:'#123abc'}));
const section=renderLegend({id:'e'},{legend:{status:'available',legends:[{kind:'categorical',entries},{kind:'gradient',entries:entries.map((e,i)=>({...e,position:i/29}))}]}});
const search=walk(section).find(n=>n.tagName==='input');assert.ok(search);assert.equal(search.type,'search');
search.value='Event 29';search.oninput();
const group=section.children.find(n=>n.className==='legend-group'),rows=walk(group).filter(n=>n.className==='legend-entry');
assert.equal(rows.filter(n=>!n.hidden).length,1);assert.ok(!rows[29].hidden);
const samples=walk(section).find(n=>n.tagName==='details');assert.ok(samples&&!samples.open);
assert.ok(samples.textContent.includes('Captured samples'));
const missing=renderLegend({id:'e'},{});assert.ok(missing.textContent.includes('No captured legend'));
const unsafe=renderLegend({id:'e'},{legend:{status:'available',legends:[{kind:'categorical',entries:[{value:'x',label:'safe',color:'url(https://evil)'}]}]}});
assert.ok(!walk(unsafe).find(n=>n.className==='legend-swatch').style.backgroundColor);
''')


    def test_actual_api_artifact_descriptor_and_native_diagnostics(self):
        self.run_js(r'''
const section=renderLegend({id:'e'},{legend:{status:'available',source_artifact:{path:'objects/real.legend.json',hash:'saved',role:'legend'},legends:[{role:'semantic',kind:'gradient',title:'Duration',diagnostics:['Native legend color samples; interpolation between samples is approximate.'],entries:[{value:'0',label:'Low',color:'#000000',position:0},{value:'1',label:'High',color:'#ffffff',position:1}]}]}});
assert.ok(walk(section).some(n=>n.tagName==='a'&&n.href.includes('objects%2Freal.legend.json')));
assert.ok(section.textContent.includes('interpolation between samples is approximate'));
''')


if __name__ == '__main__':
    unittest.main()
