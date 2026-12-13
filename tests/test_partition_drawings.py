"""Projected partition geometry verified by native DXF and vector PDF readback."""
import hashlib
import io
import json
import re
import sys
import tempfile
import threading
import unittest
from copy import deepcopy
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,urlopen

import ezdxf
import fitz

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"archi"))
from app import Handler,Server

# Standalone original synthetic envelope with cuts through a doorway, a solid
# partition segment and parallel to a second partition through its doorway.
L,D,T,H,S=7720,5230,195,3050,180
D21={"center":1825,"width":945,"height":2110}
W41={"center":3050,"width":1250,"height":1125,"sill":840}
P61={"id":"P61","axis":"x","start":710,"end":4720,"centerline":1940,"thickness":125,"height":2620,
     "doorway":{"id":"D62","center":1825,"width":925,"height":2090}}
P72={"id":"P72","axis":"y","start":3120,"end":4625,"centerline":6230,"thickness":112,"height":2690,
     "doorway":{"id":"D73","center":3800,"width":775,"height":2075}}
BRIEF=("Rectangular shell 7.72 m by 5.23 m; walls 195 mm thick and 3.05 m high; "
       "slab 180 mm thick; door D21 on south wall, center 1825 mm, width 945 mm, height 2110 mm, sill 0 mm; "
       "window W41 on east wall, center 3050 mm, width 1250 mm, height 1125 mm, sill 840 mm")
A3_SCALE=72/(25.4*50)   # PDF points per real model millimetre
POINTS_PER_PAPER_MM=72/25.4
PDF_MM_TOL=.05          # World CAD mm, not paper mm
DXF_MM_TOL=.00001


def range_of(d):
    return d["center"]-d["width"]/2,d["center"]+d["width"]/2


def wall_plan(door):
    da,db=range_of(door)
    wa,wb=range_of(W41)
    return {
        "ARCHI_WALL_SOUTH":[(0,0,da,T),(db,0,L,T)],
        "ARCHI_WALL_NORTH":[(0,D-T,L,D)],
        "ARCHI_WALL_WEST":[(0,T,T,D-T)],
        "ARCHI_WALL_EAST":[(L-T,T,L,wa),(L-T,wb,L,D-T)],
    }


def partition_plan(part):
    a,b=range_of(part["doorway"])
    c,t=part["centerline"],part["thickness"]/2
    if part["axis"]=="x":
        return [(part["start"],c-t,a,c+t),(b,c-t,part["end"],c+t)]
    return [(c-t,part["start"],c+t,a),(c-t,b,c+t,part["end"])]


def expected_plan(door,partitions):
    layers=wall_plan(door)
    for part in partitions:
        layers["ARCHI_PARTITION_"+part["id"]]=partition_plan(part)
    return layers


def expected_section(door,partitions):
    # Output world coordinates are u=Y, v=Z; the sheet is at X=exterior
    # door center. The left/right encasing walls and slab are section material.
    x=door["center"]
    rectangles=[(0,-S,D,0),(0,door["height"],T,H),(D-T,0,D,H)]
    out={}
    for p in partitions:
        part=[]
        a,b=range_of(p["doorway"])
        sill_top=p["doorway"]["height"]
        low,high=p["centerline"]-p["thickness"]/2,p["centerline"]+p["thickness"]/2
        if p["axis"]=="x" and p["start"]<x<p["end"]:
            part=[(low,sill_top if a<x<b else 0,high,p["height"])]
        elif p["axis"]=="y" and low<x<high:
            part=[(p["start"],0,a,p["height"]),(a,sill_top,b,p["height"]),(b,0,p["end"],p["height"])]
        rectangles+=part
        out[p["id"]]=part
    return rectangles,out


def proto_polygon(rect):
    a,b,c,d=rect
    return [(a,b),(c,b),(c,d),(a,d)]


def walks_into_point(x,y,polygon):
    inside=False
    for a,b in zip(polygon,polygon[1:]+polygon[:1]):
        u,v=a
        U,V=b
        if (v>y)!=(V>y) and x<(U-u)*(y-v)/(V-v)+u:
            inside=not inside
    return inside


class PartitionDrawingQA(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=Path(tmp.name)/"projects"
        self.store.mkdir(mode=0o700)
        server=Server(("127.0.0.1",0),Handler)
        self.addCleanup(server.server_close)
        server.data=self.store
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.origin="http://127.0.0.1:"+str(server.server_port)
        self.base=self.post("/api/projects/from-brief",{"brief":BRIEF})
        self.pid=self.base["id"]
        self.at="/api/projects/"+self.pid

    def req(self,path,data=None):
        body=None if data is None else json.dumps(data).encode()
        with urlopen(Request(self.origin+path,body,{"Content-Type":"application/json"}),timeout=45) as r:
            blob=r.read()
            return r.status,json.loads(blob) if r.headers.get_content_type()=="application/json" else blob

    def post(self,path,body):
        status,data=self.req(path,body)
        self.assertEqual(status,201)
        return data

    def add(self,p,revision):
        project=self.post(self.at+"/partitions",{"revision":revision,"partition":p})
        self.assertEqual(project["revision"],revision+1)
        return project

    def edit_partition_door(self,mark,delta,revision):
        r=self.post(self.at+"/partitions/"+mark+"/doorway",{"revision":revision,"delta_mm":delta})
        self.assertEqual(r["revision"],revision+1)
        return r

    def snapshot(self):
        return {
            str(p.relative_to(self.store)): hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
            for p in self.store.rglob("*")
        }

    def download(self,fmt,revision):
        status,body=self.req(self.at+f"/export/{fmt}?revision={revision}")
        self.assertEqual(status,200)
        return body

    def extract_pdf_material(self,page):
        # Exact vector material, not pixels or text. Ignore unfilled dimension
        # lines/frame; decode filled rectangle commands and closed line paths.
        compounds=[]
        for path in page.get_drawings():
            if path["fill"] is None:
                continue
            contours=[]
            current=[]
            for item in path["items"]:
                typ=item[0]
                if typ=="re":
                    self.assertFalse(current,"unexpected mixed vector contour")
                    rect=item[1]
                    contours.append(proto_polygon((rect.x0,rect.y0,rect.x1,rect.y1)))
                elif typ=="qu":
                    self.assertFalse(current,"unexpected mixed vector contour")
                    q=item[1]
                    contours.append([tuple(p) for p in (q.ul,q.ur,q.lr,q.ll)])
                elif typ=="l":
                    a,b=tuple(item[1]),tuple(item[2])
                    if current and current[-1]!=a:
                        contours.append(current)
                        current=[]
                    if not current:current.append(a)
                    current.append(b)
                else:
                    self.fail("Unexpected filled vector material path: "+str(typ))
            if current:
                contours.append(current)
            self.assertTrue(contours)
            self.assertTrue(all(len(c)>=4 for c in contours))
            compounds.append(contours)
        self.assertTrue(compounds,"PDF has no vector material")
        return compounds

    def world_polygons(self,page,*,plan):
        boxes=self.extract_pdf_material(page)
        points=[p for group in boxes for c in group for p in c]
        x0=min(x for x,_ in points)
        bottom=max(y for _,y in points)
        # The exterior SW plan corner or section slab lower left is a physical
        # sheet origin. Calibration uses the known PDF points/unit at 1:50,
        # not the drawing's label or ratio-fitting to a target width.
        floor=bottom if plan else bottom-S*A3_SCALE
        limit=L if plan else D
        self.assertAlmostEqual((max(x for x,_ in points)-x0)/A3_SCALE,limit,delta=PDF_MM_TOL)
        return [[[( (x-x0)/A3_SCALE,(floor-y)/A3_SCALE ) for x,y in part] for part in group]
                for group in boxes]

    def assert_occupied_material(self,observed,expected):
        xs=sorted({v for x0,_,x1,_ in expected for v in (x0,x1)})
        ys=sorted({v for _,y0,_,y1 in expected for v in (y0,y1)})

        def snap(value,axis):
            key=min(axis,key=lambda v:abs(v-value))
            return key if abs(key-value)<=PDF_MM_TOL else value

        normalized=[]
        for collection in observed:
            paths=[]
            for ring in collection:
                points=[(snap(x,xs),snap(y,ys)) for x,y in ring]
                for a,b in zip(points,points[1:]+points[:1]):
                    self.assertTrue(abs(a[0]-b[0])<=PDF_MM_TOL or abs(a[1]-b[1])<=PDF_MM_TOL,
                                    msg=f"Material edge isn't cardinal: {a} to {b}")
                paths.append(points)
            normalized.append(paths)
        xx=sorted(set(xs)|{x for group in normalized for ring in group for x,_ in ring})
        yy=sorted(set(ys)|{y for group in normalized for ring in group for _,y in ring})
        mismatches=[]
        bad_area=0
        for x0,x1 in zip(xx,xx[1:]):
            for y0,y1 in zip(yy,yy[1:]):
                x,y=(x0+x1)/2,(y0+y1)/2
                wanted=any(a<x<c and b<y<d for a,b,c,d in expected)
                actual=any(sum(walks_into_point(x,y,p) for p in group)%2 for group in normalized)
                if wanted!=actual:
                    mismatches.append((x0,y0,x1,y1,wanted,actual))
                    bad_area+=(x1-x0)*(y1-y0)
        self.assertFalse(mismatches,f"Incorrect CAD material, {bad_area:g} mm²: {mismatches[:6]}")

    def verify_pdf(self,raw,door,partitions):
        self.assertTrue(raw.startswith(b"%PDF-"),"PDF download did not contain PDF bytes.")
        plan=[r for part in expected_plan(door,partitions).values() for r in part]
        section,_=expected_section(door,partitions)
        with fitz.open(stream=raw,filetype="pdf") as doc:
            self.assertEqual(len(doc),2)
            for p in doc:
                self.assertAlmostEqual(p.rect.width/POINTS_PER_PAPER_MM,420,delta=.01)
                self.assertAlmostEqual(p.rect.height/POINTS_PER_PAPER_MM,297,delta=.01)
                self.assertFalse(p.get_images())
                self.assertIn("1:50",p.get_text())
            self.assertIn("A101",doc[0].get_text())
            self.assertIn("A301",doc[1].get_text())
            self.assertIn(f'X = {door["center"]:g} mm',doc[1].get_text())
            for p in partitions:
                plan_text=doc[0].get_text()
                self.assertIn(p["id"],plan_text)
                self.assertIn(p["doorway"]["id"],plan_text)
            self.assert_occupied_material(self.world_polygons(doc[0],plan=True),plan)
            self.assert_occupied_material(self.world_polygons(doc[1],plan=False),section)

    def verify_native_dxf(self,raw,door,partitions):
        doc=ezdxf.read(io.StringIO(raw.decode("utf-8")))
        self.assertEqual(doc.header["$INSUNITS"],4)
        self.assertFalse(doc.audit().errors)
        expected=expected_plan(door,partitions)
        expected["ARCHI_SLAB"]=[(0,0,L,D)]
        observed={}
        marks=[]
        for e in doc.modelspace():
            if e.dxftype()=="LWPOLYLINE":
                self.assertTrue(e.closed)
                self.assertAlmostEqual(e.dxf.elevation,0,delta=DXF_MM_TOL)
                points=list(e.get_points("xyb"))
                self.assertEqual(len(points),4)
                self.assertTrue(all(abs(b)<DXF_MM_TOL for x,y,b in points))
                coords=[(x,y) for x,y,_ in points]
                xs,ys=zip(*coords)
                a,b,c,d=min(xs),min(ys),max(xs),max(ys)
                self.assertEqual(len(set(coords)),4)
                self.assertTrue(all(x in (a,c) and y in (b,d) for x,y in coords))
                observed.setdefault(e.dxf.layer,[]).append((a,b,c,d))
            elif e.dxftype()=="TEXT":
                if e.dxf.layer=="ARCHI_PARTITION_LABELS":
                    marks.extend(re.findall(r"\b[PD][0-9]+\b",e.dxf.text))
            else:
                self.fail("DXF material not native planar linework: "+e.dxftype())
        self.assertEqual(set(observed),set(expected))
        for layer,rects in expected.items():
            self.assertEqual(len(observed[layer]),len(rects),layer)
            for got,want in zip(sorted(observed[layer]),sorted(rects)):
                for val,target in zip(got,want):self.assertAlmostEqual(val,target,delta=DXF_MM_TOL)
        self.assertCountEqual(marks,[id_ for p in partitions for id_ in (p["id"],p["doorway"]["id"])])

    def test_both_partition_axes_and_three_exact_section_states(self):
        self.verify_pdf(self.download("pdf",1),D21,[])
        self.verify_native_dxf(self.download("dxf",1),D21,[])
        self.add(P61,1)
        with_both=self.add(P72,2)
        self.assertTrue({"pdf","dxf"}<=set(with_both["export_formats"]))
        self.assertFalse({"dxf-model","ifc"}&set(with_both["export_formats"]))
        old_pdf=self.download("pdf",3)
        self.verify_pdf(old_pdf,D21,[P61,P72])
        self.verify_native_dxf(self.download("dxf",3),D21,[P61,P72])

        # Drive the door through vs solid cut without changing the exterior
        # door or printable scale. Move both partition doorways in plan.
        self.edit_partition_door("P61",950,3)
        self.edit_partition_door("P72",190,4)
        shifted_x=deepcopy(P61)
        shifted_x["doorway"]["center"]+=950
        shifted_y=deepcopy(P72)
        shifted_y["doorway"]["center"]+=190
        self.verify_pdf(self.download("pdf",5),D21,[shifted_x,shifted_y])
        self.verify_native_dxf(self.download("dxf",5),D21,[shifted_x,shifted_y])

        # Using a real exterior edit moves the normal section cut away from
        # P61 and through P72 longitudinally: material on both sides and
        # above its door, zero material in the void.
        moved_exterior={**D21,"center":6230}
        r=self.post(self.at+"/edit",{"opening":"D21","delta_mm":6230-D21["center"],"revision":5})
        self.assertEqual(r["revision"],6)
        self.verify_pdf(self.download("pdf",6),moved_exterior,[shifted_x,shifted_y])
        self.verify_native_dxf(self.download("dxf",6),moved_exterior,[shifted_x,shifted_y])

        tangent={**D21,"center":P61["end"]}
        self.post(self.at+"/edit",{"opening":"D21","delta_mm":tangent["center"]-6230,"revision":6})
        self.verify_pdf(self.download("pdf",7),tangent,[shifted_x,shifted_y])
        jamb={**D21,"center":range_of(shifted_x["doorway"])[0]}
        self.post(self.at+"/edit",{"opening":"D21","delta_mm":jamb["center"]-tangent["center"],"revision":7})
        self.verify_pdf(self.download("pdf",8),jamb,[shifted_x,shifted_y])

        # An old partition revision did not store sheets.pdf. New exports
        # must reconstruct from that revision, not the latest geometry, and
        # not write a fallback file into the immutable saved revision.
        old_cached=self.store/self.pid/"revision-3"/"sheets.pdf"
        if old_cached.exists():old_cached.unlink()
        snapshot=self.snapshot()
        rediscovered=self.download("pdf",3)
        self.assertEqual(hashlib.sha256(rediscovered).digest(),hashlib.sha256(old_pdf).digest())
        self.verify_pdf(rediscovered,D21,[P61,P72])
        self.verify_native_dxf(self.download("dxf",3),D21,[P61,P72])
        self.assertFalse(old_cached.exists())
        for fmt in ("ifc","dxf-model"):
            with self.assertRaises(HTTPError) as e:
                self.download(fmt,3)
            self.assertEqual(e.exception.code,422)
        self.assertEqual(self.req(self.at)[1]["revision"],8)
        self.assertEqual(snapshot,self.snapshot())
