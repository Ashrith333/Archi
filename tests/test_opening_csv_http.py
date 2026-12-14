"""Live local synthetic import/edit/restart and independent STEP jamb checks."""
import csv
import hashlib
import io
import json
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'archi'))
import app
from sample_drawing import sample
from test_layer_exports import read_step

class OpeningHTTP(unittest.TestCase):
    @contextmanager
    def serve(self,enabled):
        with patch.object(app,'OPENINGS_CSV_ENABLED',enabled), app.Server(('127.0.0.1',0),app.Handler) as server:
            server.data=self.store
            self.host='http://127.0.0.1:'+str(server.server_port)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                yield
            finally:
                server.shutdown()
                thread.join()

    def call(self,url,body=None,mime='application/json',method=None):
        if isinstance(body,dict):
            body=json.dumps(body).encode()
        with urlopen(Request(self.host+url,body,{'Content-Type':mime},method=method),timeout=90) as response:
            data=response.read()
            if response.headers.get_content_type()=='application/json':
                return json.loads(data)
            return data,response.headers

    def refuse(self,url,code,*args,**kwargs):
        with self.assertRaises(HTTPError) as exc:
            self.call(url,*args,**kwargs)
        with exc.exception as err:
            self.assertEqual(err.code,code)
            self.assertEqual(err.headers.get_content_type(),'application/json')
            self.assertNotIn('Content-Disposition',err.headers)

    def snapshot(self):
        return {p.relative_to(self.store):(p.stat().st_mtime_ns,hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None)
                for p in self.store.rglob('*')}

    def download(self,n):
        data,h=self.call(self.csv+'?revision='+str(n))
        self.assertEqual(h['Content-Type'],'text/csv; charset=utf-8')
        self.assertEqual(h['Content-Disposition'],f'attachment; filename="archi-r{n}-exterior-openings.csv"')
        self.assertEqual(h['Cache-Control'],'no-store')
        self.assertEqual(h['X-Content-Type-Options'],'nosniff')
        rows=list(csv.DictReader(io.StringIO(data.decode('utf-8'),newline=''),strict=True))
        self.assertEqual([r['mark'] for r in rows],['D01','W01'])
        for r in rows:
            self.assertEqual(r['revision'],str(n))
            self.assertEqual(r['source_kind'],'pdf')
            self.assertEqual(r['project_ref'],'project_'+self.pid)
        door=rows[0]
        c={1:1750,2:2050}[n]
        self.assertEqual(tuple(Decimal(door[k]) for k in ('center_mm','jamb_min_mm','jamb_max_mm')),(c,c-425,c+425))
        self.assertEqual(Decimal(rows[1]['head_above_ffl_mm']),1960)
        return data

    def test_revisions(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict('os.environ',{'STUDIO_ASTRA_VERIFY':'0'}):
            self.store=Path(tmp)/'store'
            self.store.mkdir()
            with self.serve(False):
                payload=(b'--archi-csv\r\nContent-Disposition: form-data; name="pdf"; filename="workshop.pdf"\r\n'
                         b'Content-Type: application/pdf\r\n\r\n'+sample()+b'\r\n--archi-csv--\r\n')
                initial=self.call('/api/projects',payload,'multipart/form-data; boundary=archi-csv')
                self.pid=initial['id']
                at='/api/projects/'+self.pid
                self.csv=at+'/export/openings-csv'
                self.assertNotIn('openings-csv',initial['export_formats'])
                self.refuse(self.csv+'?revision=1',404)
            with self.serve(True):
                self.assertIn('openings-csv',self.call(at)['export_formats'])
                before=self.snapshot()
                one=self.download(1)
                self.assertEqual(before,self.snapshot())
                moved=self.call(at+'/edit',dict(opening='D01',delta_mm=300,revision=1))
                self.assertIn('openings-csv',moved['export_formats'])
                before=self.snapshot()
                self.assertEqual(one,self.download(1))
                two=self.download(2)
                self.assertNotEqual(one,two)
                for n,x in ((1,1750),(2,2050)):
                    step,_=self.call(at+f'/export/step?revision={n}&layers=south')
                    path=Path(tmp)/f'south-{n}.step'
                    path.write_bytes(step)
                    [(points,_)]=read_step(path)
                    self.assertEqual({a for a,b,z in points if z==2050},{x-425,x+425})
                for q in ('','?revision=','?revision=0','?revision=01','?revision=1&revision=2',
                          '?revision=1&layers=south','?layers=south','?revision=1&extra=1'):
                    self.refuse(self.csv+q,422)
                self.refuse(self.csv+'?revision=3',404)
                self.refuse(self.csv+'?revision=1',422,b'x',method='GET')
                self.refuse(self.csv+'?revision=1',404,{})
                self.assertEqual(before,self.snapshot())
                p=dict(id='P37',axis='x',start=750,end=5290,centerline=2170,thickness=137,height=2690)
                added=self.call(at+'/partitions',dict(revision=2,partition=p))
                self.assertNotIn('openings-csv',added['export_formats'])
                before=self.snapshot()
            with self.serve(True):
                self.refuse(self.csv+'?revision=3',422)
                self.assertNotIn('openings-csv',self.call(at)['export_formats'])
                for n,data in ((1,one),(2,two)):
                    self.assertIn('openings-csv',self.call(at+'?revision='+str(n))['export_formats'])
                    self.assertEqual(data,self.download(n))
            with self.serve(False):
                self.refuse(self.csv+'?revision=2',404)
                self.assertNotIn('openings-csv',self.call(at+'?revision=1')['export_formats'])
            self.assertEqual(before,self.snapshot())

if __name__=='__main__':
    unittest.main()
