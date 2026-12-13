"""Editable 1:1 DXF plan of a reviewed courtyard revision."""
from collections import Counter
import math

import ezdxf
from ezdxf import units
from ezdxf.enums import TextEntityAlignment

from courtyard_frame import validated_frames
from courtyard_ring import validate_graph, solids
from courtyard_roof_views import plan_rings, ROOF_LAYER
from intake import InputError
from section_view import cut_section

ROOM_ROOF_SUPPORTED = True
INTERIOR_SCREEN_SUPPORTED = True
ROOM_LINK_SUPPORTED = True
OFFSET_COURT_SUPPORTED = True


CUT_Z=1000
PREFIX="ARCHI_COURT_"
DIMENSIONS={name:PREFIX+"DIM_"+name for name in ("OVERALL","COURT","WALK","OPENINGS","INTERIOR")}


def write_courtyard_plan(model,path,revision):
    g=validate_graph(model)
    cut=cut_section(solids(g),axis="z",coordinate_mm=CUT_Z,revision=revision)
    d=g["input"]["dimensions_mm"]
    L,D,walk=(d[k] for k in ("length","depth","walk"))
    doc=ezdxf.new("R2010",setup=True)
    doc.units=units.MM
    doc.header["$MEASUREMENT"]=1
    doc.header["$LUNITS"]=2
    msp=doc.modelspace()
    text_height=max(65,min(130,min(L,D)/70))
    def layer(name,*,color=7,dashed=False,weight=18):
        if name not in doc.layers:
            doc.layers.new(name,dxfattribs={"color":color,"linetype":"DASHED" if dashed else "CONTINUOUS",
                                            "lineweight":weight})
        return name
    def polygon(points,name):
        msp.add_lwpolyline(points,close=True,dxfattribs={"layer":name})
    def rect(box,name):
        x,y,X,Y=box
        polygon(((x,y),(X,y),(X,Y),(x,Y)),name)
    def text(value,p,name,*,center=False):
        msp.add_text(value,height=text_height,dxfattribs={"layer":name}).set_placement(
            p,align=TextEntityAlignment.MIDDLE_CENTER if center else TextEntityAlignment.LEFT)
    expected_dims=[]
    def dimension(family, p1,p2,base,angle=0):
        name=layer(DIMENSIONS[family],color=2)
        item=msp.add_linear_dim(base=base,p1=p1,p2=p2,angle=angle,dimstyle="EZDXF",
                                override={"dimtxt":text_height,"dimasz":text_height*.65,
                                          "dimexo":text_height*.18,"dimexe":text_height*.18,
                                          "dimlfac":1,"dimdec":4},
                                dxfattribs={"layer":name})
        item.render()
        expected_dims.append((name,math.dist(p1,p2)))
    for path_row in cut["paths"]:
        # All supported courtyard horizontal material regions have simple
        # closed exteriors. Never flatten an unsupported inner opening.
        if path_row["role"]!="outer":
            raise InputError("The courtyard plan contains an unsupported inner cut contour.")
        name=layer(PREFIX+"CUT_"+path_row["layer"].upper(),color=32 if path_row["layer"]=="partition_p01" else 4 if path_row["layer"].startswith("glazing_") else 34 if path_row["layer"].startswith("assembly_") else 7,
                   weight=35)
        polygon(path_row["points_mm"][:-1],name)

    floor_layer=layer(PREFIX+"FLOOR_BELOW",color=8,weight=13)
    for panel in g["panels"]:
        if panel["id"].startswith("floor_"):
            rect(panel["rect_mm"],floor_layer)
    cx,cy,CX,CY=g["court"]["rect_mm"]
    above=layer(PREFIX+"CANOPY_ABOVE",color=5,dashed=True)
    rect((cx,cy,CX,CY),above)
    rect((cx-walk,cy-walk,CX+walk,CY+walk),above)

    roof_rings=plan_rings(g)
    if roof_rings:
        roof_above=layer(ROOF_LAYER,color=12,dashed=True,weight=16)
        for ring in roof_rings:
            rect(ring,roof_above)

    label_layer=layer(PREFIX+"ROOM_NAMES",color=3)
    for room in g["rooms"]:
        x,y,X,Y=room["rect_mm"]
        text(room["name"],((x+X)/2,(y+Y)/2),label_layer,center=True)
    plan_labels=layer(PREFIX+"PLAN_LABELS",color=4)
    text("OPEN COURTYARD",((cx+CX)/2,(cy+CY)/2),plan_labels,center=True)
    notes=layer(PREFIX+"NOTES",color=7)
    text(f"ARCHI COURTYARD PLAN | REV {revision} | 1:1 MM | CUT Z = 1000 ABOVE LOCAL FFL",
         (0,D+5*text_height),notes)
    text("CANOPY ABOVE IS DASHED | FLOOR SHOWN BELOW CUT | CONCEPT ONLY, NOT A SURVEY OR CONSTRUCTION DRAWING",
         (0,D+7*text_height),notes)
    text("EDITABLE PLAN DRAWING ONLY | NOT THE ARCHI AUTHORING/RE-IMPORT PROFILE",
         (0,D+9*text_height),notes)

    dimension("OVERALL",(0,0),(L,0),(0,-3*text_height))
    dimension("OVERALL",(0,0),(0,D),(-3*text_height,0),90)
    dimension("COURT",(cx,cy),(CX,cy),(cx,cy+1.4*text_height))
    dimension("COURT",(cx,cy),(cx,CY),(cx+1.4*text_height,cy),90)
    dimension("WALK",(CX,(cy+CY)/2),(CX+walk,(cy+CY)/2),(CX,(cy+CY)/2+1.5*text_height))
    walls={row["id"]:row["rect_mm"] for row in g["walls"]}

    def opening_dim(axis, bounds, a,b, *, index=0):
        x,y,X,Y=bounds
        offset=(1.25+index*.4)*text_height
        if axis=="x":
            edge=y if y<D/2 else Y
            dimension("OPENINGS",(a,edge),(b,edge),(a,edge+(-offset if edge<D/2 else offset)))
        else:
            edge=x if x<L/2 else X
            dimension("OPENINGS",(edge,a),(edge,b),(edge+(-offset if edge<L/2 else offset),a),90)
    for portal in g["portals"]:
        lo,hi=portal["station_mm"]
        opening_dim(portal["axis"],walls[portal["host"]],lo,hi)
    windows=g.get("windows",[])
    n_windows=len(windows)
    for i,w in enumerate(windows):
        x,y,X,Y=walls[w["host"]]
        a,b=w["center_mm"]-w["width_mm"]/2,w["center_mm"]+w["width_mm"]/2
        opening_dim(w["axis"],(x,y,X,Y),a,b,index=1)
        z0,z1=w["sill_mm"],w["sill_mm"]+w["height_mm"]
        if z0<CUT_Z<z1:
            where="CUT OPENING"
        elif CUT_Z<z0 or z1<CUT_Z:
            offset="ABOVE" if CUT_Z<z0 else "BELOW"
            where=f"{offset}-CUT PROJECTION"
            rect((a,y,b,Y) if w["axis"]=="x" else (x,a,X,b),
                 layer(PREFIX+"WINDOW_"+offset,color=30,dashed=True))
        else:
            raise InputError("DXF plan cut coincides with a courtyard window face.")
        text(f"{w['id']} {where} | SILL {z0:g} MM | HEIGHT {w['height_mm']:g} MM",
             (0,D+(11+2*i)*text_height),notes)
    if g.get("window_assemblies"):
        (frame,host,geom,_),=validated_frames(g)
        u,n,z,w,d0,h,_=geom
        if "assembly_"+frame["opening"].lower() not in cut["layer_area_mm2"]:
            host_x=host["wall"] in ("north","south")
            box=(u,n,u+w,n+d0) if host_x else (n,u,n+d0,u+w)
            if not (CUT_Z<z or z+h<CUT_Z):
                raise InputError("Could not verify the courtyard frame material at the plan cut.")
            offset="ABOVE" if CUT_Z<z else "BELOW"
            rect(box,layer(PREFIX+"FRAME_PROJECTION_"+offset,color=34,dashed=True))
            status=f"{offset}-CUT PROJECTION; NO FRAME MATERIAL CUT"
        else:
            status="TRUE CUT MATERIAL"
        text(f"{frame['opening']} TIMBER-GRID FRAME | {status} | "+("SEPARATE GLAZING SHEETS" if g.get("glazing") else "NO GLAZING"),
             (0,D+(11+2*n_windows)*text_height),notes)
        if g.get("glazing"):
            count=sum(layer.startswith("glazing_") for layer in cut["layer_area_mm2"])
            text(f"{frame['opening']} GLAZING | {count} OF 6 PANES SHOWN WHERE CUT; NO SEALS OR RATINGS",
                 (0,D+(13+2*n_windows)*text_height),notes)
    if roof_rings:
        text("ROOM ROOF ABOVE CUT | DASHED EAVE AND INNER EDGE | ROOF DOES NOT COVER THE WALK OR OPEN COURT",
             (0,D+max(21,15+2*n_windows)*text_height),notes)
    extra=32 if roof_rings else 26 if g.get("glazing") else 18
    center=6 if g.get("glazing") else 4
    if n_windows>2:
        last=(max(21,15+2*n_windows) if roof_rings else 13+2*n_windows if g.get("glazing")
              else 11+2*n_windows if g.get("window_assemblies") else 9+2*n_windows)
        growth=max(0,last+3-(center+extra/2))
        extra+=growth
        center+=growth/2
    if screen:=g.get("interior_screen"):
        from courtyard_interior import screen_rect
        x,y,X,Y=screen_rect(screen)
        line=max(21,15+2*n_windows)+2
        msg="P01 INTERIOR SCREEN | NONSTRUCTURAL CONCEPT"
        if door:=screen.get("passage"):
            lo=door["station_mm"]-door["width_mm"]/2
            hi=door["station_mm"]+door["width_mm"]/2
            if screen["axis"]=="x":
                dimension("INTERIOR",(lo,y),(hi,y),(lo,y-1.3*text_height))
            else:
                dimension("INTERIOR",(x,lo),(x,hi),(x-1.3*text_height,lo),90)
            msg+=f" | D01 UNFILLED PASSAGE {door['width_mm']:g} BY {door['height_mm']:g} MM"
        text(msg,(0,D+line*text_height),notes)
        growth=max(0,line+3-(center+extra/2))
        extra+=growth
        center+=growth/2
    if link:=g.get("room_link"):
        line=max(21,15+2*n_windows)+(4 if g.get("interior_screen") else 2)
        lo,hi=link["station_mm"]
        text(f"UNFILLED ROOM-TO-ROOM PASSAGE | {hi-lo:g} BY {link['height_mm']:g} MM",
             (0,D+line*text_height),notes)
        growth=max(0,line+3-(center+extra/2))
        extra+=growth
        center+=growth/2
    doc.set_modelspace_vport(height=D+extra*text_height,center=(L/2,D/2+center*text_height))
    doc.saveas(path,fmt="asc")
    verify_courtyard_plan(path,expected_dims,roof_rings)


def verify_courtyard_plan(path,expected_dims,roof_rings=()):
    try:
        opened=ezdxf.readfile(path)
        if opened.units!=units.MM or opened.dxfversion!="AC1024" or opened.audit().errors:
            raise InputError("Could not verify the native millimetre courtyard DXF.")
        measured=Counter((item.dxf.layer,round(item.get_measurement(),6))
                         for item in opened.modelspace().query("DIMENSION"))
        expected=Counter((layer,round(value,6)) for layer,value in expected_dims)
        if measured!=expected:
            raise InputError("Courtyard DXF did not retain every true linear dimension.")
        if roof_rings:
            entities=[item for item in opened.modelspace().query("LWPOLYLINE") if item.dxf.layer==ROOF_LAYER]
            expected=[((a,b),(A,b),(A,B),(a,B)) for a,b,A,B in roof_rings]
            actual=[tuple(tuple(round(v,7) for v in pair) for pair in item.get_points("xy"))
                    for item in entities]
            if (any(not item.closed for item in entities) or len(actual)!=2 or
                    actual!=[tuple(tuple(round(v,7) for v in pair) for pair in ring) for ring in expected] or
                    opened.layers.get(ROOF_LAYER).dxf.linetype.upper()!="DASHED"):
                raise InputError("Courtyard DXF could not verify the separate overhead roof outline.")
    except (OSError,ValueError,ezdxf.DXFError) as exc:
        raise InputError("Could not read back the courtyard DXF drawing.") from exc
