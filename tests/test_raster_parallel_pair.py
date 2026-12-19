import unittest
from hashlib import sha256

from intake import InputError
from partition import add_partition_solids
from raster_bim_pair import PARALLEL_PROFILE, PROFILE, inspect, review
from project_library import raster_provenance
from raster_parallel_fixture import encoded, GAPS, MEASURE, parallel_png
from raster_pair_fixture import img, M, G


class RasterParallelPair(unittest.TestCase):
    def test_review_keeps_exact_calibration_hosts_and_independent_heights(self):
        graph, record, digest=review(encoded(),MEASURE,GAPS)
        self.assertEqual(digest,sha256(parallel_png()).hexdigest())
        self.assertEqual(record["profile"],PARALLEL_PROFILE)
        self.assertEqual(record["scale"],{"numerator":50,"denominator":1})
        self.assertEqual((graph["length"],graph["depth"],graph["thickness"],graph["height"],graph["slab"]),
                         (9000,6800,200,2750,155))
        self.assertEqual([(p["id"],p["axis"],p["start"],p["end"],p["centerline"],p["doorway"])
                          for p in graph["partitions"]],[
            ("P01","x",1100,4000,4850,{"id":"D01","center":3050,"width":900,"height":2070}),
            ("P02","x",1400,8000,2550,{"id":"D02","center":5000,"width":900,"height":2070})])
        bodies=add_partition_solids(graph,{})
        self.assertAlmostEqual(bodies["partition_p01"].Volume(),(2900*2750-900*2070)*200,places=5)
        self.assertAlmostEqual(bodies["partition_p02"].Volume(),(6600*2750-900*2070)*200,places=5)
        self.assertIs(raster_provenance(record,graph,initial=True),record)

    def test_ambiguous_unscaled_and_changed_confirmation_refuse(self):
        for name in ("same_band","misaligned","joined"):
            with self.subTest(name=name), self.assertRaises(InputError):
                inspect(encoded(name))
        with self.assertRaisesRegex(InputError,"different scales"):
            review(encoded(),{**MEASURE,"depth_mm":6801},GAPS)
        for confirmed in (GAPS[:1], GAPS[::-1], [[60,44,79,48],GAPS[1]]):
            with self.subTest(confirmed=confirmed), self.assertRaisesRegex(InputError,"Confirm the exact location"):
                review(encoded(),MEASURE,confirmed)

    def test_old_profile_still_reopens_and_both_reject_wrong_identity(self):
        for source,measure,gaps,profile,other in [
                (img(),M,G,PROFILE,PARALLEL_PROFILE),
                (encoded(),MEASURE,GAPS,PARALLEL_PROFILE,PROFILE)]:
            graph,record,_=review(source,measure,gaps)
            self.assertEqual(record["profile"],profile)
            self.assertIs(raster_provenance(record,graph,initial=True),record)
            with self.assertRaisesRegex(InputError,"orientation"):
                raster_provenance({**record,"profile":other},graph,initial=True)


class RasterParallelHttp(unittest.TestCase):
    def test_http_refusal_create_edit_and_native_roundtrip(self):
        import json
        from pathlib import Path
        import tempfile
        import threading
        from urllib.error import HTTPError
        from urllib.request import Request, urlopen

        import app
        import cadquery as cq
        from ifc_import import read_ifc
        from ifc_export import ifcopenshell
        if ifcopenshell is None:
            self.skipTest("Optional IfcOpenShell unavailable")

        with tempfile.TemporaryDirectory() as tmp, app.Server(("127.0.0.1",0),app.Handler) as server:
            server.data=Path(tmp)
            t=threading.Thread(target=server.serve_forever,daemon=True)
            t.start()
            self.addCleanup(t.join)
            self.addCleanup(server.shutdown)
            def call(path,expect,body=None):
                req=Request(f"http://127.0.0.1:{server.server_port}"+path,
                            data=None if body is None else json.dumps(body).encode(),
                            headers={"Content-Type":"application/json"})
                try:
                    with urlopen(req,timeout=40) as r:
                        status,data=r.status,r.read()
                except HTTPError as e:
                    status,data=e.code,e.read()
                self.assertEqual(status,expect,(path,data[:500]))
                return data
            def decoded(path,expect,body=None):
                return json.loads(call(path,expect,body))
            inspect_url="/api/raster-bim-pair/inspect"
            review_url="/api/raster-bim-pair/review"
            create_url="/api/projects/from-raster-bim-pair-review"
            for variant in ("same_band","misaligned","joined"):
                call(inspect_url,422,{"png_base64":encoded(variant)})
            observed=decoded(inspect_url,200,{"png_base64":encoded()})
            self.assertEqual(observed["gaps_px"],GAPS)
            body={"png_base64":encoded(),"measurements":MEASURE,"confirmed_gaps_px":GAPS}
            call(review_url,422,{**body,"measurements":{**MEASURE,"depth_mm":6801}})
            call(review_url,422,{**body,"confirmed_gaps_px":GAPS[::-1]})
            r=decoded(review_url,200,body)
            token=r["review_token"]
            call(create_url,422,{**body,"measurements":{**MEASURE,"wall_height_mm":2800},"review_token":token})
            self.assertFalse(list(server.data.iterdir()))
            r1=decoded(create_url,201,{**body,"review_token":token})
            self.assertTrue(r1["policy"]["exterior_locked"])
            path="/api/projects/"+r1["id"]
            stale="/export/step?revision=1"
            old_step=call(path+stale,200)
            self.assertTrue(old_step.startswith(b"ISO-10303-21;"))
            with tempfile.TemporaryDirectory() as native_tmp:
                step_path=Path(native_tmp)/"reviewed.step"
                step_path.write_bytes(old_step)
                solids=cq.importers.importStep(str(step_path)).solids().vals()
                self.assertEqual(len(solids),7)
                self.assertTrue(all(s.isValid() for s in solids))
            old_ifc=call(path+"/export/ifc?revision=1",200)
            r2=decoded(path+"/partitions/P02/doorway",201,{"revision":1,"delta_mm":125})
            reopened=decoded(path,200)
            self.assertEqual((r2["revision"],reopened["revision"]),(2,2))
            self.assertEqual(r2["source"],r1["source"])
            self.assertEqual(r2["model"]["partitions"][0],r1["model"]["partitions"][0])
            self.assertEqual(r2["model"]["partitions"][1]["doorway"]["center"],5125)
            self.assertEqual(call(path+stale,200),old_step)
            new_ifc=call(path+"/export/ifc?revision=2",200)
            def native(source):
                f=ifcopenshell.file.from_string(source.decode())
                self.assertEqual(f.schema,"IFC4")
                return {o.RelatedOpeningElement.Tag:(o.RelatedOpeningElement.GlobalId,
                         o.RelatingBuildingElement.Tag,o.RelatingBuildingElement.GlobalId)
                        for o in f.by_type("IfcRelVoidsElement")}
            ids=native(old_ifc)
            self.assertEqual({tag:rel[1] for tag,rel in ids.items()},{"D01":"P01","D02":"P02"})
            self.assertEqual(native(new_ifc),ids)
            self.assertEqual(read_ifc(new_ifc)["model"]["partitions"],r2["model"]["partitions"])
            server.shutdown()
            t.join()
