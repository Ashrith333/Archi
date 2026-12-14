"""Independent small-grid feasibility oracle and measured synthetic exercises."""
from copy import deepcopy
from itertools import product
from random import Random
import unittest
from layout_alternatives import InvalidBrief,plan

def room(name,w,h,rotate=False):
    return dict(id=name,width=w,height=h,rotation="allow_90" if rotate else "fixed")
def join(a,b,s):
    return dict(a=a,b=b,min_shared=s)
def lock(name,x,y,w,h):
    return dict(id=name,x=x,y=y,width=w,height=h)
def brief(W,H,rooms,contacts=(),blocks=(),unit="mm"):
    return dict(unit=unit,interior=dict(width=W,height=H),rooms=rooms,
                adjacency=list(contacts),keepouts=list(blocks))

EXAMPLE=brief("10.35","7.225",[
    room("Lounge","4.1","3.2"),room("Kitchen","2.65","3.2",True),
    room("Study","2.7","2.4"),room("Dining","3.2","2.85",True)],
    [join("Kitchen","Dining","1.15"),join("Lounge","Dining","2.45")],
    [lock("Shaft","4.61","3.285","1.12","1.675")],"m")

def brute(d):
    W,H=d["interior"].values()
    def pixels(x,y,w,h):
        return set(product(range(x,x+w),range(y,y+h)))
    fixed=set()
    for r in d["keepouts"]:
        fixed|=pixels(r["x"],r["y"],r["width"],r["height"])
    def placements(r):
        w,h=r["width"],r["height"]
        for a,b in ({(w,h),(h,w)} if r["rotation"]=="allow_90" else {(w,h)}):
            for x,y in product(range(W-a+1),range(H-b+1)):
                cells=pixels(x,y,a,b)
                if not fixed&cells:
                    yield cells
    def shared(a,b):
        return sum((x+i,y+j) in b for x,y in a for i,j in ((1,0),(-1,0),(0,1),(0,-1)))
    def dfs(i,used,by_name):
        if i==len(d["rooms"]):
            return True
        r=d["rooms"][i]
        for cells in placements(r):
            if cells&used:
                continue
            groups={**by_name,r["id"]:cells}
            if all(q["a"] not in groups or q["b"] not in groups or
                   shared(groups[q["a"]],groups[q["b"]])>=q["min_shared"]
                   for q in d["adjacency"]) and dfs(i+1,used|cells,groups):
                return True
        return False
    return dfs(0,set(),{})

class TestLayouts(unittest.TestCase):
    def test_scale_repeatability_and_immutability(self):
        d=deepcopy(EXAMPLE)
        a=plan(d,limit=4)
        self.assertEqual(d,EXAMPLE)
        self.assertEqual(a["interior_mm"],[10350,7225])
        self.assertEqual(a["keepouts_mm"],{"Shaft":[4610,3285,1120,1675]})
        self.assertEqual(a["stop"],"limit")
        self.assertEqual(len({str(x["rooms_mm"]) for x in a["alternatives"]}),4)
        d["rooms"].reverse();d["adjacency"].reverse()
        self.assertEqual(plan(d,limit=4),a)
        for result in a["alternatives"]:
            edges={(r["a"],r["b"]):r["shared_mm"] for r in result["shared_edges"]}
            self.assertGreaterEqual(edges["Dining","Kitchen"],1150)
            self.assertGreaterEqual(edges["Dining","Lounge"],2450)

    def test_six_rooms_and_three_locks(self):
        d=brief(12000,7000,[room(k,3000,3000) for k in "ABCDEF"],
                [join(a,b,3000) for a,b in ("AB","BC","DE","EF","AD","BE","CF")],
                [lock("P",9000,0,3000,3000),lock("Q",9000,3000,3000,3000),
                 lock("R",0,6000,12000,1000)])
        a=plan(d)
        self.assertEqual(len(a["alternatives"]),3)
        for r in a["alternatives"]:
            self.assertEqual(len(r["shared_edges"]),7)
            self.assertEqual(r["unused_area_mm2"],0)
    def test_no_fit_by_separation_not_area(self):
        d=brief(9,6,[room("A",4,6),room("B",4,6)],[join("A","B",1)],[lock("Core",4,0,1,6)])
        self.assertEqual(plan(d)["status"],"no_fit")
        d["adjacency"]=[]
        self.assertEqual(len(plan(d)["alternatives"]),2)

    def test_unique_fit_and_exact_conversion(self):
        d=brief(15,10,[room("A",5,10),room("B",5,5)], [join("A","B",5)],
                [lock("Core",5,5,10,5),lock("Box",10,0,5,5)],"ft")
        a=plan(d)
        self.assertEqual(len(a["alternatives"]),1)
        self.assertEqual(a["alternatives"][0]["rooms_mm"],{"A":[0,0,1524,3048],"B":[1524,0,1524,1524]})
        self.assertEqual(a["stop"],"exhausted")

    def test_rotation_explicit_and_corner_not_shared(self):
        d=brief(8,3,[room("A",3,4),room("B",4,3)],[join("A","B",3)])
        self.assertEqual(plan(d)["status"],"no_fit")
        d["rooms"][0]["rotation"]="allow_90"
        self.assertEqual(plan(d)["status"],"feasible")
        d=brief(4,4,[room("A",2,2),room("B",2,2)],[join("A","B",1)],
                [lock("Core",0,0,2,2),lock("Box",2,2,2,2)])
        self.assertEqual(plan(d)["status"],"no_fit")

    def test_budget_and_area(self):
        a=plan(EXAMPLE,node_budget=1)
        self.assertEqual((a["stop"],a["status"]),("budget","undetermined"))
        d=brief(3,3,[room("A",3,2),room("B",2,2)])
        self.assertEqual(plan(d)["stop"],"area")

    def test_ambiguity(self):
        for bad in [dict(unit=None),dict(unit="feet"),dict(guess=True),
                    dict(rooms=[room("a",1,2),room("A",2,1)]),
                    dict(rooms=[room("a",1.0,2),room("B",2,1)]),
                    dict(rooms=[room("a","0.0001",2),room("B",2,1)]),
                    dict(rooms=[room("a",True,2),room("B",2,1)]),
                    dict(rooms=[dict(id="A",width=2,height=1),room("B",2,1)]),
                    dict(rooms=[room(f"R{i}",1,1) for i in range(7)]),
                    dict(keepouts=[lock("Core",10,0,2,2)]),
                    dict(keepouts=[lock("X",0,0,2,2),lock("Y",1,1,2,2)]),
                    dict(adjacency=[join("Study","Unknown",1)]),
                    dict(adjacency=[join("Study","Kitchen",1),join("Kitchen","Study",2)])]:
            with self.subTest(bad=bad),self.assertRaises(InvalidBrief):
                plan({**EXAMPLE,**bad})
    def test_pixel_oracle(self):
        rng=Random(723)
        for _ in range(350):
            W,H=rng.randint(2,5),rng.randint(2,5)
            names="ABC"[:rng.randint(2,3)]
            rooms=[room(k,rng.randint(1,3),rng.randint(1,3),rng.choice((False,True))) for k in names]
            edges=[join(a,b,rng.randint(1,3)) for a in names for b in names if a<b and rng.random()<.55]
            blocks=[lock("X",rng.randrange(W),rng.randrange(H),1,1)] if rng.random()<.65 else []
            d=brief(W,H,rooms,edges,blocks)
            self.assertEqual(plan(d)["status"],"feasible" if brute(d) else "no_fit",d)
