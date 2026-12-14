"""Archived R2→R3 manual normal-axis movement under the unchanged locked shell."""
import json
from pathlib import Path
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
import unittest

from OCP.BRepCheck import BRepCheck_Analyzer
from measured_l_v2_store import Archive, bundle, unpack
import test_measured_l_v2_experimental as lv
V2, ASK, PART, snapshot=lv.V2,lv.ASK,lv.PART,lv.snapshot
from test_measured_l_experimental import call
from test_dxf import read_step
import test_ifc as native

MOVE={"revision":2,"centerline_mm":5070}
SWAP=3650*2485*80
GROSS=1097500250


class MeasuredLMove(unittest.TestCase):
    process=lv.MeasuredLV2.process
    stop=staticmethod(lv.MeasuredLV2.stop)
    create=lv.MeasuredLV2.create
    preview=lv.MeasuredLV2.preview

    def add_partition(self,url,at):
        preview=self.preview(url,at)
        code,out,_=call(url,at+"/interior/apply",{**ASK,"ticket":preview["ticket"]})
        self.assertEqual(code,201,out)
        return json.loads(out)

    def step(self,out,rev,center):
        solids=read_step(rev,out)
        self.assertEqual(len(solids),3)
        self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in solids))
        bound=lambda shape:tuple(round(v,3) for v in native.bounds(shape))
        indexed={bound(s):s for s in solids}
        expected=(820,center-60.5,0,4470,center+60.5,2485)
        part=indexed.pop(expected)
        target=native.box(*expected)
        self.assertAlmostEqual(native.volume(part),GROSS,delta=1)
        self.assertAlmostEqual(native.common_volume(part,target),GROSS,delta=1)
        return part,indexed

    def test_immutable_move_cancellation_sealed_parent_restart_native_and_history(self):
        with TemporaryDirectory() as d:
            root=Path(d);store=root/"l-store"
            p,url=self.process(store)
            at,pid=self.create(url,store)
            self.assertEqual(call(url,at+"/interior/propose",MOVE)[0],409)
            r2=self.add_partition(url,at)
            before=snapshot(store)
            step=lambda rev:call(url,at+f"/r/{rev}/step")[1]
            r1,previous=step(1),step(2)
            for target in (4990,5070.5, True, 7400, 270, 0):
                self.assertEqual(call(url,at+"/interior/propose",{**MOVE,"centerline_mm":target})[0],422)
            self.assertEqual(call(url,at+"/interior/propose",{**MOVE,"axis":"x"})[0],422)
            bad=self.preview(url,at,MOVE)
            self.assertEqual((bad["kind"],bad["revision"],bad["committed"]),
                             ("measured_l_partition_move_review",2,False))
            result=bad["review"]
            self.assertEqual(result["partition"],{**PART,"centerline_mm":5070})
            self.assertEqual(result["change"],{"bounds_mm":[820,5009.5,0,4470,5130.5,2485],
                "layer":"interior_partition_p01","from_centerline_mm":4990,"to_centerline_mm":5070,
                "delta_mm":80,"normal_axis":"y","origin_mm":[870,-430],"added_mm3":SWAP,"removed_mm3":SWAP})
            signed={**MOVE,"ticket":bad["ticket"]}
            self.assertEqual(call(url,at+"/interior/apply",{**signed,"centerline_mm":5071})[0],422)
            self.assertEqual(call(url,at+"/interior/cancel",signed)[0],200)
            self.assertEqual(call(url,at+"/interior/apply",signed)[0],422)
            self.assertEqual(snapshot(store),before)
            ticket=self.preview(url,at,MOVE)["ticket"]
            self.stop(p);p,url=self.process(store)
            self.assertEqual(call(url,at+"/interior/apply",{**MOVE,"ticket":ticket})[0],422)
            self.assertEqual(snapshot(store),before)
            ticket=self.preview(url,at,MOVE)["ticket"]
            # Simulate an offline, same-owner replacement with different but
            # syntactically valid sealed bytes. The model is unchanged; the
            # preview still cannot authorize this different exact parent.
            parent_path=store/(pid+".r2.json")
            original=parent_path.read_bytes()
            doc,files=unpack(original,{"step"})
            parent_path.write_bytes(bundle(doc,{"step":files["step"].replace(
                b"END-ISO-10303-21;",b"/* changed archive metadata */\nEND-ISO-10303-21;")}))
            tampered=snapshot(store)
            self.assertEqual(call(url,at+"/interior/apply",{**MOVE,"ticket":ticket})[0],422)
            self.assertEqual(snapshot(store),tampered)
            parent_path.write_bytes(original)
            self.assertEqual(snapshot(store),before)
            ticket=self.preview(url,at,MOVE)["ticket"]
            code,raw,_=call(url,at+"/interior/apply",{**MOVE,"ticket":ticket})
            self.assertEqual(code,201,raw)
            r3=json.loads(raw)
            self.assertEqual((r3["revision"],r3["parent_revision"],r3["id"],r3["exterior_locked"]),
                             (3,2,pid,True))
            self.assertEqual(r3["partition"],{**r2["partition"],"centerline_mm":5070})
            self.assertEqual(r3["inputs_sha256"],r2["inputs_sha256"])
            self.assertEqual(r3["measurements"],r2["measurements"])
            self.assertEqual(call(url,at+"/interior/apply",{**MOVE,"ticket":ticket})[0],409)
            self.assertEqual(call(url,at+"/interior/propose",MOVE)[0],409)
            self.assertEqual(call(url,at+"/interior/propose",{**MOVE,"revision":3})[0],409)
            self.assertEqual(call(url,at+"/r/3/plan-dxf")[0],404)
            after=snapshot(store)
            self.assertEqual({k:after[k] for k in before},before)
            self.assertEqual(set(after)-set(before),{pid+".r3.json"})
            latest=step(3)
            old,prior=self.step(root,previous,4990)
            new,now=self.step(root,latest,5070)
            shared=native.common_volume(old,new)
            for part in (old,new): self.assertAlmostEqual(native.volume(part)-shared,SWAP,delta=1)
            self.assertEqual(prior.keys(),now.keys())
            for key in prior:
                common=native.common_volume(prior[key],now[key])
                self.assertAlmostEqual(native.volume(prior[key]),common,delta=1)
                self.assertAlmostEqual(native.volume(now[key]),common,delta=1)
            self.stop(p);p,url=self.process(store)
            self.assertEqual(step(1),r1)
            self.assertEqual(step(2),previous)
            self.assertEqual(step(3),latest)
            self.assertEqual(call(url,at+"/step")[1],latest)
            self.assertEqual(json.loads(call(url,at+"/history")[1]),
                             {"id":pid,"current_revision":3,"revisions":[1,2,3]})
            self.assertEqual(snapshot(store),after)

    def test_competing_processes_one_r3_and_unknown_orphan_fails(self):
        with TemporaryDirectory() as d:
            store=Path(d)/"l-store"
            p,u=self.process(store)
            at,pid=self.create(u,store);self.add_partition(u,at)
            q,v=self.process(store)
            before=snapshot(store)
            candidates=[(u,MOVE),(v,{**MOVE,"centerline_mm":5110})]
            signed=[(url,{**request,"ticket":self.preview(url,at,request)["ticket"]}) for url,request in candidates]
            gate=threading.Barrier(2)
            def apply(item):
                url,packet=item
                gate.wait(timeout=5)
                return call(url,at+"/interior/apply",packet)
            with ThreadPoolExecutor(2) as jobs:
                results=list(jobs.map(apply,signed))
            self.assertCountEqual([r[0] for r in results],[201,409])
            self.assertEqual({n:snapshot(store)[n] for n in before},before)
            self.assertEqual(set(snapshot(store))-set(before),{pid+".r3.json"})
            self.stop(p);self.stop(q)
            (store/(pid+".r2.json")).unlink()
            with self.assertRaisesRegex(ValueError,"orphan"):
                Archive(store)
