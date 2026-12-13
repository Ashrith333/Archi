"""Independent HTTP QA for app-owned local library and immutable revision reads."""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import uuid
from datetime import datetime,timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,urlopen

from OCP.BRepCheck import BRepCheck_Analyzer

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"archi"))
from app import Handler,Server
from sample_drawing import sample
from test_dxf import all_vertices,read_step

BRIEF="Rectangular shell 7.1 m by 4.6 m; walls 190 mm thick and 2.8 m high; slab 165 mm thick"
PRIVATE_CONTROL="Synthetic local source metadata must not be returned by the library API."


class LocalLibraryWorkflow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.store=self.folder/"projects"
        self.store.mkdir(mode=0o700)
        self.outside=self.folder/"outside-only-test-controls"
        self.outside.mkdir(mode=0o700)
        server=Server(("127.0.0.1",0),Handler)
        self.addCleanup(server.server_close)
        server.data=self.store
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        self.origin="http://127.0.0.1:"+str(server.server_port)

    def req(self,route,body=None,content_type="application/json",method=None):
        if isinstance(body,dict):
            body=json.dumps(body).encode()
        request=Request(self.origin+route,body,{"Content-Type":content_type},method=method)
        with urlopen(request,timeout=30) as response:
            data=response.read()
            return json.loads(data) if response.headers.get_content_type()=="application/json" else data

    def pdf(self):
        boundary="archi-library-independent-workshop"
        form=(f'--{boundary}\r\nContent-Disposition: form-data; name="pdf"; filename="workshop.pdf"\r\n'
              'Content-Type: application/pdf\r\n\r\n').encode()+sample()+f"\r\n--{boundary}--\r\n".encode()
        return self.req("/api/projects",form,f"multipart/form-data; boundary={boundary}")

    def brief(self):
        return self.req("/api/projects/from-brief",{"brief":BRIEF})

    def stamp(self,path,seconds):
        os.utime(path,ns=(seconds*1_000_000_000,seconds*1_000_000_000))

    def timestamp(self,seconds):
        return datetime.fromtimestamp(seconds,tz=timezone.utc).isoformat(timespec="microseconds").replace("+00:00","Z")

    def snapshot(self):
        values={}
        for p in self.store.rglob("*"):
            mode=p.lstat()
            if p.is_symlink():
                value=("link",os.readlink(p),mode.st_mtime_ns)
            elif p.is_file():
                value=("file",hashlib.sha256(p.read_bytes()).hexdigest(),mode.st_mode,mode.st_mtime_ns)
            else:
                value=("dir",mode.st_mode,mode.st_mtime_ns)
            values[str(p.relative_to(self.store))]=value
        return values

    def verify_no_private_fields(self,value,hashes=()):
        raw=json.dumps(value)
        self.assertNotIn(BRIEF,raw)
        self.assertNotIn(PRIVATE_CONTROL,raw)
        self.assertNotIn('"sha256"',raw)
        self.assertNotIn(str(self.folder),raw)
        self.assertNotIn('"raw_source"',raw)
        for value in hashes:
            self.assertNotIn(value,raw)

    def verify_jamb(self,payload,expected):
        solids=read_step(payload,self.folder)
        self.assertEqual(len(solids),5)
        self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in solids))
        pts=[tuple(round(x,6) for x in p) for p in all_vertices(solids)]
        jambs={x for x,y,z in pts if y in (0,180) and z==2050}
        self.assertEqual(jambs,set(expected))
        cut_window={y for x,y,z in pts if x in (6220,6400) and z in (910,1960)}
        self.assertEqual(cut_window,{1575,2825})

    def test_app_owned_summaries_sort_and_hide_hashes_and_future_orphans(self):
        self.assertEqual(self.req("/api/projects"),{"projects":[]})
        pdf=self.pdf()
        brief=self.brief()
        pid,p2=pdf["id"],brief["id"]
        self.assertRegex(pid,r"^[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}$")
        self.assertRegex(p2,r"^[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}$")
        doc1=self.store/pid/"revision-1"/"revision.json"
        doc2=self.store/p2/"revision-1"/"revision.json"
        # On-disk metadata sentinel emulates old local metadata extras; valid
        # model remains unchanged. Secure summary paths must allowlist fields.
        brief_doc=json.loads(doc2.read_text())
        brief_doc["source"]["raw_source"]=PRIVATE_CONTROL
        brief_doc["title"]=PRIVATE_CONTROL
        brief_doc["warnings"]=[PRIVATE_CONTROL]
        doc2.write_text(json.dumps(brief_doc))
        self.stamp(doc1,1_700_000_030)
        self.stamp(doc2,1_700_000_020)
        orphan=self.store/pid/"revision-9"
        shutil.copytree(doc1.parent,orphan)
        orphan_doc=json.loads(doc1.read_text())
        orphan_doc["revision"]=9
        orphan_doc["operation"]={"type":"restore","restored_from":1}
        (orphan/"revision.json").write_text(json.dumps(orphan_doc))
        self.stamp(orphan/"revision.json",1_700_000_100)
        (self.store/"an unrelated folder").mkdir()
        (self.store/uuid.uuid4().hex).mkdir()
        (self.store/"readme.txt").write_text("Standalone local control; not a project.")
        before=self.snapshot()

        result=self.req("/api/projects")
        self.assertEqual(set(result),{"projects"})
        self.assertEqual([p["id"] for p in result["projects"]],[pid,p2])
        for row,source,ts in zip(result["projects"],("pdf","brief"),(1_700_000_030,1_700_000_020)):
            self.assertEqual(set(row),{"id","title","current_revision","updated_at","source_kind"})
            self.assertEqual(row["current_revision"],1)
            self.assertEqual(row["source_kind"],source)
            self.assertEqual(row["updated_at"],self.timestamp(ts))
            self.assertTrue(row["title"].startswith("Project "))
        self.verify_no_private_fields(result,(pdf["source"]["sha256"],brief["source"]["sha256"]))
        self.assertEqual(self.req("/api/projects"),result)
        history=self.req("/api/projects/"+p2+"/history")
        self.assertTrue(history["complete"])
        self.assertEqual(history["current_revision"],1)
        self.verify_no_private_fields(history,(pdf["source"]["sha256"],brief["source"]["sha256"]))
        old=self.req("/api/projects/"+p2+"?revision=1")
        self.assertEqual(old["source"],{"kind":"brief"})
        self.verify_no_private_fields(old,(pdf["source"]["sha256"],brief["source"]["sha256"]))
        # The unversioned latest response may retain its certified fingerprint
        # for backwards compatibility, never arbitrary source extras.
        latest=self.req("/api/projects/"+p2)
        self.assertEqual(latest["source"],brief["source"])
        self.assertNotIn(PRIVATE_CONTROL,json.dumps(latest))
        self.assertNotIn(BRIEF,json.dumps(latest))
        pdf_at="/api/projects/"+pid
        self.assertEqual([r["revision"] for r in self.req(pdf_at+"/history")["revisions"]],[1])
        self.refuses(pdf_at+"?revision=9",404)
        self.refuses(pdf_at+"/export/step?revision=9",404)
        self.assertEqual(self.snapshot(),before)

        # Equal manifest timestamps still produce a deterministic order.
        self.stamp(doc2,1_700_000_030)
        tied=self.snapshot()
        self.assertEqual([p["id"] for p in self.req("/api/projects")["projects"]],sorted((pid,p2)))
        self.assertEqual(self.snapshot(),tied)

    def test_historical_revision_and_geometry_are_read_only(self):
        p=self.pdf()
        pid=p["id"]
        at="/api/projects/"+pid
        edited=self.req(at+"/edit",{"opening":"D01","delta_mm":300,"revision":1})
        self.assertEqual(edited["revision"],2)
        self.stamp(self.store/pid/"revision-1"/"revision.json",1_700_000_010)
        self.stamp(self.store/pid/"revision-2"/"revision.json",1_700_000_020)
        before=self.snapshot()
        history=self.req(at+"/history")
        self.assertEqual(history,{"id":pid,"current_revision":2,"complete":True,"revisions":[
            {"revision":2,"current":True,"operation":"opening_center_shift","updated_at":self.timestamp(1_700_000_020)},
            {"revision":1,"current":False,"operation":"import","updated_at":self.timestamp(1_700_000_010)},
        ]})
        self.verify_no_private_fields(history,(p["source"]["sha256"],))
        historical=self.req(at+"?revision=1")
        now=self.req(at)
        self.assertEqual(historical["revision"],1)
        self.assertEqual(historical["current_revision"],2)
        self.assertEqual(historical["source"],{"kind":"pdf"})
        self.assertEqual(historical["model"],p["model"])
        self.assertEqual(now["revision"],2)
        self.assertEqual(now["model"],edited["model"])
        self.verify_no_private_fields(historical,(p["source"]["sha256"],))
        self.verify_jamb(self.req(at+"/export/step?revision=1"),(1325,2175))
        self.verify_jamb(self.req(at+"/export/step"),(1625,2475))
        mesh=self.req(at+"/export/mesh?revision=1")
        self.assertEqual(len(mesh),5)
        south=next(part for part in mesh if part["name"]=="south")
        self.assertEqual({int(x) for x,y,z in south["vertices"] if z==2050},{1325,2175})
        self.assertEqual(self.req(at+"/history"),history)
        self.assertEqual(self.req(at)["revision"],2)
        self.refuses(at+"/edit",409,{"opening":"D01","delta_mm":300,"revision":1})
        self.assertEqual(self.snapshot(),before)

        revision3=self.req(at+"/restore",{"revision":1})
        self.assertEqual(revision3["revision"],3)
        new=self.req(at+"/history")
        self.assertEqual(new["current_revision"],3)
        self.assertTrue(new["complete"])
        self.assertEqual([r["revision"] for r in new["revisions"]],[3,2,1])
        self.assertEqual(new["revisions"][0]["operation"],"restore")
        self.assertEqual(new["revisions"][0]["restored_from"],1)
        self.assertEqual(self.req(at)["model"],p["model"])

    def refuses(self,route,status,body=None):
        before=self.snapshot()
        with self.assertRaises(HTTPError) as err:
            self.req(route,body)
        self.assertEqual(err.exception.code,status)
        denied=json.loads(err.exception.read())
        self.assertTrue(denied.get("error"))
        self.assertNotIn(PRIVATE_CONTROL,json.dumps(denied))
        self.assertFalse({"projects","revisions","model","sha256"}&set(denied))
        self.assertEqual(self.snapshot(),before)

    def copy_project(self,source,pid,where):
        shutil.copytree(self.store/source,where)
        for manifest in where.glob("revision-*/revision.json"):
            doc=json.loads(manifest.read_text())
            doc["id"]=pid
            manifest.write_text(json.dumps(doc))

    def test_inapplicable_query_options_and_out_of_root_routes_fail(self):
        pid=self.pdf()["id"]
        at="/api/projects/"+pid
        for route,status in (
            ("/api/projects?revision=1",422),
            ("/api/projects?revision=1&revision=2",422),
            (at+"/history?revision=1",422),
            (at+"?revision=1&revision=1",422),
            (at+"?rev=1",422),
            (at+"?revision",422),
            (at+"?revision=",422),
            (at+"?revision=0",422),
            (at+"?revision=01",422),
            (at+"?revision=999",404),
            (at+"/export/step?revision=1&revision=1",422),
            ("/api/projects/"+uuid.uuid4().hex,404),
            ("/api/projects/"+"0"*32+"/history",404),
            ("/api/projects/%2e%2e/outside-only-test-controls",404),
        ):
            with self.subTest(query=route.rsplit("?",1)[-1] if "?" in route else status):
                self.refuses(route,status)

    def test_synthetic_linked_or_writable_records_are_never_opened(self):
        good=self.pdf()["id"]
        rejected=[]
        symlink_project=uuid.uuid4().hex
        external=self.outside/symlink_project
        self.copy_project(good,symlink_project,external)
        (self.store/symlink_project).symlink_to(external,target_is_directory=True)
        rejected.append(symlink_project)

        for target,mode in (
            ("current","symlink"),("current","hardlink"),
            ("revision-1","directory-symlink"),
            ("revision-1/revision.json","symlink"),
            ("revision-1/revision.json","hardlink"),
            ("revision-1/revision.json","world-writable"),
            (".","world-writable"),
        ):
            pid=uuid.uuid4().hex
            project=self.store/pid
            self.copy_project(good,pid,project)
            location=project/target
            # Links point only to the synthetic copy deliberately created
            # outside the project store, never to any real environment data.
            if mode=="world-writable":
                location.chmod(0o777 if location.is_dir() else 0o666)
            else:
                safe_target=self.outside/(pid+"-synthetic")
                location.rename(safe_target)
                if mode=="hardlink":
                    os.link(safe_target,location)
                else:
                    location.symlink_to(safe_target,target_is_directory=safe_target.is_dir())
            rejected.append(pid)
        self.assertEqual([row["id"] for row in self.req("/api/projects")["projects"]],[good])
        for pid in rejected:
            for suffix in ("","/history","?revision=1","/export/step?revision=1","/export/mesh?revision=1"):
                with self.subTest(suffix=suffix,project=pid):
                    self.refuses("/api/projects/"+pid+suffix,404)

    def test_linked_artifacts_fail_and_invalid_old_manifest_is_incomplete(self):
        p=self.pdf()
        pid=p["id"]
        at="/api/projects/"+pid
        self.req(at+"/edit",{"opening":"D01","delta_mm":300,"revision":1})
        r1=self.store/pid/"revision-1"
        # A valid committed manifest must not make artifact links safe.
        for filename,mode,fmt in (("model.step","symlink","step"),("mesh.json","hardlink","mesh")):
            original=r1/filename
            foreign=self.outside/filename
            original.rename(foreign)
            if mode=="symlink":
                original.symlink_to(foreign)
            else:
                os.link(foreign,original)
            self.refuses(at+"/export/"+fmt+"?revision=1",404)
            if fmt=="mesh":
                # Scoped GLB consumes the persisted mesh; scope cannot bypass
                # the rejection. Scoped STEP is generated from the safe graph.
                self.refuses(at+"/export/glb?revision=1&layers=south",404)
        old_manifest=r1/"revision.json"
        secure_file=self.outside/"revision-control.json"
        old_manifest.rename(secure_file)
        old_manifest.symlink_to(secure_file)
        self.refuses(at+"?revision=1",404)
        self.refuses(at+"/export/step?revision=1",404)
        self.refuses(at+"/export/mesh?revision=1",404)
        history=self.req(at+"/history")
        self.assertFalse(history["complete"])
        self.assertEqual([r["revision"] for r in history["revisions"]],[2])
        self.assertEqual(self.req(at)["revision"],2)
