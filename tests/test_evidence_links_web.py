"""Actual HTTP -> CLI -> SQLite reasoning-link acceptance and security."""
import http.client
import json
import os
from pathlib import Path
import select
import subprocess
import tempfile
import unittest
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
CLI = Path(os.environ.get('PA_VAULT_BIN', ROOT/'build/pa-vault')).resolve()
WEB = Path(os.environ.get('PA_VAULT_WEB_BIN', CLI.with_name('pa-vault-web')))


class EvidenceLinksWeb(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='pa-links-web-', dir=os.environ.get('TMPDIR'))
        self.addCleanup(self.tmp.cleanup)
        self.vault = Path(self.tmp.name)/'vault'
        self.a = self.cli('analysis','create','--title','A')['id']
        self.source = self.cli('create','--title','Source')['id']
        self.target = self.cli('create','--title','Target')['id']
        self.proc = subprocess.Popen([str(WEB),'--cli',str(CLI),'--vault',str(self.vault),'--port','0'],
                                     stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,cwd=ROOT)
        self.addCleanup(self.stop)
        ready,_,_ = select.select([self.proc.stdout],[],[],8)
        self.assertTrue(ready, 'Server did not announce port')
        self.port = int(self.proc.stdout.readline().strip().rstrip('/').rsplit(':',1)[1])
        self.token = self.req('/api/session')[1]['token']

    def stop(self):
        self.proc.terminate()
        self.proc.communicate(timeout=8)

    def cli(self,*args):
        p = subprocess.run([str(CLI),'--vault',str(self.vault),*args],capture_output=True,text=True,timeout=20)
        self.assertEqual(p.returncode,0,p.stderr)
        return json.loads(p.stdout)

    def req(self,path,method='GET',body=None,headers=None):
        conn = http.client.HTTPConnection('127.0.0.1',self.port,timeout=20)
        try:
            conn.request(method,path,body=body,headers=headers or {})
            res = conn.getresponse()
            return res.status,json.loads(res.read())
        finally:
            conn.close()

    def headers(self):
        return {'Origin':f'http://127.0.0.1:{self.port}','X-CSRF-Token':self.token,
                'Content-Type':'application/x-www-form-urlencoded'}

    def post(self,path,fields,headers=None):
        return self.req(path,'POST',urlencode(fields),self.headers() if headers is None else headers)

    def test_link_unlink_readback_history_and_scoped_list(self):
        fields = {'id':self.source,'to':self.target,'analysis':self.a}
        status,linked = self.post('/api/link',fields)
        self.assertEqual(status,200,linked)
        self.assertEqual(linked['leads_to'],[self.target])
        self.assertEqual(self.req('/api/show?'+urlencode({'id':self.source,'analysis':self.a})),(200,linked))
        self.assertEqual(next(e for e in self.req('/api/list?analysis='+self.a)[1] if e['id']==self.source),linked)
        before = self.cli('history',self.source)
        self.assertEqual(self.post('/api/link',fields),(200,linked))
        self.assertEqual(self.cli('history',self.source),before)
        status,unlinked = self.post('/api/unlink',fields)
        self.assertEqual(status,200,unlinked)
        self.assertEqual(unlinked['leads_to'],[])
        self.assertEqual(self.cli('show',self.source),unlinked)
        self.assertEqual(self.cli('history',self.source)[-1]['operation'],'unlink')

    def test_security_protections_and_field_validation_leave_state_unchanged(self):
        fields = {'id':self.source,'to':self.target,'analysis':self.a}
        before = self.cli('export')
        for path in ('/api/link','/api/unlink'):
            self.assertEqual(self.req(path+'?'+urlencode(fields))[0],405)
            valid = self.headers()
            for headers in ({}, {**valid,'Origin':'https://evil.example'},
                            {**valid,'X-CSRF-Token':'wrong'},
                            {**valid,'Sec-Fetch-Site':'cross-site'}):
                self.assertEqual(self.post(path,fields,headers)[0],403)
            for key in ('id','to','analysis'):
                for value in ('','--vault','../escape','a;sh','bad id','x'*201):
                    self.assertEqual(self.post(path,{**fields,key:value})[0],400,(key,value))
            self.assertEqual(self.post(path,{**fields,'command':'rm'})[0],400)
            self.assertEqual(self.post(path,{'id':self.source})[0],400)
            self.assertEqual(self.req(path,'POST',urlencode(fields)+'&to=duplicate',valid)[0],400)
            self.assertEqual(self.post(path+'?to=extra',fields)[0],400)
        self.assertEqual(self.cli('export'),before)

    def test_cross_analysis_missing_and_self_endpoints_fail_atomically(self):
        other = self.cli('analysis','create','--title','Other')['id']
        foreign = self.cli('create','--title','Foreign')['id']
        before = self.cli('export','--analysis',self.a)
        for path in ('/api/link','/api/unlink'):
            for source,target,scope in ((self.source,foreign,self.a),(foreign,self.target,self.a),
                                        (self.source,self.target,other),(self.source,'missing',self.a),
                                        (self.source,self.source,self.a)):
                status,error = self.post(path,{'id':source,'to':target,'analysis':scope})
                self.assertEqual(status,422,error)
        self.assertEqual(self.cli('export','--analysis',self.a),before)
        self.assertEqual(self.cli('analysis','current')['id'],other)


if __name__ == '__main__':
    unittest.main()
