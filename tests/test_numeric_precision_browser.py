"""Real headless Chromium DOM coverage of production numeric render expressions.

No npm/Python browser dependencies; skips only when Chromium is unavailable.
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class NumericPrecisionBrowserTests(unittest.TestCase):
    def test_numeric_surfaces_in_real_dom(self):
        chrome = next((shutil.which(name) for name in
                       ('google-chrome', 'chromium', 'chromium-browser')
                       if shutil.which(name)), None)
        if not chrome:
            self.skipTest('Chromium needed for real production DOM execution')
        html = (ROOT / 'web/index.html').read_text()
        shell, script = html.split('<script nonce="__TOKEN__">', 1)
        script = script.split("$('#searchForm').onsubmit")[0]
        checks = r'''
const check=(condition,message)=>{if(!condition)throw Error(message)};
const raw=['0','-12.3456789','0.00000000000123456789','9007199254740993','inf','nan',null];
const values=[0,-12.3456789,1.23456789e-12,9007199254740992,Infinity,NaN,null];
const table={columns:raw.map((_,i)=>'001.230000 category '+i),rows:[{label:'001.230000',values,value_texts:raw}],unit:'ms'};
const fixture={id:'e',title:'Numeric',views:[]};const before=JSON.stringify(table);
const card=make('article');document.querySelector('#main').append(card);
renderNumerical(fixture,{presentation:'table',numerical:{status:'parsed',tables:[table]}},card);
const cells=[...card.querySelectorAll('td')];
check(JSON.stringify(cells.map(n=>n.textContent))===JSON.stringify(['0','-12.3457','1.23457e-12','9007199254740993','inf','nan','—']),'table edge cases');
check(cells[1].title.includes(raw[1])&&cells[1].getAttribute('aria-label').includes(raw[1]),'exact accessible value');
check(card.querySelector('th[scope="row"]').textContent==='001.230000','row labels remain literal');
check(JSON.stringify(table)===before,'raw fixture unchanged');
for(const unit of ['%','percent','percentage','pct',' PERCENT ']){
 const c=make('article');renderNumerical(fixture,{presentation:'table',unit,numerical:{status:'parsed',tables:[{columns:['a','b','c'],rows:[{values:[0.123456789,-12.3456789,1.23456789e-12]}]}]}},c);
 check([...c.querySelectorAll('td')].map(n=>n.textContent).join('|')==='0.12|-12.35|1.23e-12','percentage alias '+unit);
}
const scalar={value:12.3456789,value_text:'12.3456789000',unit:'%'},v={id:'v',kind:'histogram',result_mode:'scalar',label:'001.230000',numerical:{status:'parsed',scalar}};
const s=make('article');renderNumerical(fixture,v,s);check(s.querySelector('.scalar').textContent==='12.35 %','scalar precision');
const comparison=make('section');comparison.id='comparison';document.body.append(comparison);selected=fixture;
renderComparison(fixture,{comparable:true,rows:[{view_id:'v',label:'001.230000',...scalar}]});check(comparison.querySelectorAll('td')[1].textContent==='12.35','comparison precision');
analysis={id:'a',title:'Analysis'};hints=[{id:'h',title:'Hint'}];groups=[{id:'g',hint_id:'h',title:'Group'}];evidence=allEvidence=[{...fixture,group_id:'g',views:[v]}];
renderLibrary();const peek=document.querySelector('.evidence-summary');peek.open=true;peek.ontoggle();check(peek.querySelector('.badge').textContent==='001.230000: 12.35 %','preview precision');
const plot=make('article');renderDistribution({unit:'%'},{columns:['[0.000000001, 1.23456789)'],rows:[{label:'Row',values:[12.3456789],value_texts:[scalar.value_text]}]},plot);
check([...plot.querySelectorAll('.distribution-tick')].some(n=>n.textContent==='12.35'),'distribution precision');
check(plot.querySelector('.distribution-bar title').textContent.includes(scalar.value_text),'distribution exact tooltip');
'''
        tail = """
const outcome=document.createElement('pre');outcome.id='numeric-test-result';
try { CHECKS;outcome.textContent='NUMERIC_BROWSER_PASS'; }
catch(err){outcome.textContent='NUMERIC_BROWSER_FAIL: '+err.stack;}
document.body.append(outcome);
""".replace('CHECKS', checks)
        with tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR')) as tmp:
            page = Path(tmp) / 'numeric.html'
            page.write_text(shell+'<script>'+script+tail+'</script></body></html>')
            result = subprocess.run(
                [chrome, '--headless', '--no-sandbox', '--disable-gpu',
                 '--disable-dev-shm-usage', '--no-first-run',
                 '--user-data-dir='+str(Path(tmp)/'profile'), '--dump-dom', page.as_uri()],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('<pre id="numeric-test-result">NUMERIC_BROWSER_PASS</pre>',
                          result.stdout, result.stdout[-6000:]+result.stderr[-2000:])


if __name__ == '__main__':
    unittest.main()
