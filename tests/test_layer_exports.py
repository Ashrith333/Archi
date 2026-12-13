"""Scope regressions at the HTTP boundary, with independent solid readbacks."""
import json
import math
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from OCP.BRep import BRep_Tool
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_SOLID, TopAbs_VERTEX
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"archi"))
from app import Handler, Server, ifc_supported
from sample_drawing import sample

try:
    import rhino3dm
except ImportError:
    rhino3dm = None


def xyz(x,y,z):
    return tuple(round(v,5) for v in (x,y,z))


def read_step(path):
    reader = STEPControl_Reader()
    if int(reader.ReadFile(str(path))) != 1 or not reader.TransferRoots():
        raise AssertionError("STEP could not be reopened")
    result = []
    solids = TopExp_Explorer(reader.OneShape(),TopAbs_SOLID)
    while solids.More():
        shape = solids.Current()
        if not BRepCheck_Analyzer(shape,True).IsValid():
            raise AssertionError("Invalid STEP B-rep")
        props = GProp_GProps()
        BRepGProp.VolumeProperties_s(shape,props,True)
        verts = TopExp_Explorer(shape,TopAbs_VERTEX)
        coordinates = set()
        while verts.More():
            vertex=BRep_Tool.Pnt_s(TopoDS.Vertex_s(verts.Current()))
            coordinates.add(xyz(vertex.X(),vertex.Y(),vertex.Z()))
            verts.Next()
        result.append((coordinates,props.Mass()))
        solids.Next()
    return result


class ExportWorkflow(unittest.TestCase):
    def test_layer_scope_and_exact_interchange(self):
        with tempfile.TemporaryDirectory() as tmp, Server(("127.0.0.1",0),Handler) as server:
            server.data = Path(tmp)
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                self.workflow(server,Path(tmp))
            finally:
                server.shutdown()
                thread.join()

    def workflow(self,server,directory):
        origin = "http://127.0.0.1:"+str(server.server_port)

        def request(route,raw=None,content_type="application/json"):
            if isinstance(raw,dict):
                raw=json.dumps(raw).encode()
            with urlopen(Request(origin+route,raw,{"Content-Type":content_type}),timeout=20) as response:
                body=response.read()
                return (json.loads(body) if response.headers.get_content_type()=="application/json" else body),response.headers

        boundary = "archi-layer-test"
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="pdf"; filename="workshop.pdf"\r\n'
                'Content-Type: application/pdf\r\n\r\n').encode()+sample()+f"\r\n--{boundary}--\r\n".encode()
        project,_ = request("/api/projects",body,f"multipart/form-data; boundary={boundary}")
        endpoint="/api/projects/"+project["id"]
        self.assertEqual({x["id"] for x in project["layers"]},{"south","north","east","west","slab"})
        self.assertEqual(set(project["export_formats"]),{"step","glb","pdf","dxf","dxf-model","drawing-set"}|({"3dm"} if rhino3dm else set())|({"ifc"} if ifc_supported() else set()))
        edit,_ = request(endpoint+"/edit",{"opening":"D01","delta_mm":300,"revision":1})
        self.assertEqual(edit["revision"],2)
        self.assertEqual(edit["layers"],project["layers"])
        scope="layers=east,south"
        shape_versions={}
        for revision,jambs in ((1,(1325,2175)),(2,(1625,2475))):
            data,headers = request(endpoint+f"/export/step?revision={revision}&{scope}")
            self.assertEqual(headers["Content-Disposition"],f'attachment; filename="archi-r{revision}-south-east.step"')
            path=directory/"scoped.step"
            path.write_bytes(data)
            parts=read_step(path)
            self.assertEqual(len(parts),2)
            east = next(v for v,volume in parts if min(x for x,y,z in v)==6220)
            south = next(v for v,volume in parts if min(x for x,y,z in v)==0)
            self.assertEqual({x for x,y,z in south if z==2050},set(jambs))
            self.assertEqual({y for x,y,z in east if z==910 or z==1960},{1575.0,2825.0})
            expected_south = 180*(6400*2900-850*2050)
            expected_east = 180*((4400-2*180)*2900-1250*1050)
            self.assertTrue(math.isclose(sum(volume for _,volume in parts),expected_south+expected_east,abs_tol=1,rel_tol=0))
            shape_versions[revision]={"south":south,"east":east}
        all_step,_=request(endpoint+"/export/step")
        (directory/"full.step").write_bytes(all_step)
        self.assertEqual(len(read_step(directory/"full.step")),5)
        binary,_ = request(endpoint+f"/export/glb?revision=1&{scope}")
        self.assertEqual(binary[:4],b"glTF")
        length,kind=struct.unpack_from("<I4s",binary,12)
        self.assertEqual(kind,b"JSON")
        gltf=json.loads(binary[20:20+length])
        self.assertEqual({node["name"] for node in gltf["nodes"]},{"south","east"})
        self.assertEqual({n["extras"]["layer"] for n in gltf["nodes"]},{"south","east"})
        self.assertEqual(len(gltf["meshes"]),2)
        mesh,_=request(endpoint+"/export/mesh")
        self.assertEqual({p["layer"] for p in mesh},{"south","north","east","west","slab"})
        self.assertTrue(request(endpoint+"/export/pdf")[0].startswith(b"%PDF-"))
        for path in (
            "/export/step?layers=", "/export/step?layers", "/export/step?layers=south,",
            "/export/step?layers=door", "/export/step?layers=south,south",
            "/export/step?layers=south&layers=east", "/export/step?layers=south,%20east",
            "/export/step?layer=south", "/export/step?revision=&layers=south",
            "/export/glb?revision=1&revision=2&layers=south", "/export/pdf?layers=slab","/export/mesh?layers=slab",
        ):
            with self.subTest(path=path), self.assertRaises(HTTPError) as error:
                request(endpoint+path)
            self.assertEqual(error.exception.code,422)
        if rhino3dm is None:
            with self.assertRaises(HTTPError) as error:
                request(endpoint+"/export/3dm")
            self.assertEqual(error.exception.code,422)
        else:
            for revision in (1,2):
                data,_=request(endpoint+f"/export/3dm?revision={revision}&{scope}")
                path=directory/"scoped.3dm"
                path.write_bytes(data)
                doc=rhino3dm.File3dm.Read(str(path))
                self.assertEqual(doc.ArchiveVersion,80)
                self.assertEqual(doc.Settings.ModelUnitSystem,rhino3dm.UnitSystem.Millimeters)
                self.assertEqual(doc.Strings.GetValue("archi:revision"),str(revision))
                self.assertEqual({l.Name for l in doc.Layers},{"south","east"})
                self.assertEqual(len(doc.Objects),2)
                for obj in doc.Objects:
                    layer=doc.Layers[obj.Attributes.LayerIndex].Name
                    self.assertEqual(obj.Attributes.GetUserString("archi:layer"),layer)
                    brep=obj.Geometry
                    self.assertIsInstance(brep,rhino3dm.Brep)
                    self.assertTrue(brep.IsSolid and brep.IsValid)
                    self.assertEqual(brep.SolidOrientation,rhino3dm.BrepSolidOrientation.Outward)
                    vertices={xyz(v.Location.X,v.Location.Y,v.Location.Z) for v in brep.Vertices}
                    self.assertEqual(vertices,shape_versions[revision][layer])
            data,_=request(endpoint+"/export/3dm")
            path=directory/"full.3dm"
            path.write_bytes(data)
            doc=rhino3dm.File3dm.Read(str(path))
            self.assertEqual(len(doc.Objects),5)
            for layer in ("south","north","east","west","slab"):
                data,_=request(endpoint+f"/export/3dm?revision=2&layers={layer}")
                path=directory/"one-layer.3dm"
                path.write_bytes(data)
                one=rhino3dm.File3dm.Read(str(path))
                self.assertEqual({layer_info.Name for layer_info in one.Layers},{layer})
                self.assertEqual(one.Settings.ModelUnitSystem,rhino3dm.UnitSystem.Millimeters)
                self.assertEqual(len(one.Objects),1)
                geom=next(iter(one.Objects)).Geometry
                self.assertTrue(geom.IsValid and geom.IsSolid)
                self.assertEqual(geom.SolidOrientation,rhino3dm.BrepSolidOrientation.Outward)
                if layer=="slab":
                    bbox=geom.GetBoundingBox(True)
                    self.assertEqual(xyz(bbox.Min.X,bbox.Min.Y,bbox.Min.Z),(0,0,-160))
                    self.assertEqual(xyz(bbox.Max.X,bbox.Max.Y,bbox.Max.Z),(6400,4400,0))
            self.assertTrue(all(o.Geometry.IsValid and o.Geometry.IsSolid for o in doc.Objects))
        self.assertEqual(request(endpoint)[0]["revision"],2)
