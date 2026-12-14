"""Read-only exact centerline options for one native freestanding partition."""
import math
import re
from model import InputError, solids
from partition import partition_footprint, partition_layer_id
from interior_chat import typed, check_preview

KIND="interior_partition_options"
NUM=r"[0-9]{1,6}"
EXAMPLE=("Compare interior partition P67 along x, centerlines 2500 or 3400 mm, "
         "start 1800 mm, end 6100 mm, thickness 120 mm, height 2450 mm")
_SHAPE=re.compile(
    rf"compare\s+interior\s+partition\s+(P[0-9]{{1,4}})\s+along\s+([xy]),\s*"
    rf"cent(?:er|re)lines\s+({NUM}(?:\s+or\s+{NUM}){{1,2}})\s+mm,\s*start\s+({NUM})\s+mm,\s*"
    rf"end\s+({NUM})\s+mm,\s*(?:thickness|width)\s+({NUM})\s+mm,\s*height\s+({NUM})\s+mm\s*[.?]?",re.I
)


def request(text):
    if not isinstance(text,str) or len(text)>200 or not re.match(r"\s*compare\s+interior\s+partition\b",text,re.I):
        return None
    m=_SHAPE.fullmatch(text.strip())
    if not m:
        raise InputError("Give dimensions and two or three alternative centerlines in whole millimetres. Example: "+EXAMPLE+".")
    mark,axis,centers,a,b,t,h=m.groups()
    options=tuple(int(v) for v in re.split(r"\s+or\s+",centers,flags=re.I))
    if len(set(options))!=len(options) or not all(v>0 for v in options):
        raise InputError("Specify two or three distinct positive centerlines.")
    template=typed({"id":mark.upper(),"axis":axis.lower(),"centerline":options[0],
                    "start":int(a),"end":int(b),"thickness":int(t),"height":int(h)})
    return {k:v for k,v in template.items() if k!="centerline"},options


def proof(model,part):
    shape=solids(model)[partition_layer_id(part["id"])]
    if not shape.isValid() or len(shape.Solids())!=1:
        raise InputError("The CAD kernel could not verify the candidate partition solid.")
    b=shape.BoundingBox()
    rect=[b.xmin,b.ymin,b.xmax,b.ymax]
    expected=partition_footprint(part)
    expected3=(*expected,0,part["height"])
    if not all(math.isclose(a,e,abs_tol=1e-6,rel_tol=0)
               for a,e in zip((*rect,b.zmin,b.zmax),expected3)):
        raise InputError("The candidate solid does not match the supplied local measurements.")
    volume=round(shape.Volume(),6)
    check_preview({"status":"added","added_mm3":volume,"removed_mm3":0},part)
    return {"rect_mm":[round(v,6) for v in rect],"added_mm3":volume}
