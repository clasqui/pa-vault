"""Execute production CFG rendering against declared API-object fixtures, not measurements."""
import shutil
import subprocess
import unittest

from test_ui_layout import HARNESS, ROOT


class CfgMetadataUiTests(unittest.TestCase):
    def run_js(self, checks):
        if not shutil.which('node'):
            self.skipTest('Node needed for production DOM execution')
        script = (ROOT / 'web/index.html').read_text().split('<script nonce="__TOKEN__">')[1].split('</script>')[0]
        script = script.split("$('#searchForm').onsubmit")[0]
        result = subprocess.run(['node'], input=HARNESS + script + checks, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_timeline_configuration_is_read_only_and_uses_cfg_time_units(self):
        self.run_js(r'''
const injected='<img src=x onerror=alert(1)>';
const view={id:'v',kind:'timeline',unit:'bytes',metric:'old',presentation:'table',artifacts:[],cfg:{path:'objects/saved.cfg'},cfg_metadata:{parser_version:1,status:'parsed',diagnostics:[],summary:{selection:'exact',kind:'timeline',name:injected,time_range:{status:'resolved',start:0,end:2500,duration:2500,unit:'ns',basis:'absolute'},event_types:[{id:60000019,label:'MPI <calls>'}],event_type_filter:{operator:'>=',ids:[60000019],labels:['MPI <calls>']}},windows:[{id:1,name:injected,display_unit:'us'}],histograms:[]}};
renderEvidence({id:'e',views:[view]});
const all=walk(nodes['#main']),section=all.find(n=>n.className==='cfg-metadata');
assert.ok(section,'Timeline inspector needs Saved configuration');
assert.ok(section.textContent.includes('Saved configuration'));
assert.ok(section.textContent.includes('Read-only · derived from saved CFG'));
const fields=walk(section).filter(n=>n.tagName==='dl').flatMap(n=>n.children);
const value=key=>fields[fields.findIndex(n=>n.tagName==='dt'&&n.textContent===key)+1].textContent;
assert.equal(value('Window name'),injected);assert.equal(value('Start'),'0 ns');
assert.equal(value('End'),'2500 ns');assert.equal(value('Duration'),'2.5 µs');
assert.ok(value('Configured event filter').includes('>= 60000019'));
assert.ok(value('Configured event filter').includes('MPI <calls>'));
assert.ok(!section.textContent.includes('bytes'));
assert.ok(!walk(section).some(n=>['input','select','textarea','button','img','script'].includes(n.tagName)));
assert.ok(all.some(n=>n.tagName==='a'&&n.textContent==='Configuration ↗'));
for(const suffix of ['unit','metric','presentation'])assert.ok(!all.some(n=>n.id==='view-0-'+suffix));
''')

    def test_duration_automatically_selects_a_readable_time_multiple(self):
        self.run_js(r'''
for(const [value,unit,expected] of [
 [0,'ns','0 ns'],[999,'ns','999 ns'],[1000,'ns','1 µs'],
 [1234567,'ns','1.23457 ms'],[507702271,'ns','507.702 ms'],
 [1e9,'ns','1 s'],[1500,'us','1.5 ms'],[1e6,'us','1 s'],
 [0.001,'us','1 ns'],[0.0005,'ms','500 ns'],[500,'ms','500 ms'],
 [0.5,'s','500 ms'],[999999.9,'ns','1 ms'],[123,'ticks','123 ticks']
]){
 const range={status:'resolved',duration:value,unit};const before=JSON.stringify(range);
 assert.equal(cfgTimeText(range,'duration'),expected);
 assert.equal(JSON.stringify(range),before,'Formatting must not change raw metadata');
}
assert.equal(cfgTimeText({status:'estimated',duration:507702271,unit:'ns'},'duration'),'≈ 507.702 ms');
assert.equal(cfgTimeText({status:'resolved',end:507702271,unit:'ns'},'end'),'507702271 ns');
const fields=cfgFields({name:'Duration',time_range:{status:'resolved',duration:507702271,duration_text:'507702271.000000000000',unit:'ns'}});
const index=fields.children.findIndex(n=>n.tagName==='dt'&&n.textContent==='Duration');
assert.equal(fields.children[index+1].title,'507702271.000000000000 ns');
''')

    def test_missing_invalid_and_unresolved_times_are_explicit_not_zero(self):
        self.run_js(r'''
for(const status of ['unresolved','invalid']){
 const section=renderCfgMetadata({cfg_metadata:{status:'partial',diagnostics:['Trace length not available'],summary:{selection:'exact',name:'Relative bounds',time_range:{status,start:null,end:null,duration:null,unit:null,basis:'relative',start_text:'10%',end_text:'90%',relative_start:0.1,relative_end:0.9},event_types:[]}}});
 assert.ok(section.textContent.toLowerCase().includes(status));
 assert.ok(!section.textContent.includes('null'));assert.ok(!section.textContent.includes('0 ns'));
 assert.ok(section.textContent.includes('10%'));assert.ok(section.textContent.includes('90%'));
 assert.ok(section.textContent.includes('relative'));assert.ok(section.textContent.includes('Trace length not available'));
 assert.ok(!section.textContent.includes('undefined'));
}
for(const metadata of [undefined,{status:'unavailable',diagnostics:[],summary:{selection:'none'}}]){
 renderEvidence({id:'legacy',views:[{id:'v',kind:'timeline',cfg:{path:'saved.cfg'},cfg_metadata:metadata}]});
 const all=walk(nodes['#main']),section=all.find(n=>n.className==='cfg-metadata');
 assert.ok(section.textContent.includes('Configuration summary unavailable'));
 assert.ok(!walk(section).some(n=>n.className==='error'||n.className==='warning'));
 assert.ok(all.some(n=>n.tagName==='a'&&n.href.includes('saved.cfg')));
}
const unknown=renderCfgMetadata({cfg_metadata:{status:'partial',summary:{selection:'exact',name:null,time_range:{status:'resolved',start:5,end:null,duration:null,unit:'us',basis:'control'}}}});
assert.ok(unknown.textContent.includes('Unknown'));assert.ok(!unknown.textContent.includes('null'));
''')

    def test_ambiguous_configuration_lists_each_candidate_without_selecting_first(self):
        self.run_js(r'''
const range={status:'resolved',start:10,end:20,duration:10,unit:'ms',basis:'control'};
const windows=[{id:7,name:'Control <literal>',type:'single',level:'thread',open:false,parents:[],time_range:range,event_type_filter:{operator:'!=',ids:[42],labels:['Calls']},event_types:[{id:42,label:'Calls'}]}, {id:8,name:'Derived window',parents:[7],time_range:{status:'invalid',unit:null,basis:'unknown'},event_types:[]}];
const histograms=[{index:0,name:'Duration histogram',control_window_id:7,data_window_id:8,extra_control_window_id:9,statistic:'Time <sum>',analysis_limits:'Alltrace',time_range:range,event_types:[{id:99,label:'Compute'}]}];
const section=renderCfgMetadata({cfg_metadata:{status:'parsed',summary:{selection:'ambiguous',name:null,time_range:null},windows,histograms}});
assert.ok(section.textContent.includes('Multiple configured views'));
assert.ok(!section.children.some(n=>n.tagName==='dl'),'Ambiguous summary must not select first window');
const details=section.children.find(n=>n.tagName==='details');assert.ok(details&&!details.open);
const candidates=walk(details).filter(n=>n.className==='cfg-candidate');assert.equal(candidates.length,3);
assert.ok(candidates[0].textContent.includes('Control <literal>'));assert.ok(candidates[0].textContent.includes('10 ms'));
assert.ok(candidates[0].textContent.includes('!= 42 (Calls)'));
assert.ok(candidates[1].textContent.includes('Derived window'));assert.ok(candidates[1].textContent.includes('Invalid'));
assert.ok(candidates[1].textContent.includes('Parents 7'));
for(const text of ['Duration histogram','Time <sum>','Control window 7','Data window 8','Extra control window 9','Alltrace','99 (Compute)'])assert.ok(candidates[2].textContent.includes(text),text);
assert.ok(!walk(section).some(n=>['input','select','textarea','button','img','script'].includes(n.tagName)));
''')

    def test_exact_histogram_exposes_statistic_without_replacing_summary_time(self):
        self.run_js(r'''
const range={status:'resolved',start:1,end:5,duration:4,unit:'us',basis:'control'};
const metadata={status:'parsed',summary:{selection:'exact',kind:'histogram',name:'Communication',time_range:range,event_types:[{id:7,label:'MPI'}]},histograms:[{index:0,name:'Communication',statistic:'Average duration',control_window_id:2,data_window_id:3,time_range:{...range,unit:'ms'}}],windows:[]};
const section=renderCfgMetadata({cfg_metadata:metadata}),summary=section.children.find(n=>n.tagName==='dl');
assert.ok(summary.textContent.includes('Average duration'));assert.ok(summary.textContent.includes('1 us'));
assert.ok(!summary.textContent.includes('1 ms'));assert.ok(summary.textContent.includes('Control window 2'));
''')

    def test_saved_configuration_has_compact_wrapping_definition_layout(self):
        html = (ROOT / 'web/index.html').read_text()
        self.assertRegex(html, r'\.cfg-fields\s*\{[^}]*display:grid')
        self.assertRegex(html, r'\.cfg-fields dd\s*\{[^}]*overflow-wrap:anywhere')

    def test_header_estimates_display_converted_times_not_relative_tokens(self):
        self.run_js(r'''
const range={status:'estimated',start:250,end:750,duration:500,unit:'ns',basis:'relative',trace_time_source:'header_declared',start_text:'0.25',end_text:'0.75',relative_start:0.25,relative_end:0.75};
const section=renderCfgMetadata({cfg_metadata:{status:'parsed',summary:{selection:'exact',name:'Relative timeline',time_range:range,event_types:[]},windows:[],histograms:[]}});
assert.ok(section.textContent.includes('≈ 250 ns'));
assert.ok(section.textContent.includes('≈ 750 ns'));
assert.ok(section.textContent.includes('≈ 500 ns'));
assert.ok(!section.textContent.includes('0.75 ns'));
assert.ok(section.textContent.includes('declared trace-header duration'));
assert.ok(section.textContent.includes('may extend the trace end'));
assert.equal(cfgTimeText({status:'resolved',start:9007199254740992,start_text:'9007199254740993',unit:'ns',basis:'absolute'},'start'),'9007199254740993 ns');
''')

    def test_empty_event_filters_preserve_all_vs_unknown_and_operator(self):
        self.run_js(r'''
assert.equal(cfgEventFilter({event_types:[]}), 'Unknown · no configured event-type filter recorded');
const all=cfgEventFilter({event_type_filter:{operator:'All',ids:[],labels:[]}});
assert.ok(all.includes('All'));assert.ok(!all.includes('Unknown'));assert.ok(!all.includes('no events'));
const empty=cfgEventFilter({event_type_filter:{operator:'=',ids:[],labels:[]}});
assert.ok(empty.startsWith('='));assert.ok(empty.includes('no IDs'));assert.ok(empty.includes('unknown'));
assert.ok(!empty.includes('no events'));
const inherited=cfgEventFilter({event_types:[{id:42,label:'Parent threshold'}]});
assert.ok(!inherited.startsWith('='),'Inherited references must not invent an equality filter');
assert.ok(inherited.includes('dependency filters'));assert.ok(inherited.includes('42 (Parent threshold)'));
''')


    def test_wide_event_identifiers_remain_distinct_after_json_transport(self):
        self.run_js(r'''
const record=JSON.parse('{"event_type_filter":{"operator":"=","ids":[9007199254740992,9007199254740993],"id_texts":["9007199254740992","9007199254740993"],"labels":["first","second"]},"event_types":[{"id":9007199254740992,"id_text":"9007199254740992","label":"first"},{"id":9007199254740993,"id_text":"9007199254740993","label":"second"}]}');
for(const candidate of [record,{...record,type:'derived'}]){
 const text=cfgEventFilter(candidate);
 assert.ok(text.includes('9007199254740992 (first)'));
 assert.ok(text.includes('9007199254740993 (second)'));
}
''')

    def test_derived_candidate_cannot_reintroduce_a_default_all_filter(self):
        self.run_js(r'''
const events=[{id:42,label:'Parent threshold'}];
const record={id:2,type:'derived',name:'Derived view',open:true,parents:[1,1],event_types:events,event_type_filter:{operator:'All',ids:[],labels:[]},time_range:{status:'resolved',start:0,end:10,duration:10,unit:'ns',basis:'absolute'}};
const summary={selection:'exact',kind:'timeline',name:'Derived view',time_range:record.time_range,event_types:events};
const section=renderCfgMetadata({cfg_metadata:{status:'parsed',summary,windows:[record],histograms:[]}});
assert.ok(!section.textContent.includes('all event types configured'));
assert.ok(section.textContent.includes('42 (Parent threshold)'));
assert.ok(section.textContent.includes('dependency filters'));
''')


if __name__ == '__main__':
    unittest.main()
