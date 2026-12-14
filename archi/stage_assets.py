"""Private six-room native artifact generator. No route, manifest, signer or authority."""
import io
import json
import math
import struct
from hashlib import sha256
from xml.etree.ElementTree import Element, SubElement, tostring

import cadquery as cq
from OCP.APIHeaderSection import APIHeaderSection_MakeHeader
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer
from OCP.StepBasic import StepBasic_Product
from OCP.StepRepr import StepRepr_NextAssemblyUsageOccurrence
from OCP.TCollection import TCollection_HAsciiString
from OCP.TopAbs import TopAbs_COMPOUND, TopAbs_SOLID
from OCP.TopoDS import TopoDS_Iterator
from model import glb, mesh_data
from north_split_store import ASSETS
from section_view import cut_section
from six_room_preview import LAYERS, SCHEMA, audit, match

NATIVE_COUNT=22
MM_BOUNDS=0.002

def require(condition, why):
    if not condition: raise ValueError(why)

def canonical_step(bodies):
    keys=sorted(bodies)
    require(len(keys)==NATIVE_COUNT,"Expected 22 known native bodies.")
    compound=cq.Compound.makeCompound([bodies[k] for k in keys])
    writer=STEPControl_Writer()
    require(writer.Transfer(compound.wrapped,STEPControl_AsIs)==IFSelect_RetDone,"STEP translation failed.")
    model=writer.Model()
    text=TCollection_HAsciiString
    header=APIHeaderSection_MakeHeader(model)
    header.SetName(text("archi-six-room.step"))
    header.SetTimeStamp(text("1970-01-01T00:00:00"))
    products=occurrences=0
    for i in range(1,model.NbEntities()+1):
        node=model.Value(i)
        if isinstance(node,StepBasic_Product):
            products+=1
            ident=text(f"six-room-component-{products:02d}")
            node.SetId(ident);node.SetName(ident)
        elif isinstance(node,StepRepr_NextAssemblyUsageOccurrence):
            occurrences+=1
            node.SetId(text(f"occurrence-{occurrences:02d}"))
    require(products==NATIVE_COUNT+1 and occurrences==NATIVE_COUNT,"Unexpected STEP component structure.")
    stream=io.BytesIO()
    require(writer.WriteStream(stream)==IFSelect_RetDone,"STEP serialization failed.")
    return stream.getvalue()

def box(body):
    b=body.BoundingBox()
    return tuple(round(getattr(b,a),3) for a in ("xmin","ymin","zmin","xmax","ymax","zmax"))

def reopen_checked(data,bodies):
    require(type(data) is bytes and 0<len(data)<=ASSETS["model.step"],"Invalid STEP bytes.")
    reader=STEPControl_Reader()
    require(reader.ReadStream("archi-six-room.step",io.BytesIO(data))==IFSelect_RetDone,"STEP cannot be reopened.")
    reader.SetSystemLengthUnit(1.0)
    require(reader.TransferRoots()==1,"Could not recover exactly one STEP assembly.")
    whole=reader.OneShape()
    def only_solids(shape):
        if shape.ShapeType()==TopAbs_SOLID:return 1
        require(shape.ShapeType()==TopAbs_COMPOUND,"Unexpected non-solid leaf in STEP assembly.")
        it=TopoDS_Iterator(shape)
        count=0
        while it.More():
            count+=only_solids(it.Value());it.Next()
        return count
    require(only_solids(whole)==NATIVE_COUNT,"The STEP assembly does not have precisely 22 solid leaves.")
    shapes=cq.Shape.cast(whole).Solids()
    expected={box(v):k for k,v in bodies.items()}
    got={box(v):v for v in shapes}
    require(len(shapes)==len(got)==len(expected)==len(bodies)==NATIVE_COUNT and
            got.keys()==expected.keys(),"Actual STEP bodies differ from the approved graph.")
    named={expected[k]:v for k,v in got.items()}
    require(all(v.isValid() and len(v.Solids())==1 and v.Volume()>0 and match(v,bodies[k])
                for k,v in named.items()),"STEP occupied geometry differs.")
    return {k:named[k] for k in sorted(named)}

def bounds(vectors):
    axes=tuple(zip(*vectors))
    return tuple(f(values) for f in (min,max) for values in axes)

def checked_mesh(bodies):
    mesh=mesh_data(bodies)
    expected=list(bodies)
    require([record["name"] for record in mesh]==expected,"Mesh ordering changed.")
    for row in mesh:
        k=row["name"]; vertices=row["vertices"]; triangles=row["triangles"]
        require(row["layer"]==k and vertices and triangles and
                all(len(v)==3 and all(math.isfinite(n) for n in v) for v in vertices) and
                all(len(t)==3 and len(set(t))==3 and
                    all(type(i) is int and 0<=i<len(vertices) for i in t) for t in triangles),"Invalid native mesh.")
        require(all(abs(a-b)<=MM_BOUNDS for a,b in zip(box(bodies[k]),bounds(vertices))),
                "Tessellation doesn't cover the native body.")
    return mesh

def check_glb_binary(data,mesh):
    require(len(data)>28 and len(data)<=ASSETS["model.glb"],"GLB size is invalid.")
    magic,version,total=struct.unpack_from("<4sII",data)
    amount,jtag=struct.unpack_from("<I4s",data,12)
    end=20+amount
    require((magic,version,total)==(b"glTF",2,len(data)) and jtag==b"JSON" and
            amount%4==0 and end+8<len(data),"Invalid GLB header.")
    meta=json.loads(data[20:end]); size,btag=struct.unpack_from("<I4s",data,end)
    buf=data[end+8:]
    require(size==len(buf) and size%4==0 and btag==b"BIN\0" and
            meta["buffers"]==[{"byteLength":len(buf)}],"GLB binary payload does not match metadata.")
    nodes=meta["nodes"]; models=meta["meshes"]
    require(len(nodes)==len(models)==len(mesh)==NATIVE_COUNT and meta.get("scene")==0 and
            meta["scenes"]==[{"nodes":list(range(NATIVE_COUNT))}],"GLB scene composition changed.")
    def read(i, dtype, comp, components, typ):
        a=meta["accessors"][i]; view=meta["bufferViews"][a["bufferView"]]
        start=view["byteOffset"]; count=a["count"]*components
        require(a["componentType"]==comp and a["type"]==typ and view["buffer"]==0 and
                a.get("byteOffset",0)==0 and not view.get("byteStride") and start%4==0 and
                view["byteLength"]==count*4 and 0<=start<=len(buf)-count*4,"Invalid GLB accessor.")
        return struct.unpack_from("<"+dtype*count,buf,start)
    for k,row in enumerate(mesh):
        name=row["name"]; nd=nodes[k]; m=models[k]
        require(nd["name"]==m["name"]==nd["extras"]["layer"]==name and nd["mesh"]==k and
                len(m["primitives"])==1 and not {"matrix","rotation","translation","scale","children"}&nd.keys(),
                "GLB node naming or transforms differ from the native layers.")
        p=m["primitives"][0]
        require(p.get("mode",4)==4 and set(p["attributes"])=={"POSITION"},"Expected the exact triangle primitive.")
        xyz=read(p["attributes"]["POSITION"],"f",5126,3,"VEC3")
        tri=read(p["indices"],"I",5125,1,"SCALAR")
        acc=meta["accessors"][p["attributes"]["POSITION"]]
        box_actual=bounds(zip(xyz[::3],xyz[1::3],xyz[2::3]))
        require(all(abs(a-b)<.000002 for a,b in zip(box_actual,acc["min"]+acc["max"])),
                "GLB accessor bounds disagree with actual vertices.")
        expect=[v/1000 for x,y,z in row["vertices"] for v in (x,z,-y)]
        require(len(xyz)==len(expect) and all(abs(a-b)<.000002 for a,b in zip(xyz,expect)) and
                tri==tuple(i for t in row["triangles"] for i in t),
                "Actual GLB geometry differs from the named native mesh.")

def plan_svg(graph,bodies,n):
    cut=cut_section(bodies,axis="z",coordinate_mm=1000,revision=n)
    paths=cut["paths"]
    x,y,X,Y=bounds(p for path in paths for p in path["points_mm"])
    g=Element("svg",{"xmlns":"http://www.w3.org/2000/svg",
             "viewBox":f"{x-500} {-Y-500} {X-x+1000} {Y-y+1000}","role":"img"})
    SubElement(g,"title").text=f"Archi R{n}: six-room courtyard, native +1,000 mm plan"
    SubElement(g,"desc").text="Fixed exterior, South entry and open court. North and West walk openings."
    def rect(r,c,k):
        x,y,X,Y=r
        return SubElement(g,"rect",{"x":str(x),"y":str(-Y),"width":str(X-x),"height":str(Y-y),"fill":c,"data-region":k})
    rect(graph["court"]["rect_mm"],"#e7edf6","open-court")
    for band in graph["circulation"]["bands"]:rect(band["rect_mm"],"#f3e5c5",band["id"])
    for row in graph["rooms"]:rect(row["rect_mm"],"#e3eee7",row["id"])
    grouped={}
    for row in paths:
        layer=row["layer"]
        points=row["points_mm"]
        require(len(points)>=3 and all(len(p)==2 and all(math.isfinite(q) for q in p) for p in points),
                "Plan lacks exact model contours.")
        path="M"+"L".join(f"{x},{-y}" for x,y in points)+"Z"
        grouped[layer]=grouped.get(layer,"")+path
    for layer,path in sorted(grouped.items()):
        SubElement(g,"path",{"d":path,"fill":"#0b7656" if "divider" in layer else "#273744",
                             "fill-rule":"evenodd","data-layer":layer})
    host={w["id"]:w["rect_mm"] for w in graph["walls"]}
    written=0
    for row in graph["portals"]:
        layer=row["host"]
        if layer not in ("walk_wall_north","walk_wall_west"):continue
        a,b=row["station_mm"];x,y,X,Y=host[layer]
        x1,y1,x2,y2=(a,(Y+y)/2,b,(Y+y)/2) if row["axis"]=="x" else ((X+x)/2,a,(X+x)/2,b)
        SubElement(g,"line",{"x1":str(x1),"y1":str(-y1),"x2":str(x2),"y2":str(-y2),"stroke":"#0b7656",
                             "stroke-width":"42","data-opening":row["id"]})
        written+=1
    require(written==4 and LAYERS<=set(grouped),"Plan missing the two measured split hosts.")
    def label(name,r,m):
        x,y,X,Y=r
        text=SubElement(g,"text",{"x":str((X+x)/2),"y":str(-(Y+y)/2),
                 "font-size":"260","font-family":"sans-serif","text-anchor":"middle",
                 "fill":"#263744","data-room":m})
        text.text=name if len(name)*220<X-x-200 else m.replace("room_","").replace("_"," ")
        if text.text!=name:SubElement(text,"title").text=name
    for row in graph["rooms"]:label(row["name"],row["rect_mm"],row["id"])
    label("Open court",graph["court"]["rect_mm"],"court")
    return tostring(g,encoding="utf-8",xml_declaration=True)

def artifacts(graph,bodies,old,baseline,n):
    require(graph.get("schema")==SCHEMA and graph["exterior_locked"] is True and type(n) is int and
            n==graph["base"]["revision"]+1,"Invalid exact six-room staging context.")
    audit(graph,bodies,old,baseline)
    step=canonical_step(bodies)
    actual=reopen_checked(step,bodies)
    result=audit(graph,actual,old,baseline)
    mesh=checked_mesh(actual)
    glb_data=glb(mesh);check_glb_binary(glb_data,mesh)
    out={"model.step":step,"model.glb":glb_data,
         "mesh.json":json.dumps(mesh,separators=(",",":"),allow_nan=False).encode(),
         "plan-z1000.svg":plan_svg(graph,actual,n)}
    require(out.keys()==ASSETS.keys() and all(0<len(v)<=ASSETS[k] for k,v in out.items()),"Asset inventory invalid.")
    return out,{k:sha256(v).hexdigest() for k,v in out.items()},result
