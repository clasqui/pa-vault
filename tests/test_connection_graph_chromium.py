"""Real Chromium graph rendering/interaction checks; no browser packages required."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ChromiumGraphTests(unittest.TestCase):
    def test_graph_layout_focus_activation_and_bounded_scroll(self):
        chrome = next((shutil.which(name) for name in ('google-chrome', 'chromium', 'chromium-browser') if shutil.which(name)), None)
        if not chrome:
            self.skipTest('Chromium executable required')
        html = (ROOT / 'web/index.html').read_text()
        html = html.split("$('#searchForm').onsubmit")[0]
        fixture = r'''
try {
 const check=(value,message)=>{if(!value)throw Error(message)};
 analysis={id:'a',title:'Test'};
 allEvidence=[{id:'one',title:'One <literal>',leads_to:['two','three','two','missing']},{id:'two',title:'Two',leads_to:['one','three']},{id:'three',title:'Three'},{id:'unlinked',title:'Unlinked'}];
 renderConnections();
 const vertices=[...document.querySelectorAll('.connection-vertex')],edges=[...document.querySelectorAll('.connection-arrow')],viewport=document.querySelector('.connection-viewport');
 check(vertices.length===4&&edges.length===4,'Wrong cycle/branch/unlinked counts');
 check(edges.every(e=>e.getTotalLength()>0&&getComputedStyle(e).stroke!=='none'&&getComputedStyle(e).markerEnd.includes('connection-arrowhead')),'Edges must be visible with arrowheads');
 check(document.querySelectorAll('svg .connection-label')[0].textContent==='One <literal>','Unsafe or missing literal label');
 let opened;openEvidence=async id=>{opened=id};const one=vertices[0];one.focus();check(document.activeElement===one,'SVG node not focusable');
 for(const key of ['Enter',' ']){opened=null;one.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));check(opened==='one','Keyboard activation failed')}
 opened=null;one.dispatchEvent(new MouseEvent('click',{bubbles:true}));check(opened==='one','Click activation failed');
 const desktopWidth=document.documentElement.clientWidth;
 check(document.documentElement.scrollWidth<=desktopWidth,'Whole page overflows');
 check(viewport.clientHeight<=560&&getComputedStyle(viewport).overflowX==='auto','Viewport not bounded');
 // Exercise many nodes and narrow graph container, without shrinking the whole SVG.
 allEvidence=Array.from({length:24},(_,i)=>({id:'n'+String(i).padStart(2,'0'),title:'Finding '+i,leads_to:['n'+String((i+1)%24).padStart(2,'0')]}));renderConnections();
 const large=document.querySelector('.connection-viewport');large.style.width='280px';
 check(large.scrollWidth>large.clientWidth,'Graph should scroll horizontally');large.scrollLeft=120;check(large.scrollLeft===120,'Graph cannot scroll');
 check(document.documentElement.scrollWidth<=document.documentElement.clientWidth,'Large graph expands page');
 allEvidence=[{id:'single',title:'Solo',leads_to:['single','missing']}];renderConnections();
 check(document.querySelectorAll('.connection-vertex').length===1&&document.querySelectorAll('.connection-arrow').length===1,'Singleton/self-cycle should render finitely');
 check(!document.querySelector('svg').innerHTML.includes('NaN'),'Invalid single-node geometry');
 check(document.querySelector('.connection-node').textContent.includes('unavailable destination'),'Missing destination must remain in details');
 allEvidence=[];renderConnections();check(!document.querySelector('svg')&&document.querySelector('#main').textContent.includes('No evidence'),'Empty graph state');
 document.body.dataset.graphResult='PASS';
} catch(error) {document.body.dataset.graphResult='FAIL: '+error.message}
'''
        html += fixture + '</script></body></html>'
        with tempfile.TemporaryDirectory(prefix='graph-chromium-', dir=os.environ.get('TMPDIR')) as directory:
            page = Path(directory) / 'graph.html'
            page.write_text(html)
            for width in (1100, 390):
                with self.subTest(width=width):
                    result = subprocess.run([chrome, '--headless', '--no-sandbox', '--disable-gpu', '--no-proxy-server', '--disable-dev-shm-usage', '--user-data-dir='+str(Path(directory) / str(width)), '--window-size='+str(width)+',900', '--dump-dom', page.as_uri()], text=True, capture_output=True, timeout=40)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn('data-graph-result="PASS"', result.stdout, result.stdout[-5000:] + result.stderr[-1000:])


if __name__ == '__main__':
    unittest.main()
