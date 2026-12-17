"""Independent hand-authored synthetic measuring sheet; no customer source."""
from decimal import Decimal as D
import hashlib, io, json, sys
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas

# Exact surveyed dimensions in this synthetic example. The PDF only prints mm.
X_IN=(0,111,348)
Y_IN=(0,149,312)
# Physical levels: G, First, Typical 1--3; named L1--L5 by evidence protocol.
ELEV_MM=("0","2845","5875","9080","12010")
THICK_MM=("172.5","197","205.5","212","187")
VOID_IN=(193,44,263,131)
SCALE={"C":D(".25"),"A":D(".50"),"B":D(".40")}
ORIG={"C":(30,340),"A":(245,375),"B":(105,57)}
ASSIGN={"C":("L3","L4","L5"),"A":("L1",),"B":("L2",)}

def strd(x):
    return format(D(x).normalize(),"f")

def readymade(level="L2", *, bad_dimensions=False, overdraw=False, footprint_defect=None):
    stream=io.BytesIO()
    canvas=Canvas(stream,pagesize=(520,620),invariant=1,pageCompression=0)
    p={"profile":"reviewed-vector-stack-v1","page":1,"page_box_pt":["0","0","520","620"],
       "grid_mm":{k:[strd(D(n)*D("25.4")) for n in axis] for k,axis in (("x",X_IN),("y",Y_IN))},
       "levels":[{"id":f"L{i+1}","template":"ABCCC"[i],"elevation_mm":z,"slab_thickness_mm":THICK_MM[i]} for i,z in enumerate(ELEV_MM)],
       "templates":{}}
    canvas.setStrokeColorRGB(0,0,0)
    canvas.setFillColorRGB(0,0,0)
    for name,(u,v) in ORIG.items():
        f=SCALE[name]; px=[D(u)+n*f for n in X_IN]; py=[D(v)+n*f for n in Y_IN]
        b=(px[0]-8,py[0]-8,px[-1]+8,py[-1]+53)
        x,y,x2,y2=map(float,b)
        canvas.rect(x,y,x2-x,y2-y,stroke=1,fill=0)
        for x_axis in px: canvas.line(float(x_axis),y,float(x_axis),y2)
        for y_axis in py: canvas.line(x,float(y_axis),x2,float(y_axis))
        # A separate closed outline is the slab boundary, not the crop or the grid.
        defect=footprint_defect if name=="B" else None
        if defect!="absent":
            slide=.125 if defect=="shift" else 0
            canvas.rect(float(px[0])+slide,float(py[0]),float(px[-1]-px[0]),float(py[-1]-py[0]),stroke=1,fill=0)
        canvas.setFont("Helvetica",6)
        if defect!="unlabeled":
            canvas.drawString(float(px[0])+5,float(py[0])+10,"SLAB FOOTPRINT")
        dims={k:[strd(D(axis[i+1]-axis[i])*D("25.4")) for i in range(2)] for k,axis in (("x",X_IN),("y",Y_IN))}
        p["templates"][name]={"crop_pt":list(map(strd,b)),"grid_pt":{"x":list(map(strd,px)),"y":list(map(strd,py))},"dimensions_mm":dims}
        canvas.setFont("Helvetica",6)
        canvas.drawString(x+9,y2-13,"PLAN "+name+" LEVELS "+",".join(ASSIGN[name]))
        for axis,offset in [("x",25),("y",37)]:
            printed=dims[axis]
            if bad_dimensions and name=="B" and axis=="y":
                printed=["3784.7",printed[1]]
            canvas.drawString(x+9,y2-offset,axis.upper()+" MM "+" ".join(printed))
    # Source is physically on the uniquely-bound First floor template B.
    u,v=ORIG["B"]; f=SCALE["B"]
    a,b,A,B=[D((u,v)[i%2])+n*f for i,n in enumerate(VOID_IN)]
    p["void"]={"level":level,"box_pt":list(map(strd,(a,b,A,B)))}
    canvas.rect(float(a),float(b),float(A-a),float(B-b),stroke=1,fill=0)
    canvas.setFont("Helvetica",5)
    canvas.drawString(float(a)+2,float(b)+10,"VOID "+level)
    if overdraw:canvas.line(2,2,8,7)
    canvas.showPage(); canvas.save()
    pdf=stream.getvalue()
    p["pdf_sha256"]=hashlib.sha256(pdf).hexdigest()
    return pdf,p

if __name__=="__main__":
    out=Path(sys.argv[1]);out.mkdir()
    for name,kwargs in [("holdout",{}),("wrong-printed-dimension",{"bad_dimensions":True}),
                        ("wrong-void-level",{"level":"L1"}),("unaccounted-mark",{"overdraw":True}),
                        ("missing-footprint",{"footprint_defect":"absent"}),
                        ("shifted-footprint",{"footprint_defect":"shift"}),
                        ("unlabeled-footprint",{"footprint_defect":"unlabeled"})]:
        pdf,review=readymade(**kwargs)
        (out/(name+".pdf")).write_bytes(pdf)
        (out/(name+".json")).write_text(json.dumps(review,indent=2)+"\n")
