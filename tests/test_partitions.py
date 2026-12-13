"""Independent live HTTP partition QA; all CAD inputs and truth are synthetic."""
import hashlib
import json
import math
import struct
import sys
import tempfile
import threading
import unittest
from copy import deepcopy
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request,urlopen

from OCP.BRepCheck import BRepCheck_Analyzer

repo=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(repo/"archi"))
from app import Handler,Server
from test_dxf import read_step
from test_ifc import bounds,box,common_volume,cut,volume

L,D,T,H,S=8325,5465,215,3180,175
P37={"id":"P37","axis":"x","start":750,"end":5290,"centerline":2170,"thickness":137,"height":2690,
     "doorway":{"id":"D38","center":2610,"width":975,"height":2115}}
P48={"id":"P48","axis":"y","start":3010,"end":4860,"centerline":6540,"thickness":118,"height":2510}
DELTA=325.5
BRIEF=("Rectangular shell 8.325 m by 5.465 m; walls 215 mm thick and 3.18 m high; slab 175 mm thick; "
       "door D08 on south wall, center 1850 mm, width 945 mm, height 2055 mm, sill 0 mm; "
       "window W11 on east wall, center 3125 mm, width 1315 mm, height 1150 mm, sill 820 mm")
SHELL_IDS={"south","north","east","west","slab"}
AFFECTED_EXPORTS={"dxf-model","ifc"}


def extent(part):
    c,t=part["centerline"],part["thickness"]/2
    start,end,h=part["start"],part["end"],part["height"]
    if part["axis"]=="x":
        return start,c-t,0,end,c+t,h
    return c-t,start,0,c+t,end,h


def door_extent(part,door):
    lo=door["center"]-door["width"]/2
    hi=door["center"]+door["width"]/2
    c,t=part["centerline"],part["thickness"]/2
    if part["axis"]=="x":return lo,c-t,0,hi,c+t,door["height"]
    return c-t,lo,0,c+t,hi,door["height"]


def analytic(parts):
    # Deliberately independent exterior wall corner ownership, so truth is a
    # union of geometric solids and not a duplicate of the app's shape recipe.
    south=box(T,0,0,L-T,T,H)
    north=box(T,D-T,0,L-T,D,H)
    west=box(0,0,0,T,D,H)
    east=box(L-T,0,0,L,D,H)
    slab=box(0,0,-S,L,D,0)
    d=box(1850-945/2,0,0,1850+945/2,T,2055)
    w=box(L-T,3125-1315/2,820,L,3125+1315/2,1970)
    output=[cut(south,d),north,west,cut(east,w),slab]
    voids=[d,w]
    for p in parts:
        b=box(*extent(p))
        if "doorway" in p:
            aperture=box(*door_extent(p,p["doorway"]))
            output.append(cut(b,aperture))
            voids.append(aperture)
        else:
            output.append(b)
    return output,voids


class PartitionQA(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.store=self.folder/"projects"
        self.store.mkdir(mode=0o700)
        server=Server(("127.0.0.1",0),Handler)
        self.addCleanup(server.server_close)
        server.data=self.store
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        self.origin="http://127.0.0.1:"+str(server.server_port)
        self.baseline=self.post("/api/projects/from-brief",{"brief":BRIEF})
        self.pid=self.baseline["id"]
        self.at="/api/projects/"+self.pid

    def request(self,path,body=None):
        if isinstance(body,dict):body=json.dumps(body).encode()
        with urlopen(Request(self.origin+path,body,{"Content-Type":"application/json"}),timeout=45) as r:
            data=r.read()
            return r.status,json.loads(data) if r.headers.get_content_type()=="application/json" else data

    def post(self,path,data):
        status,result=self.request(path,data)
        self.assertEqual(status,201)
        return result

    def add(self,part,revision):
        r=self.post(self.at+"/partitions",{"revision":revision,"partition":part})
        self.assertEqual(r["revision"],revision+1)
        return r

    def doorway(self,patch):
        return self.post(self.at+"/partitions/P37/doorway",patch)

    def compare(self,a,b):
        return self.request(self.at+"/compare?"+urlencode({"from_revision":a,"to_revision":b}))[1]

    def snapshot(self):
        result={}
        for p in self.store.rglob("*"):
            stat=p.lstat()
            result[str(p.relative_to(self.store))]=(hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None,
                                                   stat.st_mode,stat.st_mtime_ns)
        return result

    def shape_compare(self,a,b):
        both=sum(common_volume(p,q) for p in a for q in b)
        return sum(map(volume,a))-both,sum(map(volume,b))-both

    def verified_step(self,revision,parts):
        status,raw=self.request(self.at+f"/export/step?revision={revision}")
        self.assertEqual(status,200)
        shapes=read_step(raw,self.folder)
        self.assertEqual(len(shapes),5+len(parts))
        self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in shapes))
        all_bounds=[bounds(s) for s in shapes]
        bbox=[min(b[i] for b in all_bounds) if i<3 else max(b[i] for b in all_bounds) for i in range(6)]
        for actual,expected in zip(bbox,[0,0,-S,L,D,H]):
            self.assertAlmostEqual(actual,expected,delta=.01)
        reference,voids=analytic(parts)
        missing,excess=self.shape_compare(reference,shapes)
        self.assertAlmostEqual(missing,0,delta=1)
        self.assertAlmostEqual(excess,0,delta=1)
        for v in voids:
            self.assertAlmostEqual(sum(common_volume(v,s) for s in shapes),0,delta=1)
        overlap=sum(common_volume(a,b) for i,a in enumerate(shapes) for b in shapes[i+1:])
        self.assertAlmostEqual(overlap,0,delta=1)
        return shapes

    def identify_unchanged_shell(self,baseline,parts):
        for old in baseline:
            candidates=[new for new in parts if all(
                math.isclose(a,b,rel_tol=0,abs_tol=.01) for a,b in zip(bounds(old),bounds(new)))]
            self.assertEqual(len(candidates),1)
            removed,added=self.shape_compare([old],candidates)
            self.assertAlmostEqual(removed,0,delta=1)
            self.assertAlmostEqual(added,0,delta=1)

    def refuses(self,path,body=None,codes=(422,)):
        before=self.snapshot()
        with self.assertRaises(HTTPError) as e:
            self.request(path,body)
        self.assertIn(e.exception.code,codes)
        data=json.loads(e.exception.read())
        self.assertTrue(data.get("error"))
        self.assertFalse({"id","model"}&set(data))
        if e.exception.code==409:
            self.assertEqual(data["revision"],self.request(self.at)[1]["revision"])
        else:
            self.assertNotIn("revision",data)
        self.assertEqual(self.snapshot(),before)

    def glb_vertices(self,raw):
        magic,version,total=struct.unpack_from("<4sII",raw)
        self.assertEqual((magic,version,total),(b"glTF",2,len(raw)))
        n,tag=struct.unpack_from("<I4s",raw,12)
        self.assertEqual(tag,b"JSON")
        g=json.loads(raw[20:20+n])
        size,tag=struct.unpack_from("<I4s",raw,20+n)
        self.assertEqual(tag,b"BIN\0")
        binary=raw[28+n:28+n+size]
        result={}
        for node in g["nodes"]:
            layer=node["name"]
            primitive,=g["meshes"][node["mesh"]]["primitives"]
            accessor=g["accessors"][primitive["attributes"]["POSITION"]]
            view=g["bufferViews"][accessor["bufferView"]]
            stride=view.get("byteStride",12)
            offset=view.get("byteOffset",0)+accessor.get("byteOffset",0)
            self.assertEqual((accessor["type"],accessor["componentType"]),("VEC3",5126))
            world=[]
            for i in range(accessor["count"]):
                x,z,negative_y=struct.unpack_from("<fff",binary,offset+stride*i)
                world.append((x*1000,-negative_y*1000,z*1000))
            self.assertNotIn(layer,result)
            result[layer]=world
        return result

    def verify_partition_glb(self,vertices,part):
        lo=tuple(min(p[i] for p in vertices) for i in range(3))
        hi=tuple(max(p[i] for p in vertices) for i in range(3))
        for e,a in zip(extent(part),(*lo,*hi)):
            self.assertAlmostEqual(a,e,delta=.002)
        if "doorway" in part:
            jamb=door_extent(part,part["doorway"])
            start=max(v for v in vertices if abs(v[2]-jamb[5])<.002)
            axis=0 if part["axis"]=="x" else 1
            self.assertAlmostEqual(start[axis],jamb[axis+3],delta=.002)
            stations={round(v[axis],2) for v in vertices if abs(v[2]-jamb[5])<.002}
            self.assertEqual(stations,{jamb[axis],jamb[axis+3]})

    def test_independent_occupied_step_geometry_and_revision_local_exports(self):
        shell=self.verified_step(1,[])
        first=self.add(P37,1)
        self.verified_step(2,[P37])
        second=self.add(P48,2)
        old=self.verified_step(3,[P37,P48])
        self.identify_unchanged_shell(shell,old)
        self.assertEqual(second["checks"]["solids"],7)
        self.assertEqual({d["id"] for d in second["layers"]},SHELL_IDS|{"partition_p37","partition_p48"})
        self.assertEqual({d["label"] for d in second["layers"] if d["id"].startswith("partition_")},
                         {"Partition P37","Partition P48"})

        moved=deepcopy(P37)
        moved["doorway"]["center"]+=DELTA
        moved_model=self.doorway({"revision":3,"delta_mm":DELTA})
        self.assertEqual(moved_model["revision"],4)
        current=self.verified_step(4,[moved,P48])
        expected=DELTA*P37["thickness"]*P37["doorway"]["height"]
        previous_loss,current_gain=self.shape_compare(old,current)
        self.assertAlmostEqual(previous_loss,expected,delta=1)
        self.assertAlmostEqual(current_gain,expected,delta=1)
        self.identify_unchanged_shell(shell,current)

        # The actual changed strips are checked separately, not inferred from
        # equal before/after total volume. Old left void gets filled; new
        # right strip is removed, each through the full partition thickness.
        x0,y0,z0,x1,y1,z1=door_extent(P37,P37["doorway"])
        added=box(x0,y0,z0,x0+DELTA,y1,z1)
        removed=box(x1,y0,z0,x1+DELTA,y1,z1)
        for strip,before,after in ((added,0,expected),(removed,expected,0)):
            self.assertAlmostEqual(sum(common_volume(strip,s) for s in old),before,delta=1)
            self.assertAlmostEqual(sum(common_volume(strip,s) for s in current),after,delta=1)
        comparison=self.compare(3,4)
        by_layer={layer["layer"]:layer for layer in comparison["layers"]}
        self.assertEqual({k for k,v in by_layer.items() if v["status"]!="unchanged"},{"partition_p37"})
        self.assertAlmostEqual(by_layer["partition_p37"]["added_mm3"],expected,delta=.05)
        self.assertAlmostEqual(by_layer["partition_p37"]["removed_mm3"],expected,delta=.05)

        # Starting from a historical revision rather than current is read-only.
        before=self.snapshot()
        old_projection=self.request(self.at+"?revision=1")[1]
        self.assertEqual(old_projection["revision"],1)
        self.assertEqual(old_projection["current_revision"],4)
        self.assertFalse(old_projection["model"].get("partitions",[]))
        self.assertEqual(set(self.baseline["export_formats"]),set(old_projection["export_formats"]))
        self.assertEqual(set(self.request(self.at+"?revision=2")[1]["export_formats"]),set(first["export_formats"]))
        self.assertEqual(self.snapshot(),before)
        self.verify_exports(moved_model,moved,P48)
        self.verify_inspectors(moved,P48)

        # Exercise absolute centre path, removal, and restoration without
        # rewriting historical data or silently losing partition graphs.
        returned=self.doorway({"revision":4,"center_mm":P37["doorway"]["center"]})
        self.assertEqual(returned["revision"],5)
        self.assertEqual(self.compare(3,5)["totals"]["added_mm3"],0)
        self.assertEqual(self.compare(3,5)["totals"]["removed_mm3"],0)
        removed_revision=self.post(self.at+"/partitions/P48/remove",{"revision":5})
        self.assertEqual(removed_revision["revision"],6)
        self.verified_step(6,[P37])
        self.refuses(self.at+"/partitions",{"revision":6,"partition":P48})
        restored=self.post(self.at+"/restore",{"revision":3})
        self.assertEqual(restored["revision"],7)
        self.verified_step(7,[P37,P48])
        history=self.request(self.at+"/history")[1]
        self.assertEqual(history["current_revision"],7)
        self.assertTrue(history["complete"])
        self.assertEqual([row["revision"] for row in history["revisions"]],list(range(7,0,-1)))
        shell_again=self.post(self.at+"/restore",{"revision":1})
        self.assertEqual(shell_again["revision"],8)
        self.verified_step(8,[])
        self.assertEqual(set(shell_again["export_formats"]),set(self.baseline["export_formats"]))
        self.refuses(self.at+"/partitions",{"revision":8,"partition":P37})
        self.refuses(self.at+"/partitions",{"revision":8,"partition":{
            **P37,"id":"P89","doorway":{**P37["doorway"],"id":"D38"}}})

    def verify_exports(self,project,one,two):
        before=self.snapshot()
        formats=set(project["export_formats"])
        self.assertTrue({"step","glb","pdf","dxf"}<=formats)
        self.assertFalse(AFFECTED_EXPORTS&formats)
        full=self.glb_vertices(self.request(self.at+"/export/glb?revision=4")[1])
        self.assertEqual(set(full),SHELL_IDS|{"partition_p37","partition_p48"})
        self.verify_partition_glb(full["partition_p37"],one)
        self.verify_partition_glb(full["partition_p48"],two)
        scope=self.glb_vertices(self.request(self.at+"/export/glb?revision=4&layers=partition_p37")[1])
        self.assertEqual(set(scope),{"partition_p37"})
        self.verify_partition_glb(scope["partition_p37"],one)
        alone=read_step(self.request(self.at+"/export/step?revision=4&layers=partition_p37")[1],self.folder)
        self.assertEqual(len(alone),1)
        self.assertTrue(BRepCheck_Analyzer(alone[0],True).IsValid())
        expected=analytic([one])[0][-1]
        loss,gain=self.shape_compare([expected],alone)
        self.assertAlmostEqual(loss,0,delta=1)
        self.assertAlmostEqual(gain,0,delta=1)
        if "3dm" in formats:
            import rhino3dm
            p=self.folder/"partition-proof.3dm"
            p.write_bytes(self.request(self.at+"/export/3dm?revision=4")[1])
            m=rhino3dm.File3dm.Read(str(p))
            self.assertIsNotNone(m)
            self.assertEqual(m.Settings.ModelUnitSystem,rhino3dm.UnitSystem.Millimeters)
            self.assertEqual(len(m.Objects),7)
            objects={m.Layers[o.Attributes.LayerIndex].Name:o.Geometry for o in m.Objects}
            for key,part in (("partition_p37",one),("partition_p48",two)):
                g=objects[key]
                self.assertTrue(g.IsSolid and g.IsValid)
                bb=g.GetBoundingBox(True)
                actual=[bb.Min.X,bb.Min.Y,bb.Min.Z,bb.Max.X,bb.Max.Y,bb.Max.Z]
                for v,e in zip(actual,extent(part)):self.assertAlmostEqual(v,e,delta=.01)
                if "doorway" in part:
                    x0,y0,z0,x1,y1,z1=door_extent(part,part["doorway"])
                    vertices={tuple(round(a,5) for a in (v.Location.X,v.Location.Y,v.Location.Z)) for v in g.Vertices}
                    self.assertTrue({(x,y,z) for x in (x0,x1) for y in (y0,y1) for z in (z0,z1)}<=vertices)
        else:
            self.refuses(self.at+"/export/3dm?revision=4",codes=(404,422))
        for fmt in sorted(AFFECTED_EXPORTS):
            with self.subTest(unsupported_export=fmt):
                self.refuses(self.at+"/export/"+fmt+"?revision=4",codes=(404,422))
                if fmt in self.baseline["export_formats"]:
                    self.assertEqual(self.request(self.at+"/export/"+fmt+"?revision=1")[0],200)
        self.refuses(self.at+"/export/step?revision=1&layers=partition_p37",codes=(404,422))
        self.assertEqual(self.snapshot(),before)

    def verify_inspectors(self,one,two):
        result=self.request(self.at+"/section?axis=z&coordinate_mm=1000&revision=4")[1]
        expected=(one["end"]-one["start"]-one["doorway"]["width"])*one["thickness"]
        self.assertAlmostEqual(result["layer_area_mm2"]["partition_p37"],expected,delta=.001)
        self.assertAlmostEqual(result["layer_area_mm2"]["partition_p48"],(two["end"]-two["start"])*two["thickness"],delta=.001)
        catalog=self.request(self.at+"/vertices?revision=4")[1]
        native={tuple(row["world_mm"]):row["id"] for row in catalog["vertices"] if row["layer"]=="partition_p37"}
        x0,y0,_,x1,_,z1=door_extent(one,one["doorway"])
        q=urlencode({"revision":4,"first_id":native[(x0,y0,z1)],"second_id":native[(x1,y0,z1)]})
        measure=self.request(self.at+"/measure?"+q)[1]
        self.assertAlmostEqual(measure["distance_mm"],one["doorway"]["width"],delta=1e-6)

    def test_invalid_intersections_ambiguous_payloads_spoofs_and_stale_edits_refused(self):
        self.add(P37,1)
        self.add(P48,2)
        crossing={**P48,"id":"P90","centerline":2700,"start":1500,"end":3000}
        touching_shell={**P37,"id":"P90","start":T,"centerline":3400,"doorway":{"id":"D99","center":2200,"width":800,"height":2000}}
        isolated={**P48,"id":"P90","centerline":6900}
        wrong_door_state={**isolated,"doorway":{"id":"D08","center":3900,"width":850,"height":2000}}
        narrow={**isolated,"doorway":{"id":"D90","center":3150,"width":500,"height":2000}}
        shallow={**isolated,"doorway":{"id":"D90","center":3900,"width":500,"height":2510}}
        cases=[
            ("crossing",crossing),("touching exterior face",touching_shell),
            ("parallel overlapping",{**P48,"id":"P90","centerline":6545}),
            ("short-axis touching",{**P48,"id":"P90","centerline":6658}),
            ("duplicate partition ID",{**P48,"centerline":6900}),
            ("unknown axis",{**isolated,"axis":"z"}),
            ("spoofed id",{**isolated,"id":"south"}),
            ("spoofed property",{**isolated,"layer":"slab"}),
            ("out of height",{**isolated,"height":H+1}),
            ("exterior opening ID collision",wrong_door_state),
            ("no jamb",narrow),("no lintel",shallow),
            ("zero length",{**isolated,"end":isolated["start"]}),
        ]
        for label,p in cases:
            with self.subTest(invalid_partition=label):
                self.refuses(self.at+"/partitions",{"revision":3,"partition":p})
        self.refuses(self.at+"/partitions",{"revision":3,"partition":isolated,"model":{"openings":[]}})
        self.refuses(self.at+"/partitions",{"revision":2,"partition":isolated},codes=(409,))
        self.refuses(self.at+"/partitions/P37/doorway",{"revision":2,"delta_mm":100},codes=(409,))
        self.refuses(self.at+"/partitions/P37/remove",{"revision":2},codes=(409,))
        self.refuses(self.at+"/partitions/P37/doorway",{"revision":3,"delta_mm":100,"center_mm":2700})
        self.refuses(self.at+"/partitions/P37/doorway",{"revision":3,"center_mm":750})
        self.refuses(self.at+"/partitions/P48/doorway",{"revision":3,"center_mm":3700},codes=(404,422))
        self.refuses(self.at+"/partitions/P90/remove",{"revision":3},codes=(404,422))
        self.assertEqual(self.request(self.at)[1]["revision"],3)
        self.assertEqual(set(d["id"] for d in self.request(self.at)[1]["layers"]),SHELL_IDS|{"partition_p37","partition_p48"})
