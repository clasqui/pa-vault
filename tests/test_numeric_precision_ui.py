"""Execute production numeric renderers, not a copied formatting implementation."""
import unittest
import test_ui_layout


class NumericPrecisionTests(unittest.TestCase):
    run_js = test_ui_layout.LayoutTests.run_js

    # Reuse the production-script DOM runner without inheriting layout test cases.
    def test_table_measurements_are_readable_and_exact_values_accessible(self):
        self.run_js(r'''
const values=[1.234567891,0,-12.3456789,1.23456789e-12,1.23456789e30,Infinity,NaN,null,9007199254740992];
const raw=['1.234567891000','0','-12.3456789','0.00000000000123456789','1.23456789e30','inf','nan',null,'9007199254740993'];
const table={columns:values.map((_,i)=>'Category '+i),rows:[{label:'001.230000',values,value_texts:raw}],unit:'ms'};
const card=make('article');renderNumerical({id:'e'},{presentation:'table',numerical:{status:'parsed',tables:[table]}},card);
const cells=walk(card).filter(n=>n.tagName==='td');
assert.equal(cells[0].textContent,'1.23457');
assert.equal(cells[1].textContent,'0');assert.equal(cells[2].textContent,'-12.3457');
assert.equal(cells[3].textContent,'1.23457e-12');
assert.equal(cells[4].textContent,'1.23456789e30','Exact integral measurements are not rounded');
assert.equal(cells[5].textContent,'inf');assert.equal(cells[6].textContent,'nan');assert.equal(cells[7].textContent,'—');
assert.equal(cells[8].textContent,'9007199254740993');
assert.ok(cells[0].title.includes(raw[0]));assert.ok(cells[0].attributes['aria-label'].includes(raw[0]));
assert.ok(walk(card).some(n=>n.tagName==='th'&&n.textContent==='001.230000'));
assert.deepEqual(table.rows[0].value_texts,raw);
''')


    def test_only_explicit_percentage_units_round_without_rescaling(self):
        self.run_js(r'''
for(const unit of ['%','percent','percentage','pct',' PERCENT ','Pct']){
 const card=make('article');
 renderNumerical({id:'e'},{presentation:'table',unit,numerical:{status:'parsed',tables:[{columns:['a','b','c','d','e','f'],rows:[{values:[12.3456789,0.123456,0.000000123456,-99.99999,0,1.005]}]}]}},card);
 const cells=walk(card).filter(n=>n.tagName==='td');
 assert.deepEqual(cells.map(n=>n.textContent),['12.35','0.12','1.23e-7','-100','0','1.01'],unit);
}
for(const unit of ['ms','ratio','percentile','% Time','unknown','']){
 const card=make('article');renderNumerical({id:'e'},{presentation:'table',metric:'percent efficiency',numerical:{status:'parsed',tables:[{unit,statistic:'Percentage',columns:['percent'],rows:[{label:'100.1234567',values:[0.123456789]}]}]}},card);
 assert.equal(walk(card).find(n=>n.tagName==='td').textContent,'0.123457',unit);
}
''')


    def test_scalar_comparison_preview_and_distribution_use_the_same_precision(self):
        self.run_js(r'''
const scalar={value:12.3456789,value_text:'12.3456789000',unit:'percent',source_artifact:'objects/exact.csv'};
const view={id:'v',kind:'histogram',result_mode:'scalar',label:'001.230000',numerical:{status:'parsed',scalar}};
const e={id:'e',group_id:'g',title:'Evidence',views:[view]},before=JSON.stringify(e);
const card=make('article');renderNumerical(e,view,card);
const result=walk(card).find(n=>n.className==='scalar');assert.equal(result.textContent,'12.35 percent');assert.ok(result.title.includes(scalar.value_text));
selected=e;renderComparison(e,{comparable:true,rows:[{view_id:'v',label:'001.230000',...scalar,status:'parsed'}]});
const cells=walk(nodes['#comparison']).filter(n=>n.tagName==='td');assert.equal(cells[0].textContent,'001.230000');assert.equal(cells[1].textContent,'12.35');assert.ok(cells[1].title.includes(scalar.value_text));
analysis={id:'a',title:'Analysis'};hints=[{id:'h',title:'Hint'}];groups=[{id:'g',hint_id:'h',title:'Group'}];evidence=allEvidence=[e];
renderLibrary();const peek=walk(nodes['#main']).find(n=>n.className==='evidence-summary');peek.open=true;peek.ontoggle();
const badge=walk(peek).find(n=>n.className==='badge');assert.equal(badge.textContent,'001.230000: 12.35 percent');assert.ok(badge.title.includes(scalar.value_text));
const plot=make('article');renderDistribution({unit:'%'},{columns:['[0.00000001, 1.23456789)'],rows:[{label:'001.230000',values:[12.3456789],value_texts:[scalar.value_text]}]},plot);
const ticks=walk(plot).filter(n=>n.tagName==='text'&&n.attributes.class==='distribution-tick');assert.ok(ticks.some(n=>n.textContent==='12.35'));
assert.ok(walk(plot).some(n=>n.tagName==='title'&&n.textContent.includes(scalar.value_text)));
assert.equal(JSON.stringify(e),before,'Presentation must never rewrite raw objects');
''')


    def test_zero_without_leading_digit_keeps_a_visible_magnitude(self):
        self.run_js(r'''
for(const raw of ['.0','.000','-.000','+.000']){
 const card=make('article');renderNumerical({id:'e'},{presentation:'table',unit:'ms',numerical:{status:'parsed',tables:[{columns:['Zero'],rows:[{values:[Number(raw)],value_texts:[raw]}]}]}},card);
 const cell=walk(card).find(n=>n.tagName==='td');
 assert.match(cell.textContent,/^[+-]?0$/,'Zero must stay visible: '+raw);
 assert.ok(cell.title.includes(raw),'Keep the exact zero spelling accessible');
}
''')

    def test_exact_integral_percentage_spellings_do_not_keep_fractional_padding(self):
        self.run_js(r'''
for(const [raw,value,expected] of [['100.000000000',100,'100'],['-0.000000000',-0,'0'],['9007199254740993.000000000',9007199254740992,'9007199254740993'],['1.23456789e30',1.23456789e30,'1234567890000000000000000000000']]){
 const card=make('article');renderNumerical({id:'e'},{presentation:'table',unit:'%',numerical:{status:'parsed',tables:[{columns:['a'],rows:[{values:[value],value_texts:[raw]}]}]}},card);
 const cell=walk(card).find(n=>n.tagName==='td');assert.equal(cell.textContent,expected);assert.ok(cell.title.includes(raw));
}
assert.equal(numericText(0,'1e-500','ms'),'1e-500','Do not hide a legacy raw value below the Number range');
assert.equal(numericText(1e-320,null,'ms'),'1e-320');
assert.equal(numericText(-1e-320,null,'%'),'-1e-320');
assert.equal(numericText(1.23456789e30,null,'%'),'1234567890000000000000000000000');
assert.equal(numericText(42,'42.0000000000','ms'),'42');
assert.equal(numericText(9007199254740992,'9007199254740993.0000000000','bytes'),'9007199254740993');
''')


if __name__ == '__main__':
    unittest.main()
