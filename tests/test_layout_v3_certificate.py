from copy import deepcopy
from itertools import combinations
import unittest
from layout_v3_certificate import preview,InvalidBrief

def brief(side="south"):
    req=dict(unit="mm",revision=3,exterior_locked=True,keepouts=[],
       model=dict(length=8400,depth=7400,thickness=200,height=3000,slab=180,
                  openings=[dict(id="D01",wall=side,center=4200,width=1000,base=0,height=2200)]),
       rooms=[dict(id="Living",width=8000,height=3200,rotation="fixed"),
              dict(id="Studio",width=8000,height=3650,rotation="fixed")],
       divider=dict(thickness=150,door_width=960,door_height=2150),
       entry="D01",access=dict(width=900,height=2100))
    if side in ("east","west"):
        req["model"].update(length=7400,depth=8400)
        for r in req["rooms"]:r.update(width=r["height"],height=r["width"])
    return req

def window(center,width=200):
    return dict(id="W01",wall="west",center=center,width=width,base=900,height=1400)

class Certificate(unittest.TestCase):
    def test_each_orientation(self):
        for side in ("south","north","west","east"):
            req=brief(side)
            frozen=deepcopy(req)
            result=preview(req)
            self.assertEqual(result,preview(req))
            self.assertEqual(req,frozen)
            self.assertFalse(result["committed"] or result["native_verified"])
            self.assertEqual({tuple(a["entry_order"]) for a in result["candidates"]},
                             {("Living","Studio"),("Studio","Living")})
            for option in result["candidates"]:
                graph=deepcopy(option["candidate_model"])
                part,=graph.pop("partitions")
                self.assertEqual(graph,frozen["model"])
                rects=option["room_rects_xywh_mm"]
                for r in frozen["rooms"]:
                    self.assertEqual(rects[r["id"]][2:],[r["width"],r["height"]])
                outlines=[*rects.values(),option["reserved_wall_xywh_mm"]]
                self.assertEqual(sum(w*h for _,_,w,h in outlines),8000*7000)
                for x,y,w,h in outlines:
                    self.assertTrue(200<=x<x+w<=graph["length"]-200 and 200<=y<y+h<=graph["depth"]-200)
                for a,b in combinations(outlines,2):
                    self.assertTrue(any(min(a[i]+a[i+2],b[i]+b[i+2])<=max(a[i],b[i]) for i in range(2)))
                axis=0 if side in ("north","south") else 1
                run=1-axis
                self.assertEqual(part["axis"],"xy"[axis])
                self.assertEqual((part["start"],part["end"],part["thickness"]),(200,8200,150))
                self.assertEqual(part["centerline"],outlines[-1][run]+75)
                prism=option["clear_prism_xyzXYZ_mm"]
                self.assertEqual((prism[axis],prism[axis+3],prism[2],prism[5]),(3750,4650,0,2100))
                self.assertEqual((prism[run],prism[run+3]),(0,7200) if side in ("south","west") else (200,7400))
                for door in (part["doorway"],graph["openings"][0]):
                    self.assertTrue(door["center"]-door["width"]/2<=prism[axis]<
                        prism[axis+3]<=door["center"]+door["width"]/2 and door["height"]>=prism[5])
                for r in rects.values():
                    self.assertGreaterEqual(min(r[run]+r[run+2],prism[run+3])-max(r[run],prism[run]),900)
    def test_projected_band_refuses_only_one(self):
        req=brief()
        req["model"]["openings"].append(window(3650)) # y=3550 touches first divider
        result=preview(req)
        a,=result["candidates"]
        self.assertEqual(a["reserved_wall_xywh_mm"],[200,3850,8000,150])
        self.assertEqual(result["refused"][0]["entry_order"],["Living","Studio"])
    def test_refusals(self):
        for change in (lambda s:s.update(exterior_locked=False),lambda s:s.update(revision=0),
                       lambda s:s.update(unit="cm"),lambda s:s.update(keepouts=[{}]),
                       lambda s:s.update(entry="D02"),lambda s:s["model"].update(partitions=[]),
                       lambda s:s["model"]["openings"].append(window(3700,1000)),
                       lambda s:s["model"]["openings"][0].update(base=10),
                       lambda s:s["model"]["openings"][0].update(center=710),
                       lambda s:s["model"]["openings"][0].update(width=890),
                       lambda s:s["access"].update(height=2200),
                       lambda s:s["divider"].update(door_height=3000),
                       lambda s:s["divider"].update(door_width=8000),
                       lambda s:s["divider"].update(thickness=151),
                       lambda s:s["rooms"][0].update(width=7999),
                       lambda s:s["rooms"][0].update(id="ReservedWall"),
                       lambda s:s["rooms"][0].update(rotation="allow_90"),
                       lambda s:s["rooms"].append(dict(s["rooms"][0]))):
            req=brief()
            change(req)
            if req["model"]["openings"][0]["center"]==710:req["divider"].update(door_width=1020)
            with self.subTest(req=req),self.assertRaises(InvalidBrief):
                preview(req)
