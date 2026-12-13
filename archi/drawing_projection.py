"""Exact orthogonal drawing primitives for Archi's freestanding partitions."""
from partition import partition_footprint


def occupied_spans(start, stop, gaps=()):
    """Compute disjoint occupied intervals, merging projected opening gaps."""
    cursor=start
    for lo,hi in sorted(gaps):
        lo,hi=max(lo,start),min(hi,stop)
        if hi<=lo or hi<=cursor:
            continue
        if lo>cursor:
            yield cursor,lo
        cursor=max(cursor,hi)
    if cursor<stop:
        yield cursor,stop


def _threshold_gap(part):
    door=part.get("doorway")
    if door is None:
        return None
    half=door["width"]/2
    return door["center"]-half,door["center"]+half


def partition_plan_rectangles(part):
    """Closed model-space XY rectangle bounds, excluding the doorway projection."""
    x0,y0,x1,y1=partition_footprint(part)
    gap=_threshold_gap(part)
    spans=occupied_spans(part["start"],part["end"],(gap,) if gap else ())
    if part["axis"]=="x":
        return [(lo,y0,hi,y1) for lo,hi in spans]
    return [(x0,lo,x1,hi) for lo,hi in spans]


def partition_plan_marks(part):
    """Short editable mark labels with exact centerline anchors in XY."""
    gap=_threshold_gap(part)
    spans=occupied_spans(part["start"],part["end"],(gap,) if gap else ())
    lo,hi=max(spans,key=lambda s:s[1]-s[0])
    def xy(station):
        return (station,part["centerline"]) if part["axis"]=="x" else (part["centerline"],station)
    marks=[(part["id"],xy((lo+hi)/2))]
    if gap:
        marks.append((part["doorway"]["id"],xy(part["doorway"]["center"])))
    return marks


def partition_section_yz(part, cut_x):
    """Return the filled +X-facing Y/Z section, with exact opening notches.

    A plane tangent to the exterior of a partition has no hatched material.
    A cut coincident with a doorway jamb shows its solid face; the doorway
    gap applies only to cuts strictly between the two jamb coordinates.
    """
    x0,y0,x1,y1=partition_footprint(part)
    if not x0<cut_x<x1:
        return None
    gap=_threshold_gap(part)
    h=part["height"]
    door=part.get("doorway")
    door_mark=None
    if part["axis"]=="x":
        through=gap and gap[0]<cut_x<gap[1]
        bottom=door["height"] if through else 0
        outline=[(y0,bottom),(y1,bottom),(y1,h),(y0,h)]
        if through:
            door_mark=(door["id"],((y0+y1)/2,bottom/2))
    elif gap:
        lo,hi=gap
        clear=door["height"]
        outline=[(y0,0),(lo,0),(lo,clear),(hi,clear),(hi,0),(y1,0),(y1,h),(y0,h)]
        door_mark=(door["id"],((lo+hi)/2,clear/2))
    else:
        outline=[(y0,0),(y1,0),(y1,h),(y0,h)]
    return {
        "outline_yz":outline,
        "y_bounds":(y0,y1),
        "mark":(part["id"],((y0+y1)/2,h)),
        "door_mark":door_mark,
    }
