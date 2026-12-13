"""Independent DXF authoring, HTTP checks and exact STEP readback."""
import io
import json
import math
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import ezdxf
from OCP.BRep import BRep_Tool
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.GProp import GProp_GProps
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_SOLID, TopAbs_VERTEX
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Pnt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "archi"))
from app import Handler, Server
from sample_drawing import sample

# Intentionally not in the product's model module. All numbers are CAD mm.
L, D, T, H, S = 7460, 5240, 230, 3030, 175
OPENINGS = {
    "D07": ("south", 2200, 915, 2090, 0),
    "W09": ("east", 2980, 1320, 1030, 785),
    "W14": ("north", 3505, 1100, 1210, 820),
    "W18": ("west", 2995, 1040, 975, 800),
}
ORIGIN_CORNERS = ((0, 0), (L, 0), (L, D), (0, D))


def outside_marker(spec):
    wall, center, width, *_ = spec
    lo, hi = center-width/2, center+width/2
    if wall in ("south", "north"):
        y = 0 if wall == "south" else D
        return ((lo, y), (hi, y))
    x = 0 if wall == "west" else L
    return ((x, lo), (x, hi))


def original_dxf(units=5, mode=None):
    """Build actual native geometry independently, not via product exporter."""
    scale = {1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0}.get(units, 10.0)
    document = ezdxf.new("R2010")
    document.header["$INSUNITS"] = units
    model = document.modelspace()
    for name in ["ARCHI_OUTLINE", "ARCHI_NOTES", *(f"ARCHI_OPENING_{key}" for key in OPENINGS)]:
        document.layers.new(name)

    def point(xy):
        return tuple(value/scale for value in xy)

    corners = list(ORIGIN_CORNERS)
    if mode == "trapezoid":
        corners[2] = (L-200, D)
    elif mode == "displaced":
        corners = [(x+100,y+75) for x,y in corners]
    if mode != "scoped_no_outline":
        polyline = model.add_lwpolyline([point(xy) for xy in corners], close=mode!="open_outline",
                                       dxfattribs={"layer": "ARCHI_OUTLINE"})
        if mode == "curved_outline":
            polyline[0] = (*point(corners[0]),0,0,.25)
        if mode == "duplicate_outline":
            model.add_lwpolyline([point(xy) for xy in corners], close=True,
                                 dxfattribs={"layer": "ARCHI_OUTLINE"})
    notes = [
        "ARCHI ENVELOPE V1", "FFL=0",
        f"WALL_THICKNESS={T/scale:.12g}", f"WALL_HEIGHT={H/scale:.12g}", f"SLAB_THICKNESS={S/scale:.12g}",
    ]
    if mode == "missing_note":
        notes.pop()
    if mode == "conflicting_note":
        notes.append(f"WALL_HEIGHT={(H+200)/scale:.12g}")
    if mode == "nonzero_datum":
        notes[1] = "FFL=1"
    if mode == "no_openings":
        notes.append("OPENINGS=NONE")
    else:
        for key, spec in OPENINGS.items():
            if mode == "scoped_no_outline" and key != "D07":
                continue
            wall, _, _, height, sill = spec
            if mode == "mismatched_host" and key == "D07":
                wall = "north"
            notes.append(f"OPENING {key} HOST={wall.upper()} HEIGHT={height/scale:.12g} SILL={sill/scale:.12g}")
            p1, p2 = outside_marker(spec)
            if mode == "raised_marker" and key == "D07":
                p2 = (*p2,5)
            if not (mode == "missing_marker" and key == "D07"):
                model.add_line(point(p1), point(p2),dxfattribs={"layer":f"ARCHI_OPENING_{key}"})
            if mode == "duplicate_marker" and key == "D07":
                model.add_line(point(p1), point(p2),dxfattribs={"layer":f"ARCHI_OPENING_{key}"})
    for index, note in enumerate(notes):
        model.add_text(note,dxfattribs={"layer":"ARCHI_NOTES","insert":(10/scale,(160+150*index)/scale),
                                       "height":30/scale})
    if mode == "unknown_layer":
        document.layers.new("PARTITIONS")
        model.add_line(point((400,400)),point((L-400,400)),dxfattribs={"layer":"PARTITIONS"})
    if mode == "unsupported_block":
        block = document.blocks.new("MODEL_FROM_BLOCK")
        block.add_line((0,0),(1,1))
        model.add_blockref("MODEL_FROM_BLOCK",(0,0))
    text = io.StringIO()
    document.write(text)
    result = text.getvalue()
    if mode == "missing_units":
        # Preserve valid group-code structure; don't let ezdxf header defaults
        # supply units that are absent in the source document.
        lines = result.splitlines(keepends=True)
        for index,line in enumerate(lines):
            if line.strip()=="$INSUNITS":
                del lines[index-1:index+3]
                break
        result = "".join(lines)
    return result.encode("ascii")


def cad_box(x0,y0,z0,x1,y1,z1):
    return BRepPrimAPI_MakeBox(gp_Pnt(x0,y0,z0), gp_Pnt(x1,y1,z1)).Shape()


def read_step(data, folder):
    path=folder/"reopen.step"
    path.write_bytes(data)
    reader=STEPControl_Reader()
    if int(reader.ReadFile(str(path))) != 1:
        raise AssertionError("Cannot read exported STEP.")
    reader.SetSystemLengthUnit(1.0)
    if not reader.TransferRoots():
        raise AssertionError("Cannot transfer STEP roots.")
    exp=TopExp_Explorer(reader.OneShape(),TopAbs_SOLID)
    result=[]
    while exp.More():
        result.append(exp.Current())
        exp.Next()
    return result


def intersections(left,right):
    op=BRepAlgoAPI_Common(left,right)
    if not op.IsDone():
        raise AssertionError("Independent STEP intersection did not complete.")
    return mm3(op.Shape())


def mm3(shape):
    p=GProp_GProps()
    BRepGProp.VolumeProperties_s(shape,p,True)
    return p.Mass()


def all_vertices(shapes):
    for shape in shapes:
        ex=TopExp_Explorer(shape,TopAbs_VERTEX)
        while ex.More():
            v=BRep_Tool.Pnt_s(TopoDS.Vertex_s(ex.Current()))
            yield (v.X(),v.Y(),v.Z())
            ex.Next()


def independent_truth(openings):
    # A different wall-corner partition than the application's geometry, so
    # equality requires the correct occupied space, not coincident solid order.
    parts={
        "west":cad_box(0,0,0,T,D,H),
        "east":cad_box(L-T,0,0,L,D,H),
        "south":cad_box(T,0,0,L-T,T,H),
        "north":cad_box(T,D-T,0,L-T,D,H),
    }
    voids={}
    for key,spec in openings.items():
        wall,center,width,height,sill=spec
        low,high=center-width/2,center+width/2
        xyz={
            "south":(low,0,sill,high,T,sill+height),
            "north":(low,D-T,sill,high,D,sill+height),
            "east":(L-T,low,sill,L,high,sill+height),
            "west":(0,low,sill,T,high,sill+height),
        }[wall]
        voids[key]=cad_box(*xyz)
        cutter=BRepAlgoAPI_Cut(parts[wall],voids[key])
        if not cutter.IsDone():
            raise AssertionError("Independent reference construction failed.")
        parts[wall]=cutter.Shape()
    return [*parts.values(),cad_box(0,0,-S,L,D,0)],voids


class DxfWorkflow(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.folder=Path(t.name)
        server=Server(("127.0.0.1",0),Handler)
        self.addCleanup(server.server_close)
        server.data=self.folder/"projects"
        server.data.mkdir()
        self.store=server.data
        self.origin="http://127.0.0.1:"+str(server.server_port)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def req(self,path,data=None,content_type="application/json"):
        if isinstance(data,dict):
            data=json.dumps(data).encode()
        with urlopen(Request(self.origin+path,data,{"Content-Type":content_type}),timeout=30) as response:
            payload=response.read()
            if response.headers.get_content_type()=="application/json":
                payload=json.loads(payload)
            return payload,response.headers

    def upload(self, *parts):
        boundary="archi-independent-dxf-fixture"
        data=b""
        for field,payload in parts:
            kind="application/pdf" if field=="pdf" else "application/dxf"
            data+=(f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="synthetic.{field}"\r\n'
                   f'Content-Type: {kind}\r\n\r\n').encode()+payload+b"\r\n"
        return self.req("/api/projects",data+f"--{boundary}--\r\n".encode(),
                        f"multipart/form-data; boundary={boundary}")[0]

    def rejects(self,*parts):
        original={entry.name for entry in self.store.iterdir()}
        with self.assertRaises(HTTPError) as error:
            self.upload(*parts)
        self.assertEqual(error.exception.code,422)
        response=json.loads(error.exception.read())
        self.assertTrue(response.get("error"))
        self.assertFalse({"id","model","revision"}&set(response))
        self.assertEqual({entry.name for entry in self.store.iterdir()},original)

    def verify_model(self,project,openings):
        expected={"length":L,"depth":D,"thickness":T,"height":H,"slab":S}
        actual=project["model"]
        for key, value in expected.items():
            self.assertAlmostEqual(actual[key],value,places=6)
        rows={op["id"]:op for op in actual["openings"]}
        self.assertEqual(set(rows),set(openings))
        for key,(wall,center,width,height,sill) in openings.items():
            self.assertEqual(rows[key]["wall"],wall)
            for field,value in zip(("center","width","height","base"),(center,width,height,sill)):
                self.assertAlmostEqual(rows[key][field],value,places=6)

    def verify_step(self,step,openings):
        solids=read_step(step,self.folder)
        self.assertEqual(len(solids),5)
        self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in solids))
        vertices=list(all_vertices(solids))
        for axis,lo,hi in ((0,0,L),(1,0,D),(2,-S,H)):
            self.assertAlmostEqual(min(p[axis] for p in vertices),lo,places=5)
            self.assertAlmostEqual(max(p[axis] for p in vertices),hi,places=5)
        volume=sum(mm3(s) for s in solids)
        analytic=(L*D-(L-2*T)*(D-2*T))*H+L*D*S-sum(T*op[2]*op[3] for op in openings.values())
        self.assertTrue(math.isclose(volume,analytic,abs_tol=1,rel_tol=0))
        truth,voids=independent_truth(openings)
        ix=sum(intersections(left,right) for left in solids for right in truth)
        self.assertAlmostEqual(volume-ix,0,delta=1)
        self.assertAlmostEqual(analytic-ix,0,delta=1)
        self.assertAlmostEqual(sum(intersections(a,b) for i,a in enumerate(solids) for b in solids[i+1:]),0,delta=1)
        for name,void in voids.items():
            self.assertAlmostEqual(sum(intersections(s,void) for s in solids),0,delta=1,msg=name)

    def test_centimetres_convert_actual_opening_lines_to_exact_solids(self):
        p=self.upload(("dxf",original_dxf(5)))
        self.assertEqual(p["source"]["kind"],"dxf")
        self.assertIn("DXF",p["planner"])
        self.assertTrue(any("centimetres to mm" in w for w in p["warnings"]))
        self.verify_model(p,OPENINGS)
        at="/api/projects/"+p["id"]
        self.verify_step(self.req(at+"/export/step")[0],OPENINGS)
        pdf,_=self.req(at+"/export/pdf")
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertEqual(self.req(at)[0]["revision"],1)
        empty=self.upload(("dxf",original_dxf(5,"no_openings")))
        self.verify_model(empty,{})
        self.verify_step(self.req("/api/projects/"+empty["id"]+"/export/step")[0],{})

    def test_all_declared_dxf_unit_codes_normalize_to_same_cad_model(self):
        labels={1:"inches",2:"feet",4:"millimetres",5:"centimetres",6:"metres"}
        for units,label in labels.items():
            with self.subTest(units=units):
                project=self.upload(("dxf",original_dxf(units)))
                self.verify_model(project,OPENINGS)
                self.assertTrue(any("from "+label+" to mm" in w for w in project["warnings"]))

    def test_rejections_create_no_project_or_model(self):
        cases=["trapezoid","curved_outline","open_outline","displaced","duplicate_outline",
               "missing_note","conflicting_note","nonzero_datum","mismatched_host","missing_marker",
               "duplicate_marker","raised_marker","unknown_layer","unsupported_block","missing_units",
               "scoped_no_outline"]
        for mode in cases:
            with self.subTest(mode=mode):
                self.rejects(("dxf",original_dxf(5,mode)))
        for units in (0,3):
            with self.subTest(units=units):
                self.rejects(("dxf",original_dxf(units)))
        self.rejects(("dxf",b"0\nSECTION\n"))
        self.rejects(("dxf",b"AutoCAD Binary DXF\r\n\x1a\x00"))
        self.rejects(("dxf",original_dxf()),("pdf",sample()))
        self.rejects(("dxf",original_dxf()),("dxf",original_dxf()))
        self.rejects(("dxf",original_dxf()),("door_width_source",b"A201"))

    def reopen_dxf(self,raw):
        self.assertFalse(raw.startswith(b"AutoCAD Binary DXF"))
        doc=ezdxf.read(io.StringIO(raw.decode("utf-8")))
        self.assertEqual(doc.header["$INSUNITS"],4)
        self.assertFalse(doc.audit().errors)
        return doc.modelspace()

    def verify_native_plan(self, raw, openings):
        paper = self.reopen_dxf(raw)
        by_layer={}
        for ent in paper:
            by_layer.setdefault(ent.dxf.layer,[]).append(ent)
        wall_layers={side:f"ARCHI_WALL_{side.upper()}" for side in ("north","south","east","west")}
        self.assertEqual(set(by_layer),{*wall_layers.values(),"ARCHI_SLAB","ARCHI_OPENING_LABELS"})
        for side,layer in wall_layers.items():
            x_axis=side in ("south","north")
            axis=0 if x_axis else 1
            orient=1-axis
            start,stop=(0,L) if x_axis else (T,D-T)
            near,far={"south":(0,T),"north":(D-T,D),"east":(L-T,L),"west":(0,T)}[side]
            opens=sorted((center-width/2,center+width/2)
                         for host,center,width,_,_ in openings.values() if host==side)
            expected=[]
            for lo,hi in opens:
                if lo>start:
                    expected.append((start,lo))
                start=hi
            if stop>start:
                expected.append((start,stop))
            actual=[]
            for ent in by_layer[layer]:
                self.assertEqual(ent.dxftype(),"LWPOLYLINE")
                self.assertTrue(ent.closed)
                points=list(ent.get_points("xyb"))
                self.assertEqual(len(points),4)
                self.assertTrue(all(abs(p[2])<1e-12 for p in points))
                v0,v1=min(p[axis] for p in points),max(p[axis] for p in points)
                self.assertEqual(set((p[axis],p[orient]) for p in points),{(x,y) for x in (v0,v1) for y in (near,far)})
                actual.append((v0,v1))
            self.assertEqual(sorted(actual),expected)
        slab,=by_layer["ARCHI_SLAB"]
        self.assertTrue(slab.closed)
        self.assertEqual(set(tuple(xy) for xy in slab.get_points("xy")),set(ORIGIN_CORNERS))
        self.assertTrue(all(e.dxftype()=="TEXT" for e in by_layer["ARCHI_OPENING_LABELS"]))
        self.assertEqual({e.dxf.text for e in by_layer["ARCHI_OPENING_LABELS"]},set(openings))

    def verify_native_exchange(self,raw,openings):
        geom=self.reopen_dxf(raw)
        expected={"ARCHI_OUTLINE","ARCHI_NOTES",*(f"ARCHI_OPENING_{key}" for key in openings)}
        self.assertEqual({ent.dxf.layer for ent in geom},expected)
        profile=[e for e in geom if e.dxf.layer=="ARCHI_OUTLINE"]
        self.assertEqual(len(profile),1)
        self.assertTrue(profile[0].closed)
        self.assertEqual(set(tuple(xy) for xy in profile[0].get_points("xy")),set(ORIGIN_CORNERS))
        for key,spec in openings.items():
            line,=[e for e in geom if e.dxf.layer==f"ARCHI_OPENING_{key}"]
            self.assertEqual(line.dxftype(),"LINE")
            self.assertEqual({tuple(line.dxf.start),tuple(line.dxf.end)},{(*p,0) for p in outside_marker(spec)})
        notes=[e.dxf.text for e in geom if e.dxf.layer=="ARCHI_NOTES"]
        self.assertIn("ARCHI ENVELOPE V1",notes)
        self.assertIn("FFL=0",notes)
        if not openings:
            self.assertIn("OPENINGS=NONE",notes)

    def test_native_plan_and_exchange_roundtrip_preserve_geometry(self):
        p=self.upload(("dxf",original_dxf()))
        self.assertTrue({"dxf","dxf-model","step","pdf"}.issubset(p["export_formats"]))
        at="/api/projects/"+p["id"]
        changed=dict(OPENINGS)
        host,center,width,height,base=OPENINGS["D07"]
        changed["D07"]=(host,center+325.5,width,height,base)
        edited,_=self.req(at+"/edit",{"opening":"D07","delta_mm":325.5,"revision":1})
        self.assertEqual(edited["revision"],2)
        for revision,openings in ((1,OPENINGS),(2,changed)):
            suffix=f"?revision={revision}"
            native_plan,_=self.req(at+"/export/dxf"+suffix)
            self.verify_native_plan(native_plan,openings)
            self.rejects(("dxf",native_plan))
            model_dxf,_=self.req(at+"/export/dxf-model"+suffix)
            self.verify_native_exchange(model_dxf,openings)
            after=self.upload(("dxf",model_dxf))
            self.verify_model(after,openings)
            self.verify_step(self.req("/api/projects/"+after["id"]+"/export/step")[0],openings)
        for mode in ("dxf","dxf-model"):
            with self.subTest(export=mode), self.assertRaises(HTTPError) as err:
                self.req(at+f"/export/{mode}?layers=south")
            self.assertEqual(err.exception.code,422)
        self.assertEqual(self.req(at)[0]["revision"],2)
        source_pdf=self.upload(("pdf",sample()))
        self.assertEqual(source_pdf["model"]["length"],6400)
        pdf_endpoint="/api/projects/"+source_pdf["id"]
        self.assertTrue(self.req(pdf_endpoint+"/export/pdf")[0].startswith(b"%PDF-"))
        self.assertEqual(len(read_step(self.req(pdf_endpoint+"/export/step")[0],self.folder)),5)

    def test_zero_openings_exchange_is_not_an_unlabeled_guess(self):
        p=self.upload(("dxf",original_dxf(5,"no_openings")))
        data,_=self.req("/api/projects/"+p["id"]+"/export/dxf-model")
        self.verify_native_exchange(data,{})
        again=self.upload(("dxf",data))
        self.verify_model(again,{})
