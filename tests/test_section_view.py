"""Independent HTTP cut checks on the synthetic workshop's analytic footprints."""
import hashlib
import json
import math
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request,urlopen

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"archi"))
from app import Handler,Server
from sample_drawing import sample

# All expected coordinates are original fixture dimensions, not derived from
# the app's BRep objects or its emitted shapes.
L,D,T,H,S=6400,4400,180,2900,160
SOUTH_DOOR=(1325,2175,0,2050)
EAST_WINDOW=(1575,2825,910,1960)
AREA_EPS=0.001
LENGTH_EPS=0.00001


def rect(u0,v0,u1,v1):
    return [(u0,v0),(u1,v0),(u1,v1),(u0,v1)]


def signed_area(points):
    p0,q0=points[0]
    return sum((p-p0)*(s-q0)-(r-p0)*(q-q0)
               for (p,q),(r,s) in zip(points,points[1:]+points[:1]))/2


class SectionWorkflow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=Path(tmp.name)/"projects"
        self.store.mkdir()
        server=Server(("127.0.0.1",0),Handler)
        self.addCleanup(server.server_close)
        server.data=self.store
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        self.origin="http://127.0.0.1:"+str(server.server_port)
        boundary="archi-section-original-synthetic-workshop"
        form=(f'--{boundary}\r\nContent-Disposition: form-data; name="pdf"; filename="workshop.pdf"\r\n'
              'Content-Type: application/pdf\r\n\r\n').encode()+sample()+f"\r\n--{boundary}--\r\n".encode()
        result=self.req("/api/projects",form,f"multipart/form-data; boundary={boundary}")
        self.at="/api/projects/"+result["id"]

    def req(self,route,body=None,ctype="application/json"):
        if isinstance(body,dict):
            body=json.dumps(body).encode()
        with urlopen(Request(self.origin+route,body,{"Content-Type":ctype}),timeout=30) as result:
            return json.loads(result.read())

    def cut(self,axis,coord,revision=None):
        query={"axis":axis,"coordinate_mm":coord}
        if revision is not None:query["revision"]=revision
        return self.req(self.at+"/section?"+urlencode(query))

    def state(self):
        # Check file content and membership, not just the reported revision.
        return {
            str(p.relative_to(self.store)): hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
            for p in self.store.rglob("*")
        }

    def verify_footprint(self,section,axis,coord,want,revision=1):
        self.assertEqual(section["source_revision"],revision)
        self.assertEqual(section["units"],"mm")
        meta=section["plane"]
        self.assertEqual(meta["axis"],axis)
        expected_axes={"x":("y","z"),"y":("x","z"),"z":("x","y")}
        self.assertEqual((meta["u_world_axis"],meta["v_world_axis"]),expected_axes[axis])
        self.assertAlmostEqual(meta["coordinate_mm"],coord,delta=LENGTH_EPS)
        regions={}
        # Independent verification of rings (including hole winding and their
        # associated cut region) and areas computed from actual emitted points.
        for path in section["paths"]:
            self.assertIs(path["closed"],True)
            points=[tuple(point) for point in path["points_mm"]]
            self.assertEqual(points[0],points[-1])
            points=points[:-1]
            self.assertGreaterEqual(len(points),4)
            self.assertTrue(all(len(p)==2 and all(math.isfinite(v) for v in p) for p in points))
            self.assertEqual(len(points),len(set(points)))
            self.assertTrue(all(
                (abs(x-a)<LENGTH_EPS)!=(abs(y-b)<LENGTH_EPS)
                for (x,y),(a,b) in zip(points,points[1:]+points[:1])
            ))
            self.assertIn(path["role"],("outer","hole"))
            area=signed_area(points)
            if path["role"]=="outer":
                self.assertGreater(area,0)
            else:
                self.assertLess(area,0)
            region=regions.setdefault((path["layer"],path["region"]),{"outer":[],"hole":[]})
            region[path["role"]].append((points,area))
        by_layer={}
        for (layer,_),region in regions.items():
            self.assertEqual(len(region["outer"]),1)
            outline,outer_area=region["outer"][0]
            holes=[points for points,_ in region["hole"]]
            area=outer_area+sum(a for _,a in region["hole"])
            by_layer.setdefault(layer,[]).append((outline,holes,area))
        self.assertEqual(set(by_layer),set(want))
        self.assertEqual(set(section["layer_area_mm2"]),set(want))
        total=0
        for layer,expected_regions in want.items():
            self.assertEqual(len(by_layer[layer]),len(expected_regions))
            layer_area=0
            unused=list(by_layer[layer])
            for outer,holes in expected_regions:
                same_outer=[(i,actual) for i,actual in enumerate(unused)
                            if self.same_loop(actual[0],outer)]
                self.assertEqual(len(same_outer),1,msg=(layer,outer,unused))
                i,(_,got_holes,got_area)=same_outer[0]
                del unused[i]
                self.assertEqual(len(got_holes),len(holes))
                for hole in holes:
                    self.assertEqual(sum(self.same_loop(got,hole) for got in got_holes),1)
                expected_area=abs(signed_area(outer))-sum(abs(signed_area(h)) for h in holes)
                self.assertAlmostEqual(got_area,expected_area,delta=AREA_EPS)
                layer_area+=expected_area
            self.assertAlmostEqual(section["layer_area_mm2"][layer],layer_area,delta=AREA_EPS)
            total+=layer_area
        self.assertAlmostEqual(section["section_area_mm2"],total,delta=AREA_EPS)

    def same_loop(self,actual,want):
        def nearby(p,q):
            return all(abs(a-b)<LENGTH_EPS for a,b in zip(p,q))

        # A kernel may retain collinear intermediate vertices after slicing.
        # Remove those only when they are strictly on the connecting segment,
        # not reversals; the surviving corners must match in cyclic order.
        clean=[]
        for i,b in enumerate(actual):
            a,c=actual[i-1],actual[(i+1)%len(actual)]
            ab=(b[0]-a[0],b[1]-a[1])
            bc=(c[0]-b[0],c[1]-b[1])
            collinear=abs(ab[0]*bc[1]-ab[1]*bc[0])<LENGTH_EPS
            same_direction=ab[0]*bc[0]+ab[1]*bc[1]>0
            if not (collinear and same_direction):
                clean.append(b)
        if len(clean)!=len(want):
            return False
        for loop in (list(want),list(reversed(want))):
            if any(all(nearby(p,q) for p,q in zip(clean,loop[i:]+loop[:i])) for i in range(len(loop))):
                return True
        return False

    def x_opening(self,is_open):
        return {
            "south":[(rect(0,SOUTH_DOOR[3] if is_open else 0,T,H),[])],
            "north":[(rect(D-T,0,D,H),[])],
            "slab":[(rect(0,-S,D,0),[])],
        }

    def test_vertical_door_window_and_in_plane_hole(self):
        state=self.state()
        door=self.cut("x",1750)
        self.verify_footprint(door,"x",1750,self.x_opening(True))
        # Through the window: east appears as two disjoint regions, independent
        # from the solid west wall and slab.
        y_expected={
            "west":[(rect(0,0,T,H),[])],
            "east":[(rect(L-T,0,L,EAST_WINDOW[2]),[]),
                    (rect(L-T,EAST_WINDOW[3],L,H),[])],
            "slab":[(rect(0,-S,L,0),[])],
        }
        self.verify_footprint(self.cut("y",2200),"y",2200,y_expected)
        # Parallel to east wall face but strictly inside the wall thickness:
        # one enclosing east cut with a true rectangular hole, not two regions.
        east_hole=(rect(T,0,D-T,H),[rect(EAST_WINDOW[0],EAST_WINDOW[2],EAST_WINDOW[1],EAST_WINDOW[3])])
        inside_east=self.cut("x",L-T/2)
        east_expected={**self.x_opening(False),"east":[east_hole]}
        self.verify_footprint(inside_east,"x",L-T/2,east_expected)
        notch=[(0,0),(SOUTH_DOOR[0],0),(SOUTH_DOOR[0],SOUTH_DOOR[3]),
               (SOUTH_DOOR[1],SOUTH_DOOR[3]),(SOUTH_DOOR[1],0),(L,0),(L,H),(0,H)]
        self.verify_footprint(self.cut("y",90),"y",90,{
            "south":[(notch,[])],"slab":[(rect(0,-S,L,0),[])],
        })
        self.assertEqual(self.cut("x",L-T/2),inside_east)
        self.assertEqual(self.state(),state)

    def test_horizontal_cut_through_openings_then_above_and_slab_only(self):
        voids={
            "south":[(rect(0,0,SOUTH_DOOR[0],T),[]),(rect(SOUTH_DOOR[1],0,L,T),[])],
            "north":[(rect(0,D-T,L,D),[])],
            "west":[(rect(0,T,T,D-T),[])],
            "east":[(rect(L-T,T,L,EAST_WINDOW[0]),[]),(rect(L-T,EAST_WINDOW[1],L,D-T),[])],
        }
        self.verify_footprint(self.cut("z",1000),"z",1000,voids)
        solid={**voids,"south":[(rect(0,0,L,T),[])],"east":[(rect(L-T,T,L,D-T),[])]}
        self.verify_footprint(self.cut("z",2100),"z",2100,solid)
        self.verify_footprint(self.cut("z",-100),"z",-100,{"slab":[(rect(0,0,L,D),[])]})

    def test_old_cut_is_stable_while_latest_uses_edited_door(self):
        before=self.cut("x",1750,1)
        self.verify_footprint(before,"x",1750,self.x_opening(True))
        edited=self.req(self.at+"/edit",{"opening":"D01","delta_mm":1000,"revision":1})
        self.assertEqual(edited["revision"],2)
        state=self.state()
        self.assertEqual(self.cut("x",1750,1),before)
        self.verify_footprint(self.cut("x",1750),"x",1750,self.x_opening(False),2)
        self.verify_footprint(self.cut("x",2750,1),"x",2750,self.x_opening(False),1)
        self.verify_footprint(self.cut("x",2750,2),"x",2750,self.x_opening(True),2)
        self.assertEqual(self.state(),state)

    def test_invalid_outside_and_face_coincident_cuts_do_not_write(self):
        state=self.state()
        for suffix in (
            "", "?axis=x", "?coordinate_mm=1750", "?axis=w&coordinate_mm=1750",
            "?axis=x&axis=z&coordinate_mm=1750", "?axis=x&coordinate_mm=1750&coordinate_mm=2200",
            "?axis=x&coordinate_mm=", "?axis=x&coordinate_mm=NaN", "?axis=x&coordinate_mm=Infinity",
            "?axis=x&coordinate_mm=1e3", "?axis=x&coordinate_mm=1000001",
            "?axis=x&coordinate_mm=1750&layers=south", "?axis=x&coordinate_mm=1750&revision=0",
            "?axis=x&coordinate_mm=1750&revision=1&revision=1",
            "?axis=x&coordinate_mm=-5", "?axis=y&coordinate_mm=4500", "?axis=x&coordinate_mm=6400",
            "?axis=x&coordinate_mm=0", "?axis=z&coordinate_mm=-160", "?axis=z&coordinate_mm=2900",
            "?axis=z&coordinate_mm=0", "?axis=x&coordinate_mm=1325", "?axis=y&coordinate_mm=1575",
            "?axis=z&coordinate_mm=910", "?axis=x&coordinate_mm=1325.0000004",
        ):
            with self.subTest(query=suffix),self.assertRaises(HTTPError) as err:
                self.req(self.at+"/section"+suffix)
            self.assertEqual(err.exception.code,422)
        with self.assertRaises(HTTPError) as err:
            self.cut("x",1750,77)
        self.assertEqual(err.exception.code,404)
        self.assertEqual(self.state(),state)
        self.assertEqual(self.req(self.at)["revision"],1)
