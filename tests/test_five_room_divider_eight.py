"""Focused cap test on actual signed HTTP saves, unchanged archaeology and native geometry."""
import json
from hashlib import sha256
import unittest
from test_dxf import read_step
from test_ifc import bounds,volume,common_volume
import test_five_room_divider_repeat as helper

class Eight(unittest.TestCase):
    for name in ("request","setUp","launch","call","reject","snapshot","split"):
        locals()[name]=getattr(helper.Repeat,name)
    stop=staticmethod(helper.Repeat.stop)

    def test_signed_through_cap_exact_chain(self):
        server=self.launch()
        pid,at,_=self.split()
        original=self.call(at)
        self.assertEqual(original["project_features"]["north_divider_moves_remaining"],8)
        store=self.store/pid
        a,b=(at+"/five-room-divider/"+x for x in ("propose","apply"))
        moves=(420,-90,10,-10,15,-15,20,-20)
        expected=[]
        net=0
        for n,delta in enumerate(moves,3):
            op={"type":"courtyard_north_divider_move","base_revision":n,"delta_mm":delta}
            review=self.call(a,{"operation":op})
            revision=self.call(b,{"operation":op,"review_token":review["review_token"]})
            self.assertEqual(revision["revision"],n+1)
            net+=delta; expected.append(net)
            row=next(w for w in revision["model"]["walls"] if w["id"]=="room_divider_north_split")
            self.assertEqual(row["rect_mm"],[8040+net,9290,8220+net,12110])
            self.assertEqual(revision["model"]["portals"],original["model"]["portals"])
            self.assertEqual(revision["model"]["court"],original["model"]["court"])
            features=revision["project_features"]
            self.assertEqual(features["north_divider_moves_limit"],8)
            self.assertEqual(features["north_divider_moves_remaining"],10-n)
            self.assertEqual(features["north_divider_review"],n<10)
            record=json.loads((store/f"revision-{n+1}"/"revision.json").read_bytes())
            self.assertEqual(record["previous"]["revision"],n)
            self.assertEqual(record["split"]["revision"],3)
        after=self.snapshot()
        self.reject(a,{"operation":{"type":"courtyard_north_divider_move","base_revision":11,"delta_mm":1}},422)
        self.reject(b,{"operation":op,"review_token":review["review_token"]},422)
        self.assertEqual(self.snapshot(),after)
        self.stop(server);self.launch()
        self.assertEqual([r["revision"] for r in self.call(at+"/history")["revisions"]],list(range(11,0,-1)))
        latest=None; predecessor=None
        for n,net in zip(range(3,12),[0,*expected]):
            graph=self.call(at+"?revision="+str(n))
            self.assertEqual(next(w["rect_mm"][0] for w in graph["model"]["walls"] if w["id"]=="room_divider_north_split"),8040+net)
            file=(store/f"revision-{n}"/"revision.json").read_bytes()
            record=json.loads(file)
            if n==3: split=sha256(file).hexdigest()
            else:
                self.assertEqual(record["previous"],{"revision":n-1,"sha256":predecessor})
                self.assertEqual(record["split"],{"revision":3,"sha256":split})
            predecessor=sha256(file).hexdigest()
            native=self.call(at+"/export/step?revision="+str(n))
            self.assertEqual(sha256(native).hexdigest(),record["assets"]["model.step"])
            # Actual exact solid positions at every historical revision, including net +/- backtracking.
            body=read_step(native,self.folder)
            index={tuple(round(x,6) for x in bounds(s)):s for s in body}
            self.assertEqual(len(index),21)
            expected_wall=(8040+net,9290,0,8220+net,12110,3200)
            self.assertIn(expected_wall,index)
            for key,shape in index.items():
                if n==3:continue
                if key==expected_wall:continue
                self.assertAlmostEqual(volume(shape)+volume(first[key])-2*common_volume(shape,first[key]),0,delta=.001)
            if n==3:first=index
        self.assertEqual(self.snapshot(),after)
