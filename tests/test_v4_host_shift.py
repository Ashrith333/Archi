from copy import deepcopy
from itertools import product
import unittest

from v4_host_shift import propose

REQ = dict(partition_id="P26",opening="D65",shift_axis="y",delta_mm=250)


def fixture():
    # Synthetic benchmark R4 after D65 shifted +180 and -75, D66 +150.
    return dict(length=9000.,depth=6500.,thickness=200.,height=3100.,slab=180.,
        openings=[dict(id="D41",wall="south",center=3400.,width=1000.,base=0.,height=2100.),
                  dict(id="W21",wall="east",center=4550.,width=1100.,base=900.,height=1100.)],
        partitions=[
            dict(id="P26",topology="spanning",axis="x",start=200.,end=8800.,centerline=3000.,
                 thickness=120.,height=2800.,doorway=dict(id="D65",center=3655.,width=900.,height=2100.)),
            dict(id="P27",topology="branch",axis="y",host="P26",start=3060.,end=6300.,centerline=6250.,
                 thickness=100.,height=2600.,doorway=dict(id="D66",center=4750.,width=800.,height=2000.))])


def mirror(m):
    host,branch=m["partitions"]
    host["centerline"]=3500.
    branch.update(start=200.,end=3440.)
    branch["doorway"]["center"]=1750.
    m["openings"][0]["wall"]="north"
    m["openings"][1]["center"]=1950.


def transpose(m):
    m["depth"],m["length"]=m["length"],m["depth"]
    for p in m["partitions"]:
        p["axis"]="y" if p["axis"]=="x" else "x"
    for o in m["openings"]:
        o["wall"]={"east":"north","south":"west","north":"east"}[o["wall"]]


def boxes(m):
    # Independent decomposition into non-overlapping jambs and lintel.
    rows=[]
    for p in m["partitions"]:
        a=p["centerline"]-p["thickness"]/2
        b=a+p["thickness"]
        d=p["doorway"]
        low,high=d["center"]-d["width"]/2,d["center"]+d["width"]/2
        for x,y,z in ((p["start"],low,0),(high,p["end"],0),(low,high,d["height"])):
            bounds=((x,y),(a,b),(z,p["height"]))
            if p["axis"]=="y":
                bounds=bounds[1],bounds[0],bounds[2]
            rows.append((p["id"],bounds))
    return rows


def common(a,b):
    result=1
    for (lo,hi),(start,end) in zip(a,b):
        result*=max(0,min(hi,end)-max(lo,start))
    return result


def oracle(before,after):
    a,b=boxes(before),boxes(after)
    both=sum(common(x,y) for _,x in a for _,y in b)
    reassign=sum(common(x,y) for i,x in a for j,y in b if i!=j)
    old=sum(common(x,x) for _,x in a)
    new=sum(common(y,y) for _,y in b)
    return dict(added_mm3=new-both,removed_mm3=old-both,reassigned_mm3=reassign,net_mm3=new-old)


class HostShift(unittest.TestCase):
    def test_exact_benchmark(self):
        m=fixture()
        initial=deepcopy(m)
        r=propose(m,REQ)
        self.assertEqual(m,initial)
        initial["partitions"][0]["centerline"]=3250.
        initial["partitions"][1]["start"]=3310.
        self.assertEqual(initial,r["model"])
        self.assertEqual(r["operation"]["branch_opening"],"D66")
        self.assertEqual(r["layers"]["partition_p26"],dict(added_mm3=2662800000,removed_mm3=2662800000))
        self.assertEqual(r["layers"]["partition_p27"],dict(added_mm3=0,removed_mm3=65000000))
        self.assertEqual(r["assembly"],dict(added_mm3=2631600000,removed_mm3=2696600000,
                                          reassigned_mm3=31200000,net_mm3=-65000000))

    def test_sign_axis_side_partial_full(self):
        for low,swap,delta in product((False,True),(False,True),(-250,-120,-50,50,120,250)):
            with self.subTest(low=low,swap=swap,delta=delta):
                m=fixture()
                if low: mirror(m)
                if swap: transpose(m)
                axis="x" if swap else "y"
                old=deepcopy(m)
                m["partitions"].reverse()
                r=propose(m,dict(REQ,shift_axis=axis,delta_mm=delta))
                self.assertEqual(r["assembly"],oracle(m,r["model"]))
                endpoint="end" if low else "start"
                self.assertEqual(r["operation"]["branch_endpoint"],endpoint)
                old["partitions"][0]["centerline"]+=delta
                old["partitions"][1][endpoint]+=delta
                old["partitions"].reverse()
                self.assertEqual(old,r["model"])

    def test_wrong_ownership(self):
        for patch in (dict(partition_id="P27"),dict(opening="D66"),dict(shift_axis="x"),
                      dict(shift_axis="north"),dict(partition_id="p26"),dict(delta_mm=True),
                      dict(delta_mm=0),dict(delta_mm=2.5),dict(delta_mm=250.),
                      dict(branch_endpoint="start"),dict(host="P26")):
            with self.assertRaises(ValueError):propose(fixture(),dict(REQ,**patch))
        for key in REQ:
            with self.assertRaises(ValueError):propose(fixture(),{k:v for k,v in REQ.items() if k!=key})

    def test_ambiguous_topology(self):
        for change in (dict(host="P27"),dict(axis="x"),dict(topology="spanning"),
                       dict(start=3061),dict(start=3059),dict(height=2801),dict(centerline=4155)):
            m=fixture()
            m["partitions"][1].update(change)
            with self.assertRaises(ValueError):propose(m,REQ)
        m=fixture()
        m["partitions"].append(deepcopy(m["partitions"][1]))
        with self.assertRaises(ValueError):propose(m,REQ)

    def test_jamb_contacts(self):
        for low in (False,True):
            m=fixture()
            m["openings"]=[]
            if low:
                mirror_input=fixture()
                mirror(mirror_input)
                m["partitions"]=mirror_input["partitions"]
            d=-1290 if low else 1290
            with self.assertRaises(ValueError):propose(m,dict(REQ,delta_mm=d))
            propose(m,dict(REQ,delta_mm=d+(1 if low else -1)))

    def test_outer_touch_and_clear_endpoint_but_blocked_sweep(self):
        m=fixture()
        with self.assertRaises(ValueError):propose(m,dict(REQ,delta_mm=940))
        propose(m,dict(REQ,delta_mm=939))
        for wall in ("east","west"):
            m=fixture()
            m["openings"][1].update(wall=wall,center=3125,width=100)
            with self.assertRaisesRegex(ValueError,"crosses"):propose(m,REQ)

