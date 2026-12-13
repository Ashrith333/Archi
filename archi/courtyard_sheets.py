"""Revision-bound, dimensioned vector A3 sheets of the supported courtyard solids."""
from __future__ import annotations

from collections import defaultdict
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from intake import InputError
from courtyard_ring import validate_graph, solids, section_stations
from section_view import cut_section
from courtyard_roof_views import ROOF_FILL, ROOF_STROKE, draw_plan_edge, draw_elevation

ROOM_ROOF_SUPPORTED = True
INTERIOR_SCREEN_SUPPORTED = True
ROOM_LINK_SUPPORTED = True
OFFSET_COURT_SUPPORTED = True


PT=72/25.4
WIDTH, HEIGHT=420*PT,297*PT
VIEW_LEFT, VIEW_BOTTOM=45*PT,52*PT
VIEW_WIDTH_MM,VIEW_DEPTH_MM=310,190
WALL=(.22,.34,.38)
SLAB=(.84,.88,.9)
CANOPY=(.34,.52,.66)
INK=(.12,.22,.25)
FRAME_FILL=(.78,.59,.40)
FRAME_STROKE=(.38,.23,.14)
GLASS=(.23,.61,.72)
SCREEN_FILL=(.65,.49,.37)
DIRECTIONS={
    "south":("West to east","length",False),
    "north":("East to west","length",True),
    "west":("North to south","depth",True),
    "east":("South to north","depth",False),
}


def denominator(model):
    d=model["input"]["dimensions_mm"]
    l,b=d["length"],d["depth"]
    h=d["slab"]+d["wall_height"]
    if roof:=model.get("room_roof"):
        o=roof["overhang_mm"]
        h+=roof["inner_rise_mm"]+roof["vertical_thickness_mm"]
        l+=2*o
        b+=2*o
    views=((l,b),(b,h),(l,h))
    depth_limit=176 if len({w["host"] for w in model.get("windows",[])})>1 else VIEW_DEPTH_MM
    for n in (50,100,200):
        if all(w<=VIEW_WIDTH_MM*n and z<=depth_limit*n for w,z in views):
            return n
    raise InputError("The courtyard does not fit the supported A3 drawing scales at 100% print size.")


def catalogue(model,design):
    if model.get("windows"):
        from courtyard_window_sheets import catalogue as window_catalogue
        return window_catalogue(model,design)
    approach=design["approach_side"] or "south"
    entry=model["input"]["entry_side"]
    result=[("C101","Ground-floor plan"),("C301","North–south section"),("C302","East–west section"),
            ("C401",f"{approach.title()} approach elevation")]
    if entry!=approach:
        result.append(("C402",f"{entry.title()} entrance elevation"))
    return result


def _rect(c, x,y,k, coords,fill):
    a,b,A,B=coords
    if A-a>0 and B-b>0:
        c.setStrokeColorRGB(*INK)
        c.setFillColorRGB(*fill)
        c.setLineWidth(.45)
        c.rect(x+a*k,y+b*k,(A-a)*k,(B-b)*k,stroke=1,fill=1)


def _section_material(c, section, x,y,k):
    grouped=defaultdict(list)
    for path in section["paths"]:
        grouped[(path["layer"],path["region"])].append(path["points_mm"])
    for (part,_),loops in grouped.items():
        frame=part.startswith("assembly_")
        glass=part.startswith("glazing_")
        roof=part.startswith("roof_")
        fill=SCREEN_FILL if part=="partition_p01" else ROOF_FILL if roof else GLASS if glass else FRAME_FILL if frame else SLAB if part.startswith("floor_") else CANOPY if part.startswith("canopy_") else WALL
        target=c.beginPath()
        for ring in loops:
            a,b=ring[0]
            target.moveTo(x+a*k,y+b*k)
            for a,b in ring[1:]:
                target.lineTo(x+a*k,y+b*k)
            target.close()
        if glass:
            c.saveState()
            c.setFillAlpha(.36)
        c.setStrokeColorRGB(*(ROOF_STROKE if roof else GLASS if glass else FRAME_STROKE if frame else INK))
        c.setFillColorRGB(*fill)
        c.setLineWidth(.45)
        c.drawPath(target,stroke=1,fill=1,fillMode=0)
        if glass:
            c.restoreState()


def _h_dim(c,x0,x1,y,label):
    c.saveState()
    c.setStrokeColorRGB(*INK); c.setFillColorRGB(*INK); c.setLineWidth(.5)
    c.line(x0,y,x1,y)
    for x in (x0,x1):
        c.line(x-2,y-3,x+2,y+3)
    c.setFont("Helvetica",8)
    c.drawCentredString((x0+x1)/2,y+5,label)
    c.restoreState()


def _v_dim(c,x,y0,y1,label):
    c.saveState()
    c.translate(x,(y0+y1)/2)
    c.rotate(90)
    _h_dim(c,-(y1-y0)/2,(y1-y0)/2,0,label)
    c.restoreState()


def _name(value):
    # Built-in Helvetica has no universal character map. Preserve names in
    # the model. Give the printed index a truthful fallback instead of boxes
    # or a transliteration that may misidentify the room.
    try:
        value.encode("cp1252")
    except UnicodeEncodeError:
        return "Name shown in project"
    return value




def _screen_note(c,g):
    if screen:=g.get("interior_screen"):
        room=next(row for row in g["rooms"] if row["id"]==screen["room"])
        note=f"P01 nonstructural screen | {_name(room['name'])}"
        if door:=screen.get("passage"):
            note+=f" | D01 unfilled passage {door['width_mm']:g} × {door['height_mm']:g} mm"
        c.setFillColorRGB(*INK)
        c.setFont("Helvetica",8)
        c.drawString(16*PT,254*PT,note)
    if link:=g.get("room_link"):
        lo,hi=link["station_mm"]
        c.setFillColorRGB(*INK)
        c.setFont("Helvetica",8)
        c.drawString(215*PT,254*PT,f"Unfilled room-to-room passage {hi-lo:g} × {link['height_mm']:g} mm")


def render(model,design,out,revision):
    if model.get("windows"):
        from courtyard_window_sheets import render as window_render
        return window_render(model,design,out,revision)
    g=validate_graph(model)
    cuts=section_stations(g)
    d=g["input"]["dimensions_mm"]
    L,D,S,H=(d[name] for name in ("length","depth","slab","wall_height"))
    x,y=VIEW_LEFT,VIEW_BOTTOM
    N=denominator(g)
    k=PT/N
    ffl=y+S*k
    roof=g.get("room_roof")
    if roof:
        x+=roof["overhang_mm"]*k
        y+=roof["overhang_mm"]*k
    material=solids(g)
    c=canvas.Canvas(out,pagesize=(WIDTH,HEIGHT),invariant=1)
    c.setTitle("Archi | Courtyard dimensioned drawing set")

    def title(sid, name, summary):
        c.setStrokeColorRGB(*INK); c.setFillColorRGB(*INK)
        c.setLineWidth(.6)
        c.rect(9*PT,9*PT,402*PT,279*PT)
        c.setFont("Helvetica-Bold",20); c.drawString(16*PT,274*PT,f"{sid}  {name}")
        c.setFont("Helvetica",9); c.drawString(16*PT,266*PT,summary)
        c.line(9*PT,258*PT,411*PT,258*PT)
        c.line(9*PT,33*PT,411*PT,33*PT)
        c.setFont("Helvetica-Bold",10)
        c.drawString(16*PT,26*PT,f"ARCHI  /  REV {revision}  /  A3  /  1:{N}")
        c.setFont("Helvetica",9)
        c.drawString(16*PT,19*PT,"Print at 100% | Dimensions in mm | Local finished floor 0; site levels not verified")
        c.drawString(16*PT,13*PT,"Concept only. No structural, accessibility, site or code verification.")
        bx=327*PT
        bar=50*PT
        c.line(bx,23*PT,bx+bar,23*PT)
        for edge in (bx,bx+bar):
            c.line(edge,21.6*PT,edge,24.4*PT)
        c.drawString(bx,17*PT,f"{50*N/1000:g} m at 1:{N}")

    plan_summary="Cut Z = 1000 mm above FFL | Dashed perimeter: canopy above | Shaded floor is below the cut"
    if roof:
        plan_summary="Cut Z = 1000 | Long dash: room roof above | Blue dash: canopy above/shared inner roof edge"
    title("C101","Ground-floor plan",plan_summary)
    _screen_note(c,g)
    for row in g["panels"]:
        if row["id"].startswith("floor_"):
            _rect(c,x,y,k,row["rect_mm"],SLAB)
    _section_material(c,cut_section(material,axis="z",coordinate_mm=1000,revision=revision),x,y,k)
    a,b,A,B=g["court"]["rect_mm"]
    w=d["walk"]
    c.saveState()
    c.setStrokeColorRGB(*CANOPY); c.setLineWidth(1)
    c.setDash(4,2)
    for q,r,Q,R in ((a,b,A,B),(a-w,b-w,A+w,B+w)):
        c.rect(x+q*k,y+r*k,(Q-q)*k,(R-r)*k,stroke=1,fill=0)
    c.setStrokeColorRGB(*INK); c.setLineWidth(.5); c.setDash(7,3)
    # Marks show each section's station; linework is neither cut material nor walls.
    c.line(x+cuts["x"]*k,y-2*PT,x+cuts["x"]*k,y+D*k+2*PT)
    c.line(x-2*PT,y+cuts["y"]*k,x+L*k+2*PT,y+cuts["y"]*k)
    c.restoreState()
    draw_plan_edge(c,g,x,y,k)
    c.setFillColorRGB(*INK); c.setFont("Helvetica-Bold",8)
    c.drawString(x+cuts["x"]*k+3,y+D*k+3*PT,"C301")
    c.drawString(x+L*k+3*PT,y+cuts["y"]*k+3,"C302")
    court="Open courtyard"
    if (A-a)*k>stringWidth(court,"Helvetica-Bold",8)+6:
        c.drawCentredString(x+(a+A)*k/2,y+(b+B)*k/2+6,court)
    else:
        c.drawCentredString(x+(a+A)*k/2,y+(b+B)*k/2+3,"CT")
    for i,room in enumerate(g["rooms"]):
        u,v,U,V=room["rect_mm"]
        mark="R"+room["id"].split("_")[1][0].upper()
        c.setFont("Helvetica-Bold",8)
        # Room markers sit away from the section centreline passing through
        # each room, including small valid rooms at 1:200.
        mx=(u+U)/2+(U-u)*.18 if i in (0,2) else (u+U)/2
        my=(v+V)/2+(V-v)*.18 if i in (1,3) else (v+V)/2
        c.drawCentredString(x+mx*k,y+my*k+1,mark)
        px=(16+98*i)*PT
        c.setFont("Helvetica",8); c.drawString(px,36*PT,f'{mark}  {_name(room["name"])}')
    _h_dim(c,x,x+L*k,(VIEW_BOTTOM if roof else y)-5*PT,f"{L:g} E-W "+("wall overall" if roof else "overall"))
    _v_dim(c,(VIEW_LEFT if roof else x)-8*PT,y,y+D*k,f"{D:g} N-S "+("wall overall" if roof else "overall"))
    c.setFillColorRGB(*INK); c.setFont("Helvetica",8)
    c.drawString(16*PT,249*PT,
                 f"CT open court {A-a:g} x {B-b:g}  |  walk {w:g} clear  |  {'5 original portals' if g.get('room_link') else '5 portals'} each {d['door_width']:g} clear")
    c.drawString(235*PT,249*PT,f"Entry: {g['input']['entry_side']} exterior wall")
    c.showPage()
    if roof:
        y=VIEW_BOTTOM

    for sid,name,axis,cut,extent,court_span,along in (
            ("C301","North–south section","x",cuts["x"],D,(b,B),"Y"),
            ("C302","East–west section","y",cuts["y"],L,(a,A),"X")):
        title(sid,name,f"Cut {axis.upper()} = {cut:g} mm from local southwest origin; +{along} runs right | Court open through floor, canopy and room roof" if roof else
              f"Cut {axis.upper()} = {cut:g} mm from local southwest origin; +{along} runs right | Court open through floor and canopy")
        _section_material(c,cut_section(material,axis=axis,coordinate_mm=cut,revision=revision),x,ffl,k)
        _h_dim(c,x,x+extent*k,y-6*PT,f"{extent:g} overall")
        _h_dim(c,x+court_span[0]*k,x+court_span[1]*k,247*PT,f"{court_span[1]-court_span[0]:g} open court")
        c.setFillColorRGB(*INK); c.setFont("Helvetica",9)
        c.drawString(16*PT,36*PT,
                     f"Slab underside -{S:g} | FFL 0 | Canopy underside +{d['canopy_underside']:g} | Canopy top +{d['canopy_underside']+d['canopy_depth']:g} | Wall top +{H:g}" + (f" | Roof top +{H+roof['inner_rise_mm']+roof['vertical_thickness_mm']:g}" if roof else ""))
        c.showPage()

    approach=design["approach_side"] or "south"
    entry=g["input"]["entry_side"]
    index=catalogue(g,design)
    for (sid,name),side in zip(index[3:],(approach,entry)):
        direction,key,reflect=DIRECTIONS[side]
        width=d[key]
        basis={"unknown":"default south; approach not specified","assumed":"assumed approach",
               "user_confirmed":"approach confirmed by user"}[design["approach_basis"]] if sid=="C401" else "actual entrance side"
        title(sid,name,f"Exterior view | {direction} | {basis}"+
              (" | Actual entry shown on C402" if side!=entry else " | One exterior entry opening") +
              (" | Room roof silhouette" if roof else ""))
        _rect(c,x,ffl,k,(0,-S,width,0),SLAB)
        if side==entry:
            p=g["portals"][-1]
            lo,hi=p["station_mm"]
            if reflect:
                lo,hi=width-hi,width-lo
            height=p["height_mm"]
            # One wall silhouette with an open-bottom notch avoids false
            # station/seam lines above the actual portal lintel.
            c.setStrokeColorRGB(*INK); c.setFillColorRGB(*WALL); c.setLineWidth(.45)
            outline=c.beginPath()
            outline.moveTo(x,ffl)
            for u,z in ((lo,0),(lo,height),(hi,height),(hi,0),(width,0),(width,H),(0,H)):
                outline.lineTo(x+u*k,ffl+z*k)
            outline.close()
            c.drawPath(outline,stroke=1,fill=1)
            c.setFillColorRGB(*INK); c.setFont("Helvetica",9)
            c.drawString(16*PT,36*PT,
                         f"Entry {hi-lo:g} wide x {height:g} high | Center {(lo+hi)/2:g} from view left | No glazing modeled")
        else:
            _rect(c,x,ffl,k,(0,0,width,H),WALL)
        draw_elevation(c,g,key,reflect,x,ffl,k)
        _h_dim(c,x,x+width*k,y-6*PT,f"{width:g} overall")
        _v_dim(c,x-8*PT,ffl,ffl+H*k,f"{H:g} wall height")
        c.showPage()
    c.save()
