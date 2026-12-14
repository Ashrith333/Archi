"""Independent authored drawing, native extents, all-or-none read-only intake."""
import http.client
import io
import json
import math
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import ezdxf
import test_dxf_spanning_divider as tagged
import test_orthogonal_dxf as authored
import test_project_chat as workflow


def encode(doc):
    stream=io.StringIO()
    doc.write(stream)
    return stream.getvalue().encode("ascii")


def drawing(version="R2013",unit=1):
    """Native ordinary drafting entities; no Archi generator or authoring tags."""
    doc=ezdxf.new(version)
    doc.units=unit
    plan=doc.modelspace()
    for key in ("A-WALL","A-CUT","A-ROUND","Arc over zero","North curve"):
        doc.layers.new(key)
    doc.layers.get("A-CUT").off()
    plan.add_line((-2,1),(3,1),dxfattribs={"layer":"A-WALL"})
    plan.add_lwpolyline([(4,-2),(6,-2),(6,0),(4,0)],close=True,dxfattribs={"layer":"A-CUT"})
    plan.add_circle((0,4),1,dxfattribs={"layer":"A-ROUND"})
    plan.add_arc((12,0),2,315,45,dxfattribs={"layer":"Arc over zero"})
    plan.add_arc((3,12),3,30,150,dxfattribs={"layer":"North curve"})
    return doc


class DxfDrawingInspection(unittest.TestCase):
    setUp=workflow.ProjectChatWorkflow.setUp
    launch=workflow.ProjectChatWorkflow.launch
    stop=staticmethod(workflow.ProjectChatWorkflow.stop)
    request=workflow.ProjectChatWorkflow.request
    call=workflow.ProjectChatWorkflow.call
    snapshot=workflow.ProjectChatWorkflow.snapshot
    upload_dxf=authored.SectionDxf.upload_dxf

    def inspect(self,raw,url="/api/dxf-inspection",media="application/dxf",headers=None):
        with urlopen(Request(self.origin+url,raw,{"Content-Type":media,**(headers or {})}),timeout=45) as out:
            self.assertEqual((out.status,out.headers.get("Cache-Control")),(200,"no-store"))
            return json.load(out)

    def fails(self,raw,code=422,**opts):
        with self.assertRaises(HTTPError) as error:
            self.inspect(raw,**opts)
        payload=json.load(error.exception)
        self.assertEqual(error.exception.code,code,payload)
        self.assertNotIn("primitives",payload)
        self.assertNotIn("layers",payload)
        return payload["error"]

    def bounds(self,real,want):
        self.assertEqual(len(real),4)
        for got,expected in zip(real,want):
            self.assertAlmostEqual(got,expected,delta=1e-7)

    def test_ordinary_layers_exact_arc_bounds_inches_negative_coordinates_no_project(self):
        self.launch()
        before=self.snapshot()
        raw=encode(drawing())
        result=self.inspect(raw)
        self.assertEqual(result["kind"],"dxf_linework_evidence")
        self.assertFalse(result["committed"])
        self.assertEqual((result["version"],result["original_units"],result["entity_count"]),("R2013","in",5))
        for key in ("id","revision","model","proposal_token","source","sha256"):
            self.assertNotIn(key,result)
        self.bounds(result["bounds_mm"],[-50.8,-50.8,355.6,381])
        layer={entry["name"]:entry for entry in result["layers"]}
        self.assertCountEqual(layer,("A-WALL","A-CUT","A-ROUND","Arc over zero","North curve"))
        self.assertTrue(layer["A-CUT"]["source_off"])
        self.assertFalse(layer["A-CUT"]["source_frozen"])
        self.bounds(layer["A-CUT"]["bounds_mm"],[101.6,-50.8,152.4,0])
        self.bounds(layer["A-ROUND"]["bounds_mm"],[-25.4,76.2,25.4,127])
        s=math.sqrt(2)*25.4
        self.bounds(layer["Arc over zero"]["bounds_mm"],[304.8+s,-s,355.6,s])
        d=3*math.sqrt(3)/2*25.4
        self.bounds(layer["North curve"]["bounds_mm"],[76.2-d,342.9,76.2+d,381])
        self.assertEqual(layer["North curve"]["counts"],{"ARC":1})
        first=result["primitives"][3]
        self.assertEqual((first["center_mm"],first["radius_mm"],first["start_deg"],first["sweep_deg"]),
                         ([304.8,0.],50.8,315.,90.))
        self.assertEqual(self.inspect(raw),result)
        self.assertEqual(self.call("/api/projects")["projects"],[])
        self.assertEqual(self.snapshot(),before)
        with self.assertRaises(HTTPError) as error:
            self.upload_dxf(raw)
        self.assertEqual(error.exception.code,422)
        self.assertEqual(self.snapshot(),before)
        project=self.upload_dxf(tagged.original_drawing())
        self.assertEqual((project["revision"],project["model"]["length"]),(1,8000))
        self.assertEqual(len(self.call("/api/projects")["projects"]),1)
        old=self.call("/api/projects/"+project["id"]+"/export/step")
        after=self.snapshot()
        self.assertEqual(self.inspect(raw),result)
        self.assertEqual(self.call("/api/projects/"+project["id"]+"/export/step"),old)
        self.assertEqual(self.snapshot(),after)

    def test_supported_versions_units_and_exact_entity_caps(self):
        self.launch()
        before=self.snapshot()
        factors={1:25.4,2:304.8,4:1.,5:10.,6:1000.}
        for version in ("R2010","R2013","R2018"):
            for code,factor in factors.items():
                reply=self.inspect(encode(drawing(version,code)))
                self.assertEqual((reply["version"],reply["insunits_code"]),(version,code))
                self.bounds(reply["bounds_mm"],[-2*factor,-2*factor,14*factor,15*factor])
        large=ezdxf.new("R2010")
        large.units=4
        for i in range(250): large.modelspace().add_line((i,0),(i,1))
        self.assertEqual(self.inspect(encode(large))["entity_count"],250)
        large.modelspace().add_line((251,0),(251,1))
        self.fails(encode(large))
        many=ezdxf.new("R2010")
        many.units=4
        for offset in range(6):
            many.modelspace().add_lwpolyline([(j,offset) for j in range(512)])
        self.fails(encode(many))
        self.assertEqual(self.snapshot(),before)

    def test_mixed_unsupported_objects_and_unsafe_metadata_fail_entire_inspection(self):
        self.launch()
        before=self.snapshot()
        def add(kind):
            doc=drawing()
            m=doc.modelspace()
            if kind=="text":
                m.add_text("DO NOT INTERPRET AS A DIMENSION")
            if kind=="elevated":
                m.add_line((0,0,1),(1,2,1))
            if kind=="paper":
                doc.layout().add_line((0,0),(1,2))
            if kind=="sided":
                m.add_circle((1,2),1,dxfattribs={"extrusion":(0,0,-1)})
            if kind=="insert":
                block=doc.blocks.new("UNSUPPORTED BLOCK")
                block.add_line((0,0),(1,2))
                m.add_blockref("UNSUPPORTED BLOCK",(0,0))
            if kind=="xref":
                ref=doc.blocks.new("EXTERNAL",dxfattribs={"flags":4,"xref_path":"must-never-be-loaded.dxf"})
                self.assertEqual(ref.block.dxf.xref_path,"must-never-be-loaded.dxf")
            if kind=="point":
                m.add_point((0,0))
            if kind=="bulged":
                m.add_lwpolyline([(0,0,.45),(1,1,0)],format="xyb")
            if kind=="polywidth":
                m.add_lwpolyline([(0,0),(1,2)],dxfattribs={"const_width":0.1})
            if kind=="flattened_arc":
                m.add_arc((1,1),1,90,90)
            if kind=="topology":
                m.add_lwpolyline([(0,0),(1,1)],close=True)
            return encode(doc)
        for kind in ("text","elevated","paper","sided","insert","xref","point","bulged","polywidth","flattened_arc","topology"):
            with self.subTest(kind=kind):
                message=self.fails(add(kind))
                if kind=="paper":
                    self.assertIn("paper-space",message)
                if kind in ("insert","xref"):
                    self.assertIn("blocks",message)
        good=encode(drawing())
        for raw in (good[:-8],good.replace(b"A-WALL",b"<script>"),good+b"not an EOF",
                    good.replace(b"$INSUNITS",b"$IGNORED"),good.replace(b"AC1027",b"AC1015"),
                    good.replace(b"Arc over zero",b"External|Layer"),encode(drawing(unit=0)),
                    good.replace(b"AcDbArc",b"AcDbLine"),b"AutoCAD Binary DXF\x1a\x00"):
            self.fails(raw)
        # An oversized declaration is refused before bytes are read: sending
        # the whole body can encounter a TCP broken pipe on early rejection.
        connection=http.client.HTTPConnection(self.origin.removeprefix("http://"),timeout=10)
        try:
            connection.request("POST","/api/dxf-inspection",headers={
                "Content-Type":"application/dxf","Content-Length":str(1024**2+1)})
            resp=connection.getresponse()
            self.assertEqual(resp.status,422)
            self.assertIn("larger than the allowed size",resp.read().decode())
        finally:
            connection.close()
        self.fails(good,url="/api/dxf-inspection?units=mm")
        self.fails(good,media="application/octet-stream")
        self.fails(good,headers={"Content-Encoding":"gzip"})
        self.fails(good,code=403,headers={"Origin":"https://example.invalid"})
        self.assertEqual(self.call("/api/projects")["projects"],[])
        self.assertEqual(self.snapshot(),before)
