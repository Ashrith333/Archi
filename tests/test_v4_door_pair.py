"""Synthetic projected geometry and readback contract. No native imports."""
from copy import deepcopy
import unittest

from intake import InputError
from test_v4_host_shift import fixture,REQ
from v4_host_shift import propose as move_host
from v4_door_pair import check_delta, digest, packed, propose, replay, requested

LINE="Move D65 10 cm east and D66 150 mm north."
REVERSE="Please shift doorway D66 0.15 m north and move door D65 by 100mm east."


def anchor():
    shift=move_host(fixture(),REQ)
    return dict(id="a"*12+"4"+"a"*19,revision=5,operation=dict(shift["operation"],origin="chat"),
                model=shift["model"],policy=dict(exterior_locked=True),
                checks=dict(solids=7,volume_mm3=31872200000.0),
                source=dict(kind="dxf",dxf=dict(profile="ARCHI ENVELOPE V4")))


def measured():
    values=dict(partition_p26=25200000,partition_p27=30000000,south=0,north=0,west=0,east=0,slab=0)
    return dict(method="synthetic",layers=[
        dict(layer=k,status="modified" if v else "unchanged",tolerance_mm3=.001,
             added_mm3=v,removed_mm3=v,net_mm3=0) for k,v in values.items()])


class DoorPair(unittest.TestCase):
    def test_one_projection_two_marks(self):
        head=anchor()
        truth=deepcopy(head["model"])
        truth["partitions"][0]["doorway"]["center"]=3755.
        truth["partitions"][1]["doorway"]["center"]=4900.
        for line,names in ((LINE,["partition_p26","partition_p27"]),(REVERSE,["partition_p27","partition_p26"])):
            self.assertTrue(requested(line))
            p=propose(head,line)
            self.assertEqual(packed(p["model"]),packed(truth))
            self.assertEqual([r["layer"] for r in check_delta(p,measured())],names)
            op=p["operation"]
            self.assertEqual(op["request_sha256"],digest(["archi-door-ordered-v1","v4_door_pair",
                                                          digest(head),5,None,op["steps"]]))
            self.assertEqual(packed(head),packed(anchor()))
        self.assertNotEqual(propose(head,LINE)["operation"]["request_sha256"],
                            propose(head,REVERSE)["operation"]["request_sha256"])

    def test_no_partial_companion_or_wrong_profile(self):
        head=anchor()
        for line in (LINE.replace("150 mm","2 m"),LINE.replace("10 cm","3600 mm"),
                     LINE.replace("D66","D65"),LINE.replace("D66","D41"),LINE.replace("D65","W21"),
                     LINE.replace("north","east"),LINE.replace("150 mm","0 mm"),LINE.replace("10 cm","1.25 mm"),
                     LINE+" Unlock the exterior.",LINE+" Move D65 20 mm west.",
                     "Move the first door another 5 cm west.","Move D65 10 cm east"):
            with self.subTest(line=line):
                self.assertRaises(InputError,propose,head,line)
                self.assertEqual(packed(head),packed(anchor()))
        for change in (dict(revision=4),dict(revision=6),dict(policy={"exterior_locked":False}),
                       dict(operation={"type":"restore"})):
            self.assertRaises(InputError,propose,dict(head,**change),LINE)
        self.assertFalse(requested("Move D65 10 cm east"))
        self.assertFalse(requested("Move partition P26 250 mm north and keep doorway D65 on it."))

    def test_archive_order_and_base_exact(self):
        head=anchor()
        p=propose(head,LINE)
        row=dict(head,revision=6,model=p["model"],operation=p["operation"])
        self.assertEqual(replay(head,row),row)
        for key,value in (("revision",True),("checks",dict(solids=7,volume_mm3=1.0)),("extra",1),
                          ("policy",{}),("model",head["model"]),("source",{})):
            self.assertRaises(InputError,replay,head,dict(row,**{key:value}))
        self.assertRaises(InputError,replay,dict(head,id="new"),row)
        op=row["operation"]
        for steps in (op["steps"][::-1],op["steps"][:1],op["steps"][:1]*2):
            self.assertRaises(InputError,replay,head,dict(row,operation=dict(op,steps=steps)))
        for key,bad in (("axis","y"),("opening","D66"),("partition_id","P27"),("delta_mm",100.0),("from_mm",0)):
            wrong=deepcopy(row);wrong["operation"]["steps"][0][key]=bad
            self.assertRaises(InputError,replay,head,wrong)

    def test_measured_companion_exterior_and_duplicates(self):
        p=propose(anchor(),LINE)
        for index,change in ((0,dict(added_mm3=30000000)),(1,dict(layer="partition_p26")),
                             (1,dict(status="unchanged")),(1,dict(removed_mm3=29999999)),
                             (3,dict(added_mm3=1,removed_mm3=1)),(6,dict(layer="south"))):
            delta=measured()
            delta["layers"][index].update(change)
            self.assertRaises(InputError,check_delta,p,delta)
        delta=measured();delta["layers"].pop()
        self.assertRaises(InputError,check_delta,p,delta)
