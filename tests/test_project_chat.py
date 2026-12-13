"""Black-box project persistence, review and exact geometry on synthetic CAD."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from urllib.error import HTTPError

import test_ifc as q
from test_dxf import read_step

BRIEF=('Rectangular shell 8.15 m by 5.34 m; walls 217 mm thick and 3.14 m high; '
       'slab 182 mm thick; door D31 on south wall, center 2.18 m, width 912 mm, '
       'height 2065 mm, sill 0 mm; window W42 on east wall, center 3.05 m, '
       'width 1135 mm, height 1110 mm, sill 845 mm')


class ProjectChatWorkflow(unittest.TestCase):
    request=q.IfcWorkflow.request

    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder=Path(folder.name)
        self.store=self.folder/'projects'
        self.store.mkdir(mode=0o700)

    def launch(self):
        app=Path(__file__).resolve().parents[1]/'archi'/'app.py'
        server=subprocess.Popen([sys.executable,str(app),'--port','0','--data',str(self.store)],
                                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
        self.addCleanup(self.stop,server)
        startup=server.stdout.readline().strip()
        self.assertIn('http://127.0.0.1:',startup)
        self.origin=startup.split()[-1]
        return server

    @staticmethod
    def stop(server):
        if server.poll() is None:
            server.terminate()
            try: server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=15)
        server.stdout.close()

    def call(self,route,body=None):
        return self.request(route,body)[0]

    def reject(self,route,body,status):
        with self.assertRaises(HTTPError) as e:
            self.call(route,body)
        self.assertEqual(e.exception.code,status,e.exception.read())

    def snapshot(self):
        return {str(p.relative_to(self.store)):hashlib.sha256(p.read_bytes()).digest()
                for p in self.store.rglob('*') if p.is_file()}

    def check_step(self,at,rev,center):
        solids=read_step(self.call(at+f'/export/step?revision={rev}'),self.folder)
        self.assertEqual(len(solids),5)
        self.assertTrue(all(q.BRepCheck_Analyzer(s,True).IsValid() for s in solids))
        door=q.box(center-456,0,0,center+456,217,2065)
        south=q.cut(q.box(0,0,0,8150,217,3140),door)
        north=q.box(0,5123,0,8150,5340,3140)
        west=q.box(0,217,0,217,5123,3140)
        window=q.box(7933,2482.5,845,8150,3617.5,1955)
        east=q.cut(q.box(7933,217,0,8150,5123,3140),window)
        slab=q.box(0,0,-182,8150,5340,0)
        for expected in (south,north,west,east,slab):
            matches=[s for s in solids if all(abs(a-b)<.01 for a,b in zip(q.bounds(s),q.bounds(expected)))]
            self.assertEqual(len(matches),1)
            shared=q.common_volume(matches[0],expected)
            self.assertAlmostEqual(shared,q.volume(expected),delta=1)
            self.assertAlmostEqual(shared,q.volume(matches[0]),delta=1)
        self.assertAlmostEqual(sum(q.common_volume(s,door) for s in solids),0,delta=1)

    def test_same_project_multiturn_reopen_approved_revision_geometry(self):
        server=self.launch()
        project=self.call('/api/projects/from-brief',{'brief':BRIEF})
        twin=self.call('/api/projects/from-brief',{'brief':BRIEF})
        pid=project['id']
        at='/api/projects/'+pid
        chat=at+'/chat'
        self.assertIsNone(self.call(chat)['context'])
        initial=self.snapshot()
        self.reject(chat+'/propose',{'revision':1,'instruction':'Move it another 95 mm east'},422)
        self.reject(chat+'/propose',{'revision':1,'instruction':'Move D31 15 mm north'},422)
        self.reject(chat+'/propose',{'revision':1,'instruction':'Move D31 20 m east'},422)
        prompt='  PlEaSe MOVE D31 32.75 cm east.  '
        body={'revision':1,'instruction':prompt}
        proposal=self.call(chat+'/propose',body)
        self.assertEqual((proposal['id'],proposal['revision'],proposal['committed']),(pid,1,False))
        self.assertEqual(proposal['operation']['delta_mm'],327.5)
        first={**body,'proposal_token':proposal['proposal_token']}
        self.reject(chat+'/apply',body,422)
        self.reject(chat+'/apply',{**first,'instruction':prompt.strip()},422)
        self.reject('/api/projects/'+twin['id']+'/chat/apply',first,422)
        self.assertEqual(self.snapshot(),initial)
        def try_same_proposal():
            try: return self.call(chat+'/apply',first)
            except HTTPError as e: return e.code
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:try_same_proposal(),range(2)))
        self.assertIn(409,results)
        committed,=[r for r in results if isinstance(r,dict)]
        self.assertEqual((committed['id'],committed['revision']),(pid,2))
        fup='Move it another 85.25 mm east'
        body2={'revision':2,'instruction':fup}
        current=self.snapshot()
        pending=self.call(chat+'/propose',body2)
        self.assertEqual(pending['operation']['from_mm'],2507.5)
        self.assertEqual(pending['operation']['to_mm'],2592.75)
        self.assertEqual(self.snapshot(),current)
        self.stop(server)
        self.launch()
        reopened=self.call(chat)
        self.assertEqual((reopened['id'],reopened['current_revision']),(pid,2))
        self.assertTrue(reopened['complete'])
        self.assertIsNotNone(reopened['context'])
        self.assertIn(proposal['summary'],[t['summary'] for t in reopened['turns']])
        self.reject(chat+'/apply',{**body2,'proposal_token':pending['proposal_token']},422)
        self.assertEqual(self.snapshot(),current)
        replacement=self.call(chat+'/propose',body2)
        edited=self.call(chat+'/apply',{**body2,'proposal_token':replacement['proposal_token']})
        self.assertEqual((edited['id'],edited['revision']),(pid,3))
        self.check_step(at,1,2180)
        self.check_step(at,2,2507.5)
        self.check_step(at,3,2592.75)
        compare=self.call(at+'/compare?from_revision=1&to_revision=3')
        for key in ('added_mm3','removed_mm3'):
            self.assertAlmostEqual(compare['totals'][key],412.75*217*2065,delta=1)
        later={'revision':3,'instruction':'Move it another 52.5 mm east'}
        stale=self.call(chat+'/propose',later)
        restored=self.call(at+'/restore',{'revision':1})
        self.assertEqual((restored['id'],restored['revision']),(pid,4))
        self.assertIsNone(self.call(chat)['context'])
        self.reject(chat+'/apply',{**later,'proposal_token':stale['proposal_token']},409)
        self.reject(chat+'/propose',{**later,'revision':4},422)
        self.check_step(at,4,2180)
        self.assertEqual(len(self.call('/api/projects')['projects']),2)
        for file in self.store.rglob('revision.json'):
            text=file.read_text()
            for secret in ('PlEaSe MOVE D31',fup,later['instruction'],first['proposal_token'],
                           replacement['proposal_token'],stale['proposal_token']):
                self.assertNotIn(secret,text)

    def test_interior_context_moves_only_its_host(self):
        self.launch()
        item=self.call('/api/projects/from-brief',{'brief':BRIEF})
        at='/api/projects/'+item['id']
        part=dict(id='P01',axis='y',start=900,end=4300,centerline=4200,thickness=130,
                  height=2600,doorway=dict(id='D32',center=2440,width=900,height=2100))
        current=self.call(at+'/partitions',{'revision':1,'partition':part})
        self.assertIsNone(self.call(at+'/chat')['context'])
        for rev,text,to_mm in [(2,'Move doorway D32 110 mm north',2550),
                               (3,'Move it another 90 mm south',2460)]:
            body={'revision':rev,'instruction':text}
            proposal=self.call(at+'/chat/propose',body)
            self.assertEqual(proposal['operation']['type'],'partition_doorway_move')
            self.assertEqual(proposal['operation']['to_mm'],to_mm)
            current=self.call(at+'/chat/apply',{**body,'proposal_token':proposal['proposal_token']})
            self.assertEqual((current['id'],current['revision']),(item['id'],rev+1))
            ctx=self.call(at+'/chat')['context']
            self.assertEqual((ctx['opening'],ctx['partition_id'],ctx['axis']),('D32','P01','y'))
        affected=self.call(at+'/compare?from_revision=2&to_revision=4')
        changed=[x for x in affected['layers'] if x['added_mm3'] or x['removed_mm3']]
        self.assertEqual([x['layer'] for x in changed],['partition_p01'])
        self.assertAlmostEqual(changed[0]['added_mm3'],20*130*2100,delta=1)
