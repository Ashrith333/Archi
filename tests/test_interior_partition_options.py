"""Compare two valid and one obstructed partition positions on immutable source CAD."""
import unittest
import test_interior_partition_chat as harness
import test_ifc as native

COMPARE=("Compare interior partition P67 along x, centerlines 2500 or 3400 or 4300 mm, "
         "start 1800 mm, end 6100 mm, thickness 120 mm, height 2450 mm")
PART={"id":"P09","axis":"y","start":3100,"end":3600,"centerline":5000,"thickness":110,"height":2380}
AMOUNT=1_264_200_000

def picked(mm):
    return f"Add interior partition P67 along x, centerline {mm} mm, start 1800 mm, end 6100 mm, thickness 120 mm, height 2450 mm"


class InteriorPartitionOptions(unittest.TestCase):
    setUp=harness.InteriorPartitionChat.setUp
    launch=harness.InteriorPartitionChat.launch
    stop=staticmethod(harness.InteriorPartitionChat.stop)
    request=harness.InteriorPartitionChat.request
    call=harness.InteriorPartitionChat.call
    snapshot=harness.InteriorPartitionChat.snapshot
    reject=harness.InteriorPartitionChat.reject
    dxf=harness.InteriorPartitionChat.dxf
    step=harness.InteriorPartitionChat.step

    def test_options_are_read_only_and_both_valid_positions_reopen_natively(self):
        self.launch()
        first,second=self.dxf(),self.dxf()
        initial={}
        for at in (first,second):
            saved=self.call(at+"/partitions",{"revision":1,"partition":PART})
            self.assertTrue(saved["policy"]["exterior_locked"])
            initial[at]=(self.step(at,2),self.call(at)["source"],self.call(at+"/chat"),self.call(at+"/history"))
        before=self.snapshot()
        body={"revision":2,"instruction":COMPARE}
        result=self.call(first+"/chat/propose",body)
        self.assertEqual(set(result),{"kind","id","revision","committed","partition","options"})
        self.assertEqual((result["kind"],result["id"],result["revision"],result["committed"]),
                         ("interior_partition_options",first.rsplit("/",1)[1],2,False))
        self.assertEqual(result["partition"],{"id":"P67","axis":"x","start":1800,"end":6100,"thickness":120,"height":2450})
        options=result["options"]
        self.assertEqual([v["status"] for v in options],["available","blocked","available"])
        for candidate,y in ((options[0],2500),(options[2],4300)):
            self.assertEqual(candidate,{"center_mm":y,"status":"available","rect_mm":[1800,y-60,6100,y+60],"added_mm3":AMOUNT})
        self.assertEqual(set(options[1]),{"center_mm","status","reason"})
        self.assertIn("P09",options[1]["reason"])
        two=COMPARE.replace("2500 or 3400 or 4300","4300 or 2500")
        self.assertEqual(self.call(first+"/chat/propose",{"revision":2,"instruction":two})["options"],
                         [options[2],options[0]])
        for bad in (
             COMPARE.replace("2500 or 3400 or 4300","2500"),
             COMPARE.replace("2500 or 3400 or 4300","2500 or 2500 or 4300"),
             COMPARE.replace("2500 or 3400 or 4300","2500 or 3400 or 4300 or 5100"),
             COMPARE.replace(" or "," and ",1),COMPARE.replace("P67","P09"),
             COMPARE.replace("2500","0"),COMPARE.replace("2500","2.5 m"),COMPARE.replace("along x","along z"),
             COMPARE.replace("height 2450 mm","height 2450"),COMPARE+" and save",COMPARE+"; "+COMPARE,
             COMPARE.replace("start 1800 mm","start 6101 mm"),
        ):
            self.reject(first+"/chat/propose",{**body,"instruction":bad},422)
        all_out=COMPARE.replace("2500 or 3400 or 4300","80 or 90")
        self.assertEqual([v["status"] for v in self.call(first+"/chat/propose",{**body,"instruction":all_out})["options"]],
                         ["blocked","blocked"])
        valid={"revision":2,"instruction":picked(2500)}
        signed=self.call(first+"/chat/propose",valid)
        claim={**valid,"proposal_token":signed["proposal_token"]}
        self.reject(first+"/chat/apply",{**body,"proposal_token":signed["proposal_token"]},422)
        self.reject(second+"/chat/apply",claim,422)
        self.reject(first+"/chat/apply",{**body,"proposal_token":"0"*64},422)
        self.reject(first+"/chat/propose",{**body,"revision":1},409)
        for at in (first,second):
            self.assertEqual(self.call(at+"/chat"),initial[at][2])
            self.assertEqual(self.call(at+"/history"),initial[at][3])
        self.assertEqual(self.snapshot(),before)
        for at,center in ((first,2500),(second,4300)):
            body={"revision":2,"instruction":picked(center)}
            preview=self.call(at+"/chat/propose",body)
            result=self.call(at+"/chat/apply",{**body,"proposal_token":preview["proposal_token"]})
            self.assertEqual((result["revision"],result["policy"],result["source"]),(3,{"exterior_locked":True},initial[at][1]))
            self.assertEqual(len(result["model"]["partitions"]),2)
            self.assertEqual(result["model"]["partitions"][-1]["centerline"],center)
            self.assertEqual(self.call(at+"/export/step?revision=2"),initial[at][0][0])
            _,parts=self.step(at,3)
            a=parts.pop((1800,center-60,0,6100,center+60,2450))
            truth=native.box(1800,center-60,0,6100,center+60,2450)
            self.assertAlmostEqual(native.volume(a),AMOUNT,delta=1)
            self.assertAlmostEqual(native.common_volume(a,truth),AMOUNT,delta=1)
            old=initial[at][0][1]
            self.assertEqual(parts.keys(),old.keys())
            for coords,shape in old.items():
                self.assertTrue(native.BRepCheck_Analyzer(parts[coords],True).IsValid())
                self.assertAlmostEqual(native.volume(parts[coords]),native.volume(shape),delta=1)
                self.assertAlmostEqual(native.common_volume(parts[coords],shape),native.volume(shape),delta=1)
            self.reject(at+"/chat/propose",{"revision":2,"instruction":COMPARE},409)
            self.reject(at+"/chat/propose",{"revision":3,"instruction":COMPARE},422)
