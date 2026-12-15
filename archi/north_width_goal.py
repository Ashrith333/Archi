"""One exact North-room width request, converted only into a bounded divider move."""
from decimal import Decimal
from math import isfinite
import re

from north_divider_intent import ROOMS, normalized, UNITS, ALIASES
from north_split_adapter import DIVIDER

OP = "courtyard_north_divider_move"
PREFIX = re.compile(r"(?:(?:could|can|would) you )?(?:please )?make\b")
METRIC = tuple(a for a,v in ALIASES.items() if v in ("mm","cm","m"))
GOAL = re.compile(PREFIX.pattern + r" (?P<name>.+?) (?P<amount>[0-9]{1,5}(?:\.[0-9]{1,4})?) ?"
                  r"(?P<unit>"+"|".join(sorted(METRIC,key=len,reverse=True))+r") (?P<way>wider|wide)")


class WidthRefused(ValueError):
    """Recognized width request does not establish one safe exact change."""


def width(room):
    rect=room["rect_mm"]
    if (type(rect) is not list or len(rect)!=4 or
            any(type(v) not in (int,float) or not isfinite(v) or not -30000<=v<=30000 or v!=int(v) for v in rect)):
        raise WidthRefused("The saved clear room width could not be verified.")
    x,y,X,Y=map(int,rect)
    if X<=x or Y<=y or room.get("area_mm2")!=(X-x)*(Y-y):
        raise WidthRefused("The saved clear room width or area could not be verified.")
    return X-x


def resolve(text,model,revision):
    """None means other intent. Never infer units, a room, or an axis."""
    request=normalized(" ".join(text.strip().split()))
    if request.endswith((".","?")):
        request=request[:-1]
    if not PREFIX.match(request):
        return None
    m=GOAL.fullmatch(request)
    if not m:
        raise WidthRefused("Use one exact saved North room and a width in mm, cm, or m, like 'Make the Music Room 200 mm wider'.")
    name=m["name"]
    names={name,name.removeprefix("the ")}
    names={s[1:-1] if s.startswith('"') and s.endswith('"') else s for s in names}
    matching=[r for r in model["rooms"] if normalized(r["name"]) in names]
    if len(matching)!=1 or matching[0]["id"] not in ROOMS:
        raise WidthRefused("Name exactly one of the two rooms on the saved North divider. No room was guessed.")
    chosen=matching[0]
    both=[[r for r in model["rooms"] if r["id"]==mark] for mark in ROOMS]
    walls=[w for w in model["walls"] if w["id"]==DIVIDER]
    if any(len(rows)!=1 for rows in both) or len(walls)!=1:
        raise WidthRefused("The two saved rooms do not resolve to one exact North divider.")
    w,e=(rows[0]["rect_mm"] for rows in both)
    rect=walls[0]["rect_mm"]
    if not (w[2]==rect[0]<rect[2]==e[0] and w[1]==e[1]==rect[1]<rect[3]==w[3]==e[3]):
        raise WidthRefused("The two saved rooms must share the single verified divider.")
    prior=width(chosen)
    amount=Decimal(m["amount"])*UNITS[ALIASES[m["unit"]]]
    if amount!=amount.to_integral_value() or not 1<=amount<=30000:
        raise WidthRefused("Use a positive width that converts exactly to whole millimetres.")
    target=prior+int(amount) if m["way"]=="wider" else int(amount)
    change=target-prior
    if not change:
        raise WidthRefused("This room is already that clear width. Nothing was saved.")
    if not 1200<=target<=30000 or abs(change)>30000:
        raise WidthRefused("The requested clear width is outside the supported room dimensions.")
    delta=change if chosen["id"]==ROOMS[0] else -change
    return {"type":OP,"base_revision":revision,"delta_mm":delta}, {
        "room_id":chosen["id"],"room_name":chosen["name"],"from_mm":prior,"to_mm":target}


def verify(goal,review):
    """Bind the displayed goal to the same native room rectangles as the review."""
    try:
        prev,new=review["prior_rooms"],review["rooms"]
        delta=review["operation"]["delta_mm"]
        if ([r["id"] for r in prev]!=list(ROOMS) or [r["id"] for r in new]!=list(ROOMS) or
                any(a["name"]!=b["name"] or width(b)-width(a)!=d for a,b,d in zip(prev,new,(delta,-delta)))):
            raise WidthRefused("The native review does not match the measured room widths.")
        i=ROOMS.index(goal["room_id"])
        if (goal["room_name"]!=prev[i]["name"] or
                (goal["from_mm"],goal["to_mm"])!=(width(prev[i]),width(new[i]))):
            raise WidthRefused("The native review does not match the requested width.")
    except (KeyError,ValueError,TypeError,IndexError) as exc:
        if isinstance(exc, WidthRefused):
            raise
        raise WidthRefused("The native review does not match the measured room widths.") from None
