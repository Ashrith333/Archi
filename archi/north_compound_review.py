"""Two measured North steps on one immutable saved graph; no Save or credentials."""
from math import isfinite
import re

from courtyard_lineage import LineageError
from intake import InputError
from north_divider_intent import normalized
from north_divider_move import DIVIDER,DOORS,ROOMS,shift
import north_revision_compare as facts
import north_walk_door_move as door
import north_width_goal as width_goal

EXACT=re.compile(r"(?P<width>.+ wider) and cent(?:er|re) its doorway",re.DOTALL)
COMPOUND_HINT=re.compile(r"\band(?:\s+then)?\s+cent(?:er|re)\b")
LIMIT=30000
FORMAT="archi-five-room-compound-v1"
OP="courtyard_north_compound_width_center"
OP_FIELDS={"type","base_revision","room","target_width_mm"}


class CompoundRefused(ValueError):
    """No complete compound proposal can be independently verified."""


def phrase(text):
    value=normalized(" ".join(text.strip().split()))
    return value[:-1] if value.endswith((".","?")) else value


def recognizes(text):
    value=phrase(text)
    return bool(width_goal.PREFIX.match(value) and not width_goal.GOAL.fullmatch(value) and COMPOUND_HINT.search(value))


def exact(condition,message):
    if not condition:raise CompoundRefused(message)


def station(row,mark):
    raw=facts.doorway(row,mark)
    exact(all(type(v) in (int,float) and isfinite(v) and abs(v)<=LIMIT and v==int(v) for v in raw),
          "The saved doorway endpoints are not exact whole millimetres.")
    return [int(v) for v in raw]


def parse_operation(text,original,n):
    found=EXACT.fullmatch(phrase(text))
    exact(found is not None,
          "Use one exact width increase and 'center its doorway', with no extra clauses. No edits saved.")
    try:
        resolved=width_goal.resolve(found["width"],original,n)
        exact(resolved is not None,"Name one exact saved North room and use a whole-millimetre width increase.")
        _,goal=resolved
    except (ValueError,TypeError,KeyError,IndexError,StopIteration) as exc:
        raise CompoundRefused("Step 1 did not verify a safe divider shift: "+str(exc)) from None
    return {"type":OP,"base_revision":n,"room":goal["room_id"],"target_width_mm":goal["to_mm"]}


def model_review(text,original,n):
    """Return both measured stages without returning the canonical typed edit."""
    return replay(parse_operation(text,original,n),original,n)


def replay(typed,original,n):
    """A proposed or saved compound op derives both steps from one sealed graph."""
    try:
        exact(type(typed) is dict and set(typed)==OP_FIELDS and typed["type"]==OP
              and type(typed["base_revision"]) is int and typed["base_revision"]==n
              and type(typed["room"]) is str and typed["room"] in ROOMS
              and type(typed["target_width_mm"]) is int and 1200<=typed["target_width_mm"]<=LIMIT,
              "Choose one exact native North room width target for the current revision.")
        src=facts.rows(original,"rooms")[typed["room"]]
        old=width_goal.width(src); target=typed["target_width_mm"]
        exact(0<target-old<=LIMIT,"Use a positive clear-width increase within the current model limits.")
        change=target-old; delta=change if typed["room"]==ROOMS[0] else -change
        width_op={"type":width_goal.OP,"base_revision":n,"delta_mm":delta}
        goal={"room_id":src["id"],"room_name":src["name"],"from_mm":old,"to_mm":target}
        intermediate=shift(original,side="east" if delta>0 else "west",mm=abs(delta))
    except (ValueError,TypeError,KeyError,IndexError,StopIteration) as exc:
        raise CompoundRefused("Step 1 did not verify a safe divider shift: "+str(exc)) from None
    try:
        marks=goal["room_id"],ROOMS[1-ROOMS.index(goal["room_id"])]
        target,other=(DOORS[ROOMS.index(mark)] for mark in marks)
        old_portals=facts.rows(original,"portals")
        before=station(old_portals[target],marks[0])
        new_room=facts.rows(intermediate,"rooms")[marks[0]]
        width_goal.width(new_room)  # exact bound, dimensions and area
        x0,_,x1,_=map(int,new_room["rect_mm"])
        exact((x0+x1)%2==0 and sum(before)%2==0,
              "The room center or existing doorway center falls on a half millimetre. No rounding was used.")
        to_center=(x0+x1)//2
        old_center=sum(before)//2
        move=to_center-old_center
        exact(0<abs(move)<=LIMIT,"The doorway is already centered or is outside the supported shift.")
        final=door.move(intermediate,target,move)
        new_portals=facts.rows(final,"portals")
        after=station(new_portals[target],marks[0])
        exact(sum(after)==to_center*2 and sum(before)==old_center*2
              and [b-a for a,b in zip(before,after)]==[move,move],
              "The new aperture did not verify at the exact proposed room center.")
        exact(all(facts.equivalent(a,new_portals[k]) for k,a in old_portals.items() if k!=target)
              and old_portals.keys()==new_portals.keys()
              and facts.equivalent(old_portals[other],new_portals[other])
              and facts.equivalent(facts.exterior(original),facts.exterior(final))
              and facts.equivalent(original["court"],final["court"])
              and final["exterior_locked"] is True,
              "The two-step proposal did not preserve the exterior, courtyard and other doorway.")
        prev=facts.rows(original,"rooms");updated=facts.rows(final,"rooms")
        exact(facts.equivalent(intermediate["rooms"],final["rooms"]) and prev.keys()==updated.keys(),
              "The doorway step changed the verified room plan.")
        width_goal.verify(goal,{"prior_rooms":[prev[r] for r in ROOMS],"rooms":[updated[r] for r in ROOMS],
                                "operation":width_op})
        measured=[]
        for mark in ROOMS:
            a,b=prev[mark],updated[mark]
            measured.append({"id":mark,"name":a["name"],"from_mm":width_goal.width(a),"to_mm":width_goal.width(b),
                             "from_area_mm2":int(a["area_mm2"]),"to_area_mm2":int(b["area_mm2"])})
        return final,{
            "rooms":measured,"divider":{"id":DIVIDER,"delta_mm":delta},
            "door":{"id":target,"room_id":marks[0],"host":door.HOST,"before_station_mm":before,
                    "after_station_mm":after,"before_center_mm":old_center,"after_center_mm":to_center,
                    "delta_mm":move},
            "recorded":{"exterior_unchanged":True,"court_unchanged":True,"other_walk_door_unchanged":True}}
    except (ValueError,InputError,TypeError,KeyError,IndexError,StopIteration) as exc:
        raise CompoundRefused("Step 2 did not verify a safe centered doorway: "+str(exc)) from None


def check_native(reader,n,candidate,review):
    """Validate both native pieces from the same sealed source, with no staging."""
    from five_room_followon_store import geometry
    from section_view import cut_section
    try:
        _,prior=geometry(reader,n)
        divider=prior[DIVIDER].translate((review["divider"]["delta_mm"],0,0))
        host=door.native_host(candidate)
        exact(all(b.isValid() and len(b.Solids())==1 and b.Volume()>0 for b in (divider,host)),
              "The combined preview did not verify both affected native pieces.")
        solids={**prior,DIVIDER:divider,door.HOST:host}
        section=cut_section(solids,axis="z",coordinate_mm=1000,revision=n)
        section.pop("source_revision",None)
        section.update(scope="unsaved_candidate",base_revision=n)
        return {"graph":candidate,"section":section},solids
    except (LineageError,ValueError,InputError,KeyError,RuntimeError,TypeError) as exc:
        raise CompoundRefused("Both native pieces could not be verified. No edits saved.") from exc
