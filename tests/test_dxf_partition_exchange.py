"""Independent DXF Envelope V2 authoring and occupied STEP readback."""
import hashlib
import io
import json
import sys
import tempfile
import threading
import unittest
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,urlopen

import ezdxf
from OCP.BRepCheck import BRepCheck_Analyzer

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"archi"))
from app import Handler,Server
from test_dxf import read_step
from test_ifc import bounds,box,common_volume,cut,volume

# Original held-out shell, all expected dimensions defined in physical mm.
L,D,T,H,S=8640,5930,220,3260,185
DOOR={"id":"D09","wall":"south","center":2140,"width":965,"height":2095,"base":0}
WINDOW={"id":"W17","wall":"east","center":3460,"width":1280,"height":1160,"base":875}
P16={"id":"P16","axis":"x","start":1010,"end":5620,"centerline":2175,"thickness":138,"height":2695,
     "doorway":{"id":"D67","center":2840,"width":1015,"height":2120}}
P27={"id":"P27","axis":"y","start":3050,"end":5020,"centerline":6895,"thickness":112,"height":2575,
     "doorway":{"id":"D78","center":3985,"width":790,"height":2055}}
SHELL={"length":L,"depth":D,"thickness":T,"height":H,"slab":S,"openings":[DOOR,WINDOW]}
HEADERS={4:1,5:10,6:1000}


def span(center,width):
    return center-width/2,center+width/2


def xy(axis,along,perp):
    return (along,perp) if axis=="x" else (perp,along)


def original_drawing(units=5,profile=2,mode=None):
    """Write native entities directly, never using Archi's exporter as source."""
    factor=Decimal(HEADERS.get(units,10))
    doc=ezdxf.new("R2010")
    doc.header["$INSUNITS"]=units
    model=doc.modelspace()
    def native(value): return float(Decimal(str(value))/factor)
    def pt(coords): return tuple(native(v) for v in coords)
    def number(value): return format(Decimal(str(value))/factor,"f")
    def layer(name):
        if not doc.layers.has_entry(name):doc.layers.new(name)
        return {"layer":name}
    def line(name,a,b):
        # Reverse marker endpoints to prove orientation derives from geometry
        # rather than from arbitrary drawing direction.
        model.add_line(pt(b),pt(a),dxfattribs=layer(name))

    model.add_lwpolyline([pt(p) for p in [(0,0),(L,0),(L,D),(0,D)]],
                         close=True,dxfattribs=layer("ARCHI_OUTLINE"))
    notes=[f"ARCHI ENVELOPE V{profile}","FFL=0",f"WALL_THICKNESS={number(T)}",
           f"WALL_HEIGHT={number(H)}",f"SLAB_THICKNESS={number(S)}"]
    if mode=="mixed_headers":notes.append("ARCHI ENVELOPE V1")
    for o in (DOOR,WINDOW):
        a,b=span(o["center"],o["width"])
        a,b=((a,0),(b,0)) if o["wall"]=="south" else ((L,a),(L,b))
        line("ARCHI_OPENING_"+o["id"],a,b)
        notes.append(f'OPENING {o["id"]} HOST={o["wall"].upper()} HEIGHT={number(o["height"])} SILL={number(o["base"])}')
    if (profile==2 and mode!="v2_no_parts") or mode=="v1_with_partition_markers":
        for p in (P16,P27):
            name=p["id"]
            c=p["centerline"]
            base_at=p["start"]
            if name=="P16" and mode=="wall_attachment":
                base_at=T
            if name=="P27" and mode=="crossed_partitions":
                c,base_at=2800,1800
            a,b=xy(p["axis"],base_at,c),xy(p["axis"],p["end"],c)
            if name=="P16" and mode=="diagonal":
                b=(b[0],b[1]+150)
            if name=="P16" and mode=="nonplanar":
                b=(*b,.5)
            partlayer="ARCHI_PARTITION_"+name
            if name!="P16" or mode!="missing_partition_marker":
                line(partlayer,a,b)
            if name=="P16" and mode=="duplicate_partition_marker":
                line(partlayer,a,b)
            if name!="P16" or mode!="missing_partition_note":
                notes.append(f'PARTITION {name} THICKNESS={number(p["thickness"])} HEIGHT={number(p["height"])}')
            opening=p["doorway"]
            lo,hi=span(opening["center"],opening["width"])
            layer_mark=opening["id"]
            if name=="P16" and mode=="opening_id_reused":layer_mark=DOOR["id"]
            if name=="P16" and mode=="off_centerline":c+=.5
            if name=="P16" and mode=="no_jamb":lo=p["start"]
            if name=="P16" and mode=="raised_door":
                a,b=(*xy(p["axis"],lo,c),.5),(*xy(p["axis"],hi,c),.5)
            elif name=="P16" and mode=="wrong_door_axis":
                a,b=xy("y",lo,c),xy("y",hi,c)
            else:
                a,b=xy(p["axis"],lo,c),xy(p["axis"],hi,c)
            doorlayer="ARCHI_PARTITION_OPENING_"+layer_mark
            if name!="P16" or mode!="missing_door_marker":
                line(doorlayer,a,b)
            host=P27["id"] if name=="P16" and mode=="wrong_host" else name
            h=p["height"] if name=="P16" and mode=="no_lintel" else opening["height"]
            if name!="P16" or mode!="missing_door_note":
                notes.append(f"INTERIOR_DOOR {layer_mark} HOST={host} HEIGHT={number(h)}")
    for index,text in enumerate(notes):
        model.add_text(text,dxfattribs={**layer("ARCHI_NOTES"),"insert":pt((20,180+80*index)),"height":native(26)})
    if mode=="opaque_marker_payload":
        doc.appids.new("SYNTHETIC_EXTRA_DATA")
        entity=next(e for e in model if e.dxf.layer=="ARCHI_PARTITION_P16")
        entity.set_xdata("SYNTHETIC_EXTRA_DATA",[(1000,"benign unexpected fixture metadata")])
    if mode=="partition_layer_off":
        doc.layers.get("ARCHI_PARTITION_P16").off()
    if mode=="partition_layer_frozen":
        doc.layers.get("ARCHI_PARTITION_P16").freeze()
    if mode=="missing_layer_definition":
        doc.layers.remove("ARCHI_PARTITION_P16")
    stream=io.StringIO()
    doc.write(stream)
    raw=stream.getvalue().splitlines(keepends=True)
    if mode in ("missing_units","duplicate_units"):
        index=next(i for i,value in enumerate(raw) if value.strip()=="$INSUNITS")
        if mode=="missing_units":del raw[index-1:index+3]
        else:raw[index+3:index+3]=["  9\n","$INSUNITS\n"," 70\n","4\n"]
    return "".join(raw).encode("ascii")


def partition_frame(part):
    c,t=part["centerline"],part["thickness"]/2
    a,b,h=part["start"],part["end"],part["height"]
    if part["axis"]=="x":return a,c-t,0,b,c+t,h
    return c-t,a,0,c+t,b,h


def door_frame(part):
    o=part["doorway"]
    c,t=part["centerline"],part["thickness"]/2
    a,b=span(o["center"],o["width"])
    if part["axis"]=="x":return a,c-t,0,b,c+t,o["height"]
    return c-t,a,0,c+t,b,o["height"]


def analytic(parts):
    d0,d1=span(DOOR["center"],DOOR["width"])
    w0,w1=span(WINDOW["center"],WINDOW["width"])
    door=box(d0,0,0,d1,T,DOOR["height"])
    window=box(L-T,w0,WINDOW["base"],L,w1,WINDOW["base"]+WINDOW["height"])
    # The analytic shell assigns corner ownership differently from Archi.
    # Occupied union and door/window void checks thus ignore STEP entity order.
    union=[cut(box(T,0,0,L-T,T,H),door),box(T,D-T,0,L-T,D,H),box(0,0,0,T,D,H),
           cut(box(L-T,0,0,L,D,H),window),box(0,0,-S,L,D,0)]
    voids=[door,window]
    for p in parts:
        body=box(*partition_frame(p))
        clear=box(*door_frame(p))
        union.append(cut(body,clear))
        voids.append(clear)
    return union,voids


class DxfPartitionExchangeQA(unittest.TestCase):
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

    def req(self,path,body=None,ctype="application/json"):
        if isinstance(body,dict):body=json.dumps(body).encode()
        with urlopen(Request(self.origin+path,body,{"Content-Type":ctype}),timeout=45) as r:
            data=r.read()
            return r.status,json.loads(data) if r.headers.get_content_type()=="application/json" else data

    def upload(self,raw):
        boundary="native-dxf-envelope-qa"
        form=(f'--{boundary}\r\nContent-Disposition: form-data; name="dxf"; filename="native envelope.dxf"\r\n'
              'Content-Type: application/dxf\r\n\r\n').encode()+raw+f"\r\n--{boundary}--\r\n".encode()
        status,project=self.req("/api/projects",form,f"multipart/form-data; boundary={boundary}")
        self.assertEqual(status,201)
        return project

    def snapshot(self):
        return {str(p.relative_to(self.store)):(hashlib.sha256(p.read_bytes()).hexdigest(),p.stat().st_mtime_ns)
                if p.is_file() else None for p in self.store.rglob("*")}

    def compare_points(self,got,want,tol=.00001):
        self.assertEqual(len(got),len(want))
        for a,b in zip(got,want):
            self.assertAlmostEqual(a,b,delta=tol)

    def verified_graph(self,graph,parts):
        for key in ("length","depth","thickness","height","slab"):
            self.assertAlmostEqual(graph[key],SHELL[key],places=6)
        self.assertCountEqual([o["id"] for o in graph["openings"]],[DOOR["id"],WINDOW["id"]])
        for expected in (DOOR,WINDOW):
            got=next(o for o in graph["openings"] if o["id"]==expected["id"])
            self.assertEqual(got["wall"],expected["wall"])
            self.compare_points([got[k] for k in ("center","width","height","base")],
                                [expected[k] for k in ("center","width","height","base")])
        actual=graph.get("partitions",[])
        self.assertCountEqual([p["id"] for p in actual],[p["id"] for p in parts])
        for p in parts:
            a=next(x for x in actual if x["id"]==p["id"])
            self.assertEqual(a["axis"],p["axis"])
            dims=("start","end","centerline","thickness","height")
            self.compare_points([a[k] for k in dims],[p[k] for k in dims])
            self.assertEqual(a["doorway"]["id"],p["doorway"]["id"])
            dims=("center","width","height")
            self.compare_points([a["doorway"][k] for k in dims],[p["doorway"][k] for k in dims])

    def verified_step(self,at,revision,parts):
        raw=self.req(at+f"/export/step?revision={revision}")[1]
        solids=read_step(raw,self.folder)
        self.assertEqual(len(solids),5+len(parts))
        self.assertTrue(all(BRepCheck_Analyzer(s,True).IsValid() for s in solids))
        boxes=[bounds(s) for s in solids]
        whole=[min(v[i] for v in boxes) if i<3 else max(v[i] for v in boxes) for i in range(6)]
        self.compare_points(whole,(0,0,-S,L,D,H),tol=.01)
        expected,voids=analytic(parts)
        shared=sum(common_volume(x,y) for x in solids for y in expected)
        self.assertAlmostEqual(sum(map(volume,solids)),shared,delta=1)
        self.assertAlmostEqual(sum(map(volume,expected)),shared,delta=1)
        for clear in voids:
            self.assertAlmostEqual(sum(common_volume(x,clear) for x in solids),0,delta=1)
        for i,first in enumerate(solids):
            self.assertAlmostEqual(sum(common_volume(first,x) for x in solids[i+1:]),0,delta=1)
        return solids

    def same_native_solids(self,a,b):
        self.assertEqual(len(a),len(b))
        for left in a:
            bb=bounds(left)
            goals=[right for right in b if all(abs(x-y)<.01 for x,y in zip(bb,bounds(right)))]
            self.assertEqual(len(goals),1)
            overlap=common_volume(left,goals[0])
            self.assertAlmostEqual(volume(left),overlap,delta=1)
            self.assertAlmostEqual(volume(goals[0]),overlap,delta=1)

    def verify_native_dxf(self,raw,parts):
        doc=ezdxf.read(io.StringIO(raw.decode("ascii")))
        self.assertFalse(doc.audit().errors)
        self.assertEqual(doc.header["$INSUNITS"],4)
        model=doc.modelspace()
        notes=[e.dxf.text for e in model if e.dxf.layer=="ARCHI_NOTES"]
        self.assertEqual([x for x in notes if x.startswith("ARCHI ENVELOPE")],
                         ["ARCHI ENVELOPE V2" if parts else "ARCHI ENVELOPE V1"])
        expected={"ARCHI_NOTES","ARCHI_OUTLINE","ARCHI_OPENING_D09","ARCHI_OPENING_W17"}
        for p in parts:
            axis,c=p["axis"],p["centerline"]
            start,end=p["start"],p["end"]
            layer1,layer2="ARCHI_PARTITION_"+p["id"],"ARCHI_PARTITION_OPENING_"+p["doorway"]["id"]
            expected.update((layer1,layer2))
            ob=p["doorway"]
            a,b=span(ob["center"],ob["width"])
            for name,p0,p1 in ((layer1,xy(axis,start,c),xy(axis,end,c)),(layer2,xy(axis,a,c),xy(axis,b,c))):
                marker,=[e for e in model if e.dxf.layer==name]
                self.assertEqual(marker.dxftype(),"LINE")
                seen=sorted((tuple(marker.dxf.start),tuple(marker.dxf.end)))
                for actual,wanted in zip(seen,sorted(((*p0,0),(*p1,0)))):
                    self.compare_points(actual,wanted)
        self.assertEqual({e.dxf.layer for e in model},expected)

    def test_two_axes_non_mm_import_and_edited_historical_exact_roundtrip(self):
        original=original_drawing(5)
        project=self.upload(original)
        at="/api/projects/"+project["id"]
        self.verified_graph(project["model"],[P16,P27])
        self.assertTrue({"step","dxf-model","dxf","pdf"}<=set(project["export_formats"]))
        self.assertNotIn("ifc",project["export_formats"])
        self.check_provenance(project,original,"cm",2)
        self.check_provenance(self.req(at)[1],original,"cm",2)
        self.assertTrue(any("from cm to mm" in x for x in project["warnings"]))
        before=self.verified_step(at,1,[P16,P27])

        moved=deepcopy(P16)
        moved["doorway"]["center"]+=313.5
        status,edited=self.req(at+"/partitions/P16/doorway",{"revision":1,"delta_mm":313.5})
        self.assertEqual(status,201)
        self.assertEqual(edited["revision"],2)
        current=self.verified_step(at,2,[moved,P27])
        self.assertEqual(self.req(at+"?revision=1")[1]["source"],{"kind":"dxf"})
        self.check_provenance(self.req(at)[1],original,"cm",2)
        # Read both historical and latest V2 exports after the move; match
        # exactly on reimport, with explicit normalized millimetre provenance.
        for revision,parts,prior in [(1,[P16,P27],before),(2,[moved,P27],current)]:
            no_writes=self.snapshot()
            raw=self.req(at+f"/export/dxf-model?revision={revision}")[1]
            self.verify_native_dxf(raw,parts)
            self.assertEqual(self.snapshot(),no_writes)
            other=self.upload(raw)
            self.check_provenance(other,raw,"mm",2)
            self.verified_graph(other["model"],parts)
            rebuilt=self.verified_step("/api/projects/"+other["id"],1,parts)
            self.same_native_solids(prior,rebuilt)
        status,restored=self.req(at+"/restore",{"revision":1})
        self.assertEqual(status,201)
        self.assertEqual(restored["revision"],3)
        self.verified_graph(restored["model"],[P16,P27])
        self.check_provenance(self.req(at)[1],original,"cm",2)
        self.same_native_solids(before,self.verified_step(at,3,[P16,P27]))
        exported=self.req(at+"/export/dxf-model?revision=3")[1]
        self.verify_native_dxf(exported,[P16,P27])
        rebuilt=self.upload(exported)
        self.same_native_solids(before,self.verified_step("/api/projects/"+rebuilt["id"],1,[P16,P27]))
        self.assertEqual(self.req(at)[1]["revision"],3)

    def test_v1_backward_compatible_with_no_partition_entities(self):
        raw=original_drawing(6,profile=1)
        old=self.upload(raw)
        at="/api/projects/"+old["id"]
        self.check_provenance(old,raw,"m",1)
        self.verified_graph(old["model"],[])
        existing=self.verified_step(at,1,[])
        out=self.req(at+"/export/dxf-model?revision=1")[1]
        self.verify_native_dxf(out,[])
        reopened=self.upload(out)
        self.check_provenance(reopened,out,"mm",1)
        self.same_native_solids(existing,self.verified_step("/api/projects/"+reopened["id"],1,[]))

    def test_presentation_dxf_remains_not_an_authoring_source(self):
        project=self.upload(original_drawing(5))
        at="/api/projects/"+project["id"]
        plan=self.req(at+"/export/dxf?revision=1")[1]
        state=self.snapshot()
        with self.assertRaises(HTTPError) as error:
            self.upload(plan)
        self.assertEqual(error.exception.code,422)
        self.assertEqual(self.snapshot(),state)

    def check_provenance(self,project,input_bytes,unit,profile):
        self.assertEqual(project["source"]["kind"],"dxf")
        self.assertEqual(project["source"]["sha256"],hashlib.sha256(input_bytes).hexdigest())
        self.assertEqual(project["source"]["dxf"],{
            "profile":f"ARCHI ENVELOPE V{profile}","source_length_unit":unit,
            "mm_per_source_unit":{"m":1000,"cm":10,"mm":1}[unit],
        })

    def test_mixed_versions_units_and_tampered_semantics_fail_without_committing(self):
        self.upload(original_drawing(5,profile=1))
        state=self.snapshot()
        cases=[("mixed profile headers",original_drawing(mode="mixed_headers")),
               ("V1 with partition markers",original_drawing(profile=1,mode="v1_with_partition_markers")),
               ("unitless",original_drawing(0)),
               ("unsupported unit",original_drawing(3))]
        modes=("missing_units","duplicate_units","v2_no_parts","diagonal","nonplanar","missing_partition_marker",
               "duplicate_partition_marker","missing_partition_note","crossed_partitions","wall_attachment",
               "wrong_host","wrong_door_axis","off_centerline","raised_door","opening_id_reused",
               "no_jamb","no_lintel","missing_door_marker","missing_door_note","opaque_marker_payload",
               "partition_layer_off","partition_layer_frozen","missing_layer_definition")
        cases.extend((mode,original_drawing(mode=mode)) for mode in modes)
        for label,raw in cases:
            with self.subTest(case=label),self.assertRaises(HTTPError) as error:
                self.upload(raw)
            self.assertEqual(error.exception.code,422)
            outcome=json.loads(error.exception.read())
            self.assertTrue(outcome["error"])
            self.assertFalse({"id","revision","model"}&set(outcome))
            self.assertEqual(self.snapshot(),state)
