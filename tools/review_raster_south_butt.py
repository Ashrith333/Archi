"""Explicitly reviewed horizontal partition with a single south butt branch."""
import argparse
import json
import sys
from base64 import b64encode
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "archi"))
from intake import InputError
from raster_bim import LIMIT, _read_png
import model

PROFILE = "archi-reviewed-raster-south-butt-v1"
INTENT = "horizontal-spanning-plus-south-butt"
DISCLAIMER = "Modeled contact only; the PNG cannot resolve concealed overlap. Not for construction."


def need(c,msg):
    if not c: raise InputError(msg)


def runs(vals):
    out=[]
    for i,b in enumerate(vals):
        if not b and (not out or out[-1][1]!=i):out.append([i,i+1])
        elif not b:out[-1][1]+=1
    return out


def build_graph(data,m,review):
    raw,px,w,h=_read_png(b64encode(data).decode(),None)
    need(raw[24:29]==b"\x01\x00\x00\x00\x00","Exact non-interlaced 1-bit PNG only.")
    need(w <= 256 and h <= 256,"T-junction review is bounded to 256 pixels per side.")
    black={(x,y) for y in range(h) for x in range(w) if px[y*w+x]==0}
    need(black,"No ink")
    x0=min(x for x,y in black);X=max(x for x,y in black)+1
    y0=min(y for x,y in black);Y=max(y for x,y in black)+1
    need(min(x0,y0,w-X,h-Y)>=2,"White margin required")
    t=next((y-y0 for y in range(y0,Y) if any((x,y) not in black for x in range(x0,X))),0)
    need(t>=2,"Exterior frame")
    a,b,A,B=x0+t,y0+t,X-t,Y-t
    need(a<A and b<B and all((x,y) in black for x in range(x0,X) for y in range(y0,Y)
        if not(a<=x<A and b<=y<B)),"Uniform closed shell")
    inside={(x,y) for x,y in black if a<=x<A and b<=y<B}
    evidence=[]
    for top in range(b+1,B-t-1):
        hrow=runs([px[top*w+x] for x in range(a,A)])
        if len(hrow)!=2 or hrow[0][0]!=0 or hrow[1][1]!=A-a or not all(
           runs([px[y*w+x] for x in range(a,A)])==hrow for y in range(top,top+t)):continue
        gl,gr=hrow[0][1]+a,hrow[1][0]+a
        horizontal={(x,y) for x in range(a,A) for y in range(top,top+t) if not gl<=x<gr}
        rest=inside-horizontal
        if not rest:continue
        s=min(x for x,y in rest);e=max(x for x,y in rest)+1
        if e-s!=t or s<=a or e>=A or not(e<gl or s>gr):continue
        if any(y<top+t for x,y in rest):continue
        rr=runs([0 if (s,y) in rest else 255 for y in range(top+t,B)])
        if len(rr)!=2 or rr[0][0]!=0 or rr[1][1]!=B-top-t:continue
        v0,v1=rr[0][1]+top+t,rr[1][0]+top+t
        if rest!={(x,y) for x in range(s,e) for y in range(top+t,B) if not v0<=y<v1}:continue
        evidence.append((top,s,e,gl,gr,v0,v1))
    need(len(evidence)==1,"Require exactly one piecewise pixel match for an explicit horizontal/south butt T.")
    top,s,e,gl,gr,v0,v1=evidence[0]
    gaps=[[gl,top,gr,top+t],[s,v0,e,v1]]
    need(review=={"topology":INTENT,"gaps":gaps},"Confirm exact topology intent and both gaps in order.")
    need(len(m)==5 and all(type(v)is int and 0<v<100001 for v in m),"Whole-mm input")
    L,D,H,S,DH=m
    need(L*(Y-y0)==D*(X-x0),"Independent dimensions disagree")
    scale=Fraction(L,X-x0)
    def mm(n):
        v=n*scale
        need(v.denominator in (1,2),"No rounding source dimensions")
        return float(v) if v.denominator==2 else int(v)
    th=mm(t)
    p=[dict(id="P01",topology="spanning",axis="x",start=th,end=L-th,centerline=mm(Y-Fraction(2*top+t,2)),thickness=th,height=H,
            doorway=dict(id="D01",center=mm(Fraction(gl+gr,2)-x0),width=mm(gr-gl),height=DH)),
       dict(id="P02",topology="branch",host="P01",axis="y",start=th,end=mm(Y-top-t),centerline=mm(Fraction(s+e,2)-x0),thickness=th,height=H,
            doorway=dict(id="D02",center=mm(Y-Fraction(v0+v1,2)),width=mm(v1-v0),height=DH))]
    g=dict(length=L,depth=D,thickness=th,height=H,slab=S,openings=[],partitions=p)
    model.validate(g);model.validate_sheet_window(g)
    return g

def make_receipt(source, dimensions, picks):
    graph = build_graph(source, dimensions, picks)
    payload = {
        "profile": PROFILE,
        "source_sha256": sha256(source).hexdigest(),
        "dimensions_mm": dimensions,
        "modeled_review": picks,
        "model": graph,
        "limitation": DISCLAIMER,
    }
    encoded = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return dict(payload, review_sha256=sha256(encoded.encode("ascii")).hexdigest())


def write_outputs(directory, receipt):
    from cadquery import importers
    from dxf_export import write_dxf_exchange
    from dxf_import import parse_dxf

    graph = receipt["model"]
    directory.mkdir()
    step, dxf, review = (directory / name for name in ("model.step", "model.dxf", "review.json"))
    try:
        model.export_step(model.solids(graph), step)
        solids = importers.importStep(str(step)).solids().vals()
        need(len(solids) == 7 and all(s.isValid() for s in solids), "STEP solid readback failed.")
        write_dxf_exchange(graph, dxf)
        restored, _, _ = parse_dxf(dxf.read_bytes())
        need(restored == graph, "Typed DXF model readback failed.")
        with review.open("x", encoding="ascii") as handle:
            handle.write(json.dumps(receipt, sort_keys=True) + "\n")
    except BaseException:
        for path in (review, dxf, step):
            path.unlink(missing_ok=True)
        directory.rmdir()
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("review", "export"))
    parser.add_argument("source", type=Path)
    parser.add_argument("--dimensions-mm", nargs=5, type=int, required=True,
                        metavar=("WIDTH", "DEPTH", "WALL_HEIGHT", "SLAB", "DOOR_HEIGHT"))
    parser.add_argument("--intent", choices=(INTENT,), required=True)
    for door in ("d01", "d02"):
        parser.add_argument("--" + door, nargs=4, type=int, required=True,
                            metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    parser.add_argument("--review-sha256")
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args(argv)
    if args.mode == "review":
        if args.output_dir is not None or args.review_sha256 is not None:
            parser.error("Review does not accept an output directory or receipt.")
    elif args.output_dir is None or args.review_sha256 is None:
        parser.error("Export needs a review digest and new output directory.")
    try:
        with args.source.open("rb") as handle:
            source = handle.read(LIMIT + 1)
        need(len(source) <= LIMIT, "PNG exceeds the byte limit.")
        picks = {"topology": args.intent, "gaps": [args.d01, args.d02]}
        receipt = make_receipt(source, args.dimensions_mm, picks)
        if args.mode == "export":
            need(args.review_sha256 == receipt["review_sha256"], "Review digest does not match the source and inputs.")
            write_outputs(args.output_dir, receipt)
        print(json.dumps(receipt, sort_keys=True))
        return 0
    except (InputError, OSError, RuntimeError, ValueError) as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
