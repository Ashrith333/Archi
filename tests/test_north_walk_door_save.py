"""Exact signed DoorV1 HTTP, sealed native exports and independent move quotas."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import io,json,math,unittest
from urllib.error import HTTPError
import ezdxf,fitz
import test_five_room_divider_save as define
from test_dxf import read_step
from test_ifc import BRepCheck_Analyzer,bounds,box,common_volume,volume

OP="courtyard_north_walk_door_move"
WEST="portal_north_west";EAST="portal_north_east"
D={"type":OP,"base_revision":4,"opening":WEST,"delta_mm":100}

def cut(dxf):
    doc=ezdxf.read(io.StringIO(dxf.decode("ascii")));assert doc.units==4
    def span(r):
        p=r.get_points("xy")
        return min(x for x,y in p),max(x for x,y in p)
    return sorted(span(r) for r in doc.modelspace().query("LWPOLYLINE") if r.dxf.layer=="ARCHI_CUT_WALK_WALL_NORTH")

class Door(unittest.TestCase):
    for f in ("setUp","request","call","reject","launch","snapshot","split"):
        locals()[f]=getattr(define.TestDividerSave,f)
    stop=staticmethod(define.TestDividerSave.stop)
    def save(self,base,op):
        one=self.call(base+"/propose",{"operation":op})
        return self.call(base+"/apply",{"operation":op,"review_token":one["review_token"]})
    def test_order_signed_clarification_restart_and_archive_geometry(self):
        server=self.launch()
        pid,at,r3=self.split()
        div=at+"/five-room-divider";door=at+"/five-room-door"
        self.assertTrue(r3["project_features"]["north_walk_door_review"])
        r4=self.save(div,define.MOVE)
        self.assertEqual(r4["project_features"]["north_divider_moves_remaining"],7)
        assets={(n,k):self.call(at+f"/export/{k}?revision={n}") for n in (1,2,3,4)
                for k in (("step","glb","mesh","drawing-set") if n<3 else ("step","glb","mesh","split-plan","split-plan-a3","split-plan-dxf"))}
        old_png=self.call(at+"/drawings/C101?revision=1")
        frozen=self.snapshot()
        self.reject(door+"/propose",{"operation":{**D,"opening":EAST,"delta_mm":-1200}},422)
        self.reject(door+"/propose",{"operation":{**D,"opening":"portal_entry"}},422)
        self.reject(door+"/propose",{"operation":{**D,"delta_mm":100.0}},422)
        self.reject(door+"/propose",{"operation":{**D,"base_revision":3}},422)
        preview=self.call(door+"/propose",{"operation":D})
        self.assertFalse(preview["committed"])
        self.assertEqual(preview["changed_layers"],["walk_wall_north"])
        self.assertEqual(preview["prior_door"]["station_mm"],[5735,6665])
        self.assertEqual(preview["door"]["station_mm"],[5835,6765])
        self.assertEqual(preview["section"]["plane"]["coordinate_mm"],1000)
        self.assertEqual(self.snapshot(),frozen)
        signed={"operation":D,"review_token":preview["review_token"]}
        self.stop(server);server=self.launch()
        self.reject(door+"/apply",signed,422)
        self.assertEqual(self.snapshot(),frozen)
        signed["review_token"]=self.call(door+"/propose",{"operation":D})["review_token"]
        self.reject(door+"/apply",{**signed,"operation":{**D,"delta_mm":101}},422)
        q=self.call(div+"/propose",{"instruction":"Move the divider between Music Room and Guest Room 90 west."})
        self.assertEqual(q["kind"],"clarification");self.assertIn("clarification_token",q)
        def race(_):
            try:return self.call(door+"/apply",signed)
            except HTTPError as e:e.close();return e.code
        with ThreadPoolExecutor(max_workers=2) as p: outcomes=list(p.map(race,(0,1)))
        r5,=[r for r in outcomes if isinstance(r,dict)]
        self.assertIn(422,outcomes)
        self.assertEqual(r5["revision"],5)
        self.assertEqual(r5["project_features"]["north_divider_moves_remaining"],7)
        self.assertEqual(r5["project_features"]["north_walk_door_moves_remaining"],0)
        self.assertEqual({k for k,v in r5["model"].items() if v!=r4["model"][k]},{"portals"})
        self.reject(div+"/propose",{"clarification_token":q["clarification_token"],"answer":"mm"},422)
        self.reject(door+"/apply",signed,422)
        self.reject(door+"/propose",{"operation":{**D,"base_revision":5}},422)
        r6=self.save(div,{**define.MOVE,"base_revision":5,"delta_mm":-90})
        self.assertEqual(r6["revision"],6)
        self.assertEqual(r6["model"]["portals"],r5["model"]["portals"])
        self.assertEqual(r6["project_features"]["north_divider_moves_remaining"],6)
        saved5={k:self.call(at+f"/export/{k}?revision=5") for k in ("step","glb","mesh","split-plan","split-plan-a3","split-plan-dxf")}
        self.stop(server);self.launch()
        self.assertEqual(self.call(at)["model"],r6["model"])
        self.assertEqual([r["revision"] for r in self.call(at+"/history")["revisions"]],[6,5,4,3,2,1])
        turn=self.call(at+"/chat")["turns"][-2]
        self.assertEqual(turn["operation"]["opening"],WEST)
        self.assertIn("Music Room walk doorway 100 mm east",turn["summary"])
        self.assertEqual(self.call(at+"/drawings/C101?revision=1"),old_png)
        for (n,k),content in assets.items():
            replay=self.call(at+f"/export/{k}?revision={n}")
            self.assertEqual(cut(replay) if k=="split-plan-dxf" else replay,cut(content) if k=="split-plan-dxf" else content)
        for k,content in saved5.items():
            replay=self.call(at+f"/export/{k}?revision=5")
            self.assertEqual(cut(replay) if k=="split-plan-dxf" else replay,cut(content) if k=="split-plan-dxf" else content)
        self.assertEqual(cut(saved5["split-plan-dxf"]),[(4310,5835),(6765,9635),(10565,11990)])
        with fitz.open(stream=saved5["split-plan-a3"],filetype="pdf") as pdf:
            self.assertIn("REVISION 5",pdf[0].get_text())
            self.assertIn("Music Room",pdf[0].get_text())
        self.assertIn(b"portal_north_west",saved5["split-plan"])
        location=self.store/pid
        previous=(location/"revision-4/revision.json").read_bytes()
        split=(location/"revision-3/revision.json").read_bytes()
        doc5=json.loads((location/"revision-5/revision.json").read_bytes())
        self.assertEqual(doc5["previous"],{"revision":4,"sha256":sha256(previous).hexdigest()})
        self.assertEqual(doc5["split"],{"revision":3,"sha256":sha256(split).hexdigest()})
        make=lambda b:{tuple(round(v,6) for v in bounds(s)):s for s in read_step(b,self.folder)}
        a,b=make(assets[4,"step"]),make(saved5["step"])
        self.assertEqual((len(a),len(b)),(21,21))
        self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in b.values()))
        host=(4310,9100,0,11990,9290,3200)
        for k,v in a.items():
            measured=volume(v)+volume(b[k])-2*common_volume(v,b[k])
            self.assertAlmostEqual(measured,80940000 if k==host else 0,delta=.001)
        for p in ((5835,9100,0,6765,9290,2130),(9635,9100,0,10565,9290,2130),(5800,4500,-185,10500,7800,3200)):
            self.assertLess(math.fsum(common_volume(s,box(*p)) for s in b.values()),.001)

    def test_independent_cap_door_first_then_eight_divider_moves(self):
        self.launch()
        _,at,_=self.split();door=at+"/five-room-door";div=at+"/five-room-divider"
        moved=self.save(door,{**D,"base_revision":3})
        self.assertEqual(moved["project_features"]["north_divider_moves_remaining"],8)
        self.assertEqual(moved["project_features"]["north_walk_door_moves_remaining"],0)
        for n in range(4,12):
            op={**define.MOVE,"base_revision":n,"delta_mm":10 if n%2==0 else -10}
            item=self.save(div,op)
            self.assertEqual(item["project_features"]["north_divider_moves_remaining"],11-n)
            self.assertEqual(item["project_features"]["north_walk_door_moves_remaining"],0)
            self.assertEqual(item["model"]["portals"],moved["model"]["portals"])
        self.assertEqual(item["revision"],12)
        self.reject(div+"/propose",{"operation":{**define.MOVE,"base_revision":12}},422)
        self.reject(door+"/propose",{"operation":{**D,"base_revision":12}},422)
        self.assertEqual([r["revision"] for r in self.call(at+"/history")["revisions"]],list(range(12,0,-1)))
