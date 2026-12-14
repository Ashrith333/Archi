"""Independent local tests: explicit L R1 native seal and one atomic R2."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest

from OCP.BRepCheck import BRepCheck_Analyzer
from measured_l_app import isolated_store
from measured_l_v2_store import Archive, bundle, unpack, LIMIT
from test_measured_l_experimental import call
from test_dxf import read_step
import test_ifc as native

APP=Path(__file__).resolve().parents[1]/"archi"/"measured_l_v2_app.py"
V2="/measured-l-v2"
SOURCE={
    "units":"mm","outer":[(870,-430),(10170,-430),(10170,3370),(6330,3370),(6330,7170),(870,7170)],
    "inner":[(1080,-220),(9960,-220),(9960,3160),(6120,3160),(6120,6960),(1080,6960)],
    "outer_closed":True,"inner_closed":True,"thickness":210,"height":3020,"slab":174,
}
PART={"axis":"x","start_mm":820,"end_mm":4470,"centerline_mm":4990,"thickness_mm":121,"height_mm":2485}
ASK={"revision":1,"partition":PART}


def snapshot(store):
    return {p.name:p.read_bytes() for p in store.iterdir()}


class MeasuredLV2(unittest.TestCase):
    def process(self,store):
        p=subprocess.Popen([sys.executable,str(APP),"--data",str(store)],stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,text=True)
        self.addCleanup(self.stop,p)
        address=p.stdout.readline().strip()
        self.assertTrue(address.startswith("http://127.0.0.1:"),address or p.stderr.read())
        return p,address

    @staticmethod
    def stop(p):
        if p.poll() is None:p.terminate();p.wait(timeout=15)
        p.stdout.close()
        p.stderr.close()

    def create(self,address,store):
        initial=snapshot(store)
        c=call(address,V2+"/review",SOURCE)
        self.assertEqual(c[0],200)
        self.assertEqual(snapshot(store),initial)
        offer=json.loads(c[1])
        confirm={"measurements":SOURCE,"ticket":offer["ticket"]}
        c=call(address,V2+"/create",confirm)
        self.assertEqual(c[0],201)
        persisted=snapshot(store)
        self.assertEqual(call(address,V2+"/create",confirm)[0],200)
        self.assertEqual(snapshot(store),persisted)
        pid=json.loads(c[1])["id"]
        return V2+"/p/"+pid, pid

    def preview(self,url,at,ask=ASK):
        response=call(url,at+"/interior/propose",ask)
        self.assertEqual(response[0],200,response[1])
        q=json.loads(response[1])
        self.assertFalse(q["committed"])
        return q

    def test_exact_sealed_native_r1_and_r2_archive_restart_no_writes_before_save(self):
        with TemporaryDirectory() as temp:
            store=Path(temp)/"v2"
            proc,url=self.process(store)
            self.assertEqual(call(url,"/")[0],404)
            self.assertEqual(call(url,V2+"/app.js")[0],404)
            self.assertEqual(call(url,"/measured-l-shell/")[0],404)
            at,pid=self.create(url,store)
            existing=snapshot(store)
            def art(rev,ext):
                reply=call(url,at+f"/r/{rev}/"+ext)
                self.assertEqual(reply[0],200,reply[1])
                return reply[1]
            r1,dxf=art(1,"step"),art(1,"plan-dxf")
            self.assertEqual(art(1,"step"),r1)
            self.assertEqual(call(url,at+"/r/2/step")[0],404)
            for invalid in (
                {**PART,"end_mm":6900}, {**PART,"start_mm":210},
                {**PART,"height_mm":3021}, {**PART,"thickness_mm":120.5},
            ):
                self.assertEqual(call(url,at+"/interior/propose",{"revision":1,"partition":invalid})[0],422)
            draft=self.preview(url,at)
            reviewed=draft["review"]
            self.assertEqual(reviewed["change"],{"bounds_mm":[820,4929.5,0,4470,5050.5,2485],
                                 "layer":"interior_partition_p01","added_mm3":1097500250,
                                 "removed_mm3":0,"origin_mm":[870,-430]})
            packet={**ASK,"ticket":draft["ticket"]}
            self.assertEqual(call(url,at+"/interior/apply",{**packet,
                              "partition":{**PART,"end_mm":4469}})[0],422)
            self.assertEqual(call(url,at+"/interior/cancel",packet)[0],200)
            self.assertEqual(call(url,at+"/interior/apply",packet)[0],422)
            self.assertEqual(snapshot(store),existing)
            new=self.preview(url,at)
            packet={**ASK,"ticket":new["ticket"]}
            self.stop(proc)
            proc,url=self.process(store)
            self.assertEqual(call(url,at+"/interior/apply",packet)[0],422)
            self.assertEqual(snapshot(store),existing)
            draft=self.preview(url,at)
            packet={**ASK,"ticket":draft["ticket"]}
            self.assertEqual(call(url,at+"/interior/apply",packet)[0],201)
            self.assertEqual(call(url,at+"/interior/apply",packet)[0],409)
            self.assertEqual(call(url,at+"/interior/propose",ASK)[0],409)
            self.assertEqual(call(url,at+"/interior/propose",{**ASK,"revision":2})[0],409)
            self.assertEqual(call(url,at+"/r/2/plan-dxf")[0],404)
            state=snapshot(store)
            self.assertEqual({name:state[name] for name in existing},existing)
            self.assertEqual(set(state)-set(existing),{pid+".r2.json"})
            self.assertEqual(art(1,"step"),r1)
            self.assertEqual(art(1,"plan-dxf"),dxf)
            r2=art(2,"step")
            old=read_step(r1,Path(temp)); new=read_step(r2,Path(temp))
            self.assertEqual((len(old),len(new)),(2,3))
            self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in new))
            truth=native.box(820,4929.5,0,4470,5050.5,2485)
            self.assertAlmostEqual(native.volume(truth),1097500250,delta=1)
            for original in [*old,truth]:
                expected,=[v for v in new if all(abs(a-b)<.01
                            for a,b in zip(native.bounds(original),native.bounds(v)))]
                common=native.common_volume(original,expected)
                self.assertAlmostEqual(common,native.volume(original),delta=1)
                self.assertAlmostEqual(common,native.volume(expected),delta=1)
            self.assertAlmostEqual(sum(native.common_volume(a,b) for i,a in enumerate(new) for b in new[i+1:]),0,delta=1)
            self.stop(proc)
            proc,url=self.process(store)
            self.assertEqual(art(1,"step"),r1); self.assertEqual(art(1,"plan-dxf"),dxf); self.assertEqual(art(2,"step"),r2)
            self.assertEqual(json.loads(call(url,at+"/history")[1]),
                             {"id":pid,"current_revision":2,"revisions":[1,2]})
            self.assertEqual(snapshot(store),state)

    def test_cross_process_competing_signed_edits_only_one_commits(self):
        with TemporaryDirectory() as temp:
            store=Path(temp)/"v2"
            _,u=self.process(store)
            at,pid=self.create(u,store)
            _,v=self.process(store)
            initial=snapshot(store)
            candidates=[(u,ASK),(v,{**ASK,"partition":{**PART,"centerline_mm":5150}})]
            commands=[(url,{**query,"ticket":self.preview(url,at,query)["ticket"]})
                      for url,query in candidates]
            gate=threading.Barrier(2)
            def apply(item):
                url,payload=item
                gate.wait(timeout=5)
                return call(url,at+"/interior/apply",payload)
            with ThreadPoolExecutor(2) as jobs:
                results=list(jobs.map(apply,commands))
            self.assertCountEqual([r[0] for r in results],[201,409])
            now=snapshot(store)
            self.assertEqual({n:now[n] for n in initial},initial)
            self.assertEqual(set(now)-set(initial),{pid+".r2.json"})
            winner=json.loads(next(r[1] for r in results if r[0]==201))
            for url in (u,v):
                self.assertEqual(json.loads(call(url,at+"/r/2/model")[1]),winner)
                self.assertEqual(call(url,at+"/r/1/step")[1],unpack(initial[pid+".r1.json"],{"step","plan-dxf"})[1]["step"])

    def test_archive_refuses_old_store_unsafe_entries_corrupt_bundle_and_oversize(self):
        with TemporaryDirectory() as temp:
            root=Path(temp)
            old=root/"old"
            isolated_store(old)
            baseline=snapshot(old)
            with self.assertRaises(ValueError): Archive(old)
            self.assertEqual(snapshot(old),baseline)
            loose=root/"loose";loose.mkdir(mode=0o755)
            with self.assertRaises(ValueError): Archive(loose)
            alias=root/"alias";alias.symlink_to(old,target_is_directory=True)
            with self.assertRaises(ValueError): Archive(alias)
            path=root/"test"
            archive=Archive(path)
            try:
                name="a"*32+".r1.json"
                link=path/name
                link.symlink_to(old/"measured-l-store-v1.json")
                with self.assertRaises(ValueError): archive.read(name)
                link.unlink()
                with self.assertRaises(ValueError): archive.publish(name,b"z"*(LIMIT+1))
                mock=bundle({"example":"unused"},{"plan-dxf":b"abc"})
                broken=mock.replace(b"YWJj",b"YWJk")
                from measured_l_app import InputError
                with self.assertRaises(InputError): unpack(broken,{"plan-dxf"})
                self.assertNotIn(name,snapshot(path))
                with ThreadPoolExecutor(2) as jobs:
                    accepted=list(jobs.map(lambda v:archive.publish(name,v),[b"first",b"second"]))
                self.assertCountEqual(accepted,[True,False])
                self.assertIn(archive.read(name),(b"first",b"second"))
                self.assertFalse(archive.publish(name,b"third"))
            finally:
                archive.close()
            (path/"foreign.json").write_text("{}")
            with self.assertRaises(ValueError): Archive(path)
