"""Sealed L History comparison with native reopen, exact area and separate volume."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from measured_l_v2_store import bundle, unpack
from test_measured_l_experimental import call
import test_measured_l_v2_experimental as fixture
import test_measured_l_v2_partition_move as move
import test_ifc as native


class MeasuredLHistoryCut(unittest.TestCase):
    process=fixture.MeasuredLV2.process
    stop=staticmethod(fixture.MeasuredLV2.stop)
    create=fixture.MeasuredLV2.create
    preview=fixture.MeasuredLV2.preview
    add_partition=move.MeasuredLMove.add_partition
    native_step=move.MeasuredLMove.step

    def rectangle(self,changed,truth):
        self.assertEqual(len(changed["regions"]),1)
        patch,=changed["regions"]
        loop,=patch["loops_mm"]
        x,y,X,Y=truth
        self.assertEqual(loop[0],loop[-1])
        self.assertEqual({tuple(c) for c in loop},{(x,y),(X,y),(x,Y),(X,Y)})
        expected=(X-x)*(Y-y)
        self.assertEqual((changed["area_mm2"],patch["area_mm2"]),(expected,expected))
        return expected

    def one_move(self,root,url,store,target):
        at,pid=self.create(url,store)
        endpoint=at+"/r2-r3-cut"
        self.assertEqual(call(url,endpoint)[0],404)
        self.add_partition(url,at)
        frozen2=fixture.snapshot(store)
        self.assertEqual(call(url,endpoint)[0],404)
        self.assertEqual(fixture.snapshot(store),frozen2)
        saved=lambda n,suffix:call(url,at+f"/r/{n}/"+suffix)[1]
        r1=saved(1,"step")
        r1plan=saved(1,"plan-dxf")
        previous=saved(2,"step")
        payload={"revision":2,"centerline_mm":target}
        preview=self.preview(url,at,payload)
        self.assertEqual(call(url,at+"/interior/apply",{**payload,"ticket":preview["ticket"]})[0],201)
        after=saved(3,"step")
        frozen=fixture.snapshot(store)
        code,raw,_=call(url,endpoint)
        self.assertEqual(code,200,raw)
        state=json.loads(raw)
        self.assertEqual((state["kind"],state["id"],state["from_revision"],state["to_revision"],state["layer"],
                          state["plane"],state["units"],state["volume_units"],state["committed"],state["exterior_locked_both"]),
                         ("measured_l_r2_r3_cut",pid,2,3,"interior_partition_p01",
                          {"axis":"z","coordinate_mm":500,"u_world_axis":"x","v_world_axis":"y"},
                          "mm2","mm3",False,True))
        self.assertEqual((state["from_centerline_mm"],state["to_centerline_mm"],state["normal_axis"]),
                         (4990,target,"y"))
        if target==5070:
            removed=(820,4929.5,4470,5009.5)
            added=(820,5050.5,4470,5130.5)
            area,volume=292000,725620000
        else:
            removed=(820,4929.5,4470,5050.5)
            added=(820,4039.5,4470,4160.5)
            area,volume=441650,1097500250
        old,others_before=self.native_step(root,previous,4990)
        new,others_after=self.native_step(root,after,target)
        for side,rect,before,afterward in (("removed",removed,old,new),("added",added,new,old)):
            self.assertEqual(self.rectangle(state[side],rect),area)
            self.assertEqual(state[side+"_volume_mm3"],volume)
            band=native.box(rect[0],rect[1],495,rect[2],rect[3],505)
            self.assertAlmostEqual(native.common_volume(before,band)/10,area,delta=.01)
            self.assertAlmostEqual(native.common_volume(afterward,band),0,delta=1)
        common=native.common_volume(old,new)
        if target==4100:
            self.assertAlmostEqual(common,0,delta=1)
        for b in (old,new):
            self.assertAlmostEqual(native.volume(b)-common,volume,delta=1)
        self.assertEqual(others_before.keys(),others_after.keys())
        for key,a in others_before.items():
            b=others_after[key]
            self.assertAlmostEqual(native.common_volume(a,b),native.volume(a),delta=1)
            self.assertAlmostEqual(native.volume(b),native.volume(a),delta=1)
        for wrong in (endpoint+"?from=3&to=2",endpoint.replace("r2-r3","r3-r2"),endpoint.replace(pid,"0"*32)):
            self.assertEqual(call(url,wrong)[0],404)
        self.assertEqual(call(url,endpoint,{"revision":2})[0],404)
        self.assertEqual((r1,r1plan,previous,after),(saved(1,"step"),saved(1,"plan-dxf"),saved(2,"step"),saved(3,"step")))
        self.assertEqual(fixture.snapshot(store),frozen)
        return at,pid,previous,raw

    def test_short_and_nonoverlapping_moves_and_independent_slice_proof(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            store=root/"archive"
            running,url=self.process(store)
            for center in (5070,4100):
                at,pid,old,raw=self.one_move(root,url,store,center)
                r3file=store/(pid+".r3.json")
                original=r3file.read_bytes()
                record,files=unpack(original,{"step"})
                # A correctly formatted bundle with its own matching asset hash,
                # but the wrong genuine native STEP for its typed record.
                r3file.write_bytes(bundle(record,{"step":old}))
                corrupt=fixture.snapshot(store)
                code,rejection,_=call(url,at+"/r2-r3-cut")
                self.assertEqual(code,422,rejection)
                self.assertIn(b"sealed STEP pair",rejection)
                self.assertEqual(fixture.snapshot(store),corrupt)
                r3file.write_bytes(original)
                self.assertEqual(call(url,at+"/r2-r3-cut")[1],raw)
            self.stop(running)
