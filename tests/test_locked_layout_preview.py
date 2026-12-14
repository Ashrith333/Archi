from copy import deepcopy
import unittest
from locked_layout_preview import capability,prepare,InvalidBrief

BRIEF=("Rectangular shell 8.4 m by 7.4 m; walls 200 mm thick and 3 m high; slab 180 mm thick; "
       "door D01 on south wall, center 4.2 m, width 1000 mm, height 2200 mm, sill 0 mm; "
       "window W07 on west wall, center 3.65 m, width 200 mm, height 900 mm, sill 1400 mm")
ARGS=dict(first="Living",second="Studio",first_depth=3200,second_depth=3650,
          thickness=150,door_width=960,door_height=2150,path_width=900,path_height=2100)
def packet(head):
    return dict(ARGS,revision=2,entry="D01",fingerprint=capability(head)["fingerprint"])

def fixture():
    m=dict(length=8400.,depth=7400.,thickness=200.,height=3000.,slab=180.,
           openings=[dict(id="D01",wall="south",center=4200.,width=1000.,height=2200.,base=0.),
                     dict(id="W07",wall="west",center=3650.,width=200.,height=900.,base=1400.)])
    initial=dict(id="a"*32,model=m,revision=1,operation=dict(type="import"),
                 source=dict(kind="brief",method="deterministic-written-brief-v1",sha256="a"*64))
    locked=dict(deepcopy(initial),revision=2,policy=dict(exterior_locked=True),
                operation=dict(type="rules_update",exterior_locked=True))
    return locked,initial,packet(locked)

class Contract(unittest.TestCase):
    def test_locked_two_orders(self):
        head,prior,request=fixture()
        snapshot=deepcopy((head,prior,request))
        study=prepare(head,prior,request)
        opt,=study["candidates"]
        self.assertEqual(opt["entry_order"],["Studio","Living"])
        self.assertEqual(opt["clear_prism_xyzXYZ_mm"],[3750,0,0,4650,7200,2100])
        self.assertEqual(len(study["refused"]),1)
        self.assertEqual(len(prepare(head,prior,dict(request,first_depth=2600,second_depth=4250))["candidates"]),2)
        self.assertEqual((head,prior,request),snapshot)

    def test_binding(self):
        for mutate in (lambda h,p,b:h.update(id="c"*32),lambda h,p,b:h.update(current_revision=3),
            lambda h,p,b:p["source"].update(sha256="f"*64),lambda h,p,b:h.update(lineage_read_only=True),
            lambda h,p,b:h["policy"].update(exterior_locked=False),lambda h,p,b:h["model"].update(slab=181.2),
            lambda h,p,b:b.update(entry="W07"),lambda h,p,b:b.update(model={}),
            lambda h,p,b:b.update(path_width=1001),lambda h,p,b:b.update(thickness=151),
            lambda h,p,b:b.update(first="studio"),lambda h,p,b:b.update(revision=True)):
            head,prior,body=fixture();mutate(head,prior,body)
            with self.subTest(body=body),self.assertRaises(InvalidBrief):
                prepare(head,prior,body)
