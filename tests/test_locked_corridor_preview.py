"""Contract only. These checks do not load native libraries or the product server."""
import unittest
from copy import deepcopy
from locked_corridor_preview import capability, prepare
from locked_layout_preview import capability as two_room
from layout_alternatives import InvalidBrief

BRIEF=("Rectangular shell 6.35 m by 8.2 m; walls 200 mm thick and 3.1 m high; slab 180 mm thick; "
       "door D01 on south wall, center 950 mm, width 1100 mm, height 2300 mm, sill 0 mm; "
       "window W01 on east wall, center 2550 mm, width 150 mm, height 900 mm, sill 1250 mm")
BAYS=[dict(id="Living",run=2700,station=1300),dict(id="Guest",run=2500,station=3900),
      dict(id="Study",run=2300,station=6600)]

def fixture():
    shell=dict(length=6350,depth=8200,thickness=200,height=3100,slab=180,
           openings=[dict(id="D01",wall="south",center=950,width=1100,height=2300,base=0),
                     dict(id="W01",wall="east",center=2550,width=150,height=900,base=1250)])
    initial=dict(id="b"*32,model=shell,revision=1,operation=dict(type="import"),
                 source=dict(kind="brief",method="deterministic-written-brief-v1",sha256="a"*64))
    head=dict(deepcopy(initial),revision=2,policy=dict(exterior_locked=True),
              operation=dict(type="rules_update",exterior_locked=True))
    body=dict(revision=2,fingerprint=capability(head)["fingerprint"],entry="D01",bays=deepcopy(BAYS))
    return head,initial,body

class CorridorContract(unittest.TestCase):
    def test_declared_order_only(self):
        head,prior,body=fixture()
        before=deepcopy((head,prior,body))
        self.assertNotEqual(two_room(head)["fingerprint"],body["fingerprint"])
        option=prepare(head,prior,body)
        self.assertEqual(option["entry_order"],["Living","Guest","Study"])
        self.assertEqual(option["trunk"],[500,0,0,1400,8000,2100])
        self.assertEqual(option["dividers"],[[1850,2900,6150,3050],[1850,5550,6150,5700]])
        self.assertEqual([r["void"] for r in option["openings"]],
            [[1700,y,0,1850,y+1000,2200] for y in (1000,3600,6300)])
        self.assertEqual((head,prior,body),before)
        body["bays"][0].update(id="Study",run=2300)
        body["bays"][2].update(id="Living",run=2700)
        with self.assertRaisesRegex(InvalidBrief,"exterior aperture"):
            prepare(head,prior,body)

    def test_no_foreign_or_ambiguous_geometry(self):
        for change in [lambda h,p,b:h.update(current_revision=3),
                       lambda h,p,b:h.update(id="c"*32),
                       lambda h,p,b:h.update(lineage_read_only=True),
                       lambda h,p,b:h["policy"].update(exterior_locked=False),
                       lambda h,p,b:h["model"].update(partitions=[]),
                       lambda h,p,b:h["source"].update(kind="ifc"),
                       lambda h,p,b:h["source"].pop("method"),
                       lambda h,p,b:p["source"].update(sha256="f"*64),
                       lambda h,p,b:p["model"].update(depth=8201),
                       lambda h,p,b:b.update(fingerprint=two_room(h)["fingerprint"]),
                       lambda h,p,b:b.update(revision=1),
                       lambda h,p,b:b.update(entry="W01"),
                       lambda h,p,b:b.update(locked_solids=[]),
                       lambda h,p,b:b.update(model=h["model"]),
                       lambda h,p,b:b.update(save=True),
                       lambda h,p,b:b["bays"].pop(),
                       lambda h,p,b:b["bays"][0].update(run=2701),
                       lambda h,p,b:b["bays"][0].update(station=2500),
                       lambda h,p,b:b["bays"][0].update(station=3901),
                       lambda h,p,b:b["bays"][1].update(id="guest!"),
                       lambda h,p,b:b["bays"][1].update(id="living"),
                       lambda h,p,b:b["bays"][1].update(id="D9004"),
                       lambda h,p,b:b["bays"][1].update(station=1.25)]:
            h,p,b=fixture();change(h,p,b)
            with self.subTest(change=change),self.assertRaises(InvalidBrief):
                prepare(h,p,b)

    def test_eligibility(self):
        for update in [dict(wall="east"),dict(center=5000),dict(base=1),dict(id="D9002"),
                       dict(width=850),dict(height=1900)]:
            h,_,_=fixture();h["model"]["openings"][0].update(update)
            self.assertIsNone(capability(h))
        h,_,_=fixture()
        h["model"]["openings"].append(dict(h["model"]["openings"][0],wall="north",id="D02"))
        self.assertIsNone(capability(h))
