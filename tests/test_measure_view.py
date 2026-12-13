"""Black-box measurement QA with independently enumerated workshop vertices."""
import hashlib
import itertools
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

L,D,T,H,S=6400,4400,180,2900,160
DOOR_EDGES=(1325,2175)
DOOR_TOP=2050
WINDOW_EDGES=(1575,2825)
WINDOW_LEVELS=(910,1960)


def corners(xs,ys,zs):
    return set(itertools.product(xs,ys,zs))


def analytic_vertices(shift=0):
    result={
        "slab":corners((0,L),(0,D),(-S,0)),
        "south":corners((0,L),(0,T),(0,H)),
        "north":corners((0,L),(D-T,D),(0,H)),
        "west":corners((0,T),(T,D-T),(0,H)),
        "east":corners((L-T,L),(T,D-T),(0,H)),
    }
    result["south"] |= corners(tuple(x+shift for x in DOOR_EDGES),(0,T),(0,DOOR_TOP))
    result["east"] |= corners((L-T,L),WINDOW_EDGES,WINDOW_LEVELS)
    return {(name,point) for name,coordinates in result.items() for point in coordinates}


def key(vertex):
    return vertex["layer"],tuple(vertex["world_mm"])


class MeasureWorkflow(unittest.TestCase):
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
        boundary="measurement-test-workshop"
        source=(f'--{boundary}\r\nContent-Disposition: form-data; name="pdf"; filename="workshop.pdf"\r\n'
                'Content-Type: application/pdf\r\n\r\n').encode()+sample()+f"\r\n--{boundary}--\r\n".encode()
        result=self.req("/api/projects",source,f"multipart/form-data; boundary={boundary}")
        self.at="/api/projects/"+result["id"]

    def req(self,route,body=None,content_type="application/json"):
        if isinstance(body,dict):
            body=json.dumps(body).encode()
        with urlopen(Request(self.origin+route,body,{"Content-Type":content_type}),timeout=30) as reply:
            return json.loads(reply.read())

    def catalog(self,revision=None):
        return self.req(self.at+"/vertices"+("" if revision is None else "?"+urlencode({"revision":revision})))

    def measure(self,a,b,revision=None):
        query={"first_id":a,"second_id":b}
        if revision is not None:query["revision"]=revision
        return self.req(self.at+"/measure?"+urlencode(query))

    def state(self):
        return {
            str(p.relative_to(self.store)): hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
            for p in self.store.rglob("*")
        }

    def check_catalog(self,catalog,revision,shift=0):
        self.assertEqual(catalog["source_revision"],revision)
        self.assertEqual(catalog["units"],"mm")
        self.assertEqual(catalog["coordinate_precision_mm"],1e-7)
        vertices=catalog["vertices"]
        self.assertEqual(len(vertices),56)
        by_position={key(v):v for v in vertices}
        self.assertEqual(len(by_position),56)
        self.assertEqual(set(by_position),analytic_vertices(shift))
        self.assertEqual([key(v) for v in vertices],sorted(by_position))
        self.assertEqual(len({v["id"] for v in vertices}),56)
        for vertex in vertices:
            self.assertRegex(vertex["id"],r"^v_[0-9a-f]{24}$")
            self.assertEqual(len(vertex["world_mm"]),3)
            self.assertTrue(all(math.isfinite(x) for x in vertex["world_mm"]))
        return by_position

    def check_length(self,a,b,delta,revision=1):
        out=self.measure(a["id"],b["id"],revision)
        self.assertEqual(out["source_revision"],revision)
        self.assertEqual(out["units"],"mm")
        self.assertEqual(out["coordinate_precision_mm"],1e-7)
        self.assertEqual(out["method"],"brep_vertex_to_vertex")
        self.assertEqual(out["from"],a)
        self.assertEqual(out["to"],b)
        self.assertEqual(out["delta_mm"],dict(zip(("x","y","z"),delta)))
        self.assertAlmostEqual(out["distance_mm"],math.hypot(*delta),delta=0.000001)
        return out

    def test_analytic_vertices_distances_deltas_and_layer_identity(self):
        snapshot=self.state()
        catalog=self.catalog()
        v=self.check_catalog(catalog,1)
        self.assertEqual(self.catalog(1),catalog)

        low=v["slab",(0,0,-S)]
        high=v["slab",(L,D,0)]
        self.check_length(low,high,(L,D,S))
        self.check_length(high,low,(-L,-D,-S))
        # Length, depth and slab thickness independently, not just a single
        # diagonal. Then cross layers for the full building's vertical rise.
        self.check_length(low,v["slab",(L,0,-S)],(L,0,0))
        self.check_length(low,v["slab",(0,D,-S)],(0,D,0))
        self.check_length(low,v["slab",(0,0,0)],(0,0,S))
        self.check_length(low,v["north",(L,D,H)],(L,D,H+S))
        self.check_length(v["south",(DOOR_EDGES[0],0,DOOR_TOP)],
                          v["south",(DOOR_EDGES[1],0,DOOR_TOP)],(850,0,0))
        self.check_length(v["east",(L,WINDOW_EDGES[0],WINDOW_LEVELS[0])],
                          v["east",(L,WINDOW_EDGES[1],WINDOW_LEVELS[0])],(0,1250,0))
        self.check_length(v["east",(L,WINDOW_EDGES[0],WINDOW_LEVELS[0])],
                          v["east",(L,WINDOW_EDGES[0],WINDOW_LEVELS[1])],(0,0,1050))
        # The floor and the external wall have separate semantic vertices at
        # the same coordinates. Distinct IDs should not produce a fake distance.
        a,b=v["slab",(0,0,0)],v["south",(0,0,0)]
        self.assertNotEqual(a["id"],b["id"])
        self.check_length(a,b,(0,0,0))
        self.assertEqual(self.state(),snapshot)

    def test_revision_history_preserves_unmoved_ids_and_invalidates_moved_ids(self):
        baseline=self.catalog(1)
        old=self.check_catalog(baseline,1)
        edit=self.req(self.at+"/edit",{"opening":"D01","delta_mm":1000,"revision":1})
        self.assertEqual(edit["revision"],2)
        snapshot=self.state()
        current=self.catalog()
        new=self.check_catalog(current,2,1000)
        self.assertEqual(self.catalog(2),current)
        self.assertEqual(self.catalog(1),baseline)
        unchanged=set(old)&set(new)
        self.assertEqual(len(unchanged),48)
        for vertex in unchanged:
            self.assertEqual(old[vertex],new[vertex])
        old_only={v["id"] for k,v in old.items() if k not in unchanged}
        new_only={v["id"] for k,v in new.items() if k not in unchanged}
        self.assertEqual(len(old_only),8)
        self.assertEqual(len(new_only),8)
        self.assertFalse(old_only & {v["id"] for v in new.values()})
        self.assertFalse(new_only & {v["id"] for v in old.values()})

        lhs=old["south",(1325,0,2050)]
        rhs=new["south",(2325,0,2050)]
        fixed=old["slab",(0,0,0)]
        self.check_length(fixed,lhs,(1325,0,2050),1)
        self.check_length(fixed,rhs,(2325,0,2050),2)
        with self.assertRaises(HTTPError) as missing_old:
            self.measure(fixed["id"],rhs["id"],1)
        self.assertEqual(missing_old.exception.code,422)
        with self.assertRaises(HTTPError) as missing_new:
            self.measure(fixed["id"],lhs["id"],2)
        self.assertEqual(missing_new.exception.code,422)
        self.assertEqual(self.state(),snapshot)

    def test_bad_queries_are_explicit_and_read_only(self):
        v=self.check_catalog(self.catalog(),1)
        a=v["slab",(0,0,-S)]["id"]
        b=v["slab",(L,D,0)]["id"]
        base=urlencode({"first_id":a,"second_id":b})
        snapshot=self.state()
        cases=[
            ("vertices?revision=",422),("vertices?revision=-2",422),("vertices?revision=1.0",422),
            ("vertices?revision=1&revision=1",422),("vertices?rev=1",422),("vertices?revision=88",404),
            ("measure",422),("measure?first_id="+a,422),("measure?second_id="+b,422),
            ("measure?"+base+"&first_id="+a,422),("measure?"+base+"&second_id="+b,422),
            ("measure?first_id="+a+"&second_id="+a,422),
            ("measure?first_id="+a+"&second_id=garbage",422),
            ("measure?first_id="+a+"&second_id=",422),
            ("measure?first_id="+a+"&second_id=v_"+("f"*24),422),
            ("measure?first_id="+a+"&second_id="+b.upper(),422),
            ("measure?"+base+"&revision=0",422),("measure?"+base+"&revision=1e0",422),
            ("measure?"+base+"&revision=1&revision=1",422),("measure?"+base+"&revision=99",404),
            ("measure?"+base+"&units=in",422),
        ]
        for path,status in cases:
            with self.subTest(path=path),self.assertRaises(HTTPError) as err:
                self.req(self.at+"/"+path)
            self.assertEqual(err.exception.code,status)
            data=json.loads(err.exception.read())
            self.assertTrue(data.get("error"))
            self.assertFalse({"distance_mm","vertices","delta_mm"}&set(data))
            self.assertEqual(self.state(),snapshot)
        for path in ("vertices","measure?"+base):
            with self.subTest(get_body=path),self.assertRaises(HTTPError) as err:
                with urlopen(Request(self.origin+self.at+"/"+path,b"{}",method="GET"),timeout=10):
                    pass
            self.assertEqual(err.exception.code,422)
            self.assertEqual(self.state(),snapshot)
        self.assertEqual(self.req(self.at)["revision"],1)
