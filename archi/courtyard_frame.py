"""Exact optional timber-grid frame for one approved courtyard aperture."""
import re

from courtyard_ring import CourtyardError, validate_graph
from window_assembly import PROFILE, PRESET, add_window_assembly_solids, layer_id, validated_window_assemblies

_STYLE=re.compile(
    r"(?:please\s+)?(?:apply\s+timber[ -]grid\s+to\s+(W[0-9]{1,4})"
    r"|give\s+(W[0-9]{1,4})\s+a\s+traditional\s+timber[ -]grid)\s*\.?",re.I)


def parse_style(instruction):
    if not isinstance(instruction,str) or len(instruction)>200:
        return None
    match=_STYLE.fullmatch(instruction.strip())
    return (match[1] or match[2]).upper() if match else None


def _legacy_profile_adapter(model):
    d=model["input"]["dimensions_mm"]
    record,=model["window_assemblies"]
    if not isinstance(record,dict):
        raise CourtyardError("Invalid courtyard frame ownership.")
    opening=next((row for row in model["windows"] if row["id"]==record.get("opening")),None)
    if opening is None:
        raise CourtyardError("The timber grid must stay attached to its reviewed W mark.")
    return {"length":d["length"],"depth":d["depth"],"thickness":d["wall"],
            "openings":[{"id":opening["id"],"wall":opening["host"].removeprefix("outside_"),
                         "center":opening["center_mm"],"width":opening["width_mm"],
                         "height":opening["height_mm"],"base":opening["sill_mm"]}],
            "window_assemblies":model["window_assemblies"]}


def validated_frames(model):
    if "window_assemblies" not in model:
        return []
    frames=model["window_assemblies"]
    if not model.get("windows") or not isinstance(frames,list) or len(frames)!=1:
        raise CourtyardError("The courtyard allows one frame on an existing aperture.")
    return validated_window_assemblies(_legacy_profile_adapter(model))


def add_frame_solids(model,shapes):
    if not model.get("window_assemblies"):
        return shapes
    return add_window_assembly_solids(_legacy_profile_adapter(model),shapes)


def apply_frame(model,mark):
    base=validate_graph(model)
    if base.get("window_assemblies"):
        raise CourtyardError("This courtyard already has its supported timber-grid frame.")
    opening=next((row for row in base.get("windows",[]) if row["id"]==mark),None)
    if opening is None:
        raise CourtyardError("Timber grid requires an existing courtyard window aperture.")
    draft=validate_graph({**base,"window_assemblies":[{"opening":mark,**PRESET}]})
    return draft,{"type":"courtyard_window_frame_apply","opening":mark,"host":opening["host"],
                  "profile":PROFILE,"layer":layer_id(mark)}


def silhouette(model,shapes,revision):
    from section_view import cut_section

    (profile,host,_,measure),=validated_frames(model)
    layer=layer_id(profile["opening"])
    cut=cut_section({layer:shapes[layer]},axis=measure["plane_axis"],
                    coordinate_mm=measure["plane_coordinate_mm"],revision=revision)
    if sum(p["role"]=="outer" for p in cut["paths"])!=1 or sum(p["role"]=="hole" for p in cut["paths"])!=6:
        raise CourtyardError("Could not verify all six clear pane voids.")
    return cut
