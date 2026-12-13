"""Black-box written-brief QA, including private-source retention and exact STEP."""
import hashlib
import json
import math
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from unittest.mock import patch

from OCP.BRepCheck import BRepCheck_Analyzer

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"archi"))
from app import Handler,Server
from test_dxf import read_step
from test_ifc import bounds,box,common_volume,cut,volume

# Authored independently of the runtime parser, app fixture, and comparison
# artifacts. Distinct explicit source units normalize to exact millimetres.
L,D,T,H,S=7425,5135,180,2930,165
DOOR={"id":"D13","wall":"south","center":2115,"width":875,"height":2085,"base":0}
WINDOW={"id":"W07","wall":"east","center":2875,"width":1250,"height":1040,"base":825}
SHELL="Rectangular shell 7.425 m by 5.135 m; walls 180 mm thick and 2.93 m high; slab 165 mm thick"
DOOR_LINE="door D13 on south wall, center 2.115 m, width 875 mm, height 2085 mm, sill 0 mm"
WINDOW_LINE="window W07 on east wall, center 2.875 m, width 1250 mm, height 1.04 m, sill 825 mm"
BRIEF="; ".join((SHELL,DOOR_LINE,WINDOW_LINE))


def analytic_regions(openings):
    # Ground truth chooses different wall corner ownership than the application.
    walls={
        "south":box(T,0,0,L-T,T,H),
        "north":box(T,D-T,0,L-T,D,H),
        "west":box(0,0,0,T,D,H),
        "east":box(L-T,0,0,L,D,H),
    }
    voids=[]
    for op in openings:
        lo,hi=op["center"]-op["width"]/2,op["center"]+op["width"]/2
        z0,z1=op["base"],op["base"]+op["height"]
        coords={"south":(lo,0,z0,hi,T,z1),"east":(L-T,lo,z0,L,hi,z1)}
        void=box(*coords[op["wall"]])
        voids.append(void)
        walls[op["wall"]]=cut(walls[op["wall"]],void)
    return [*walls.values(),box(0,0,-S,L,D,0)],voids


class WrittenBriefWorkflow(unittest.TestCase):
    preview_path="/api/brief/preview"
    create_path="/api/projects/from-brief"

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.store=self.folder/"projects"
        self.store.mkdir()
        srv=Server(("127.0.0.1",0),Handler)
        self.addCleanup(srv.server_close)
        srv.data=self.store
        worker=threading.Thread(target=srv.serve_forever,daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(srv.shutdown)
        self.origin="http://127.0.0.1:"+str(srv.server_port)

    def req(self,route,body=None,headers=None):
        if isinstance(body,(dict,list)):
            body=json.dumps(body).encode()
        send_headers={"Content-Type":"application/json",**(headers or {})}
        with urlopen(Request(self.origin+route,body,send_headers),timeout=40) as reply:
            value=reply.read()
            if reply.headers.get_content_type()=="application/json":
                value=json.loads(value)
            return reply.status,value

    def state(self):
        return {
            str(p.relative_to(self.store)): hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
            for p in self.store.rglob("*")
        }

    def expected_graph(self,model,openings):
        for key,value in (("length",L),("depth",D),("thickness",T),("height",H),("slab",S)):
            self.assertAlmostEqual(model[key],value,places=6)
        by_id={row["id"]:row for row in model["openings"]}
        self.assertEqual(set(by_id),{op["id"] for op in openings})
        self.assertEqual(len(model["openings"]),len(openings))
        for expected in openings:
            actual=by_id[expected["id"]]
            self.assertEqual(actual["wall"],expected["wall"])
            for field in ("center","width","height","base"):
                self.assertAlmostEqual(actual[field],expected[field],places=6)

    def verify_step(self,at,openings):
        status,raw=self.req(at+"/export/step")
        self.assertEqual(status,200)
        reopened=read_step(raw,self.folder)
        self.assertEqual(len(reopened),5)
        self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in reopened))
        extents=[bounds(s) for s in reopened]
        observed=[min(b[i] for b in extents) if i<3 else max(b[i] for b in extents) for i in range(6)]
        for actual,expected in zip(observed,(0,0,-S,L,D,H)):
            self.assertAlmostEqual(actual,expected,delta=.01)
        expected,voids=analytic_regions(openings)
        theoretical=(L*D-(L-2*T)*(D-2*T))*H+L*D*S-T*sum(op["width"]*op["height"] for op in openings)
        actual=sum(map(volume,reopened))
        intersection=sum(common_volume(s,r) for s in reopened for r in expected)
        self.assertTrue(math.isclose(actual,theoretical,rel_tol=0,abs_tol=1))
        self.assertAlmostEqual(actual,intersection,delta=1)
        self.assertAlmostEqual(theoretical,intersection,delta=1)
        self.assertAlmostEqual(sum(common_volume(s,r) for i,s in enumerate(reopened) for r in reopened[i+1:]),0,delta=1)
        for void in voids:
            self.assertAlmostEqual(sum(common_volume(s,void) for s in reopened),0,delta=1)

    def test_preview_then_explicit_commit_builds_exact_model_without_storing_brief(self):
        raw_brief="  "+BRIEF+"\n"
        expected={"brief":raw_brief}
        before=self.state()
        status,preview=self.req(self.preview_path,expected)
        self.assertEqual(status,200)
        self.assertEqual(set(preview),{"model","warnings","planner"})
        self.expected_graph(preview["model"],[DOOR,WINDOW])
        self.assertEqual(self.state(),before)
        self.assertEqual(self.req(self.preview_path,expected)[1],preview)
        self.assertEqual(self.state(),before)

        status,made=self.req(self.create_path,expected)
        self.assertEqual(status,201)
        self.assertEqual(made["revision"],1)
        self.assertEqual(made["model"],preview["model"])
        self.assertEqual(made["planner"],preview["planner"])
        self.assertEqual(made["source"],{
            "kind":"brief","method":"deterministic-written-brief-v1",
            "sha256":hashlib.sha256(raw_brief.encode("utf-8")).hexdigest(),
        })
        self.assertEqual(made["operation"]["type"],"import")
        self.assertEqual(len([p for p in self.store.iterdir() if p.is_dir()]),1)
        at="/api/projects/"+made["id"]
        self.verify_step(at,[DOOR,WINDOW])
        status,pdf=self.req(at+"/export/pdf")
        self.assertEqual(status,200)
        self.assertTrue(pdf.startswith(b"%PDF-"))
        stored=self.req(at)[1]
        self.assertEqual(stored["source"],made["source"])
        self.assertEqual(stored["model"],preview["model"])

        # Read both project metadata and generated artifacts as bytes. Numbered
        # dimensions may appear in CAD outputs; the original prose must not.
        for value in (made,stored):
            self.assertNotIn(BRIEF,json.dumps(value))
        for file in self.store.rglob("*"):
            if file.is_file():
                data=file.read_bytes()
                for original in (BRIEF,SHELL,DOOR_LINE,WINDOW_LINE):
                    self.assertNotIn(original.encode("utf-8"),data,msg=file.name)

    def test_opening_free_units_and_offline_path(self):
        exact="Rectangular shell 24 ft by 17 ft\nwalls 7 in thick and 115 in high\nslab 6.5 in thick"
        before=self.state()
        # The existing optional external extraction checker is for vector PDF,
        # not this deterministic path, even if that setting is enabled.
        with patch.dict(os.environ,{"STUDIO_ASTRA_VERIFY":"1","OPENAI_API_KEY":"synthetic-noncredential"}):
            with patch("model.urllib.request.urlopen",side_effect=AssertionError("unexpected network request")) as outbound:
                status,view=self.req(self.preview_path,{"brief":exact})
                self.assertEqual(status,200)
                m=view["model"]
                for k,v in (("length",7315.2),("depth",5181.6),("thickness",177.8),("height",2921),("slab",165.1)):
                    self.assertAlmostEqual(m[k],v,places=6)
                self.assertEqual(m["openings"],[])
                self.assertEqual(self.state(),before)
                model_brief="Rectangular shell 742.5 cm by 513.5 cm; walls 18 cm thick and 293 cm high; slab 16.5 cm thick"
                self.assertEqual(self.req(self.preview_path,{"brief":model_brief+"; no openings"})[1]["model"]["openings"],[])
                status,made=self.req(self.create_path,{"brief":model_brief})
                self.assertEqual(status,201)
                self.expected_graph(made["model"],[])
                outbound.assert_not_called()
        self.verify_step("/api/projects/"+made["id"],[])

    def rejects(self,body,headers=None,status=422):
        before=self.state()
        for endpoint in (self.preview_path,self.create_path):
            with self.subTest(endpoint=endpoint),self.assertRaises(HTTPError) as err:
                self.req(endpoint,body,headers)
            self.assertEqual(err.exception.code,status)
            reply=json.loads(err.exception.read())
            self.assertTrue(reply.get("error"))
            self.assertFalse({"id","revision","model"}&set(reply))
            self.assertEqual(self.state(),before)

    def test_ambiguous_incompatible_and_invalid_briefs_never_commit(self):
        cases={
            "missing units on footprint":BRIEF.replace("7.425 m by 5.135 m","7.425 by 5.135"),
            "missing units on opening location":BRIEF.replace("center 2.115 m","center 2.115"),
            "missing explicit sill":BRIEF.replace(", sill 0 mm",""),
            "approximate":BRIEF.replace("7.425 m","about 7.425 m"),
            "nonrectangular":BRIEF.replace("Rectangular shell","L-shaped shell"),
            "multilevel":BRIEF+"; build a second storey",
            "roof":BRIEF+"; add a pitched roof",
            "gaps near corner":BRIEF.replace("center 2.115 m","center 400 mm"),
            "opening above wall top":BRIEF.replace("height 2085 mm","height 3300 mm"),
            "same opening marked twice":BRIEF+"; "+DOOR_LINE,
            "opening type conflicts with mark":BRIEF.replace("window W07","window D07"),
            "contradictory openings":BRIEF+"; no openings",
            "conflicting dimensions":BRIEF+"; walls 215 mm thick and 2.95 m high",
            "excessive size":BRIEF.replace("7.425 m","50 m"),
        }
        for label,value in cases.items():
            with self.subTest(case=label):
                self.rejects({"brief":value})
        self.assertEqual(self.state(),{})

    def test_strict_json_rejects_alternate_inputs_and_foreign_origin(self):
        for body in (
            {},{"brief":""},{"brief":17},{"brief":BRIEF,"model":{}},
            [],b'{"brief":"one","brief":"another"}',b'{"brief":',b'{"brief":"\\ud800"}',
        ):
            with self.subTest(body_kind=type(body).__name__):
                self.rejects(body)
        self.rejects({"brief":BRIEF},{"Content-Type":"text/plain"})
        self.rejects({"brief":BRIEF},{"Origin":"https://foreign.example"},403)
        self.assertEqual(self.state(),{})
