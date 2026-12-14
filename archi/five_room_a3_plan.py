"""One measured A3 landscape PDF at fixed 1:50; no general sheet generation."""
from io import BytesIO
from reportlab.pdfgen import canvas
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from intake import InputError
from section_view import cut_section

W,H=420,297
SCALE=50
Z=1000
ANCHOR=(52,28)
GEO=(.09,.13,.20)
DIV=(.13,.32,.45)
DIM=(.19,.36,.58)

def dimension(value):
    return f"{value:,.7f}".rstrip("0").rstrip(".")

def measured(cut):
    rows=cut["paths"]
    if not rows or any(r["role"]!="outer" or not r["closed"] for r in rows):
        raise InputError("This proof needs visible, closed, outer-only native cut regions.")
    cloud=[p for r in rows for p in r["points_mm"]]
    xy=tuple(f(p[k] for p in cloud) for f in (min,max) for k in (0,1))
    x,y,X,Y=xy
    if X-x<1 or Y-y<1 or ANCHOR[0]+(X-x)/SCALE>397 or ANCHOR[1]+(Y-y)/SCALE>275:
        raise InputError("This exact 1:50 A3 proof is only for geometry that fits without scaling.")
    doors=opening_spans(rows,"walk_wall_north",0)
    if any(ANCHOR[1]+(dy-y)/SCALE-7.2<22 for _,_,dy,_ in doors):
        raise InputError("A doorway cannot be dimensioned inside the fixed sheet margins.")
    return xy,doors

def opening_spans(rows,layer,axis):
    host=[]
    for r in rows:
        if r["layer"]!=layer: continue
        xy2=r["points_mm"][:-1]
        a,b,c,d=(f(v[k] for v in xy2) for f in (min,max) for k in (0,1))
        if len(xy2)!=4 or set(map(tuple,xy2))!={(a,b),(a,d),(c,b),(c,d)}:
            raise InputError("Do not infer a doorway from ambiguous host geometry.")
        host.append((a,c,b,d) if axis==0 else (b,d,a,c))
    host.sort()
    if len(host)!=3 or len({r[2:] for r in host})!=1:
        raise InputError("Need exactly three collinear native wall regions framing two openings.")
    doors=[(a[1],b[0],a[2],a[3]) for a,b in zip(host,host[1:])]
    if any(not a<b for a,b,_,_ in doors):
        raise InputError("Need two positive clear openings in the native cut.")
    # Validate labels as part of sheet fit. Fixture labels fit inside their
    # exact opening spans; tight or overlong labels fail, never overlap.
    for a,b,dy,unused in doors:
        if (b-a)/SCALE*mm<stringWidth(f"{dimension(b-a)} clear","Helvetica-Bold",8.5)+2*mm:
            raise InputError("A clear-door label cannot fit the measured opening at 1:50 on A3.")
    return doors

def render(cut,*,west_doors=None):
    count="Five" if west_doors is None else "Six"
    (x,y,X,Y),doors=measured(cut)
    blob=BytesIO()
    c=canvas.Canvas(blob,pagesize=(W*mm,H*mm),pageCompression=1,invariant=1)
    n=cut["source_revision"]
    c.setTitle(f"{count}-room measured plan - revision {n} - A3 1:50")
    c.setSubject("Derived from saved STEP, model Z +1000 mm, print at actual size")
    def world(p):
        a,b=p;return ANCHOR[0]+(a-x)/SCALE,ANCHOR[1]+(b-y)/SCALE
    left,bottom=world((x,y));right,top=world((X,Y))
    def line(a,b):c.line(a[0]*mm,a[1]*mm,b[0]*mm,b[1]*mm)
    c.setFont("Helvetica-Bold",17)
    c.setFillColorRGB(*GEO)
    c.drawString(15*mm,286*mm,f"{count}-room courtyard | measured plan")
    c.setFont("Helvetica-Bold",12)
    c.drawRightString(405*mm,286*mm,f"REVISION {n}   |   A3   |   1:50")
    c.setFont("Helvetica",8.5)
    c.drawRightString(405*mm,281*mm,"World cut Z +1,000 mm  |  Model X/Y  |  Dimensions in mm")
    c.drawString(15*mm,8*mm,"Concept geometry only. Not a construction or survey drawing. Print at actual size (100%).")
    for r in cut["paths"]:
        color=DIV if r["layer"] in ("room_divider_north_split","room_divider_west_split") else GEO
        c.setStrokeColorRGB(*color)
        c.setLineWidth((.35 if color==DIV else .22)*mm)
        p=c.beginPath()
        first,*rest=[world(pair) for pair in r["points_mm"][:-1]]
        p.moveTo(first[0]*mm,first[1]*mm)
        for a,b in rest:p.lineTo(a*mm,b*mm)
        p.close();c.drawPath(p,stroke=1,fill=0)
    c.setStrokeColorRGB(*DIM);c.setFillColorRGB(*DIM);c.setLineWidth(.15*mm)
    c.setFont("Helvetica-Bold",8.5)
    def tick(x,y):line((x-.8,y-.8),(x+.8,y+.8))
    def hdimension(a,b,datum,dim_y,label):
        line((a,dim_y),(b,dim_y))
        for v in (a,b):
            if dim_y<datum: line((v,dim_y-1.3),(v,datum-.7))
            else: line((v,datum+.7),(v,dim_y+1.3))
            tick(v,dim_y)
        c.drawCentredString((a+b)/2*mm,(dim_y+1.4)*mm,label)
    hdimension(left,right,bottom,17,f"{dimension(X-x)} overall")
    xx=41
    line((xx,bottom),(xx,top))
    for v in (bottom,top):
        line((xx-1.3,v),(left-.7,v));tick(xx,v)
    c.saveState()
    c.translate((xx-1.5)*mm,(bottom+top)/2*mm)
    c.rotate(90)
    c.drawCentredString(0,0,f"{dimension(Y-y)} overall")
    c.restoreState()
    for a,b,Y0,_ in doors:
        xa,dy=world((a,Y0)); xb,_=world((b,Y0))
        hdimension(xa,xb,dy,dy-7.2,f"{dimension(b-a)} clear")
    for a,b,_,X1 in west_doors or []:
        datum,ya=world((X1,a)); _,yb=world((X1,b))
        dx=datum+7.2
        line((dx,ya),(dx,yb))
        for v in (ya,yb):
            line((datum+.7,v),(dx+1.3,v));tick(dx,v)
        c.saveState()
        c.translate((dx-1.5)*mm,(ya+yb)/2*mm)
        c.rotate(90)
        c.drawCentredString(0,0,f"{dimension(b-a)} clear")
        c.restoreState()
    # 2 m true scale check mark, readable independently from the 1:50 claim.
    bar=(343,9);end=(383,9)
    line(bar,end)
    for v in (bar[0],end[0]):line((v,8),(v,10.2))
    c.setFont("Helvetica",7.5)
    c.drawCentredString((bar[0]+end[0])/2*mm,11*mm,"2 m scale check (40 mm on paper)")
    c.showPage();c.save()
    return blob.getvalue()

def fits_a3(shapes,rev):
    try:
        cut=cut_section(shapes,axis="z",coordinate_mm=Z,revision=rev)
        measured(cut)
    except (ValueError,RuntimeError):
        return False
    return True

def export_a3(shapes,rev,selected=None):
    try:
        cut=cut_section(shapes,axis="z",coordinate_mm=Z,revision=rev)
        pdf=render(cut)
        if selected is None: return pdf
        from five_room_a3_labels import annotate
        return annotate(pdf,cut,selected)[0]
    except (ValueError,RuntimeError) as exc:
        if isinstance(exc,InputError): raise
        raise InputError("This saved five-room plan cannot be printed as a validated 1:50 A3 sheet.") from exc
