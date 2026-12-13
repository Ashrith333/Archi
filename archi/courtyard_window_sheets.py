"""Window-aware courtyard A3 entry point (window-free renderer is unchanged)."""
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from courtyard_ring import validate_graph, solids, section_stations
from courtyard_sheets import (PT, WIDTH, HEIGHT, VIEW_LEFT, VIEW_BOTTOM, WALL, SLAB, CANOPY,
                              INK, FRAME_FILL, FRAME_STROKE, GLASS, DIRECTIONS, denominator, _rect, _section_material, _h_dim, _v_dim, _name, _screen_note)
from intake import InputError
from section_view import cut_section
from courtyard_roof_views import ROOF_FILL, ROOF_STROKE, draw_plan_edge, draw_elevation

WINDOW_PROJECTION=(.65,.32,.19)
CUT_Z=1000
HOST_SHEETS={"C411":"north","C412":"east","C413":"south","C414":"west"}


def catalogue(model,design):
    approach=design["approach_side"] or "south"
    entry=model["input"]["entry_side"]
    result=[("C101","Ground-floor plan"),("C301","North–south section"),("C302","East–west section"),
            ("C401",f"{approach.title()} approach elevation")]
    if entry!=approach:
        result.append(("C402",f"{entry.title()} entrance elevation"))
    hosts={aperture["host"].removeprefix("outside_") for aperture in model["windows"]}
    if len(hosts)==1:
        host,=hosts
        if host not in (approach,entry):
            result.append(("C403",f"{host.title()} window elevation"))
    else:
        result.extend((sid,f"{side.title()} window elevation") for sid,side in HOST_SHEETS.items()
                      if side in hosts-{approach,entry})
    return result


def drawing_preflight(model, revision=1, *, shapes=None):
    g=validate_graph(model)
    cuts=section_stations(g)
    d=g["input"]["dimensions_mm"]
    shapes=solids(g) if shapes is None else shapes
    # Fixed planes only: the native guard refuses a face-coincident cut, not
    # an invented offset. Review and apply preflight before making a revision.
    results={axis:cut_section(shapes,axis=axis,coordinate_mm=at,revision=revision)
             for axis,at in (("z",CUT_Z),("x",cuts["x"]),("y",cuts["y"]))}
    if g.get("window_assemblies"):
        from courtyard_frame import silhouette
        results["frame_elevation"]=silhouette(g,shapes,revision)
    return results


def window_plan_interpretation(row):
    a,b=row["sill_mm"],row["sill_mm"]+row["height_mm"]
    if a<CUT_Z<b:
        return "cut"
    if CUT_Z<a:
        return "above-cut projection"
    if b<CUT_Z:
        return "below-cut projection"
    raise InputError("The plan cut coincides with a window face. Choose a different sill or opening height.")


def render(model,design,out,revision):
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
    from courtyard_glazing import pane_specs
    glazing=g.get("glazing",[])
    glazed_mark=glazing[0]["opening"] if glazing else None
    panes=pane_specs(g) if glazed_mark else {}
    sections=drawing_preflight(g,revision)
    frame_view=sections.get("frame_elevation")
    frame_layer=frame_view["paths"][0]["layer"] if frame_view is not None else None
    apertures=g["windows"]
    host=apertures[0]["host"].removeprefix("outside_")
    hosts={aperture["host"] for aperture in apertures}
    multiple_hosts=len(hosts)>1
    owner=g["window_assemblies"][0]["opening"] if g.get("window_assemblies") else None
    frame_host=next((w["host"].removeprefix("outside_") for w in apertures if w["id"]==owner),None)
    rect_by_id={row["id"]:row["rect_mm"] for row in g["walls"]}
    marks=[(open_,window_plan_interpretation(open_),
            open_["center_mm"]-open_["width_mm"]/2,open_["center_mm"]+open_["width_mm"]/2) for open_ in apertures]
    multiple=len(marks)>1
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
    if glazed_mark:
        count=sum(layer.startswith("glazing_") for layer in sections["z"]["layer_area_mm2"])
        plan_summary+=f" | {glazed_mark} glazing: {count} of 6 panes cut" if count else f" | {glazed_mark} glazing: no panes cut"
    title("C101","Ground-floor plan",plan_summary)
    _screen_note(c,g)
    for row in g["panels"]:
        if row["id"].startswith("floor_"):
            _rect(c,x,y,k,row["rect_mm"],SLAB)
    _section_material(c,sections["z"],x,y,k)
    for aperture,interpretation,a_w,b_w in marks:
        host_rect=rect_by_id[aperture["host"]]
        if aperture["axis"]=="x":
            plan_window=(a_w,host_rect[1],b_w,host_rect[3])
        else:
            plan_window=(host_rect[0],a_w,host_rect[2],b_w)
        if interpretation!="cut":
            p,q,P,Q=plan_window
            c.saveState()
            c.setStrokeColorRGB(*WINDOW_PROJECTION); c.setLineWidth(.8); c.setDash(2,1)
            c.rect(x+p*k,y+q*k,(P-p)*k,(Q-q)*k,stroke=1,fill=0)
            c.restoreState()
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
    for i,(aperture,interpretation,_,_) in enumerate(marks):
        label=f"{aperture['id']} on {aperture['host'].removeprefix('outside_')} wall: {interpretation}; {aperture['width_mm']:g} mm wide at station {aperture['center_mm']:g} mm."
        if multiple_hosts:
            c.drawString((16+195*(i%2))*PT,(243-5*(i//2))*PT,label)
        else:
            c.drawString((16+195*i)*PT,41*PT,label)
    if frame_layer:
        frame_plan="Timber-grid material shown where cut" if frame_layer in sections["z"]["layer_area_mm2"] else "Timber grid does not intersect this cut"
        c.drawString((16 if multiple_hosts else 250)*PT,(233 if multiple_hosts else 245 if multiple else 41)*PT,frame_plan)
    c.showPage()
    if roof:
        y=VIEW_BOTTOM

    for sid,name,axis,cut,extent,court_span,along in (
            ("C301","North–south section","x",cuts["x"],D,(b,B),"Y"),
            ("C302","East–west section","y",cuts["y"],L,(a,A),"X")):
        title(sid,name,f"Cut {axis.upper()} = {cut:g} mm from local southwest origin; +{along} runs right | Court open through floor, canopy and room roof" if roof else
              f"Cut {axis.upper()} = {cut:g} mm from local southwest origin; +{along} runs right | Court open through floor and canopy")
        _section_material(c,sections[axis],x,ffl,k)
        _h_dim(c,x,x+extent*k,y-6*PT,f"{extent:g} overall")
        _h_dim(c,x+court_span[0]*k,x+court_span[1]*k,247*PT,f"{court_span[1]-court_span[0]:g} open court")
        c.setFillColorRGB(*INK); c.setFont("Helvetica",9)
        c.drawString(16*PT,36*PT,
                     f"Slab underside -{S:g} | FFL 0 | Canopy underside +{d['canopy_underside']:g} | Canopy top +{d['canopy_underside']+d['canopy_depth']:g} | Wall top +{H:g}" + (f" | Roof top +{H+roof['inner_rise_mm']+roof['vertical_thickness_mm']:g}" if roof else ""))
        if frame_layer:
            frame_section="Timber-grid material shown where cut" if frame_layer in sections[axis]["layer_area_mm2"] else "Timber grid does not intersect this cut"
            c.drawString(270*PT,41*PT,frame_section)
        c.showPage()

    approach=design["approach_side"] or "south"
    entry=g["input"]["entry_side"]
    index=catalogue(g,design)
    for sid,name in index[3:]:
        side={"C401":approach,"C402":entry,"C403":host,**HOST_SHEETS}[sid]
        direction,key,reflect=DIRECTIONS[side]
        width=d[key]
        basis={"unknown":"default south; approach not specified","assumed":"assumed approach",
               "user_confirmed":"approach confirmed by user"}[design["approach_basis"]] if sid=="C401" else ("actual entrance side" if sid=="C402" else "actual window host")
        suffix=(" | Actual entry shown on C402" if side!=entry and entry!=approach else
                " | Entry shown on C401" if side!=entry else " | One exterior entry opening")
        if multiple and side==frame_host and frame_view is not None:
            suffix+=" | Timber grid and separate glazing sheets" if glazed_mark else " | Timber-grid frame: six open panes"
        title(sid,name,f"Exterior view | {direction} | {basis}"+suffix+(" | Room roof silhouette" if roof else ""))
        _rect(c,x,ffl,k,(0,-S,width,0),SLAB)
        outline=c.beginPath()
        outline.moveTo(x,ffl)
        coords=[]
        if side==entry:
            p=g["portals"][-1]
            lo,hi=p["station_mm"]
            if reflect:
                lo,hi=width-hi,width-lo
            height=p["height_mm"]
            coords.extend(((lo,0),(lo,height),(hi,height),(hi,0)))
        coords.extend(((width,0),(width,H),(0,H)))
        for u,z in coords:
            outline.lineTo(x+u*k,ffl+z*k)
        outline.close()
        viewed=[]
        if "outside_"+side in hosts:
            for aperture,_,lo,hi in marks:
                if aperture["host"]!="outside_"+side:
                    continue
                if reflect:
                    lo,hi=width-hi,width-lo
                sill=aperture["sill_mm"]
                wy=aperture["height_mm"]
                outline.rect(x+lo*k,ffl+sill*k,(hi-lo)*k,wy*k)
                viewed.append((aperture,lo,hi,sill,wy))
        c.setStrokeColorRGB(*INK); c.setFillColorRGB(*WALL); c.setLineWidth(.45)
        c.drawPath(outline,stroke=1,fill=1,fillMode=0)
        if side==frame_host and frame_view is not None:
            frame_path=c.beginPath()
            for ring in frame_view["paths"]:
                pts=[(x+(width-u if reflect else u)*k,ffl+z*k) for u,z in ring["points_mm"]]
                frame_path.moveTo(*pts[0])
                for p in pts[1:]:
                    frame_path.lineTo(*p)
                frame_path.close()
            c.setStrokeColorRGB(*FRAME_STROKE); c.setFillColorRGB(*FRAME_FILL)
            c.drawPath(frame_path,stroke=1,fill=1,fillMode=0)
        if side==frame_host and panes:
            c.saveState()
            c.setStrokeColorRGB(*GLASS); c.setFillColorRGB(*GLASS); c.setLineWidth(.45); c.setFillAlpha(.36)
            for (px,py,z),(dx,dy,dz) in panes.values():
                u,span=(px,dx) if side in ("north","south") else (py,dy)
                left=width-u-span if reflect else u
                c.rect(x+left*k,ffl+z*k,span*k,dz*k,stroke=1,fill=1)
            c.restoreState()
        draw_elevation(c,g,key,reflect,x,ffl,k)
        c.setFillColorRGB(*INK); c.setFont("Helvetica",8)
        if side==entry:
            p=g["portals"][-1]
            e,E=p["station_mm"]
            if reflect:
                e,E=width-E,width-e
            c.drawString(16*PT,41*PT,f"Entry {E-e:g} wide x {p['height_mm']:g} high | Center {(e+E)/2:g} from view left")
        if viewed:
            if side==frame_host and frame_view is not None and not multiple:
                c.drawString(235*PT,36*PT,"Timber-grid frame with six inset glazing sheets" if glazed_mark else "Timber-grid frame: six open panes")
            for i,(aperture,lo,hi,sill,wy) in enumerate(viewed):
                c.drawString((16+195*i)*PT,36*PT,
                             f"{aperture['id']} aperture {hi-lo:g} wide x {wy:g} high | Sill {sill:g} | Center {(lo+hi)/2:g} from view left | "
                             +("6 inset sheets" if aperture["id"]==glazed_mark else "No glazing"))
        _h_dim(c,x,x+width*k,y-6*PT,f"{width:g} overall")
        _v_dim(c,x-8*PT,ffl,ffl+H*k,f"{H:g} wall height")
        c.showPage()
    c.save()
