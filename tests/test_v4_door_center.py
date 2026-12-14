"""Pure R6→R7 midpoint contract. No native imports or I/O."""
from copy import deepcopy
import unittest
from test_v4_door_pair import anchor,LINE,measured
from v4_door_pair import center_request,center,check_delta,propose,replay,CENTER,packed
from intake import InputError


def saved():
    head=anchor()
    pair=propose(head,LINE)
    return replay(head,dict(head,revision=6,model=pair["model"],operation=pair["operation"]))


class Midpoint(unittest.TestCase):
    def test_semantics_replay_native_delta_contract(self):
        head=saved()
        before=packed(head)
        for line,index,to,exchange in (
            ("Center D65",0,4500.,187740000),
            ("Center the doorway on partition P26.",0,4500.,187740000),
            ("Could you centre the door on the longer divider?",0,4500.,187740000),
            ("Place the doorway at the center of the east-west partition.",0,4500.,187740000),
            ("Put D66 in the middle of its wall.",1,4805.,19000000),
            ("Please move the door to the middle of the branch divider.",1,4805.,19000000),
            ("Center the doorway on the north-south partition.",1,4805.,19000000),
            ("Centre the door on the shorter partition",1,4805.,19000000)):
            with self.subTest(line=line):
                p=center(head,center_request(line))
                expected=deepcopy(head["model"])
                expected["partitions"][index]["doorway"]["center"]=to
                self.assertEqual(packed(expected),packed(p["model"]))
                self.assertEqual(p["operation"]["type"],CENTER)
                row=dict(head,model=p["model"],operation=p["operation"],revision=7)
                self.assertEqual(replay(head,row),row)
                delta=measured()
                for j,r in enumerate(delta["layers"][:2]):
                    v=exchange if index==j else 0
                    r.update(added_mm3=v,removed_mm3=v,status="modified" if v else "unchanged")
                self.assertEqual(check_delta(p,delta)[0]["layer"],["partition_p26","partition_p27"][index])
                for j in (index,1-index,4):
                    bad=deepcopy(delta)
                    bad["layers"][j]["removed_mm3"]+=1
                    self.assertRaises(InputError,check_delta,p,bad)
        self.assertEqual(packed(head),before)

    def test_refusals(self):
        for text in ("Center it","Center both doors","Center the door","Move D65 a bit",
                     "Center W21","Center D65 and move D66","Center D65 but widen it",
                     "Don't center D65","Center D65 on P27","Center the doorway on the left divider",
                     "Center D65\n","Move D65 100 mm east and D66 150 mm north."):
            if text in ("Move D65 a bit","Don't center D65","Center W21","Move D65 100 mm east and D66 150 mm north."):
                self.assertIsNone(center_request(text))
            else:
                self.assertRaises(InputError,center_request,text)
        self.assertRaises(InputError,center_request,"Move D65 100 mm east, then center it.")
        self.assertIsNone(center_request("Add door D62 on the north wall, center 4100 mm, width 925 mm, height 2140 mm, sill 0 mm"))
        self.assertIsNone(center_request("Add interior partition P67 along x, centerline 3200 mm"))
        for target in ("d41","p99","d98"):
            self.assertRaises(InputError,center,saved(),target)
        for mode in ("tie","sweep","fraction","noop","unlocked","wrong_parent","order"):
            head=saved()
            model=head["model"]
            main,branch=model["partitions"]
            if mode=="tie":model["depth"]=12110.;branch["end"]=11910.
            if mode=="sweep":main["doorway"]["center"]=7400.
            if mode=="fraction":model["depth"]+=1;branch["end"]+=1
            if mode=="noop":branch["doorway"]["center"]=4805.
            if mode=="unlocked":head["policy"]["exterior_locked"]=False
            if mode=="wrong_parent":head["revision"]=7
            if mode=="order":head["operation"]["steps"].reverse()
            self.assertRaises(InputError,center,head,{"tie":"longer","sweep":"d65"}.get(mode,"d66"))

    def test_saved_exactness(self):
        h=saved()
        p=center(h,"p27")
        row=dict(h,model=p["model"],operation=p["operation"],revision=7)
        for key,val in (("id","foreign"),("revision",6),("model",h["model"]),("policy",{}),
                        ("extra",True),("source",{}),("checks",dict(solids=7,volume_mm3=1.))):
            self.assertRaises(InputError,replay,h,dict(row,**{key:val}))
        for key,val in (("delta_mm",-95.),("axis","x"),("to_mm",4806.),("opening","D65")):
            bad=deepcopy(row)
            bad["operation"]["steps"][0][key]=val
            self.assertRaises(InputError,replay,h,bad)
        bad=deepcopy(row);bad["operation"]["request_sha256"]="0"*64
        self.assertRaises(InputError,replay,h,bad)
