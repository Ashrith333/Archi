"""Local-only Studio CAD service. Run python app.py --help."""
if __name__ == "__main__":
    from store_lease import preflight_existing_store
    preflight_existing_store()

import v4_chain
import project_names
import v4_host_shift
from intent import parse_v4_shift
from project_library import verify_v4_shift, pair_head, verify_pair, door_head
import v4_door_pair
import argparse, copy, hashlib, hmac, io, json, math, re, secrets, shutil, tempfile, threading, uuid
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from model import (InputError, export_all, export_formats, export_rhino,
                   export_step, glb, is_courtyard, layer_catalog, mesh_data, parse, sheets, solids, validate, validate_sheet_window)
from courtyard_ring import METHOD as COURTYARD_METHOD, SIDES as COURTYARD_SIDES, parse_brief as parse_courtyard_brief, relocate_entry, section_stations, court_position
from courtyard_window import (apply_window as add_courtyard_window, parse_instruction as parse_courtyard_window,
                              apply_width as change_courtyard_width, parse_width, preview_width, WINDOW_CAP, WINDOW_HOST_CAP)
from courtyard_frame import apply_frame as fit_courtyard_frame, parse_style as parse_courtyard_style, validated_frames
from courtyard_glazing import apply_glazing, parse_glazing, layer_groups as glazing_layer_groups
from courtyard_roof import apply_roof, roof_specs, layer_groups as roof_layer_groups
from courtyard_group_shift import is_group_request, prepare_group as prepare_courtyard_group, preview_group as preview_courtyard_group
from short_courtyard_brief import (METHOD as SHORT_COURTYARD_METHOD, EntranceClarification, apply_review_overrides,
                                   initial_review_record, is_short_request, normalized_overrides)
import door_aperture
import interior_chat
import interior_options
import rect_window_aperture
from intent import incomplete_chat_move, is_assumptions_question, is_drawing_set_request, is_exterior_lock_instruction, is_unspecified_courtyard_entry, is_courtyard_roof_request, operation_summary, parse_chat_group_move, parse_chat_move, parse_courtyard_entry, parse_move, parse_window_style, wall_windows
from partition import partition_layer_id, partition_profile, valid_partition_mark, valid_partition_door_mark
from drawing_set import gallery, render_sheet_png, sheet_index
from design_context import assumption_summary, context_for, open_checks, edited_context
from window_assembly import PROFILE as FRAME_PROFILE, PRESET as FRAME_PRESET, layer_id as frame_layer_id, validated_window_assemblies
import courtyard_interior as interior
import courtyard_underlay as underlay
import courtyard_authoring as authoring
import courtyard_atomic as atomic
import courtyard_resize as court_resize
import courtyard_room_link as room_link
import courtyard_snapshot as snapshot
import layer_locks
import north_split_store
import five_room_followon_store
import five_room_divider_save
import north_walk_door_save
import north_edit_chat
import west_split_save
import west_divider_publish
from five_room_derived_plan import export_plan as derived_five_room_plan, select_saved_parts
from five_room_a3_plan import export_a3 as derived_five_room_a3
import north_split_save
import opening_evidence
import revision_compare_chat
import pdf_width_review as vector_width
from rules import changed_exterior_rules, policy_for, require_exterior_editable, require_restore_allowed
from dxf_import import parse_dxf
import dxf_inspection
import dxf_shell_review as dxf_shell
import raster_bim
import raster_bim_pair
import dxf_interior_selection as dxf_interior
from dxf_export import write_dxf_plan, write_dxf_exchange
from section_dxf import write_a302
from ifc_import import ifc_intake_available, read_ifc
from project_library import IFC_PARTITION_MAP_KEYS, list_projects, project_chat, project_history, read_project_revision, read_project_asset
from brief_intake import review_request as check_brief_details
from store_lease import writable_store
import composite_authority as six_authority
import composite_access as six_access
import balanced_suggestion_http

try:
    import ifc_export
except ModuleNotFoundError as exc:
    if exc.name != "ifc_export":
        raise
    ifc_export = None

LIMIT=12*1024*1024
APP=Path(__file__).resolve().parent
LOCK=threading.RLock()
# Stable striped per-project serialization includes ordinary legacy routes and
# any new composite publication. No external process shares the writable store.
PROJECT_REQUEST_LOCKS=tuple(threading.RLock() for _ in range(64))
NORTH_SIX_ENABLED=False
SIX_SAVE_ENABLED=False
SIX_DXF_ENABLED=False
SIX_A3_ENABLED=False
SIX_IFC_ENABLED=False
OPENINGS_CSV_ENABLED=False
LOCKED_LAYOUT_ENABLED=False
CORRIDOR_PREVIEW_ENABLED=False
NORTH_COMPOSER_ENABLED=False
SIX_SUGGESTION_ENABLED=False
SIX_SAVE_APPROVALS=six_authority.Leases()
SIX_REVIEWS={"six-room-save":SIX_SAVE_APPROVALS,
             "six-room-opt-in":six_authority.Leases(six_authority.OPT),
             "six-room-north":six_authority.Leases(six_authority.MOVED)}
# An uncommitted proposal lasts for this service process only. Committed
# context is independent of this secret and survives an app restart.
CHAT_SIGNING_KEY=secrets.token_bytes(32)
COURTYARD_REVIEW_KEY=secrets.token_bytes(32)
NORTH_SPLIT_KEY=secrets.token_bytes(32)
WEST_SPLIT_KEY=secrets.token_bytes(32)
WEST_DIVIDER_KEY=secrets.token_bytes(32)
FIVE_ROOM_DIVIDER_KEY=secrets.token_bytes(32)
FIVE_ROOM_DOOR_KEY=secrets.token_bytes(32)
FIVE_ROOM_COMPOUND_KEY=secrets.token_bytes(32)
FIVE_ROOM_DIVIDER_SLOTS=five_room_divider_save.PendingSlots()
COURTYARD_PLANNER="Deterministic courtyard concept brief"
COURTYARD_WARNINGS=(
    "Single-storey concept: four named rooms, open-to-sky courtyard and a covered walkway. No ground surface is modeled inside the courtyard.",
    "Canopy and walls show concept geometry only; supports, site levels, drainage, accessibility and compliance are not verified.",
    "STEP, GLB, dimensioned drawings and reviewed entrance moves are supported; other structural edits are not supported.",
)
BRIEF_METHOD="deterministic-written-brief-v1"
BRIEF_PLANNER="Deterministic written brief"
BRIEF_WARNINGS=(
    "Geometry uses millimetres, the exterior southwest corner as origin, and finished floor at Z=0.",
    "This model contains only the specified single-storey perimeter walls, slab and hosted opening voids.",
)
EXPORTS={"step":("model.step","application/step"),"pdf":("sheets.pdf","application/pdf"),"drawing-set":("archi-drawing-set.pdf","application/pdf"),"drawing-set-orthogonal":("archi-drawing-set-orthogonal.pdf","application/pdf"),"glb":("model.glb","model/gltf-binary"),"mesh":("mesh.json","application/json"),"3dm":("model.3dm","application/octet-stream"),"dxf":("archi-plan.dxf","application/dxf"),"dxf-model":("archi-envelope-v1.dxf","application/dxf"),"dxf-section":("archi-a302.dxf","application/dxf"),"ifc":("model.ifc","application/octet-stream")}

def ifc_supported():
    return ifc_export is not None and ifc_export.ifc_available()

def six_ifc_ready():
    if not SIX_IFC_ENABLED or not ifc_supported():
        return False
    try:
        from ifcopenshell import geom, ifcopenshell_wrapper, validate
        return hasattr(geom,"create_shape") and hasattr(ifcopenshell_wrapper,"SERIALIZED") and hasattr(validate,"validate")
    except (ImportError,OSError):
        return False

def import_formats():
    return ["pdf", "dxf", "archi-snapshot", "courtyard-dxf"] + (["ifc"] if ifc_intake_available() else [])

def roof_export_ready(kind):
    if kind=="ifc":
        return ifc_supported() and getattr(ifc_export,"ROOM_ROOF_SUPPORTED",False)
    if kind=="3dm":
        import courtyard_rhino
        return getattr(courtyard_rhino,"ROOM_ROOF_SUPPORTED",False)
    if kind=="drawing-set":
        import courtyard_sheets
        return getattr(courtyard_sheets,"ROOM_ROOF_SUPPORTED",False)
    if kind=="dxf":
        import courtyard_dxf
        return getattr(courtyard_dxf,"ROOM_ROOF_SUPPORTED",False)
    return True


def interior_export_ready(kind):
    if kind=="ifc":
        return ifc_supported() and getattr(ifc_export,"INTERIOR_SCREEN_SUPPORTED",False)
    if kind=="3dm":
        import courtyard_rhino
        return getattr(courtyard_rhino,"INTERIOR_SCREEN_SUPPORTED",False)
    if kind=="drawing-set":
        import courtyard_sheets
        return getattr(courtyard_sheets,"INTERIOR_SCREEN_SUPPORTED",False)
    if kind=="dxf":
        import courtyard_dxf
        return getattr(courtyard_dxf,"INTERIOR_SCREEN_SUPPORTED",False)
    return True


def room_link_export_ready(kind):
    if kind=="ifc":
        return ifc_supported() and getattr(ifc_export,"ROOM_LINK_SUPPORTED",False)
    if kind=="3dm":
        import courtyard_rhino
        return getattr(courtyard_rhino,"ROOM_LINK_SUPPORTED",False)
    if kind=="drawing-set":
        import courtyard_sheets
        return getattr(courtyard_sheets,"ROOM_LINK_SUPPORTED",False)
    if kind=="dxf":
        import courtyard_dxf
        return getattr(courtyard_dxf,"ROOM_LINK_SUPPORTED",False)
    return True


def offset_export_ready(kind):
    if kind=="ifc":
        return ifc_supported() and getattr(ifc_export,"OFFSET_COURT_SUPPORTED",False)
    if kind=="3dm":
        import courtyard_rhino
        return getattr(courtyard_rhino,"OFFSET_COURT_SUPPORTED",False)
    if kind=="drawing-set":
        import courtyard_sheets
        return getattr(courtyard_sheets,"OFFSET_COURT_SUPPORTED",False)
    if kind=="dxf":
        import courtyard_dxf
        return getattr(courtyard_dxf,"OFFSET_COURT_SUPPORTED",False)
    return True


def preflight_courtyard_drawings(model,revision,*,shapes=None):
    from courtyard_window_sheets import drawing_preflight
    if court_position(model) is None:
        return drawing_preflight(model,revision,shapes=shapes)
    from section_view import cut_section
    from courtyard_frame import silhouette
    native=solids(model) if shapes is None else shapes
    for axis,coordinate in {**section_stations(model),"z":1000}.items():
        cut_section(native,axis=axis,coordinate_mm=coordinate,revision=revision)
    if model.get("window_assemblies"):
        silhouette(model,native,revision)


def courtyard_layer_groups(model):
    return [*glazing_layer_groups(model),*roof_layer_groups(model)]


def capabilities(revision):
    model=revision["model"]
    formats=export_formats(model)
    if OPENINGS_CSV_ENABLED and not is_courtyard(model):
        from opening_csv import schedule
        # commit() returns the just-written document without current_revision.
        item={"current_revision":revision["revision"],**revision}
        try:
            schedule(item,project=item.get("id"),revision=item["revision"])
        except ValueError:
            pass
        else:
            formats.append("openings-csv")
    if is_courtyard(model):
        formats.extend(("drawing-set","dxf"))
        if ifc_supported():
            formats.append("ifc")
    else:
        if not model.get("window_assemblies"):
            formats.extend(("dxf","dxf-model","drawing-set"))
            if ifc_supported():
                formats.append("ifc")
        else:
            formats.append("drawing-set")
    if is_courtyard(model) and model.get("room_roof"):
        formats=[kind for kind in formats if roof_export_ready(kind)]
    if is_courtyard(model) and model.get("interior_screen"):
        formats=[kind for kind in formats if interior_export_ready(kind)]
    if is_courtyard(model) and model.get("room_link"):
        formats=[kind for kind in formats if room_link_export_ready(kind)]
    offcenter=is_courtyard(model) and court_position(model) is not None
    if offcenter:
        formats=[kind for kind in formats if offset_export_ready(kind)]
    if is_courtyard(model):
        formats.append("archi-snapshot")
    latest=revision.get("current_revision",revision["revision"])
    response={**revision,"latest_revision":latest,"layers":layer_catalog(model),"policy":policy_for(revision),
              "import_formats":import_formats(),"export_formats":formats}
    if is_courtyard(model):
        response.update(project_features={"drawings":"drawing-set" in formats,"courtyard_interior_screen":True,"courtyard_room_link":True,"courtyard_room_link_clarification":True,"courtyard_court_resize":revision["source"]["kind"]==authoring.SOURCE and not model.get("room_roof") and not model.get("room_link") and not offcenter,"courtyard_underlay":True,"courtyard_snapshot":True,"structural_edit":False,"restore":True,"courtyard_restore":True,
                                           "courtyard_entry_edit":True,"courtyard_entry_window_batch":True,"courtyard_entry_clarification":True,"courtyard_window_add":True,"courtyard_window_width":True,"courtyard_window_capacity":WINDOW_CAP,"courtyard_window_per_host_capacity":WINDOW_HOST_CAP,"courtyard_window_group_move":True,"courtyard_frame_apply":True,"courtyard_window_glaze":True,"courtyard_room_roof_apply":not offcenter,"exterior_rules":True},
                        warnings=list(COURTYARD_WARNINGS),planner=COURTYARD_PLANNER)
    if is_courtyard(model):
        if offcenter:
            response["court_position"]=court_position(model)
        response["policy"].setdefault("layer_locks",[])
        response["project_features"]["courtyard_court_alternatives"]=response["project_features"]["courtyard_court_resize"]
        response["project_features"]["layer_locks"]=True
        response["layer_lock_targets"],response["layers"]=layer_locks.describe(
            model,response["policy"]["layer_locks"],response["layers"])
        from north_split_review import eligible
        split=eligible(revision)
        if split:
            response["project_features"]["north_split_review"]={"fingerprint":split[1]}
        from west_split_review import capability as west_review_capability
        west=west_review_capability(revision)
        if west:
            response["project_features"]["west_split_review"]=west
        if split and west and model["input"].get("entry_side")=="south" and not revision.get("lineage_read_only"):
            if SIX_SAVE_ENABLED:response["project_features"]["six_room_save"]=True
            if NORTH_SIX_ENABLED and SIX_SAVE_ENABLED:response["project_features"]["six_room_opt_in"]=True
            if SIX_SUGGESTION_ENABLED:response["project_features"]["six_room_suggestion"]=True
        from oriented_wing_review import capability as wing_review_capability
        wing_review=wing_review_capability(revision)
        if wing_review:
            response["project_features"]["oriented_wing_review"]=wing_review
    design=context_for(revision)
    response.update(design_context=design,open_checks=open_checks(design))
    if CORRIDOR_PREVIEW_ENABLED:
        from locked_corridor_preview import capability as corridor_capability
        corridor_cap=corridor_capability(response)
        if corridor_cap:
            response.setdefault("project_features",{})["locked_corridor_preview"]=corridor_cap
    if LOCKED_LAYOUT_ENABLED:
        from locked_layout_preview import capability as locked_layout_capability
        layout_cap=locked_layout_capability(response)
        if layout_cap:
            response.setdefault("project_features",{})["locked_layout_preview"]=layout_cap
    if door_aperture.supported(revision):
        response.setdefault("project_features",{}).update(door_aperture_add=True,window_aperture_add=True,interior_partition_chat=True)
    if is_courtyard(model):
        groups=courtyard_layer_groups(model)
        if groups:
            response["layer_groups"]=groups
        response["warnings"]+=entry_approach_warning(model,design)
        if model.get("room_roof"):
            response["warnings"].append("Four concept roof wings cover rooms; the courtyard and covered walk stay unchanged. No structural, drainage, or surveyed-site assumptions are verified.")
        if model.get("room_link"):
            response["warnings"].append("An open passage connects two adjacent rooms. No door leaf, structure or code compliance is implied.")
        if "authoring_provenance" in revision:
            warnings=authoring.import_warnings(model)
            response["warnings"].extend(warnings if response["policy"]["exterior_locked"] else warnings[1:])
        if "underlay" in revision:
            response["warnings"].extend(underlay.WARNINGS)
        if "snapshot_provenance" in revision:
            response["warnings"].extend(snapshot.WARNINGS)
        if model.get("interior_screen"):
            response["warnings"].append("P01 is one concept screen within the original room. The clear-boundary margin and reserved approach strip are geometry checks only; no structural, egress, accessibility or door-hardware design is inferred.")
        if "ifc" in formats:
            response["warnings"].append("Courtyard IFC4 is export only. This courtyard profile cannot be re-imported into Archi.")
    if "dxf_shell_review" in revision["source"]:
        response["planner"]=dxf_shell.PLANNER
        response["warnings"]=list(dict.fromkeys([*revision.get("warnings",[]),*dxf_shell.WARNINGS]))
    if model.get("partitions"):
        response["warnings"]=[w for w in revision.get("warnings",[]) if w!=BRIEF_WARNINGS[1]]
        response["warnings"].append("Partitions are nonstructural concept geometry. IFC re-import accepts an eligible shell with up to two separate marked freestanding partitions, each with one supported doorway.")
    if model.get("window_assemblies"):
        if is_courtyard(model):
            if model.get("glazing"):
                response["warnings"].append("Six 6 mm inset glazing sheets; conceptual geometry only, with no seals or performance rating.")
            else:
                response["warnings"].append("Timber grid models one inset frame with six open panes and no glazing.")
        else:
            response["warnings"]=[*response.get("warnings",[]),"Timber grid is frame only, with no glazing. This revision supports STEP, GLB and the dimensioned drawing set; legacy PDF and BIM outputs are unavailable."]
    for aperture_module in (door_aperture,rect_window_aperture):
        if revision["operation"]["type"]==aperture_module.TYPE:
            response["warnings"]=[*response.get("warnings",[]),aperture_module.CAVEAT]
    if revision["operation"]["type"]=="partition_add" and revision["operation"].get("origin")=="chat":
        response["warnings"]=[*response.get("warnings",[]),interior_chat.CAVEAT]
    return response

def require_frame_output(model, kind):
    if is_courtyard(model):
        if court_position(model) is not None and not offset_export_ready(kind):
            raise InputError("This output does not yet represent measured off-center courts. Use a listed format.")
        if model.get("room_link") and not room_link_export_ready(kind):
            raise InputError("This output does not yet represent the internal room passage. Use a listed format.")
        if model.get("interior_screen") and not interior_export_ready(kind):
            raise InputError("This output does not yet represent the interior screen. Use a listed format.")
        if model.get("room_roof") and not roof_export_ready(kind):
            raise InputError("This export does not yet represent the concept room roof. Use a listed format.")
        if kind not in ("step","glb","mesh","drawing-set","3dm","ifc","dxf"):
            raise InputError("This export is unsupported for courtyard concepts. Use a listed export format.")
    elif model.get("window_assemblies") and kind not in ("step","glb","mesh","drawing-set"):
        raise InputError("This output does not yet represent timber-grid frames. Use STEP, GLB or the dimensioned drawing set for this revision.")

def require_structural_edits(model):
    if is_courtyard(model):
        raise InputError("Use the dedicated courtyard editing and reviewed history controls.")


def courtyard_review_signature(pid, digest, model, evidence=None):
    payload=[pid,digest,model]
    if evidence is not None:
        payload.append(evidence)
    message=json.dumps(payload,sort_keys=True,ensure_ascii=True,allow_nan=False,
                       separators=(",",":")).encode("ascii")
    return hmac.new(COURTYARD_REVIEW_KEY,message,hashlib.sha256).hexdigest()


def drawing_set_bytes(item, *, orthogonal=False):
    require_frame_output(item["model"],"drawing-set")
    with LOCK, io.BytesIO() as buffer:
        if is_courtyard(item["model"]):
            if orthogonal:
                raise InputError("Courtyard drawing sets already include two sections.")
            from courtyard_sheets import render
            render(item["model"],context_for(item),buffer,item["revision"])
        else:
            sheets(item["model"],buffer,item["revision"],design_context=context_for(item),
                   drawing_set=True,orthogonal=orthogonal)
        return buffer.getvalue()


def export_query(raw, current_revision, kind):
    try:
        query = parse_qs(raw, keep_blank_values=True, max_num_fields=8)
    except ValueError:
        raise InputError("Invalid export options.") from None
    if set(query) - {"revision","layers"}:
        raise InputError("Unknown export option. Use revision or layers.")
    wanted = query.get("revision",[str(current_revision)])
    if len(wanted) != 1 or not re.fullmatch(r"[1-9][0-9]{0,10}",wanted[0]):
        raise InputError("Invalid revision.")
    if "layers" not in query:
        return int(wanted[0]), None, "revision" in query
    if kind not in ("step","glb","3dm"):
        raise InputError("Layer scope is supported for STEP, GLB, and 3DM only.")
    raw_layers = query["layers"]
    if len(raw_layers) != 1:
        raise InputError("Use one comma-separated layers option.")
    keys = raw_layers[0].split(",")
    if len(keys)>31 or not all(re.fullmatch(r"[a-z][a-z0-9_]{0,31}",k) for k in keys) or len(set(keys)) != len(keys):
        raise InputError("Choose one or more distinct valid layer IDs.")
    return int(wanted[0]), tuple(keys), "revision" in query

SECTION_DECIMAL = re.compile(r"[+-]?(?:[0-9]{1,7}(?:\.[0-9]{1,9})?|\.[0-9]{1,9})")

def open_revision_query(raw):
    if not raw:
        return None
    try:
        query = parse_qs(raw, keep_blank_values=True, strict_parsing=True,
                         errors="strict", max_num_fields=1)
    except ValueError:
        raise InputError("Use at most one revision option.") from None
    if set(query)!={"revision"} or len(query["revision"])!=1:
        raise InputError("Use at most one revision option.")
    rev=query["revision"][0]
    if not re.fullmatch(r"[1-9][0-9]{0,10}",rev):
        raise InputError("Invalid revision.")
    return int(rev)

def revision_compare_query(raw):
    expected={"from_revision","to_revision"}
    try:
        query=parse_qs(raw,keep_blank_values=True,strict_parsing=True,
                       errors="strict",max_num_fields=2)
    except ValueError:
        raise InputError("Use one from_revision and one to_revision.") from None
    if set(query)!=expected or any(len(value)!=1 for value in query.values()):
        raise InputError("Use one from_revision and one to_revision.")
    before,after=(query[k][0] for k in ("from_revision","to_revision"))
    if not all(re.fullmatch(r"[1-9][0-9]{0,10}",value) for value in (before,after)):
        raise InputError("Both comparison revisions must be positive integers.")
    return int(before),int(after)


def compare_section_query(raw):
    try:
        query=parse_qs(raw,keep_blank_values=True,strict_parsing=True,
                       errors="strict",max_num_fields=3)
    except ValueError:
        raise InputError("Use two saved revisions and one plan-cut Z coordinate.") from None
    if set(query)!={"from_revision","to_revision","coordinate_mm"} or any(len(v)!=1 for v in query.values()):
        raise InputError("Use exactly one from_revision, to_revision and coordinate_mm.")
    first,second,z=(query[k][0] for k in ("from_revision","to_revision","coordinate_mm"))
    if not all(re.fullmatch(r"[1-9][0-9]{0,10}",v) for v in (first,second)) or first==second:
        raise InputError("Choose two distinct positive saved revision numbers.")
    if not SECTION_DECIMAL.fullmatch(z) or not -1_000_000<=float(z)<=1_000_000:
        raise InputError("Enter a finite local Z coordinate in millimetres.")
    return int(first),int(second),float(z)


def saved_revision_comparison(root,pid,before,after):
    """Pinned native comparison shared by GET and chat. Caller holds LOCK."""
    from revision_diff import compare_revisions

    first=read_project_revision(root,pid,before,include_provenance=True)
    second=first if after==before else read_project_revision(root,pid,after,include_provenance=True)
    before_shapes=solids(first["model"])
    after_shapes=before_shapes if after==before else solids(second["model"])
    result=compare_revisions(before_shapes,after_shapes,from_revision=before,to_revision=after)
    if is_courtyard(first["model"]) and is_courtyard(second["model"]):
        from courtyard_compare_schedule import compare_schedule
        result["schedule"]=compare_schedule(first,second)
    return first,second,result


def section_query(raw, current_revision):
    try:
        query = parse_qs(raw, keep_blank_values=True, strict_parsing=True,
                         errors="strict", max_num_fields=3)
    except ValueError:
        raise InputError("Invalid section options. Use axis, coordinate_mm, and optionally revision.") from None
    if set(query)-{"axis","coordinate_mm","revision"} or any(len(value)!=1 for value in query.values()):
        raise InputError("Use one axis, one coordinate_mm, and at most one revision.")
    axis = query.get("axis", [""])[0]
    if axis not in ("x","y","z"):
        raise InputError("Section axis must be x, y, or z.")
    value = query.get("coordinate_mm", [""])[0]
    if not SECTION_DECIMAL.fullmatch(value):
        raise InputError("Section coordinate_mm must be a finite decimal in millimetres.")
    coordinate = float(value)
    if not -1_000_000 <= coordinate <= 1_000_000:
        raise InputError("Section coordinate_mm exceeds the local CAD bounds.")
    rev = query.get("revision", [str(current_revision)])[0]
    if not re.fullmatch(r"[1-9][0-9]{0,10}", rev):
        raise InputError("Invalid revision.")
    return axis, coordinate, int(rev)

def measurement_query(raw, current_revision, *, measure):
    try:
        query = parse_qs(raw, keep_blank_values=True, strict_parsing=True,
                         errors="strict", max_num_fields=3)
    except ValueError:
        raise InputError("Invalid CAD measurement options.") from None
    allowed = {"revision","first_id","second_id"} if measure else {"revision"}
    if set(query)-allowed or any(len(value)!=1 for value in query.values()):
        message = "Use one first_id, one second_id, and at most one revision." if measure else "Use at most one revision."
        raise InputError(message)
    revision = query.get("revision",[str(current_revision)])[0]
    if not re.fullmatch(r"[1-9][0-9]{0,10}",revision):
        raise InputError("Invalid revision.")
    if not measure:
        return int(revision),None,None
    first,second=(query.get(key,[""])[0] for key in ("first_id","second_id"))
    if not all(re.fullmatch(r"v_[0-9a-f]{24}",item) for item in (first,second)):
        raise InputError("Select two valid exact CAD vertex identifiers.")
    if first==second:
        raise InputError("Select two distinct CAD vertices.")
    return int(revision),first,second

def integer(v,name):
    if type(v) is not int or v < 1:
        raise InputError(name+" must be a positive integer.")
    return v

def revdir(project,n):
    return project/f"revision-{n}"

def current(project):
    try: return int((project/"current").read_text())
    except FileNotFoundError: raise FileNotFoundError("Project not found.") from None

def read_rev(project,n):
    try: return json.loads((revdir(project,n)/"revision.json").read_text())
    except FileNotFoundError: raise FileNotFoundError("Revision not found.") from None

def commit(project,draft,*,pair_review=None):
    if (draft["operation"]["type"] in v4_door_pair.TYPED)!=(pair_review is not None):
        raise InputError("This doorway edit needs its own explicit signed review.")
    n=draft["revision"]
    if n>1 and draft.get("source",{}).get("kind")=="ifc":
        prior=read_rev(project,n-1)["source"]
        source=draft["source"]
        if (IFC_PARTITION_MAP_KEYS & (prior.get("ifc",{}).keys() | source.get("ifc",{}).keys())
                and prior!=source):
            raise InputError("An edit or restore cannot change the imported IFC source identities.")
    if n>1 and draft.get("source",{}).get("kind")=="dxf":
        prior=read_rev(project,n-1)["source"]
        source=draft["source"]
        if ("dxf_shell_review" in prior or "dxf_shell_review" in source) and prior!=source:
            raise InputError("An edit cannot change the reviewed DXF boundaries or vertical inputs.")
    if n>1 and draft.get("source",{}).get("kind")==raster_bim.SOURCE:
        if read_rev(project,n-1)["source"]!=draft["source"]:
            raise InputError("An edit cannot change the calibrated original PNG evidence.")
    if n>1 and not is_courtyard(draft["model"]):
        prior=read_rev(project,n-1)
        op=draft["operation"]
        if op["type"]=="partition_add" and op.get("origin")=="chat":
            if not interior_chat.supported(prior):
                raise InputError("This rectangular source does not support a signed interior partition.")
            part=interior_chat.typed(op["partition"])
            expected,_,registry=partition_edit(prior,"partitions",{"revision":n-1,"partition":part})
            if (expected!=draft["model"] or registry!=draft.get("partition_registry") or
                    policy_for(draft)!=policy_for(prior) or prior["source"]!=draft["source"]):
                raise InputError("This edit may add one new interior partition only and must preserve the exterior rule and source.")
        if op["type"]=="partition_add" and op.get("origin")==dxf_interior.ORIGIN:
            part=op["partition"]
            dxf_interior.record(op["selection"],part,prior["source"])
            expected,_,registry=partition_edit(prior,"partitions",{"revision":n-1,"partition":part})
            if (expected!=draft["model"] or registry!=draft.get("partition_registry") or
                    policy_for(draft)!=policy_for(prior) or not policy_for(prior)["exterior_locked"]
                    or draft["source"]!=prior["source"]):
                raise InputError("A measured partition must preserve the reviewed source and locked exterior.")
        existing=door_aperture.reservations(prior)
        revised=door_aperture.reservations(draft)
        addition=draft["operation"]["type"]==door_aperture.TYPE
        if addition:
            expected,_,reserved=door_aperture.prepare(prior,draft["operation"]["aperture"],partition_registry(prior)["doors"])
            if expected!=draft["model"] or reserved!=revised or policy_for(draft)["exterior_locked"] or policy_for(prior)["exterior_locked"]:
                raise InputError("A door aperture must change exactly its one new host and keep the existing unlocked policy.")
        elif existing!=revised:
            raise InputError("Only a signed door aperture can reserve a new exterior door mark.")
        old_windows=rect_window_aperture.reservations(prior)
        new_windows=rect_window_aperture.reservations(draft)
        if draft["operation"]["type"]==rect_window_aperture.TYPE:
            expected,_,reserved=rect_window_aperture.prepare(prior,draft["operation"]["aperture"])
            if (expected!=draft["model"] or reserved!=new_windows or policy_for(draft)!=policy_for(prior)
                    or policy_for(prior)["exterior_locked"]):
                raise InputError("A window aperture must change exactly its one new host and preserve the unlocked policy.")
        elif old_windows!=new_windows:
            raise InputError("Only a signed window aperture can reserve a new exterior window mark.")
    if n>1 and is_courtyard(draft["model"]):
        head=read_project_revision(project.parent,project.name)
        reference=head.get("underlay")
        new_reference=draft.get("underlay")
        if draft["operation"]["type"]=="courtyard_underlay_add":
            if reference is not None or new_reference is None or draft["model"]!=head["model"]:
                raise InputError("Adding a control outline cannot replace a reference or change model geometry.")
            underlay.validate_record(new_reference,draft["model"])
        elif reference!=new_reference:
            raise InputError("This operation must preserve the current control outline.")
        old_active=policy_for(head).get("layer_locks",[])
        new_active=policy_for(draft).get("layer_locks",[])
        if head["revision"]!=n-1:
            raise InputError("Cannot verify layer protection against the current revision.")
        layer_locks.require_editable(head["model"],draft["model"],old_active)
        if draft["operation"]["type"]=="layer_lock_update":
            op=draft["operation"]
            a={layer_locks.target(row) for row in old_active}
            b={layer_locks.target(row) for row in new_active}
            target=layer_locks.target(op["target"])
            if (a^b!={target} or (target in b)!=op["locked"]
                    or policy_for(head)["exterior_locked"]!=policy_for(draft)["exterior_locked"]
                    or head["model"]!=draft["model"]):
                raise InputError("A layer lock update can change only its one named lock.")
        elif old_active!=new_active:
            raise InputError("Change layer protection only through Layer locks.")
    with tempfile.TemporaryDirectory(prefix=".txn-",dir=project) as tmp:
        d=Path(tmp)/"build"; d.mkdir()
        draft["checks"]=export_all(draft["model"],d,n,design_context=draft.get("design_context"))
        if draft["operation"]["type"]==v4_host_shift.TYPE:
            base=v4_chain.verified_head(project.parent,project.name,n-1)
            verify_v4_shift(base,draft)
        if pair_review is not None:
            # One staged revision only. Re-read the pinned parent, verify the exact
            # instruction again after export and refuse any staged divergence.
            line,token=pair_review
            prior,expected,_=review_pair(project.parent,project.name,line,token,apply=True,revision=n-1)
            v4_chain._same(expected["operation"],draft["operation"])
            v4_chain._same(expected["model"],draft["model"])
            verify_pair(prior,draft)
        (d/"revision.json").write_text(json.dumps(draft,indent=2))
        d.rename(revdir(project,n))
        active=project/".current-next"; active.write_text(str(n)); active.replace(project/"current")
    return draft

def opening_edit(old, opening_name, delta):
    model=copy.deepcopy(old["model"])
    opening=next((o for o in model["openings"] if o["id"]==opening_name),None)
    if not opening or type(delta) not in (int,float) or not -1e6<delta<1e6 or delta==0:
        raise InputError("Specify an existing opening and nonzero finite delta_mm.")
    before=opening["center"]
    opening["center"]+=delta
    validate(model)
    return model, {"type":"opening_center_shift","opening":opening["id"],"from_mm":before,
                   "to_mm":opening["center"],"delta_mm":delta}


PARTITION_HISTORY_CAP=256

def partition_registry(doc):
    """Bounded, project-lifetime reservation for stable partition layer IDs and door marks."""
    stored=doc.get("partition_registry",{"parts":[],"doors":[]})
    filters={"parts":valid_partition_mark,"doors":valid_partition_door_mark}
    if not isinstance(stored,dict) or stored.keys()!=filters.keys():
        raise InputError("Saved partition marks are invalid.")
    out={}
    for key,valid_mark in filters.items():
        values=stored[key]
        if not isinstance(values,list) or len(values)>PARTITION_HISTORY_CAP or not all(valid_mark(v) for v in values):
            raise InputError("Saved partition marks are invalid.")
        out[key]=set(values)
    for part in doc["model"].get("partitions",[]):
        out["parts"].add(part["id"])
        if "doorway" in part:
            out["doors"].add(part["doorway"]["id"])
    return out

def partition_edit(old, action, body):
    model=copy.deepcopy(old["model"])
    items=model.setdefault("partitions",[])
    registry=partition_registry(old)
    if action=="partitions":
        if body.keys()!={"revision","partition"} or not isinstance(body["partition"],dict):
            raise InputError("Supply one typed partition and the current revision.")
        new=body["partition"]
        if any(k in new for k in ("topology","host")):
            raise InputError("Divider topology is authored only through an explicit Envelope V3 or V4 DXF.")
        mark=new.get("id")
        if not valid_partition_mark(mark) or mark in registry["parts"]:
            raise InputError("Choose a new distinct partition mark such as P01. Previously used marks are reserved.")
        if len(registry["parts"])>=PARTITION_HISTORY_CAP:
            raise InputError("This project has reached the lifetime partition-mark limit.")
        door=new.get("doorway")
        if isinstance(door,dict):
            candidate=door.get("id")
            if (not valid_partition_door_mark(candidate) or candidate in registry["doors"] or
                    candidate in door_aperture.reservations(old)):
                raise InputError("Choose a new distinct partition doorway mark such as D02. Previously used marks are reserved.")
            if len(registry["doors"])>=PARTITION_HISTORY_CAP:
                raise InputError("This project has reached the lifetime partition doorway-mark limit.")
            registry["doors"].add(candidate)
        registry["parts"].add(mark)
        items.append(copy.deepcopy(new))
        operation={"type":"partition_add","partition_id":mark}
    else:
        _,mark,mode=action.split("/")
        part=next((p for p in items if p["id"]==mark),None)
        if part is None:
            raise InputError("That partition is not present in the current revision.")
        if mode=="remove":
            if part.get("topology") in ("spanning","branch"):
                raise InputError("Removing an authored divider is not supported.")
            if body.keys()!={"revision"}:
                raise InputError("Partition removal accepts only the current revision.")
            items.remove(part)
            operation={"type":"partition_remove","partition_id":mark}
        else:
            if body.keys() not in ({"revision","delta_mm"},{"revision","center_mm"}) or "doorway" not in part:
                raise InputError("Choose a partition with a doorway and provide either delta_mm or center_mm.")
            mode_key="delta_mm" if "delta_mm" in body else "center_mm"
            value=body[mode_key]
            if type(value) not in (int,float) or not -1e6<value<1e6:
                raise InputError("Use a finite doorway position or shift in millimetres.")
            doorway=part["doorway"]
            before=doorway["center"]
            after=before+value if mode_key=="delta_mm" else value
            if after==before:
                raise InputError("Choose a different doorway center.")
            doorway["center"]=after
            operation={"type":"partition_doorway_move","partition_id":mark,"opening":doorway["id"],
                       "from_mm":before,"to_mm":after,"delta_mm":after-before}
    validate(model)
    return model,operation,{key:sorted(values) for key,values in registry.items()}


def chat_token(pid,revision,instruction,operation,*,review_models=None):
    try:
        digest=hashlib.sha256(instruction.encode("utf-8")).hexdigest()
    except UnicodeError:
        raise InputError("The instruction contains invalid Unicode text.") from None
    context=["archi-chat-v1",pid,revision,digest,operation]
    if review_models is not None:
        context.append(review_models)
    signed=json.dumps(context,sort_keys=True,
                      separators=(",",":"),allow_nan=False).encode("utf-8")
    return hmac.new(CHAT_SIGNING_KEY,signed,hashlib.sha256).hexdigest()


def group_window_edit(head, wall, delta):
    model=copy.deepcopy(head["model"])
    members=[]
    for opening in wall_windows(model,wall):
        before=opening["center"]
        after=before+delta
        opening["center"]=after
        members.append({"opening":opening["id"],"from_mm":before,"to_mm":after})
    validate(model)
    return model,{"type":"window_group_shift","wall":wall,"delta_mm":delta,"members":members}


def window_style_edit(head, wall, openings):
    model=copy.deepcopy(head["model"])
    records=model.setdefault("window_assemblies",[])
    if set(openings)&{a["opening"] for a in records}:
        raise InputError("Timber grid is already applied to at least one selected window. Choose an unframed window.")
    records.extend({"opening":mark,**FRAME_PRESET} for mark in openings)
    records.sort(key=lambda a:a["opening"])
    validate(model)
    return model,{"type":"window_assembly_apply","profile":FRAME_PROFILE,"wall":wall,"openings":openings}


def entry_approach_warning(model,design):
    side=design["approach_side"]
    entry=model["input"]["entry_side"]
    return ([f"The saved site approach is {side}, but the courtyard entrance is {entry}. Confirm the site access separately."]
            if side is not None and side!=entry else [])


def courtyard_window_preview(base,candidate,operation,revision):
    from revision_diff import compare_revisions
    layer=operation["host"]
    row=operation["window"]
    before,after=solids(base),solids(candidate)
    diff=compare_revisions({layer:before[layer]},{layer:after[layer]},
                           from_revision=revision,to_revision=revision)
    change,=diff["layers"]
    expected=row["width_mm"]*row["height_mm"]*candidate["input"]["dimensions_mm"]["wall"]
    if (change["status"]!="modified" or change["added_mm3"]!=0
            or not math.isclose(change["removed_mm3"],expected,rel_tol=0,abs_tol=change["tolerance_mm3"])):
        raise InputError("Could not verify that only the requested courtyard aperture was removed.")
    mesh,=mesh_data({layer:after[layer]})
    return {"base_revision":revision,"units":"mm","layer_id":layer,"mesh":mesh,"model":candidate,
            "window":row,"change":{"method":diff["method"],**{k:v for k,v in change.items() if k!="layer"}}}


def courtyard_frame_preview(base,candidate,operation,revision):
    from revision_diff import compare_revisions
    layer=operation["layer"]
    record,_,_,details=validated_frames(candidate)[0]
    before,after=solids(base),solids(candidate)
    if layer in before or set(after)-set(before)!={layer}:
        raise InputError("The courtyard frame must be one new layer.")
    diff=compare_revisions({},{layer:after[layer]},from_revision=revision,to_revision=revision)
    change,=diff["layers"]
    if (change["status"]!="added" or change["removed_mm3"]!=0
            or not math.isclose(change["added_mm3"],details["volume_mm3"],rel_tol=0,abs_tol=change["tolerance_mm3"])):
        raise InputError("Could not verify the exact material of the courtyard frame.")
    mesh,=mesh_data({layer:after[layer]})
    return {"base_revision":revision,"units":"mm","layer_id":layer,"mesh":mesh,"model":candidate,
            "assemblies":[{**record,**details}],
            "change":{"method":diff["method"],**{k:v for k,v in change.items() if k!="layer"}}}


def courtyard_glazing_preview(base,candidate,operation,revision):
    from revision_diff import compare_revisions
    keys=operation["layers"]
    before,after=solids(base),solids(candidate)
    if set(after)-set(before)!=set(keys):
        raise InputError("Glazing must add precisely six independent pane layers.")
    diff=compare_revisions({},{key:after[key] for key in keys},from_revision=revision,to_revision=revision)
    layers={row["layer"]:{"method":diff["method"],**row} for row in diff["layers"]}
    changes=[layers[k] for k in keys]
    if any(row["status"]!="added" or row["removed_mm3"]!=0 for row in changes):
        raise InputError("Could not verify each exact new courtyard glazing pane.")
    meshes=mesh_data({key:after[key] for key in keys})
    return {"base_revision":revision,"units":"mm","layer_id":keys[0],"mesh":meshes[0],"model":candidate,
            "meshes":meshes,"changes":changes,"scope":operation["scope"],"glazing":candidate["glazing"],
            "change":{k:v for k,v in changes[0].items() if k!="layer"}}


def roof_preview(base,candidate,operation,revision):
    from revision_diff import compare_revisions

    keys=operation["layers"]
    before,after=solids(base),solids(candidate)
    if set(after)-set(before)!=set(keys) or set(before)-set(after):
        raise InputError("The concept roof must add only the four named wing solids.")
    diff=compare_revisions({},{key:after[key] for key in keys},from_revision=revision,to_revision=revision)
    specs=roof_specs(candidate)
    changes={}
    for row in diff["layers"]:
        spec=specs[row["layer"]]
        edges=list(zip(spec["xy"],(*spec["xy"][1:],spec["xy"][0])))
        area=abs(math.fsum(x*Y-y*X for (x,y),(X,Y) in edges))/2
        expected=area*spec["thickness_mm"]
        if (row["status"]!="added" or row["removed_mm3"]!=0
                or not math.isclose(row["added_mm3"],expected,rel_tol=0,abs_tol=row["tolerance_mm3"])):
            raise InputError("Could not verify all four exact concept roof volumes.")
        changes[row["layer"]]={"method":diff["method"],**row}
    meshes=mesh_data({key:after[key] for key in keys})
    return {"base_revision":revision,"units":"mm","layer_id":keys[0],"mesh":meshes[0],"model":candidate,
            "meshes":meshes,"changes":[changes[k] for k in keys],"scope":operation["scope"],
            "room_roof":candidate["room_roof"],"roof_specs":specs,
            "change":{k:v for k,v in changes[keys[0]].items() if k!="layer"}}


def roof_plot_guard(head,candidate):
    review=head.get("courtyard_review",{})
    bounds=review.get("plot_bound_mm")
    if "snapshot_provenance" in head:
        snapshot.provenance_for(candidate,head["snapshot_provenance"])
        return
    if bounds is None:
        return
    specs=roof_specs(candidate)
    vertices=[point for spec in specs.values() for point in spec["xy"]]
    extent=tuple(max(p[i] for p in vertices)-min(p[i] for p in vertices) for i in (0,1))
    if any(size>limit for size,limit in zip(extent,bounds)):
        raise InputError("The concept roof overhang exceeds the stated plot dimensions. No siting or setback is inferred.")


def courtyard_entry_clarification(head,pid):
    model,revision=head["model"],head["revision"]
    current=model["input"]["entry_side"]
    choices=[]
    for side in COURTYARD_SIDES:
        if side==current:
            continue
        try:
            candidate,_=relocate_entry(model,side)
            layer_locks.require_editable(model,candidate,policy_for(head).get("layer_locks",[]))
            # No candidate mesh, token or persisted proposal on a question.
            # Recheck the actual fixed native cuts without choosing a side.
            preflight_courtyard_drawings(candidate,revision)
        except InputError:
            continue
        room=model["input"]["room_names"][side]
        choices.append({"side":side,"label":f"{side.title()} wall into {room}",
                        "instruction":f"Move the entrance to the {side} side"})
    if not choices:
        raise InputError("None of the other walls can accept this exterior entrance without a geometry conflict or changing protected layers.")
    return {"kind":"courtyard_entry_clarification","id":pid,"revision":revision,"current_side":current,
            "summary":"Which wall should the exterior entrance move to? This moves only the opening. Rooms and the saved site approach stay unchanged.",
            "scope":{"changes":"exterior_entrance_only",
                     "preserves":["room_program","site_approach","court","walk","canopy","interior_portals","windows_and_frame"]},
            "choices":choices,"committed":False}


def courtyard_entry_preview(base,candidate,operation,revision):
    from revision_diff import compare_revisions

    old_side,new_side=operation["from_side"],operation["to_side"]
    old_key,new_key="outside_"+old_side,"outside_"+new_side
    before,after=solids(base),solids(candidate)
    keys=(old_key,new_key)
    diff=compare_revisions({k:before[k] for k in keys},{k:after[k] for k in keys},
                           from_revision=revision,to_revision=revision)
    rows={row["layer"]:{"method":diff["method"],**row} for row in diff["layers"]}
    old,new=rows[old_key],rows[new_key]
    d=base["input"]["dimensions_mm"]
    expected=d["wall"]*d["door_width"]*d["door_height"]
    if not (math.isfinite(expected) and expected>0
            and old["status"]==new["status"]=="modified"
            and old["removed_mm3"]==new["added_mm3"]==0
            and math.isclose(old["added_mm3"],expected,abs_tol=old["tolerance_mm3"],rel_tol=0)
            and math.isclose(new["removed_mm3"],expected,abs_tol=new["tolerance_mm3"],rel_tol=0)):
        raise InputError("Could not verify the old entrance closes and the new entrance opens exactly.")
    meshes=mesh_data({k:after[k] for k in keys})
    room=candidate["input"]["room_names"][new_side]
    return {"base_revision":revision,"layer_id":old_key,"units":"mm","mesh":meshes[0],"meshes":meshes,
            "change":{k:v for k,v in old.items() if k!="layer"},"changes":[old,new],"model":candidate,
            "entry":{"from_side":old_side,"to_side":new_side,"room":room,
                     "old_station_mm":base["portals"][-1]["station_mm"],
                     "new_station_mm":candidate["portals"][-1]["station_mm"]}}


def chat_geometry_preview(base, candidate, operation, revision):
    """Build one in-memory candidate layer and compare its actual CAD occupancy."""
    from revision_diff import compare_revisions

    kind=operation["type"]
    changed_marks=[]
    if kind=="opening_center_shift":
        opening=next((o for o in base["openings"] if o["id"]==operation["opening"]),None)
        if opening is None:
            raise InputError("The reviewed opening is not present in its base revision.")
        layer=opening["wall"]
        changed_marks=[opening["id"]]
    elif kind in (door_aperture.TYPE,rect_window_aperture.TYPE):
        layer=operation["aperture"]["wall"]
    elif kind=="window_group_shift":
        layer=operation["wall"]
        changed_marks=[row["opening"] for row in operation["members"]]
    elif kind=="window_assembly_apply":
        layer=frame_layer_id(operation["openings"][0])
        changed_marks=operation["openings"]
    elif kind in ("partition_add","partition_doorway_move"):
        layer=partition_layer_id(operation["partition_id"])
    else:
        raise InputError("This typed operation has no geometry preview.")
    before,after=solids(base),solids(candidate)
    frames=[(record,info) for record,_,_,info in validated_window_assemblies(candidate)
            if record["opening"] in changed_marks]
    affected=list(dict.fromkeys([layer,*(frame_layer_id(record["opening"]) for record,_ in frames)]))
    if not all(k in after for k in affected):
        raise InputError("The reviewed change has no matching CAD layer.")
    delta=compare_revisions({k:before[k] for k in affected if k in before},{k:after[k] for k in affected},
                            from_revision=revision,to_revision=revision)
    changes=[{"method":delta["method"],**row} for row in delta["layers"]]
    by_layer={row["layer"]:row for row in changes}
    change=by_layer[layer]
    if kind=="partition_add":
        (dxf_interior.check_preview if operation.get("origin")==dxf_interior.ORIGIN else
         interior_chat.check_preview)(change,operation["partition"])
    if kind in (door_aperture.TYPE,rect_window_aperture.TYPE):
        door_aperture.check_preview(change,operation["aperture"],base["thickness"])
    if change["status"] not in ("modified","added"):
        raise InputError("The requested move is too small to verify an exact CAD geometry change.")
    meshes=mesh_data({k:after[k] for k in affected})
    result={"base_revision":revision,"layer_id":layer,"units":"mm","mesh":meshes[0],
            "change":{k:v for k,v in change.items() if k!="layer"}}
    if frames:
        result.update(meshes=meshes,changes=changes,
                      assemblies=[{**record,**info} for record,info in frames])
    return result


def review_pair(root,pid,line,supplied,*,apply,revision):
    target=v4_door_pair.center_request(line)
    if revision>=7:
        prior=door_head(root,pid,revision)
        proposal=v4_door_pair.continue_request(prior,line)
        domain="v4-door-followup-v1"
    else:
        prior=pair_head(root,pid,center=bool(target))
        proposal=v4_door_pair.center(prior,target) if target else v4_door_pair.propose(prior,line)
        domain="v4-door-center-v1" if target else "v4-door-pair-v1"
    validate(proposal["model"])
    token=chat_token(pid,prior["revision"],line,proposal["operation"],
                     review_models=[domain,prior,proposal])
    if apply and (type(supplied) is not str or not re.fullmatch("[0-9a-f]{64}",supplied)
                  or not hmac.compare_digest(token,supplied)):
        raise InputError("Review this exact doorway change on the current project and revision.")
    return prior,proposal,token


def v4_pair_preview(base,proposal):
    from revision_diff import compare_revisions
    before,after=solids(base),solids(proposal["model"])
    if before.keys()!=after.keys() or len(after)!=7:
        raise InputError("Unexpected layers in the locked project.")
    n=proposal["operation"]["base_revision"]
    delta=compare_revisions(before,after,from_revision=n,to_revision=n)
    changes=v4_door_pair.check_delta(proposal,delta)
    meshes=mesh_data({row["layer"]:after[row["layer"]] for row in changes})
    if [(m["name"],m["layer"]) for m in meshes]!=[(r["layer"],r["layer"]) for r in changes]:
        raise InputError("The review meshes must match the measured changes.")
    return dict(base_revision=n,layer_id=changes[0]["layer"],units="mm",mesh=meshes[0],meshes=meshes,
                change={k:v for k,v in changes[0].items() if k!="layer"},changes=changes)


def v4_shift_preview(base,proposal,n):
    from revision_diff import compare_revisions
    before,after=solids(base),solids(proposal["model"])
    layers=proposal["layers"]
    if len(layers)!=2 or set(before)!=set(after) or len(after)!=7 or not layers.keys()<=after.keys():
        raise InputError("Unexpected partition layer set.")
    delta=compare_revisions({k:before[k] for k in layers},{k:after[k] for k in layers},
                            from_revision=n,to_revision=n)
    changes={row["layer"]:dict(row,method=delta["method"]) for row in delta["layers"]}
    if changes.keys()!=layers.keys():
        raise InputError("The CAD comparison omitted a partition.")
    for name,expected in layers.items():
        row=changes[name]
        if row["status"]!="modified" or any(not math.isclose(row[k],v,rel_tol=0,abs_tol=row["tolerance_mm3"])
                                            for k,v in expected.items()):
            raise InputError("The CAD comparison disagrees with the proposed divider shift.")
    first=partition_layer_id(proposal["operation"]["partition_id"])
    ordered=[first,*(k for k in layers if k!=first)]
    meshes=mesh_data({k:after[k] for k in ordered})
    return dict(base_revision=n,layer_id=first,units="mm",mesh=meshes[0],meshes=meshes,
                change={k:v for k,v in changes[first].items() if k!="layer"},
                changes=[changes[k] for k in ordered],assembly=proposal["assembly"])


class Server(ThreadingHTTPServer):
    # Drain live handlers before the launcher can release its store lease.
    daemon_threads=False

class Handler(BaseHTTPRequestHandler):
    def send_bytes(self,data,ctype,status=200,headers=None):
        self.send_response(status)
        self.send_header("Content-Type",ctype)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Security-Policy","default-src 'self'; object-src 'none'; frame-ancestors 'none'")
        for k,v in (headers or {}).items(): self.send_header(k,v)
        self.end_headers()
        self.wfile.write(data)
    def json(self,doc,status=200):
        if (NORTH_COMPOSER_ENABLED and type(doc) is dict and doc.get("profile")=="saved-north-split"
            and doc.get("revision")==doc.get("current_revision")
            and type(doc.get("project_features")) is dict):
            features={**doc["project_features"],"north_revision_compare":True}
            if all(features.get(k) is True for k in ("north_divider_review","north_walk_door_review")):
                features["north_compound_review"]=True
                features["north_compound_save"]=True
            if any(features.get(k) is True for k in ("north_divider_review","north_walk_door_review")):
                features["north_edit_chat"]=True
            doc={**doc,"project_features":features}
        self.send_bytes(json.dumps(doc,allow_nan=False).encode(),"application/json",status)
    def body(self,limit):
        try: size=int(self.headers.get("Content-Length","0"))
        except ValueError: raise InputError("Invalid request length.") from None
        if not 0<size<=limit: raise InputError("Request body is missing or larger than the allowed size.")
        return self.rfile.read(size)
    def get_json(self, *, unique_keys=False, limit=16384, exact_size=False):
        if self.headers.get_content_type()!="application/json": raise InputError("Expected JSON request.")
        def checked_dict(pairs):
            obj=dict(pairs)
            if len(obj)!=len(pairs):
                raise InputError("JSON request fields must not be duplicated.")
            return obj
        try:
            opts={"object_pairs_hook":checked_dict} if unique_keys else {}
            raw=self.body(limit)
            if exact_size and len(raw)!=int(self.headers["Content-Length"]):
                raise InputError("The JSON request body is incomplete.")
            d=json.loads(raw,**opts)
        except InputError: raise
        except (ValueError, UnicodeError, RecursionError, OverflowError): raise InputError("Expected valid JSON.") from None
        if not isinstance(d,dict): raise InputError("Expected a JSON object.")
        return d
    def create_project(self, model, warnings, planner, source, *, reviewed_id=None, reviewed_data=None, lock_exterior=False):
        pid=reviewed_id or uuid.uuid4().hex
        project=self.server.data/pid
        with LOCK:
            try:
                project.mkdir(mode=0o700)
            except FileExistsError:
                if reviewed_id is None:
                    raise
                # Repeating a reviewed creation is idempotent. Verify the
                # anchored manifest and original concept before returning it.
                existing=read_project_revision(self.server.data,pid,1,include_provenance=True)
                if existing["source"]!=source or existing["model"]!=model or existing.get("courtyard_review")!=reviewed_data:
                    raise InputError("The reviewed concept does not match the saved project.")
                return read_project_revision(self.server.data,pid,include_provenance=True)
            try:
                draft={"id":pid,"revision":1,"model":model,"warnings":warnings,"planner":planner,
                       "source":source,"operation":{"type":"import"}}
                if (lock_exterior or source.get("kind")=="dxf" and ("dxf_shell_review" in source or
                        source.get("dxf",{}).get("profile") in ("ARCHI ENVELOPE V3","ARCHI ENVELOPE V4"))
                        or source.get("kind")=="ifc" and IFC_PARTITION_MAP_KEYS<=source.get("ifc",{}).keys()):
                    draft["policy"]={"exterior_locked":True}
                if reviewed_data is not None:
                    draft["courtyard_review"]=reviewed_data
                return commit(project,draft)
            except Exception:
                shutil.rmtree(project)
                raise
    def pdf_width_review(self,apply):
        """One stateless PDF width proposal; commit only the exact reviewed packet."""
        if self.headers.get_content_type()!="multipart/form-data":
            raise InputError("Send one PDF and the review fields as multipart/form-data.")
        raw=self.body(LIMIT)
        field=BytesParser(policy=policy.default).parsebytes(
            b"Content-Type: "+self.headers["Content-Type"].encode()+b"\r\n\r\n"+raw)
        if field.defects or not field.is_multipart():
            raise InputError("Invalid width-review upload.")
        parts={}
        for part in field.iter_parts():
            name=part.get_param("name",header="content-disposition")
            if (part.defects or part.is_multipart() or part.get_content_disposition()!="form-data"
                    or name not in ("pdf","pdf_width_page","review_token","lock_exterior") or name in parts):
                raise InputError("Supply each width-review field exactly once.")
            payload=part.get_payload(decode=True)
            if part.defects or not payload:
                raise InputError("Empty or malformed width-review field.")
            parts[name]=payload
        lock=parts.pop("lock_exterior",None)
        if lock not in (None,b"true"):
            raise InputError("Supply lock_exterior=true or omit this field.")
        valid=({"pdf","pdf_width_page","review_token"},) if apply else ({"pdf"},{"pdf","pdf_width_page"})
        if set(parts) not in valid:
            raise InputError("Supply the PDF, an optional reviewed page, and a review token only when creating.")
        data=parts["pdf"]
        page=vector_width.page_number(parts["pdf_width_page"]) if "pdf_width_page" in parts else None
        if apply:
            token=parts["review_token"]
            if not re.fullmatch(rb"[0-9a-f]{32}\.[0-9a-f]{64}",token):
                raise InputError("Review the exact PDF and selected page before creating its project.")
            pid,claimed=token.decode("ascii").split(".")
        else:
            pid=uuid.uuid4().hex
        evidence,models=vector_width.read(data)
        if page is None:
            self.json({"kind":vector_width.CHOICES,**evidence,"committed":False})
            return
        if page not in models:
            raise InputError("Choose a page that supplies one of the two verified clear widths.")
        model=models[page]
        record=vector_width.provenance({**evidence,"selected_page":page},model)
        digest=hashlib.sha256(data).hexdigest()
        claim={"type":"pdf_width_review_v1","evidence":record}
        if lock:
            claim["lock_exterior"]=True
        proof=chat_token(pid,1,digest,claim,
                         review_models=model)
        if apply and not hmac.compare_digest(proof,claimed):
            raise InputError("The reviewed PDF bytes, selected page or protection changed; review again before saving.")
        with LOCK:
            # Independently prove the same graph can produce native CAD; nothing
            # is written on preview, including when model validation refuses.
            solids(model)
            if not apply:
                self.json({"kind":vector_width.PREVIEW,**record,"model":model,
                           "review_token":pid+"."+proof,"committed":False})
                return
            result=self.create_project(model,list(vector_width.WARNINGS),vector_width.PLANNER,
                                       {"kind":"pdf","sha256":digest,"pdf_width_review":record},
                                       reviewed_id=pid,lock_exterior=bool(lock))
            self.json(capabilities(result),201)

    def raster_bim_review(self,phase, *, pair=False):
        body=self.get_json(unique_keys=True,limit=raster_bim.MAX_BODY,exact_size=True)
        confirmation="confirmed_gaps_px" if pair else "confirmed_hosted_doorway"
        fields={"png_base64","measurements",confirmation}
        engine=raster_bim_pair if pair else raster_bim
        kind="raster_bim_pair" if pair else "raster_bim"
        cropped="crop_px" in body
        region={}
        if cropped:
            fields.add("crop_px")
            if not isinstance(body["crop_px"],list):
                raise InputError("Choose an explicit crop rectangle in whole source-image pixels.")
        if phase=="inspect":
            if body.keys()!=({"png_base64","crop_px"} if cropped else {"png_base64"}):
                raise InputError("Send the selected PNG and any explicit review crop for the read-only evidence view.")
            if pair and cropped:
                layout,gaps,digest,region=engine.inspect_crop(body["png_base64"],body["crop_px"])
            elif pair:
                layout,gaps,digest=engine.inspect(body["png_base64"])
            elif cropped:
                layout,digest,region=engine.inspect_crop(body["png_base64"],body["crop_px"])
            else:
                layout,digest=engine.inspect(body["png_base64"])
            self.json({"kind":kind+"_evidence","layout":layout,"source_sha256":digest,
                       "measured":False,"committed":False,**({"gaps_px":gaps} if pair else {}),
                       **({"reviewed_crop":region} if cropped else {})})
            return
        apply=phase=="create"
        if body.keys()!=(fields|{"review_token"} if apply else fields):
            raise InputError("Supply the original PNG, five measured dimensions, and confirm the doorway.")
        model,evidence,digest=engine.review(body["png_base64"],body["measurements"],body[confirmation],
                                            **({"crop":body["crop_px"]} if cropped else {}))
        if apply:
            token=body["review_token"]
            if not isinstance(token,str) or not re.fullmatch(r"[0-9a-f]{32}\.[0-9a-f]{64}",token):
                raise InputError("Review this raster and its exact calibration before creating.")
            pid,requested=token.split(".")
        else:
            pid=uuid.uuid4().hex
        proof=chat_token(pid,1,digest,{"type":evidence["profile"]},review_models=[model,evidence])
        if apply and not hmac.compare_digest(proof,requested):
            raise InputError("The original image, dimensions or confirmed geometry changed; review again.")
        solids(model)
        if not apply:
            self.json({"kind":kind+"_review","model":model,"evidence":evidence,
                       "source_sha256":digest,"policy":{"exterior_locked":True},
                       "warnings":engine.WARNINGS,"committed":False,"review_token":pid+"."+proof})
            return
        result=self.create_project(model,list(engine.WARNINGS),raster_bim.PLANNER,
                                   {"kind":raster_bim.SOURCE,"sha256":digest,"raster_bim":evidence},
                                   reviewed_id=pid,lock_exterior=True)
        self.json(capabilities(result),201)

    def reviewed_dxf_shell(self,apply):
        body=self.get_json(unique_keys=True,limit=dxf_shell.MAX_BODY)
        fields={"dxf_base64","outer_index","inner_index","wall_height_mm","slab_thickness_mm"}
        if body.keys()!=(fields|{"review_token"} if apply else fields):
            raise InputError("Supply the DXF, outer and inner contour selections, heights, and the signed token only when creating.")
        model,evidence,digest=dxf_shell.review(body)
        if apply:
            token=body["review_token"]
            if not isinstance(token,str) or not re.fullmatch(r"[0-9a-f]{32}\.[0-9a-f]{64}",token):
                raise InputError("Review these exact DXF contours before creating their shell.")
            pid,claimed=token.split(".")
        else:
            pid=uuid.uuid4().hex
        proof=chat_token(pid,1,digest,{"type":"selected_dxf_shell_review_v1"},
                         review_models=[model,evidence])
        if apply and not hmac.compare_digest(proof,claimed):
            raise InputError("The file bytes, contour choices or vertical dimensions changed. Review again before creating.")
        with LOCK:
            solids(model)
            if not apply:
                self.json({"kind":"dxf_shell_review","model":model,"selection":evidence,
                           "policy":{"exterior_locked":True},"warnings":dxf_shell.WARNINGS,
                           "committed":False,"review_token":pid+"."+proof})
                return
            result=self.create_project(model,list(dxf_shell.WARNINGS),dxf_shell.PLANNER,
                                       {"kind":"dxf","sha256":digest,"dxf_shell_review":evidence},reviewed_id=pid)
            self.json(capabilities(result),201)

    def dxf_interior_review(self,pid,project,apply):
        body=self.get_json(unique_keys=True,limit=dxf_shell.MAX_BODY)
        fields={"revision","dxf_base64","piece_indices","partition_id","door_id","height_mm","door_height_mm"}
        if body.keys()!=(fields|{"review_token"} if apply else fields):
            raise InputError("Supply the original DXF, exactly two pieces, marks and heights; a token is required only to save.")
        target=integer(body["revision"],"revision")
        with LOCK:
            head=read_project_revision(self.server.data,pid,include_provenance=True)
            n=head["revision"]
            if target!=n:
                self.json({"error":"Current revision has changed. Review the picked partition again.","revision":n},409)
                return
            require_structural_edits(head["model"])
            if not policy_for(head)["exterior_locked"]:
                raise InputError("Lock the reviewed exterior before adding the measured partition.")
            part,evidence=dxf_interior.pick(body,head["source"])
            old=read_rev(project,n)
            changed,op,registry=partition_edit(old,"partitions",{"revision":n,"partition":part})
            op.update(origin=dxf_interior.ORIGIN,partition=part,selection=evidence)
            proof=chat_token(pid,n,dxf_interior.PROFILE,op,review_models=[head["model"],changed])
            if apply and (not isinstance(body["review_token"],str) or
                          not re.fullmatch(r"[0-9a-f]{64}",body["review_token"]) or
                          not hmac.compare_digest(proof,body["review_token"])):
                raise InputError("The measured partition selection changed. Review it again before saving.")
            review=chat_geometry_preview(head["model"],changed,op,n)
            if not apply:
                self.json({"kind":"dxf_interior_review","id":pid,"revision":n,"operation":op,
                           "preview":review,"committed":False,"review_token":proof})
                return
            result=commit(project,{**old,"revision":n+1,"model":changed,"operation":op,
                                   "partition_registry":registry})
            self.json(capabilities(result),201)

    def courtyard_authoring(self,apply):
        body=self.get_json(unique_keys=True,limit=authoring.MAX_BODY)
        if body.keys()!=({"dxf_base64","review_token"} if apply else {"dxf_base64"}):
            raise InputError("Supply one measured courtyard DXF and the destination review token only when creating.")
        model,evidence,digest=authoring.read_authoring(body["dxf_base64"])
        policy={"exterior_locked":True}
        warnings=authoring.import_warnings(model)
        if apply:
            token=body["review_token"]
            if not isinstance(token,str) or not re.fullmatch(r"[0-9a-f]{32}\.[0-9a-f]{64}",token):
                raise InputError("Review this measured DXF on this instance before creating its project.")
            pid,claimed=token.split(".")
        else:
            pid=uuid.uuid4().hex
        proof=chat_token(pid,1,digest,{"type":"measured_courtyard_dxf_v1"},review_models=[model,evidence,policy])
        if apply and not hmac.compare_digest(proof,claimed):
            raise InputError("That file or its destination review changed. Review it again.")
        with LOCK:
            shapes=solids(model)
            preflight_courtyard_drawings(model,1,shapes=shapes)
            if not apply:
                self.json({"kind":"courtyard_authoring_review","model":model,"policy":policy,
                           "provenance":evidence,"warnings":warnings,
                           **({"court_position":court_position(model)} if court_position(model) is not None else {}),
                           "committed":False,"review_token":pid+"."+proof})
                return
            project=self.server.data/pid
            source={"kind":authoring.SOURCE,"sha256":digest}
            try:
                project.mkdir(mode=0o700)
            except FileExistsError:
                first=read_project_revision(self.server.data,pid,1,include_provenance=True)
                if (first["source"]!=source or first["model"]!=model or
                        first.get("authoring_provenance")!=evidence or first["policy"]!=policy):
                    raise InputError("Destination review no longer matches that imported project.")
                self.json(capabilities(read_project_revision(self.server.data,pid,include_provenance=True)),201)
                return
            try:
                draft={"id":pid,"revision":1,"model":model,"policy":policy,"authoring_provenance":evidence,
                       "source":source,"operation":{"type":"import"},
                       "warnings":warnings,"planner":"Measured CAD courtyard authoring"}
                saved=commit(project,draft)
            except Exception:
                shutil.rmtree(project)
                raise
            self.json(capabilities(saved),201)

    def portable_snapshot(self,apply):
        request=self.get_json(unique_keys=True,limit=snapshot.MAX_BODY)
        if request.keys()!=({"snapshot","review_token"} if apply else {"snapshot"}):
            raise InputError("Supply one Archi snapshot and the destination review token only when creating.")
        item=snapshot.read_snapshot(request["snapshot"])
        digest=hashlib.sha256(snapshot.canonical_bytes(item)).hexdigest()
        if apply:
            token=request["review_token"]
            if not isinstance(token,str) or not re.fullmatch(r"[0-9a-f]{32}\.[0-9a-f]{64}",token):
                raise InputError("Review this snapshot on this instance before creating its new project.")
            pid,claimed=token.split(".")
        else:
            pid=uuid.uuid4().hex
        proof=chat_token(pid,1,digest,{"type":"portable_snapshot_v1"})
        if apply and not hmac.compare_digest(proof,claimed):
            raise InputError("The snapshot or its destination review changed. Review it again.")
        model=item["model"]
        with LOCK:
            shapes=solids(model)
            preflight_courtyard_drawings(model,1,shapes=shapes)
            if model.get("room_roof") and roof_export_ready("drawing-set"):
                from courtyard_sheets import denominator
                denominator(model)
            if not apply:
                self.json({"kind":"courtyard_snapshot_review","model":model,"policy":item["policy"],
                           "design_context":item["design_context"],"provenance":item["provenance"],
                           "warnings":snapshot.WARNINGS,"committed":False,"review_token":pid+"."+proof})
                return
            project=self.server.data/pid
            source={"kind":snapshot.SOURCE,"sha256":digest}
            try:
                project.mkdir(mode=0o700)
            except FileExistsError:
                first=read_project_revision(self.server.data,pid,1,include_provenance=True)
                if first["source"]!=source or snapshot.pack(first)!=item:
                    raise InputError("The destination review no longer matches that new project.")
                self.json(capabilities(read_project_revision(self.server.data,pid,include_provenance=True)),201)
                return
            try:
                draft={"id":pid,"revision":1,"model":model,"policy":item["policy"],
                       "design_context":item["design_context"],"snapshot_provenance":item["provenance"],
                       "courtyard_reserved_windows":item["reserved_window_marks"],
                       "warnings":snapshot.WARNINGS,"planner":"Validated portable courtyard snapshot",
                       "source":source,"operation":{"type":"import"}}
                saved=commit(project,draft)
            except Exception:
                shutil.rmtree(project)
                raise
            self.json(capabilities(saved),201)

    def written_brief(self, *, preview):
        request=self.get_json(unique_keys=True)
        brief=request.get("brief")
        if type(brief) is not str or not brief.strip():
            raise InputError("Supply one nonempty written brief in the brief field.")
        short=is_short_request(brief)
        courtyard=short or re.match(r"\s*courtyard\s+concept\b",brief,re.I) is not None
        expected={"brief","review_token"} if courtyard and not preview else {"brief"}
        if short and "overrides" in request:
            expected.add("overrides")
        if request.keys()!=expected:
            if courtyard and not preview:
                raise InputError("Review the courtyard brief before creating the project.")
            raise InputError("Supply one nonempty written brief in the brief field.")
        try:
            digest=hashlib.sha256(brief.encode("utf-8")).hexdigest()
        except UnicodeError:
            raise InputError("The written brief contains invalid Unicode text.") from None
        if courtyard:
            evidence=None
            archived=None
            fields={}
            warnings=list(COURTYARD_WARNINGS)
            if short:
                try:
                    review=apply_review_overrides(brief,request.get("overrides",{}))
                except EntranceClarification as exc:
                    if not preview:
                        raise
                    return {"kind":"courtyard_brief_clarification","committed":False,
                            "question":f"You said the road is along the {exc.road} edge. Which side should have the main entrance?",
                            "road_side":exc.road,"choices":list(COURTYARD_SIDES)}
                model=review["model"]
                archived=initial_review_record(review)
                evidence=[normalized_overrides(review),archived]
                fields={key:value for key,value in archived.items() if key!="current_entry"}
                warnings=[*warnings,"Use the editable review to confirm provisional values; no site measurements were inferred."]
            else:
                model=parse_courtyard_brief(brief)
            if preview:
                with LOCK:
                    solids(model)
                pid=uuid.uuid4().hex
                return {"model":model,"warnings":warnings,"planner":COURTYARD_PLANNER,**fields,
                        "kind":"courtyard_review","review_token":pid+"."+courtyard_review_signature(pid,digest,model,evidence)}
            token=request["review_token"]
            if not isinstance(token,str) or not re.fullmatch(r"[0-9a-f]{32}\.[0-9a-f]{64}",token):
                raise InputError("Review the courtyard brief before creating the project.")
            pid,signature=token.split(".")
            if not hmac.compare_digest(signature,courtyard_review_signature(pid,digest,model,evidence)):
                raise InputError("The courtyard review has changed or expired. Review the brief again.")
            source={"kind":"brief","method":SHORT_COURTYARD_METHOD if short else COURTYARD_METHOD,"sha256":digest}
            return self.create_project(model,warnings,COURTYARD_PLANNER,source,reviewed_id=pid,reviewed_data=archived)
        from text_brief import parse_text_brief

        model,_=parse_text_brief(brief)
        validate(model)
        validate_sheet_window(model)
        warnings=list(BRIEF_WARNINGS)
        if preview:
            with LOCK:
                solids(model)
            return {"model":model,"warnings":warnings,"planner":BRIEF_PLANNER}
        source={"kind":"brief","method":BRIEF_METHOD,"sha256":digest}
        return self.create_project(model,warnings,BRIEF_PLANNER,source)
    def court_alternatives(self,pid,head,widths):
        before=head["model"]
        if not is_courtyard(before) or head["source"]["kind"]!=authoring.SOURCE:
            raise InputError("Court alternatives require a measured centered courtyard DXF project.")
        active=policy_for(head)
        if active["exterior_locked"]:
            raise InputError("The exterior is locked. Court alternatives change room-to-open-walk boundaries; use Unlock exterior to review them.")
        court_resize.require_eligible(before)
        n=head["revision"]
        baseline=solids(before)
        depth=court_resize.dims(before)[1]
        choices=[]
        for i,(width,instruction) in enumerate(widths,1):
            row={"id":f"option_{i}","width_mm":width}
            try:
                candidate,op=court_resize.prepare(before,[width,depth])
                layer_locks.require_editable(before,candidate,active.get("layer_locks",[]))
                prepared=solids(candidate)
                preflight_courtyard_drawings(candidate,n,shapes=prepared)
                _,changes=court_resize.verify_native(before,candidate,n,before_shapes=baseline,after_shapes=prepared)
                trade=court_resize.tradeoffs(before,candidate,op)
                row.update(status="available",instruction=instruction,
                           metrics={"court_area_mm2":trade["to_area_mm2"],
                                    "court_delta_mm2":trade["to_area_mm2"]-trade["from_area_mm2"],
                                    "room_changes":trade["rooms"],
                                    "changed_layers":sorted(q["layer"] for q in changes)})
            except InputError as exc:
                row.update(status="unavailable",reason=str(exc))
            choices.append(row)
        self.json({"kind":"court_alternatives","id":pid,"revision":n,"committed":False,
                   "summary":"These are unsaved east–west courtyard width options, not project revisions.",
                   "options":choices,"notes":[
                    "Room and walk boundaries adjust with the east–west court width. The north–south court dimension, outside enclosure and hosted exterior openings remain fixed.",
                    "Choose an available option to request its separate native preview and signed approval.",
                   ]})

    def clarify_named_room_link(self,pid,head,pair):
        model=head["model"]
        if model.get("room_link"):
            raise InputError("This courtyard already has its one internal room-to-room passage.")
        host="room_divider_"+pair[0]
        reservation=head.get("room_link_host_reservation")
        if reservation and reservation!=host:
            raise InputError("This project has reserved its room-passage identity on another divider.")
        protected=[]
        catalog=layer_locks.catalog(model)
        for key in map(layer_locks.target,policy_for(head).get("layer_locks",[])):
            if host in layer_locks.coverage(model,key):
                protected.append(catalog[key])
        if protected:
            raise InputError("The internal divider is protected by "+", ".join(protected)+". Unlock the controlling layer or group to review this passage.")
        native=solids(model)[host]
        review=room_link.named_limits(model,pair,native)
        self.json({"kind":"courtyard_room_link_clarification","id":pid,"revision":head["revision"],"committed":False,
                   **review,"summary":"These two saved rooms share an internal divider. What station, clear width and clear height should the passage use?",
                   "notes":[
                    "Station is the center of the proposed opening along local X from the southwest datum, not a distance from the divider end.",
                    "The two jamb edges must fall inside the shown interval. The width and height limits are necessary bounds, not a cleared location.",
                    "The exact native preview still checks both room approaches, screens and cuts. No door leaf or code/accessibility claim is inferred.",
                   ]})

    @staticmethod
    def require_available_window_mark(head,request):
        reserved=set(head.get("courtyard_reserved_windows",[]))
        active_marks={w["id"] for w in head["model"].get("windows",[])}
        if len(reserved|active_marks|{request["id"]})>256:
            raise InputError("Project window-mark history has reached its supported limit.")
        if request["id"] in reserved and request["id"] not in active_marks:
            raise InputError("That W mark remains reserved by the project history. Choose a new mark.")

    def interior_partition_options(self,pid,head,template,positions):
        """Caller holds LOCK. Uses ordinary partition validation without persisting."""
        revision=head["revision"]
        approved=read_project_revision(self.server.data,pid,revision,include_provenance=True)
        if "schema" in approved["model"] or not interior_chat.supported(approved):
            raise InputError("Compare partition positions on a supported written-brief or reviewed rectangular DXF project.")
        prior=read_rev(self.server.data/pid,revision)
        registry=partition_registry(prior)
        if template["id"] in registry["parts"] or len(registry["parts"])>=PARTITION_HISTORY_CAP:
            raise InputError("Choose an unused partition mark within the project mark limit.")
        rows=[]
        for center in positions:
            part={**template,"centerline":center}
            try:
                candidate,_,_=partition_edit(prior,"partitions",{"revision":revision,"partition":part})
            except InputError as exc:
                rows.append({"center_mm":center,"status":"blocked","reason":str(exc)})
                continue
            expected={**prior["model"],"partitions":[*prior["model"].get("partitions",[]),part]}
            if candidate!=expected:
                raise InputError("A candidate must preserve all saved geometry and add only the supplied partition.")
            rows.append({"center_mm":center,"status":"available",**interior_options.proof(candidate,part)})
        self.json({"kind":interior_options.KIND,"id":pid,"revision":revision,"committed":False,
                   "partition":template,"options":rows})

    def center_ifc_partition(self,pid,project,body,apply,mark,n):
        import ifc_partition_center as scoped
        head=read_project_revision(self.server.data,pid,n,include_provenance=True)
        first=read_project_revision(self.server.data,pid,1,include_provenance=True)
        old=read_rev(project,n)
        part,evidence,ids=scoped.resolve(first,head,mark.upper(),partition_registry(old))
        model,op,_=partition_edit(old,f"partitions/{part['id']}/doorway",
                                  {"revision":n,"center_mm":evidence["center_mm"]})
        active=policy_for(head)
        layer_locks.require_editable(head["model"],model,active.get("layer_locks",[]))
        scoped.verify(head["model"],model,op,part,evidence)
        op["origin"]="chat"
        source=scoped.exact_head(self.server.data,pid,n)
        anchor=scoped.exact_head(self.server.data,pid,1)
        token=chat_token(pid,n,body["instruction"],op,
                       review_models=[scoped.DOMAIN,source,anchor,head["source"],ids,evidence,head["model"],model,active])
        if apply:
            supplied=body["proposal_token"]
            if (type(supplied) is not str or not re.fullmatch(r"[0-9a-f]{64}",supplied)
                    or not hmac.compare_digest(supplied,token)):
                raise InputError("Review the exact IFC doorway center on the current saved revision.")
        review=chat_geometry_preview(head["model"],model,op,n)
        if review["layer_id"]!=partition_layer_id(part["id"]):
            raise InputError("Could not verify the single IFC doorway host layer.")
        if not apply:
            self.json({"kind":scoped.KIND,"id":pid,"revision":n,"operation":op,"committed":False,
                       "proposal_token":token,"preview":review,"center_evidence":evidence,
                       "summary":f"Center {op['opening']} at the exact midpoint of {part['id']}. Exterior and the other doorway unchanged."})
            return
        result=commit(project,{**old,"model":model,"revision":n+1,"operation":op,"policy":active})
        self.json(capabilities(result),201)

    def move_pair(self,pid,project,body,apply):
        # chat_edit has already checked the current pointer under LOCK.
        n=body["revision"]
        center=v4_door_pair.center_request(body["instruction"])
        if center and n<6:
            raise InputError("Center one doorway immediately after the locked revision 6 pair.")
        if apply and type(body["proposal_token"]) is not str:
            raise InputError("Apply only an unchanged, reviewed proposal.")
        if not center and n!=5 and (n<7 or v4_door_pair.requested(body["instruction"])):
            raise InputError("Review both doorway moves at the saved revision 5 partition shift.")
        line=body["instruction"]
        prior,proposal,token=review_pair(self.server.data,pid,line,body.get("proposal_token"),apply=apply,revision=n)
        preview=v4_pair_preview(prior["model"],proposal)
        op=proposal["operation"]
        if not apply:
            self.json(dict(id=pid,revision=n,operation=op,summary=operation_summary(op),
                           proposal_token=token,committed=False,preview=preview))
            return
        draft=dict(prior,revision=n+1,model=proposal["model"],operation=op)
        result=commit(project,draft,pair_review=(line,token))
        self.json(capabilities(result),201)

    def v4_shift(self,pid,project,body,request,apply):
        # Caller holds LOCK. Reconstruct from anchored history, never client geometry.
        n=body["revision"]
        prior=v4_chain.verified_head(self.server.data,pid,n)
        try:
            proposal=v4_host_shift.propose(prior["model"],request)
        except ValueError as exc:
            raise InputError(str(exc)) from exc
        model=proposal["model"]
        validate(model)
        op=dict(proposal["operation"],origin="chat")
        token=chat_token(pid,n,body["instruction"],op,review_models=[prior,proposal])
        if apply:
            supplied=body["proposal_token"]
            if (type(supplied) is not str or not re.fullmatch(r"[0-9a-f]{64}",supplied)
                    or not hmac.compare_digest(supplied,token)):
                raise InputError("Review the same divider change on this project and revision before applying.")
        preview=v4_shift_preview(prior["model"],proposal,n)
        if not apply:
            self.json(dict(id=pid,revision=n,operation=op,summary=operation_summary(op),
                           proposal_token=token,committed=False,preview=preview))
            return
        result=commit(project,dict(prior,revision=n+1,model=model,operation=op))
        self.json(capabilities(result),201)

    def chat_edit(self, pid, project, action):
        body=self.get_json(unique_keys=True)
        apply=action=="chat/apply"
        keys={"revision","instruction","proposal_token"} if apply else {"revision","instruction"}
        if body.keys()!=keys or type(body["instruction"]) is not str:
            raise InputError("Supply the current revision, one instruction, and a reviewed proposal token only when applying.")
        target=integer(body["revision"],"revision")
        instruction=body["instruction"]
        with LOCK:
            head=read_project_revision(self.server.data,pid)
            n=head["revision"]
            if target!=n:
                self.json({"error":"Current revision has changed. Review a new proposal.","revision":n},409)
                return
            if shift:=parse_v4_shift(instruction):
                self.v4_shift(pid,project,body,shift,apply)
                return
            # Route by the verified saved R7 identity, never by the newest
            # operation or current lock. The complete tail is checked in review_pair.
            def from_midpoint():
                return v4_door_pair.anchored(head,lambda revision:
                    read_project_revision(self.server.data,pid,revision,include_provenance=True))
            if v4_door_pair.host_offset_request(instruction):
                if n<7 or not from_midpoint():
                    raise InputError("Moving a doorway by divider name requires the saved locked R7 doorway midpoint.")
                self.move_pair(pid,project,body,apply)
                return
            if head["source"].get("kind")=="ifc" and (named_center:=v4_door_pair.center_request(instruction)):
                self.center_ifc_partition(pid,project,body,apply,named_center,n)
                return
            if v4_door_pair.requested(instruction) or v4_door_pair.center_request(instruction):
                if n>=7 and not from_midpoint():
                    raise InputError("This project does not have the saved locked R7 doorway midpoint.")
                self.move_pair(pid,project,body,apply)
                return
            if compare_partition:=interior_options.request(instruction):
                if apply:
                    raise InputError("Partition options are read-only. Choose one centerline for a separate signed preview.")
                template,positions=compare_partition
                self.interior_partition_options(pid,head,template,positions)
                return
            if endpoints:=opening_evidence.comparison_request(instruction,n):
                if apply:
                    raise InputError("Opening evidence comparisons are read-only and cannot be applied.")
                before,after=(read_project_revision(self.server.data,pid,i) for i in endpoints)
                self.json(opening_evidence.compare(pid,n,before,after))
                return
            if endpoints:=revision_compare_chat.request(instruction,n):
                if apply:
                    raise InputError("Saved revision comparisons are read-only and cannot be applied.")
                first,second,result=saved_revision_comparison(self.server.data,pid,*endpoints)
                self.json(revision_compare_chat.answer(pid,n,first,second,result))
                return
            if alternatives:=court_resize.recognize_alternatives(instruction):
                if apply:
                    raise InputError("Alternatives are read-only. Choose one width and review it separately.")
                self.court_alternatives(pid,head,alternatives)
                return
            if is_drawing_set_request(instruction):
                require_frame_output(head["model"],"drawing-set")
                if apply:
                    raise InputError("A drawing set request is read-only and cannot be applied.")
                deliverable="plan, sections and elevations" if is_courtyard(head["model"]) else "plan, north-south section and elevations"
                self.json({"kind":"drawing_set","id":pid,"revision":n,
                           "summary":f"Download the dimensioned {deliverable} for revision {n}.",
                           "artifact":{"format":"drawing-set","url":f"/api/projects/{pid}/export/drawing-set?revision={n}",
                                       "sheet_count":len(sheet_index(head["model"],context_for(head)))},"committed":False})
                return
            if opening_evidence.recognizes(instruction):
                if apply:
                    raise InputError("Opening evidence is read-only and cannot be applied.")
                evidence=opening_evidence.report(pid,n,head["model"])
                self.json({**evidence,"summary":opening_evidence.summarize(evidence)})
                return
            if is_assumptions_question(instruction):
                if apply:
                    raise InputError("An assumptions answer is read-only and cannot be applied.")
                self.json({"kind":"context_answer","id":pid,"revision":n,
                           "summary":assumption_summary(context_for(head), policy_for(head)),"committed":False})
                return
            if is_courtyard(head["model"]) and is_unspecified_courtyard_entry(instruction):
                require_exterior_editable(policy_for(head))
                if apply:
                    raise InputError("A clarification cannot be applied. Choose an exterior wall and review the resulting proposal first.")
                self.json(courtyard_entry_clarification(head,pid))
                return
            if named_pair:=room_link.named_request(head["model"],instruction):
                if apply:
                    raise InputError("A clarification cannot be applied. Supply station, width and height for the separate native passage review.")
                self.clarify_named_room_link(pid,head,named_pair)
                return
            if apply:
                supplied=body["proposal_token"]
                if not isinstance(supplied,str) or not re.fullmatch(r"[0-9a-f]{64}",supplied):
                    raise InputError("Apply only an unchanged, reviewed proposal.")
            active=policy_for(head)
            if not is_courtyard(head["model"]) and (incomplete:=incomplete_chat_move(instruction,head["model"],head["operation"])):
                if apply:
                    raise InputError("A clarification is read-only. Supply one complete instruction to review a move.")
                opening,part,required,allowed=incomplete
                if part is None:
                    require_exterior_editable(active)
                asks={
                    ("distance","unit","direction"):"a distance with its unit and a direction",
                    ("distance","unit"):"a distance with its unit",
                    ("unit",):"the distance unit",
                    ("unit","direction"):"the distance unit and a direction",
                    ("direction",):"a direction",
                }
                self.json({"kind":"opening_move_clarification","id":pid,"revision":n,
                           "committed":False,"opening":opening,"required":list(required),
                           "allowed_directions":list(allowed),
                           "summary":f"To move {opening}, include {asks[required]}. Its host allows {allowed[0]} or {allowed[1]}. Nothing has changed."})
                return
            rule_only=is_exterior_lock_instruction(instruction)
            review_models=None
            atomic_middle=None
            partition_marks=None
            added_door_marks=None
            added_window_marks=None
            notes=[]
            if rule_only:
                model=head["model"]
                active,operation=changed_exterior_rules(active,True)
            elif is_courtyard(head["model"]):
                side=parse_courtyard_entry(instruction)
                if batch:=atomic.recognize(instruction):
                    require_exterior_editable(active)
                    direction,window=batch
                    self.require_available_window_mark(head,window)
                    atomic_middle,model,operation=atomic.prepare(head["model"],direction,window)
                    layers=active.get("layer_locks",[])
                    layer_locks.require_editable(head["model"],atomic_middle,layers)
                    layer_locks.require_editable(atomic_middle,model,layers)
                    notes=entry_approach_warning(model,context_for(head))
                elif side is not None:
                    require_exterior_editable(active)
                    model,operation=relocate_entry(head["model"],side)
                    notes=entry_approach_warning(model,context_for(head))
                elif link_request:=room_link.recognize(instruction):
                    model,operation=room_link.prepare(head["model"],link_request)
                    reserved=head.get("room_link_host_reservation")
                    if reserved and reserved!=operation["host"]:
                        raise InputError("This project has reserved its one room-passage identity on another divider. Restore that link instead.")
                elif target_court:=court_resize.recognize(instruction,head["model"]):
                    if head["source"]["kind"]!=authoring.SOURCE:
                        raise InputError("Court resize requires a measured courtyard DXF project.")
                    if active["exterior_locked"]:
                        raise InputError("The exterior is locked. The court resize changes room-to-open-walk boundaries; use Unlock exterior to review it.")
                    model,operation=court_resize.prepare(head["model"],target_court)
                elif screen_request:=interior.parse_interior(instruction):
                    model,operation=interior.prepare(head["model"],screen_request)
                    interior.check_scope(head["model"],model)
                elif width:=parse_width(instruction):
                    require_exterior_editable(active)
                    model,operation=change_courtyard_width(head["model"],*width)
                elif is_group_request(instruction):
                    require_exterior_editable(active)
                    model,operation=prepare_courtyard_group(head["model"],instruction,previous=head["operation"])
                elif is_courtyard_roof_request(instruction):
                    if court_position(head["model"]) is not None:
                        raise InputError("Concept room roofs are not yet available for a measured off-center court.")
                    require_exterior_editable(active)
                    model,operation=apply_roof(head["model"])
                    roof_plot_guard(head,model)
                elif opening:=parse_glazing(instruction):
                    require_exterior_editable(active)
                    model,operation=apply_glazing(head["model"],opening)
                elif mark:=parse_courtyard_style(instruction):
                    require_exterior_editable(active)
                    model,operation=fit_courtyard_frame(head["model"],mark)
                elif re.match(r"\s*(?:please\s+)?add\s+window\b",instruction,re.I):
                    require_exterior_editable(active)
                    request=parse_courtyard_window(instruction)
                    self.require_available_window_mark(head,request)
                    model,operation=add_courtyard_window(head["model"],request)
                else:
                    raise InputError("Specify a courtyard entrance move, an exterior aperture, one named window width, a timber grid, glazing for one framed mark, a two-window move, a concept room roof, a measured court resize or width comparison, an in-room screen or a passage between adjacent rooms.")
                review_models=[head["model"],model] if atomic_middle is None else [head["model"],atomic_middle,model]
            elif new_partition:=interior_chat.parse(instruction):
                source=read_project_revision(self.server.data,pid,n,include_provenance=True)
                if not interior_chat.supported(source):
                    raise InputError("This chat edit requires a written brief or reviewed rectangular DXF shell without attached dividers.")
                model,operation,partition_marks=partition_edit(read_rev(project,n),"partitions",
                    {"revision":n,"partition":new_partition})
                operation["partition"]=new_partition
                notes=[interior_chat.CAVEAT]
            elif aperture:=door_aperture.parse(instruction):
                require_exterior_editable(active)
                approved_source=read_project_revision(self.server.data,pid,n,include_provenance=True)
                model,operation,added_door_marks=door_aperture.prepare(
                    approved_source,aperture,partition_registry(read_rev(project,n))["doors"])
                notes=[door_aperture.CAVEAT]
            elif aperture:=rect_window_aperture.parse(instruction):
                require_exterior_editable(active)
                approved_source=read_project_revision(self.server.data,pid,n,include_provenance=True)
                model,operation,added_window_marks=rect_window_aperture.prepare(approved_source,aperture)
                notes=[rect_window_aperture.CAVEAT]
            elif style:=parse_window_style(instruction,head["model"]):
                require_exterior_editable(active)
                model,operation=window_style_edit(head,*style)
            elif group:=parse_chat_group_move(instruction,head["model"],head["operation"]):
                require_exterior_editable(active)
                model,operation=group_window_edit(head,*group)
            else:
                name,delta,part=parse_chat_move(instruction,head["model"],head["operation"])
                if part is None:
                    require_exterior_editable(active)
                    model,operation=opening_edit(head,name,delta)
                elif from_midpoint():
                    # Existing parser resolved a single interior door. Re-resolve
                    # against the verified raw parent both now and after export.
                    self.move_pair(pid,project,body,apply)
                    return
                else:
                    model,operation,_=partition_edit(head,f"partitions/{part}/doorway",{"revision":n,"delta_mm":delta})
            layer_locks.require_editable(head["model"],model,active.get("layer_locks",[]))
            operation["origin"]="chat"
            token=chat_token(pid,n,instruction,operation,review_models=review_models)
            if apply and not hmac.compare_digest(supplied,token):
                raise InputError("This proposal cannot be used for that instruction and revision. Review a new proposal.")
            if atomic_middle is not None:
                preflight_courtyard_drawings(atomic_middle,n)
                if apply:
                    atomic.verify(head["model"],model,operation,n)
            if review_models is not None and (model.get("windows") or model.get("room_roof") or model.get("interior_screen") or model.get("room_link") or court_position(model) is not None or operation["type"]==court_resize.TYPE):
                preflight_courtyard_drawings(model,n)
                if model.get("room_roof") and roof_export_ready("drawing-set"):
                    from courtyard_sheets import denominator
                    denominator(model)
            if not apply:
                if operation["type"]=="courtyard_room_roof_apply":
                    preview=roof_preview(head["model"],model,operation,n)
                    summary=operation_summary(operation)
                elif operation["type"]=="courtyard_window_glaze":
                    preview=courtyard_glazing_preview(head["model"],model,operation,n)
                    summary=operation_summary(operation)
                elif operation["type"]==room_link.TYPE:
                    preview=room_link.preview(head["model"],model,operation,n)
                    summary=operation_summary(operation)
                elif operation["type"]==court_resize.TYPE:
                    preview=court_resize.preview(head["model"],model,operation,n)
                    summary=operation_summary(operation)
                elif operation["type"] in ("courtyard_interior_screen_add","courtyard_interior_passage_move"):
                    preview=interior.preview(head["model"],model,operation,n)
                    summary=operation_summary(operation)
                elif operation["type"]=="courtyard_window_width":
                    preview=preview_width(head["model"],model,operation,n)
                    summary=operation_summary(operation)
                elif operation["type"]=="courtyard_window_group_move":
                    preview=preview_courtyard_group(head["model"],model,operation,n)
                    summary=operation_summary(operation)
                elif operation["type"]=="courtyard_window_frame_apply":
                    preview=courtyard_frame_preview(head["model"],model,operation,n)
                    summary=operation_summary(operation)
                elif operation["type"]==atomic.TYPE:
                    preview=atomic.preview(head["model"],model,operation,n)
                    summary=operation_summary(operation)
                elif operation["type"]=="courtyard_window_add":
                    preview=courtyard_window_preview(head["model"],model,operation,n)
                    summary=operation_summary(operation)
                elif review_models is not None:
                    preview=courtyard_entry_preview(head["model"],model,operation,n)
                    room=preview["entry"]["room"]
                    summary=f"Close the {operation['from_side']} entrance and open the {operation['to_side']} entrance through {room}. Rooms and the saved site approach stay unchanged."
                else:
                    preview=None if rule_only else chat_geometry_preview(head["model"],model,operation,n)
                    summary=operation_summary(operation)
                response={"id":pid,"revision":n,"operation":operation,"summary":summary,
                          "proposal_token":token,"committed":False,"preview":preview}
                if notes:
                    response["warnings"]=notes
                self.json(response)
                return
            # Keep original typed source and lifetime reservations without
            # persisting any command text or the transient review token.
            old=read_rev(project,n)
            draft={**old,"model":model,"revision":n+1,"operation":operation,"policy":active}
            if partition_marks is not None:
                chat_geometry_preview(head["model"],model,operation,n)
                draft["partition_registry"]=partition_marks
            if added_door_marks is not None:
                # Recheck the native operation before any persisted revision, not just for display.
                chat_geometry_preview(head["model"],model,operation,n)
                draft[door_aperture.REGISTRY]=added_door_marks
            if added_window_marks is not None:
                chat_geometry_preview(head["model"],model,operation,n)
                draft[rect_window_aperture.REGISTRY]=added_window_marks
            if operation["type"] in ("courtyard_entry_relocate",atomic.TYPE) and "courtyard_review" in draft:
                draft["courtyard_review"]={**draft["courtyard_review"],
                                          "current_entry":{"side":model["input"]["entry_side"],"source":"explicit_edit"}}
            if operation["type"]==room_link.TYPE:
                room_link.check_single_added(head["model"],model)
                draft["room_link_host_reservation"]=operation["host"]
            if operation["type"] in ("courtyard_interior_screen_add","courtyard_interior_passage_move"):
                interior.check_scope(head["model"],model)
            result=commit(project,draft)
            self.json(capabilities(result),201)
    def rules_edit(self, pid, project):
        body=self.get_json(unique_keys=True)
        if body.keys()!={"revision","exterior_locked"} or type(body["exterior_locked"]) is not bool:
            raise InputError("Supply the current revision and exterior_locked as a boolean.")
        target=integer(body["revision"],"revision")
        with LOCK:
            head=read_project_revision(self.server.data,pid)
            n=head["revision"]
            if target!=n:
                self.json({"error":"Current revision has changed. Reload before editing rules.","revision":n},409)
                return
            active,operation=changed_exterior_rules(policy_for(head),body["exterior_locked"])
            old=read_rev(project,n)
            result=commit(project,{**old,"model":head["model"],"revision":n+1,
                                   "operation":operation,"policy":active})
            self.json(capabilities(result),201)
    def courtyard_underlay(self,pid,project,apply):
        request=self.get_json(unique_keys=True,limit=underlay.MAX_BODY)
        keys={"revision","dxf_base64","transform"}|({"proposal_token"} if apply else set())
        if request.keys()!=keys:
            raise InputError("Supply the current revision, one DXF control outline and its explicit datum transform.")
        expected=integer(request["revision"],"revision")
        if apply and (not isinstance(request["proposal_token"],str)
                      or not re.fullmatch(r"[0-9a-f]{64}",request["proposal_token"])):
            raise InputError("Review this control outline before attaching it.")
        with LOCK:
            head=read_project_revision(self.server.data,pid,include_provenance=True)
            n=head["revision"]
            if expected!=n:
                self.json({"error":"Current revision has changed. Review the reference again.","revision":n},409)
                return
            if not is_courtyard(head["model"]):
                raise InputError("This marked control reference is supported only for courtyard projects.")
            if "underlay" in head:
                raise InputError("This courtyard already has its one immutable control outline.")
            reference=underlay.read_reference(request["dxf_base64"],request["transform"],head["model"])
            op={"type":"courtyard_underlay_add","profile":underlay.PROFILE}
            token=chat_token(pid,n,"courtyard_underlay_v1",op,review_models=[reference])
            if not apply:
                self.json({"kind":"courtyard_control_outline","id":pid,"revision":n,"underlay":reference,
                           "summary":operation_summary(op),"warnings":underlay.WARNINGS,
                           "proposal_token":token,"committed":False})
                return
            if not hmac.compare_digest(request["proposal_token"],token):
                raise InputError("That control outline, datum or revision does not match the reviewed proposal.")
            draft={k:v for k,v in head.items() if k!="current_revision"}
            draft.update(revision=n+1,underlay=reference,operation=op)
            self.json(capabilities(commit(project,draft)),201)

    def courtyard_restore(self,pid,project,apply):
        body=self.get_json(unique_keys=True)
        fields={"revision","restore_from","proposal_token"} if apply else {"revision","restore_from"}
        if body.keys()!=fields:
            raise InputError("Supply current revision and restore_from; apply also needs the reviewed token.")
        expected=integer(body["revision"],"revision")
        target=integer(body["restore_from"],"restore_from")
        if apply and (not isinstance(body["proposal_token"],str)
                      or not re.fullmatch(r"[0-9a-f]{64}",body["proposal_token"])):
            raise InputError("Apply only an unchanged reviewed restore.")
        with LOCK:
            head=read_project_revision(self.server.data,pid,include_provenance=True)
            n=head["revision"]
            if expected!=n:
                self.json({"error":"Current revision has changed. Review the restore again.","revision":n},409)
                return
            before=head["model"]
            if not is_courtyard(before):
                raise InputError("Use the rectangular project restore action for this project.")
            if target==n:
                raise InputError("Choose an earlier revision, not the current revision.")
            historical=read_project_revision(self.server.data,pid,target,include_provenance=True)
            after=historical["model"]
            if head["source"]["kind"]==authoring.SOURCE:
                consistent=(court_resize.unchanged_baseline(before,after)
                            and head["authoring_provenance"]==historical.get("authoring_provenance"))
            else:
                consistent=all(before["input"].get(k)==after["input"].get(k) for k in ("dimensions_mm","room_names","court_center_mm"))
            if head["source"]!=historical["source"] or not consistent:
                raise InputError("That revision does not preserve this project's original reviewed source.")
            original,other=head.get("courtyard_review",{}),historical.get("courtyard_review",{})
            if {k:v for k,v in original.items() if k!="current_entry"}!={k:v for k,v in other.items() if k!="current_entry"}:
                raise InputError("That revision does not preserve this project's original reviewed plot evidence.")
            policy=policy_for(head)
            design=context_for(head)
            if policy["exterior_locked"]:
                try:
                    room_link.check_interior_restore(before,after)
                except InputError as exc:
                    raise InputError("The exterior is locked. Only an in-room screen or a genuinely internal room passage can be restored while the exterior is locked.") from exc
            locks=policy.get("layer_locks",[])
            allowed=layer_locks.catalog(after)
            missing=sorted(r["id"] for r in locks if layer_locks.target(r) not in allowed)
            if missing:
                raise InputError("Restore would remove locked layer targets: "+", ".join(missing)+". Unlock explicitly first.")
            layer_locks.require_editable(before,after,locks)
            keys=layer_locks.changed_layer_ids(before,after)
            if not keys:
                raise InputError("That revision has the same geometry. Context and rules are not restored.")
            if after.get("room_roof"):
                roof_plot_guard(head,after)
            op={"type":"courtyard_restore","restored_from":target}
            proof=chat_token(pid,n,"courtyard_restore_v1",op,
                             review_models=[before,after,policy,design,original])
            if apply and not hmac.compare_digest(proof,body["proposal_token"]):
                raise InputError("This restore approval does not match that project and revision. Review it again.")
            old_shapes,new_shapes=solids(before),solids(after)
            preflight_courtyard_drawings(after,n,shapes=new_shapes)
            if after.get("room_roof") and roof_export_ready("drawing-set"):
                from courtyard_sheets import denominator
                denominator(after)
            from revision_diff import compare_revisions
            diff=compare_revisions({k:old_shapes[k] for k in keys if k in old_shapes},
                                   {k:new_shapes[k] for k in keys if k in new_shapes},
                                   from_revision=n,to_revision=target)
            if any(row["status"]=="unchanged" for row in diff["layers"]):
                raise InputError("Could not verify the exact changed native layers for this restore.")
            warnings=entry_approach_warning(after,design)
            if not apply:
                self.json({"kind":"courtyard_restore","id":pid,"revision":n,"restore_from":target,
                           "model":after,"operation":op,"changed_layers":diff["layers"],
                           "method":diff["method"],"units":diff["units"],"summary":operation_summary(op),
                           "warnings":warnings,"committed":False,"proposal_token":proof})
                return
            draft={k:v for k,v in head.items() if k!="current_revision"}
            draft.update(model=after,revision=n+1,operation=op,policy=policy,design_context=design)
            if original and before["input"]["entry_side"]!=after["input"]["entry_side"]:
                draft["courtyard_review"]={**original,"current_entry":{"side":after["input"]["entry_side"],
                                                        "source":"restored_revision","restored_from":target}}
            reserved=set(head.get("courtyard_reserved_windows",[]))|{w["id"] for w in before.get("windows",[])}
            if len(reserved)>256:
                raise InputError("Project window-mark history has reached its supported limit.")
            if reserved:
                draft["courtyard_reserved_windows"]=sorted(reserved)
            self.json(capabilities(commit(project,draft)),201)

    def layer_lock_edit(self,pid,project):
        body=self.get_json(unique_keys=True)
        if body.keys()!={"revision","target","locked"} or type(body["locked"]) is not bool:
            raise InputError("Supply the current revision, one typed layer lock target, and locked as a boolean.")
        expected=integer(body["revision"],"revision")
        key=layer_locks.target(body["target"])
        with LOCK:
            head=read_project_revision(self.server.data,pid)
            n=head["revision"]
            if expected!=n:
                self.json({"error":"Current revision has changed. Reload before editing layer locks.","revision":n},409)
                return
            model=head["model"]
            if key not in layer_locks.catalog(model):
                raise InputError("Layer lock target is not active in this courtyard project.")
            active=policy_for(head)
            keys={layer_locks.target(row) for row in active.get("layer_locks",[])}
            if (key in keys)==body["locked"]:
                raise InputError("This direct layer lock is already set to that value.")
            if body["locked"]:
                keys.add(key)
            else:
                keys.remove(key)
            active["layer_locks"]=[{"kind":k,"id":i} for k,i in sorted(keys)]
            old=read_rev(project,n)
            draft={**old,"revision":n+1,"model":model,"policy":active,
                   "operation":{"type":"layer_lock_update","target":body["target"],"locked":body["locked"]}}
            self.json(capabilities(commit(project,draft)),201)
    def context_edit(self, pid, project):
        body=self.get_json(unique_keys=True)
        if body.keys()!={"revision","context"}:
            raise InputError("Supply the current revision and structured design context.")
        target=integer(body["revision"],"revision")
        with LOCK:
            head=read_project_revision(self.server.data,pid)
            n=head["revision"]
            if target!=n:
                self.json({"error":"Current revision has changed. Reload before editing context.","revision":n},409)
                return
            current=context_for(head)
            try:
                design=edited_context(current,body["context"])
            except ValueError as exc:
                raise InputError(str(exc)) from exc
            if design==current:
                raise InputError("Design context is already set to these values.")
            old=read_rev(project,n)
            result=commit(project,{**old,"model":head["model"],"revision":n+1,"design_context":design,
                                   "operation":{"type":"design_context_update"}})
            self.json(capabilities(result),201)
    def no_get_body(self):
        if self.headers.get("Content-Length") not in (None,"0") or self.headers.get("Transfer-Encoding"):
            raise InputError("This read-only endpoint does not accept a request body.")
    def upload(self):
        if self.headers.get_content_type()!="multipart/form-data":
            raise InputError("Upload one multipart PDF, Archi Envelope DXF, or supported IFC4 file in the pdf, dxf, or ifc field.")
        raw=self.body(LIMIT)
        field=BytesParser(policy=policy.default).parsebytes(b"Content-Type: "+self.headers["Content-Type"].encode()+b"\r\n\r\n"+raw)
        parts=[(p.get_param("name",header="content-disposition"),p) for p in field.iter_parts()]
        drawing=[(name,part) for name,part in parts if name in ("pdf","dxf","ifc")]
        if len(drawing)!=1: raise InputError("Supply exactly one PDF, Archi Envelope DXF, or supported IFC4 drawing.")
        kind,part=drawing[0]
        data=part.get_payload(decode=True)
        if not data: raise InputError("Drawing file is empty.")
        locks=[p.get_payload(decode=True) for name,p in parts if name=="lock_exterior"]
        if locks and locks!=[b"true"]:
            raise InputError("Supply lock_exterior=true once or omit this field.")
        resolution=[p.get_payload(decode=True) for name,p in parts if name=="door_width_source"]
        if len(resolution)>1 or resolution and resolution[0] not in (b"",b"A101",b"A201"):
            raise InputError("door_width_source must be A101 or A201.")
        source=resolution[0].decode("ascii") if resolution else None
        source_info={"sha256":hashlib.sha256(data).hexdigest(),"kind":kind}
        if kind=="ifc":
            if source: raise InputError("PDF door-width clarification does not apply to IFC.")
            result=read_ifc(data)
            model=result["model"]
            source_info["ifc"]=result["provenance"]
            warnings=[
                "IFC geometry and hosted voids were checked against the one-storey rectangular envelope profile.",
                "Coordinates were normalized to local southwest origin and slab-top finished floor. A source world origin is recorded for reference, not preserved as georeferencing.",
                "Source IDs are recorded for reference. Materials, property sets, fills, and native authoring history are not reconstructed.",
            ]
            if model.get("partitions"):
                warnings.append("One explicitly non-load-bearing freestanding partition and its exact hosted floor-level doorway were reconstructed. The exterior starts locked.")
            planner="Deterministic IFC4 envelope intake"
            validate(model)
        elif kind=="dxf":
            if source: raise InputError("PDF door-width clarification does not apply to DXF.")
            model,warnings,planner,dxf_source=parse_dxf(data,include_provenance=True)
            source_info["dxf"]=dxf_source
        else:
            if not data.startswith(b"%PDF-"): raise InputError("File must be a valid PDF.")
            try: model,warnings,planner=parse(data,source)
            except InputError: raise
            except RuntimeError: raise InputError("The PDF could not be read.") from None
        return self.create_project(model,warnings,planner,source_info,lock_exterior=bool(locks))
    def saved_projects(self):
        return north_split_store.list_projects(self.server.data,local_authority=lambda root,pid:
            six_access.open_access(root,pid) or west_split_save.project(root,pid) or five_room_followon_store.project(root,pid))
    def open_response(self,item):
        self.json(project_names.display(self.server.data,item))
    def dispatch(self,method):
        u=urlsplit(self.path)
        if method=="GET" and u.path in ("/guided-evidence","/guided-evidence.js","/guided-evidence.css"):
            self.no_get_body()
            if u.query or u.fragment:
                raise InputError("The drawing evidence page does not take URL options.")
            name,mime={
                "/guided-evidence":("guided-evidence.html","text/html; charset=utf-8"),
                "/guided-evidence.js":("guided-evidence.js","text/javascript; charset=utf-8"),
                "/guided-evidence.css":("guided-evidence.css","text/css; charset=utf-8"),
            }[u.path]
            self.send_bytes((APP/"static"/name).read_bytes(),mime,headers={
                "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'none'; form-action 'none'; base-uri 'none'; worker-src 'none'; frame-ancestors 'none'",
                "Referrer-Policy":"no-referrer",
            })
            return
        if method=="GET" and u.path in ("/","/ui.js","/style.css","/composed-sheet.js"):
            name,mime={"/":("index.html","text/html; charset=utf-8"),"/ui.js":("ui.js","text/javascript; charset=utf-8"),"/style.css":("style.css","text/css; charset=utf-8"),"/composed-sheet.js":("composed-sheet.js","text/javascript; charset=utf-8")}[u.path]
            self.send_bytes((APP/"static"/name).read_bytes(),mime)
            return
        if method=="GET" and u.path=="/api/health":
            reply={"status":"ok","import_formats":import_formats()}
            if getattr(self.server,"scan_ruler_enabled",False):reply["scan_ruler"]=True
            self.json(reply); return
        if method=="GET" and u.path=="/api/projects":
            self.no_get_body()
            if u.query: raise InputError("Project listing does not accept query options.")
            with LOCK:
                rows=self.saved_projects()
                rows["projects"]=[project_names.display(self.server.data,row) for row in rows["projects"]]
            self.json(rows); return
        if method=="POST" and self.headers.get("Origin") not in (None,f"http://{self.headers.get('Host')}"):
            self.json({"error":"Cross-origin changes are not allowed."},403); return
        if method=="POST" and (name_route:=re.fullmatch(r"/api/projects/([a-f0-9]{32})/display-name",u.path)):
            if u.query or self.headers.get("Transfer-Encoding") or self.headers.get("Content-Encoding") or len(self.headers.get_all("Content-Length",[]))!=1 or len(self.headers.get_all("Content-Type",[]))!=1:
                raise InputError("Send a single JSON name request without query options.")
            packet=self.get_json(unique_keys=True,limit=2048)
            with LOCK:
                target=next((row for row in self.saved_projects()["projects"] if row["id"]==name_route[1]),None)
                if target is None:raise FileNotFoundError
                try: result=project_names.rename(self.server.data,target,packet)
                except project_names.StaleName as exc:
                    self.json({"error":str(exc)},409);return
            self.json(result);return
        if getattr(self.server,"scan_ruler_enabled",False) and (u.path.startswith("/api/ruler/") or u.path.startswith("/ruler")):
            from scan_http import serve
            return serve(self,method,u.path,APP/"static")
        if u.path in ("/review-marked-stack", "/review-marked-stack.js", "/review-marked-stack.css", "/api/review-marked-stack", "/api/download-marked-stack-ifc",
                       "/review-dimension-witnesses", "/review-dimension-witnesses.js", "/api/review-dimension-witnesses"):
            from marked_stack_http import serve
            return serve(self,method,u.path,APP/"static")
        courtyard_dxf=re.fullmatch(r"/api/projects/([0-9a-f]{32})/drawings/(C30[12])-section-linework\.dxf",u.path)
        if courtyard_dxf:
            if method!="GET": raise FileNotFoundError("Section linework requires GET.")
            self.no_get_body()
            revision=open_revision_query(u.query)
            if revision is None: raise InputError("Select one explicit saved revision for courtyard section linework.")
            from courtyard_section_dxf import linework
            pid,sheet=courtyard_dxf.groups()
            with LOCK:
                item=read_project_revision(self.server.data,pid,revision)
                if item["revision"]!=revision: raise FileNotFoundError("Saved revision not found.")
                output=linework(item["model"],sheet,revision)
            name=f"archi-{sheet}-r{revision}-section-linework.dxf"
            self.send_bytes(output,"application/dxf",headers={"Content-Disposition":f'attachment; filename="{name}"'})
            return
        if method=="GET" and u.path=="/ifc-inspection.js":
            self.send_bytes((APP/"static"/"ifc-inspection.js").read_bytes(),"text/javascript; charset=utf-8")
            return
        if method=="GET" and u.path=="/ifc-lift-review.js":
            self.send_bytes((APP/"static"/"ifc-lift-review.js").read_bytes(),"text/javascript; charset=utf-8")
            return
        if method=="POST" and u.path=="/api/ifc-lift-review":
            from ifc_inspection import serve_lift_review
            return serve_lift_review(self,u)
        if method=="GET" and u.path=="/ifc-stair-side-review.js":
            self.send_bytes((APP/"static"/"ifc-stair-side-review.js").read_bytes(),"text/javascript; charset=utf-8")
            return
        if method=="POST" and u.path=="/api/ifc-stair-side-review":
            from ifc_inspection import serve_stair_review
            return serve_stair_review(self,u)
        if method=="POST" and u.path=="/api/ifc-inspection":
            from ifc_inspection import serve
            return serve(self,u)
        if method=="GET" and u.path=="/a101-redline.js":
            self.send_bytes((APP/"static"/"a101-redline.js").read_bytes(),"text/javascript; charset=utf-8")
            return
        if method=="GET" and u.path=="/north-checklist.js":
            self.send_bytes((APP/"static"/"north-checklist.js").read_bytes(),"text/javascript; charset=utf-8")
            return
        if method=="POST" and u.path=="/api/north-checklist/template":
            import north_checklist
            if (u.query or self.headers.get("Transfer-Encoding") or self.headers.get("Content-Encoding")
                    or len(self.headers.get_all("Content-Length",[]))!=1
                    or len(self.headers.get_all("Content-Type",[]))!=1):
                raise InputError("Send one uncompressed portable checklist JSON.")
            self.json(north_checklist.inspect(self.get_json(unique_keys=True,limit=north_checklist.MAX_REQUEST)));return
        if method=="POST" and u.path=="/api/dxf-inspection":
            if (u.query or self.headers.get("Transfer-Encoding") or self.headers.get("Content-Encoding")
                    or len(self.headers.get_all("Content-Length",[]))!=1
                    or len(self.headers.get_all("Content-Type",[]))!=1
                    or self.headers.get_content_type() not in ("application/dxf","application/x-dxf")):
                raise InputError("Send one raw ASCII DXF as application/dxf with no query options.")
            data=self.body(dxf_inspection.MAX_BYTES)
            if len(data)!=int(self.headers["Content-Length"]):
                raise InputError("The ASCII DXF upload is incomplete.")
            self.json(dxf_inspection.inspect(data))
            return
        if method=="POST" and u.path in ("/api/raster-bim/inspect","/api/raster-bim/review","/api/projects/from-raster-bim-review",
            "/api/raster-bim-pair/inspect","/api/raster-bim-pair/review","/api/projects/from-raster-bim-pair-review"):
            hosts={f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"}
            host=self.headers.get("Host")
            if (self.server.server_address[0]!="127.0.0.1" or host not in hosts
                    or len(self.headers.get_all("Host",[]))!=1
                    or len(self.headers.get_all("Origin",[]))>1
                    or self.headers.get("Origin") not in (None,"http://"+str(host))):
                raise InputError("Raster BIM review is available only on this exact local loopback workspace.")
            if (u.query or "Transfer-Encoding" in self.headers or "Content-Encoding" in self.headers
                    or len(self.headers.get_all("Content-Length",[]))!=1
                    or len(self.headers.get_all("Content-Type",[]))!=1
                    or not re.fullmatch(r"[1-9][0-9]{0,6}",self.headers.get("Content-Length",""))
                    or self.headers.get("Content-Type","").lower()!="application/json"):
                raise InputError("Raster BIM accepts one bounded, unencoded local JSON body with an exact length.")
            phase="create" if u.path.startswith("/api/projects/") else u.path.rsplit("/",1)[1]
            self.raster_bim_review(phase,pair="raster-bim-pair" in u.path)
            return
        if method=="POST" and u.path in ("/api/dxf-shell/preview","/api/projects/from-dxf-shell-review"):
            if u.query:
                raise InputError("DXF shell review only accepts the exact JSON draft.")
            self.reviewed_dxf_shell(u.path=="/api/projects/from-dxf-shell-review")
            return
        if method=="POST" and u.path in ("/api/pdf-width-review","/api/projects/from-pdf-width-review"):
            if u.query:
                raise InputError("PDF width review accepts multipart fields, not query options.")
            self.pdf_width_review(u.path=="/api/projects/from-pdf-width-review")
            return
        if method=="POST" and u.path in ("/api/courtyard-dxf/preview","/api/projects/from-courtyard-dxf"):
            if u.query: raise InputError("DXF authoring review accepts JSON, not query options.")
            self.courtyard_authoring(u.path=="/api/projects/from-courtyard-dxf")
            return
        if method=="POST" and u.path in ("/api/snapshot/preview","/api/projects/from-snapshot"):
            if u.query: raise InputError("Snapshot review accepts JSON, not query options.")
            self.portable_snapshot(u.path=="/api/projects/from-snapshot")
            return
        if method=="POST" and u.path=="/api/brief/intake":
            if (u.query or self.headers.get("Transfer-Encoding") or self.headers.get("Content-Encoding")
                    or len(self.headers.get_all("Content-Length",[]))!=1
                    or len(self.headers.get_all("Content-Type",[]))!=1):
                raise InputError("Send one uncompressed brief as JSON, without query options.")
            body=self.get_json(unique_keys=True,limit=73728)
            try: intake=check_brief_details(body)
            except ValueError as exc: raise InputError(str(exc)) from None
            self.json(intake); return
        if method=="POST" and u.path=="/api/brief/preview":
            self.json(self.written_brief(preview=True)); return
        if method=="POST" and u.path=="/api/projects/from-brief":
            self.json(capabilities(self.written_brief(preview=False)),201); return
        if method=="POST" and u.path=="/api/projects":
            self.json(capabilities(self.upload()),201); return
        match=re.fullmatch(r"/api/projects/([0-9a-f]{32})(?:/(edit|plan|locked-corridor-preview|locked-layout-preview(?:/step)?|six-room-preview|six-room-suggestion|(?:six-room-save|six-room-opt-in|six-room-north)/(?:prepare|cancel|apply)|oriented-wing-review|west-divider/(?:propose|apply)|west-split-review|west-split-save/(?:prepare|apply)|north-split-suggestion|north-split-review(?:/apply)?|five-room-divider/(?:propose|apply)|five-room-door/(?:propose|apply)|north-compound/(?:prepare|apply)|north-edit-chat/propose|north-milestones|north-checklist|restore(?:/(?:propose|apply))?|section|vertices|measure|history|compare(?:-section|-sheet/A(?:101|30[12]|401)\.pdf)?|rules|layer-locks|underlay/(?:propose|apply)|dxf-interior/(?:propose|apply)|context|opening-evidence|a101-redline|redline-ready\.pdf|compose-sheet(?:\.pdf|/layout)?|drawings(?:/(?:orthogonal/)?A101\.dxf|/orthogonal(?:/A(?:101|30[12]|40[12])(?:\.pdf)?)?|/(?:A(?:101|301|401|402)|C(?:101|301|302|401|402|403|41[1-4]))(?:\.pdf)?)?|chat(?:/(?:propose|apply))?|partitions(?:/P[0-9]{1,4}/(?:doorway|remove))?|export/(?:openings-csv|archi-snapshot|split-ifc|split-plan-a3|split-plan-dxf|split-plan|step|pdf|drawing-set(?:-orthogonal)?|glb|mesh|3dm|dxf|dxf-model|dxf-section|ifc)))?",u.path)
        if not match: raise FileNotFoundError("Route not found.")
        pid,action=match.groups()
        project=self.server.data/pid
        if action=="locked-corridor-preview":
            if not CORRIDOR_PREVIEW_ENABLED or method!="POST":raise FileNotFoundError
            if u.query:raise InputError("Send only the three measured bays.")
            from locked_corridor_preview import review as corridor_review
            body=self.get_json(unique_keys=True,limit=4096)
            with LOCK:
                result=corridor_review(self.server.data,pid,body)
            self.json(result);return
        if action=="locked-layout-preview/step":
            if not LOCKED_LAYOUT_ENABLED or method!="POST":raise FileNotFoundError
            if u.query:raise InputError("Send only the layout measurements and selected room order.")
            from locked_layout_step import download
            body=self.get_json(unique_keys=True,limit=4096)
            with LOCK:
                data=download(self.server.data,pid,body)
            self.send_bytes(data,"application/step",headers={
                "Content-Disposition":'attachment; filename="archi-locked-layout-r2-preview.step"'})
            return
        if action=="locked-layout-preview":
            if not LOCKED_LAYOUT_ENABLED or method!="POST":raise FileNotFoundError
            if u.query:raise InputError("Send only the explicit layout measurements.")
            from locked_layout_preview import review as layout_review
            body=self.get_json(unique_keys=True,limit=4096)
            with LOCK:
                result=layout_review(self.server.data,pid,body)
            self.json(result);return
        with LOCK:
            composite=six_access.open_access(self.server.data,pid)
        if action=="export/split-ifc":
            if method!="GET":
                raise InputError("Use GET with one explicit saved revision for IFC.")
            self.no_get_body()
            n=open_revision_query(u.query)
            if n is None or composite is None or not composite.can_export_ifc(n):
                raise InputError("Choose an original terminal six-room save and its explicit revision.")
            if not SIX_IFC_ENABLED:
                raise InputError("Six-room IFC export is disabled in this workspace.")
            if not six_ifc_ready():
                raise InputError("Six-room IFC4 requires the optional IfcOpenShell geometry and validation package.")
            try:
                from composite_ifc import derive_ifc
                with LOCK:
                    content=derive_ifc(self.server.data,pid,n)
            except (ImportError,OSError) as exc:
                raise InputError("The local IFC4 engine or export storage is unavailable.") from exc
            except (ValueError,TypeError,KeyError,RuntimeError,AttributeError) as exc:
                raise InputError("The IFC4 handoff did not pass the selected revision checks. No file exported.") from exc
            name=f"archi-six-room-r{n}-concept.ifc"
            self.send_bytes(content,"application/x-step",headers={"Content-Disposition":f'attachment; filename="{name}"'})
            return
        family=(action or "").partition("/")[0]
        if method=="POST" and family in SIX_REVIEWS:
            enabled=SIX_SAVE_ENABLED if family=="six-room-save" else NORTH_SIX_ENABLED
            if not enabled:raise FileNotFoundError("Composite workflow is disabled.")
            leases=SIX_REVIEWS[family]
            if (composite is not None)!=(family=="six-room-north"):
                raise InputError("That source is ineligible for the selected review.")
            if u.query:raise InputError("Submit only the reviewed six-room JSON approval.")
            body=self.get_json(unique_keys=True,limit=8192)
            if action.endswith("/prepare"):
                self.json(six_authority.prepare(self.server.data,pid,body,LOCK,leases));return
            if action.endswith("/cancel"):
                if type(body) is not dict or set(body)!={"approval"}:raise InputError("Choose the exact pending review to cancel.")
                self.json(six_authority.cancel(pid,body["approval"],LOCK,leases));return
            n=six_authority.apply(self.server.data,pid,body,LOCK,leases)
            try:
                with LOCK:
                    saved=six_access.open_access(self.server.data,pid)
                    if saved is None or not saved.is_native(n):raise six_authority.CommitOutcomeUnknown("Reopen the saved project to verify the new revision.")
                    result=saved.summary(n,derived_dxf=SIX_DXF_ENABLED,derived_a3=SIX_A3_ENABLED,north_move=NORTH_SIX_ENABLED,derived_ifc=six_ifc_ready())
            except (OSError,ValueError,KeyError,TypeError) as exc:
                raise six_authority.CommitOutcomeUnknown("The save pointer advanced, but the new view could not be confirmed. Reopen this project.") from exc
            self.json(result,201);return
        if method!="GET" and composite is not None:
            raise InputError("This measured six-room branch is read-only. Edits and restore are unavailable.")
        west=None if composite is not None else west_split_save.project(self.server.data,pid)
        if method in ("GET","POST") and action=="north-checklist":
            import north_checklist
            if u.query:raise InputError("Checklist requests do not take query parameters.")
            if method=="GET":
                self.no_get_body()
                self.json(north_checklist.discover(self.server.data,pid,LOCK));return
            if (self.headers.get("Transfer-Encoding") or self.headers.get("Content-Encoding")
                    or len(self.headers.get_all("Content-Length",[]))!=1
                    or len(self.headers.get_all("Content-Type",[]))!=1):
                raise InputError("Send one uncompressed JSON checklist run.")
            try:
                result=north_checklist.run(self.server.data,pid,self.get_json(unique_keys=True,limit=north_checklist.MAX_REQUEST),LOCK)
            except north_checklist.StaleChecklist as exc:
                self.json({"error":str(exc)},409);return
            self.json(result);return
        if method in ("GET","POST") and action=="north-milestones":
            import north_milestones
            if u.query:raise InputError("Local milestone requests do not take query parameters.")
            if method=="GET":
                self.no_get_body()
                self.json(north_milestones.listing(self.server.data,pid,LOCK));return
            if (self.headers.get("Transfer-Encoding") or self.headers.get("Content-Encoding")
                    or len(self.headers.get_all("Content-Length",[]))!=1
                    or len(self.headers.get_all("Content-Type",[]))!=1):
                raise InputError("Send one uncompressed JSON milestone.")
            body=self.get_json(unique_keys=True,limit=4096)
            try: result=north_milestones.update(self.server.data,pid,body,LOCK)
            except north_milestones.StaleMilestone as exc:
                self.json({"error":str(exc)},409);return
            self.json(result);return
        if method=="POST" and action=="north-edit-chat/propose":
            if not NORTH_COMPOSER_ENABLED:raise FileNotFoundError("This measured composer is disabled.")
            if west is not None:raise InputError("Choose an eligible saved North room project.")
            if u.query:raise InputError("Send only one exact sentence and current revision as JSON.")
            body=self.get_json(unique_keys=True,limit=2048)
            self.json(north_edit_chat.preview(self.server.data,pid,body,FIVE_ROOM_DIVIDER_KEY,
                       FIVE_ROOM_DOOR_KEY,LOCK,FIVE_ROOM_DIVIDER_SLOTS));return
        if method=="POST" and action in ("west-divider/propose","west-divider/apply"):
            if west is None: raise InputError("Select the current saved West split.")
            if u.query: raise InputError("Submit this measured move as JSON.")
            body=self.get_json(unique_keys=True,limit=2048)
            if action.endswith("/propose"):
                self.json(west_divider_publish.preview(self.server.data,pid,body,WEST_DIVIDER_KEY,LOCK));return
            n=west_divider_publish.apply(self.server.data,pid,body,WEST_DIVIDER_KEY,LOCK)
            updated=west_split_save.project(self.server.data,pid)
            if updated is None or updated.latest!=n:raise FileNotFoundError("Saved West divider revision unavailable.")
            self.json(updated.summary(n),201);return
        if method=="POST" and action in ("north-compound/prepare","north-compound/apply"):
            if not NORTH_COMPOSER_ENABLED:raise FileNotFoundError("This measured composer is disabled.")
            if west is not None or composite is not None:raise InputError("Choose the current saved North project.")
            if (u.query or self.headers.get("Transfer-Encoding") or self.headers.get("Content-Encoding")
                    or len(self.headers.get_all("Content-Length",[]))!=1
                    or len(self.headers.get_all("Content-Type",[]))!=1):
                raise InputError("Send one uncompressed exact combined North review as JSON.")
            from north_compound_save import apply,prepare
            body=self.get_json(unique_keys=True,limit=2048)
            if action.endswith("/prepare"):
                self.json(prepare(self.server.data,pid,body,FIVE_ROOM_COMPOUND_KEY,LOCK));return
            n=apply(self.server.data,pid,body,FIVE_ROOM_COMPOUND_KEY,LOCK)
            saved=five_room_followon_store.project(self.server.data,pid)
            if saved is None or saved.latest<n or not saved.is_native(n):
                raise FileNotFoundError("Saved combined North revision unavailable.")
            self.json(saved.summary(n),201);return
        if method=="POST" and action in ("five-room-door/propose","five-room-door/apply"):
            if west is not None: raise InputError("Select a saved North split, not a West revision.")
            if u.query: raise InputError("Send the exact North doorway move as JSON.")
            body=self.get_json(unique_keys=True,limit=2048)
            if action.endswith("/propose"):
                self.json(north_walk_door_save.preview(self.server.data,pid,body,FIVE_ROOM_DOOR_KEY,LOCK));return
            n=north_walk_door_save.apply(self.server.data,pid,body,FIVE_ROOM_DOOR_KEY,LOCK)
            saved=five_room_followon_store.project(self.server.data,pid)
            if saved is None or saved.latest<n or not saved.is_native(n): raise FileNotFoundError("Saved doorway revision unavailable.")
            self.json(saved.summary(n),201);return
        if method=="POST" and action in ("five-room-divider/propose","five-room-divider/apply"):
            if west is not None: raise InputError("This saved West revision supports only view and export.")
            if u.query: raise InputError("Send the exact divider move as JSON.")
            body=self.get_json(unique_keys=True,limit=2048)
            if action.endswith("/propose"):
                data=five_room_divider_save.preview(self.server.data,pid,body,FIVE_ROOM_DIVIDER_KEY,LOCK,FIVE_ROOM_DIVIDER_SLOTS)
                self.json(data);return
            n=five_room_divider_save.apply(self.server.data,pid,body,FIVE_ROOM_DIVIDER_KEY,LOCK)
            saved=five_room_followon_store.project(self.server.data,pid)
            if saved is None or saved.latest<n or not saved.is_native(n): raise FileNotFoundError("Saved divider revision unavailable.")
            self.json(saved.summary(n),201);return
        if method=="POST" and action in ("west-split-save/prepare","west-split-save/apply"):
            if west is not None: raise InputError("This West split is already saved and cannot be edited or restored.")
            if u.query: raise InputError("West Save options must be in the JSON approval body.")
            body=self.get_json(unique_keys=True,limit=4608)
            if action.endswith("/prepare"):
                if type(body) is not dict or set(body)!={"draft"}: raise InputError("Prepare the exact reviewed West split draft.")
                self.json(west_split_save.preview(self.server.data,pid,body["draft"],WEST_SPLIT_KEY,LOCK));return
            n=west_split_save.apply(self.server.data,pid,body,WEST_SPLIT_KEY,LOCK)
            saved=west_split_save.project(self.server.data,pid)
            if saved is None or saved.latest!=n: raise FileNotFoundError("Saved West revision unavailable.")
            self.json(saved.summary(n),201);return
        local=composite or west or five_room_followon_store.project(self.server.data,pid)
        split=local or north_split_store.split_project(self.server.data,pid)
        if method=="GET" and action=="export/split-plan-a3" and composite is not None and SIX_A3_ENABLED:
            self.no_get_body()
            n=open_revision_query(u.query)
            if n is None or not composite.can_derive(n):
                raise InputError("Choose the explicit saved native six-room revision for this A3 plan.")
            with LOCK:
                content=composite.derived_a3(n)
            name=f"archi-six-room-r{n}-a3-1-50-measured-plan.pdf"
            self.send_bytes(content,"application/pdf",headers={"Content-Disposition":f'attachment; filename="{name}"'})
            return
        if method=="GET" and action=="export/split-plan-dxf" and composite is not None and SIX_DXF_ENABLED:
            self.no_get_body()
            n=open_revision_query(u.query)
            if n is None or not composite.can_derive(n):
                raise InputError("Choose the explicit saved native six-room revision for this DXF.")
            with LOCK:
                content=composite.derived_dxf(n)
            name=f"archi-six-room-r{n}-derived-z1000-plan.dxf"
            self.send_bytes(content,"application/dxf",headers={"Content-Disposition":f'attachment; filename="{name}"'})
            return
        if action in ("export/split-plan-dxf","export/split-plan-a3"):
            if composite is not None:raise InputError("The six-room revision has no derived A3 or DXF export in this workspace.")
            if west is not None: raise InputError("This saved West revision has no A3 or DXF export.")
            if method!="GET" or split is None: raise FileNotFoundError("Saved five-room plan DXF unavailable.")
            self.no_get_body()
            n=open_revision_query(u.query)
            if n is None: raise InputError("Choose one explicit saved five-room revision for this derived plan.")
            if local is not None:
                if not 1<=n<=local.latest or not local.is_native(n): raise FileNotFoundError
                _,expected=five_room_followon_store.geometry(local.registry,n)
                selected=local.registry.read(n)
                archived,_,_=local.get_asset("step",n)
            else:
                if n!=split.latest: raise FileNotFoundError
                selected,_,_,expected=split.head(native=True)
                archived,_,_=split.get_asset("step")
            with LOCK:
                actual=select_saved_parts(archived,expected)
                if action=="export/split-plan-a3":
                    content=derived_five_room_a3(actual,n,selected)
                    media,name="application/pdf",f"archi-five-room-r{n}-a3-1-50-measured-plan.pdf"
                else:
                    content,_=derived_five_room_plan(actual,n)
                    media,name="application/dxf",f"archi-five-room-r{n}-derived-z1000-plan.dxf"
            self.send_bytes(content,media,headers={"Content-Disposition":f'attachment; filename="{name}"'})
            return
        if action=="export/openings-csv":
            if not OPENINGS_CSV_ENABLED or method!="GET": raise FileNotFoundError
            self.no_get_body()
            n=open_revision_query(u.query)
            if n is None or split is not None:
                raise InputError("Select one explicit saved rectangular revision for this schedule.")
            from opening_csv import schedule
            with LOCK:
                item=read_project_revision(self.server.data,pid,n)
                try:
                    content=schedule(item,project=pid,revision=n)
                except ValueError as exc:
                    raise InputError(str(exc)) from None
            name=f"archi-r{n}-exterior-openings.csv"
            self.send_bytes(content,"text/csv; charset=utf-8",
                            headers={"Content-Disposition":f'attachment; filename="{name}"'})
            return
        if split:
            if method!="GET":
                raise InputError("This saved five-room lineage is read-only. Edits and restore are unavailable.")
            if action in ("history","chat"):
                self.no_get_body()
                if u.query: raise InputError("History does not accept query options.")
                self.json(split.timeline(chat=action=="chat")); return
            if action is None:
                self.no_get_body()
                requested=open_revision_query(u.query)
                n=split.latest if requested is None else requested
                if local is not None and local.is_native(n):
                    if composite is not None:
                        with LOCK: result=composite.summary(n,derived_dxf=SIX_DXF_ENABLED,derived_a3=SIX_A3_ENABLED,north_move=NORTH_SIX_ENABLED,derived_ifc=six_ifc_ready())
                    else:
                        result=local.summary(n)
                    self.open_response(result);return
                if n==split.latest:
                    self.open_response(capabilities(split.summary()) if composite is not None and composite.pending else split.summary())
                    return
                split.head()
                self.open_response(capabilities(split.archived(requested)[0]));return
            if action.startswith("export/") and action!="export/archi-snapshot":
                kind=action.split("/")[-1]
                n,layers,_=export_query(u.query,split.latest,kind)
                if (local.is_native(n) if local is not None else n==split.latest):
                    self.no_get_body()
                    if kind not in north_split_store.ASSET_KIND or layers is not None:
                        raise InputError("Only complete STEP, GLB and the native Plan are available for this five-room revision.")
                    content,mime,name=local.get_asset(kind,n) if local is not None else split.get_asset(kind)
                    headers={}
                    if kind=="split-plan":
                        headers={"Content-Security-Policy":"default-src 'none'; sandbox",
                                 "X-Content-Type-Options":"nosniff"}
                    elif name:
                        headers["Content-Disposition"]=f'attachment; filename="{name}"'
                    self.send_bytes(content,mime,headers=headers)
                    return
                if kind=="split-plan": raise InputError("The five-room plan does not belong to this archived revision.")
                split.head()
                # Existing renderer, only for an explicitly selected V1 revision.
            elif action=="export/archi-snapshot" or action=="drawings" or action.startswith("drawings/"):
                n=open_revision_query(u.query)
                if n is None or (local.is_native(n) if local is not None else n==split.latest):
                    raise InputError("Drawing sheets and portable snapshots are unavailable for this five-room revision.")
                split.head()
            else:
                raise InputError("This tool is not available for a saved five-room lineage.")
        if action=="export/split-plan" and not split: raise FileNotFoundError("Plan not available.")
        def project_revision(data,project_id,n=None,**kw):
            if not split: return read_project_revision(data,project_id,n,**kw)
            if n is None: return {"revision":split.latest}
            return split.archived(n,**kw)[0]
        def project_asset(data,project_id,n,name):
            if not split: return read_project_asset(data,project_id,n,name)
            return split.archive_asset(n,name)
        if (method,action) in (("GET","a101-redline"),("GET","redline-ready.pdf"),("POST","a101-redline")):
            from redline_http import serve
            return serve(self,method,u,pid,action,project_revision,drawing_set_bytes,LOCK)
        if (method,action) in (("GET","compose-sheet"),("POST","compose-sheet.pdf"),
                               ("POST","compose-sheet/layout")):
            from composed_sheet import ACTUAL_SIZE, catalog, layout, export as export_composed_sheet
            import composed_sheet_store as layout_store
            if method=="GET":
                self.no_get_body()
                n=open_revision_query(u.query)
                if n is None: raise InputError("Select a saved revision to compose drawings.")
            else:
                if (u.query or self.headers.get("Transfer-Encoding") or self.headers.get("Content-Encoding")
                        or len(self.headers.get_all("Content-Length",[]))!=1
                        or len(self.headers.get_all("Content-Type",[]))!=1):
                    raise InputError("Send one uncompressed drawing layout as JSON, without query options.")
                packet=self.get_json(unique_keys=True,limit=2048)
                if action=="compose-sheet/layout":
                    n,draft,head,version=layout_store.save_query(packet)
                else:
                    n,pin,title,views,style=layout(packet)
            with LOCK:
                item=project_revision(self.server.data,pid,n)
                context=context_for(item)
                info,index=catalog(pid,item,context)
                if method=="GET":
                    saved,version=layout_store.read(self.server.data,info)
                    self.json({**info,"current_revision":item["current_revision"],
                               "layout_version":version,"saved_layout":saved}); return
                if action=="compose-sheet/layout":
                    try:
                        if head!=item["current_revision"]:
                            raise layout_store.StaleLayout("A newer model revision is saved. Close and reopen the composer before saving.")
                        if draft["layout"]==ACTUAL_SIZE:
                            if n!=item["current_revision"] or not hmac.compare_digest(draft["pin"],info["pin"]):
                                raise layout_store.StaleLayout("Actual size 1:50 requires the current matching revision and drawing pin.")
                            export_composed_sheet(drawing_set_bytes(item,orthogonal=True),index,n,draft["title"],
                                                  draft["views"],ACTUAL_SIZE,model=item["model"],design=context)
                        saved,version=layout_store.write(self.server.data,info,draft,version)
                    except layout_store.StaleLayout as exc:
                        self.json({"error":str(exc)},409); return
                    self.json({"id":pid,"revision":n,"current_revision":head,
                               "layout_version":version,"saved_layout":saved}); return
                if not hmac.compare_digest(pin,info["pin"]):
                    self.json({"error":"The drawing layout no longer matches this saved revision. Reopen the drawing composer."},409); return
                if style==ACTUAL_SIZE and n!=item["current_revision"]:
                    self.json({"error":"Actual size 1:50 requires the current matching revision. Open the latest revision or use a Fit layout."},409); return
                data=export_composed_sheet(drawing_set_bytes(item,orthogonal=True),index,n,title,views,style,
                                          model=item["model"],design=context)
            self.send_bytes(data,"application/pdf",headers={"Content-Disposition":f'attachment; filename="archi-custom-sheet-r{n}.pdf"'})
            return
        if method=="GET":
            if action=="export/archi-snapshot":
                self.no_get_body()
                item=project_revision(self.server.data,pid,open_revision_query(u.query))
                if not is_courtyard(item["model"]):
                    raise InputError("Portable snapshots support courtyard projects only.")
                data=snapshot.canonical_bytes(snapshot.pack(item))
                filename=f"archi-courtyard-r{item['revision']}.archi.json"
                self.send_bytes(data,"application/json",headers={"Content-Disposition":f'attachment; filename="{filename}"'})
                return
            if action=="drawings" or action and action.startswith("drawings/"):
                self.no_get_body()
                revision=open_revision_query(u.query)
                layout=action.endswith("/A101.dxf")
                single=layout or action.endswith(".pdf")
                if single and revision is None:
                    raise InputError("Select a saved revision for an individual drawing.")
                item=project_revision(self.server.data,pid,revision)
                require_frame_output(item["model"],"drawing-set")
                orthogonal=action.startswith("drawings/orthogonal")
                if action in ("drawings","drawings/orthogonal"):
                    with LOCK:
                        catalogue=gallery(pid,item["revision"],item["model"],context_for(item),orthogonal=orthogonal)
                    self.json(catalogue)
                else:
                    with LOCK:
                        sheet_id="A101" if layout else action.rsplit("/",1)[1].removesuffix(".pdf")
                        items=sheet_index(item["model"],context_for(item),orthogonal=orthogonal)
                        if sheet_id not in dict(items):
                            raise FileNotFoundError("Drawing sheet not found.")
                        if layout and (item["revision"]!=revision or item["model"].get("window_assemblies")):
                            raise InputError("Select a saved unframed rectangular plan for an A101 CAD layout.")
                        pdf=drawing_set_bytes(item,orthogonal=orthogonal)
                        if single:
                            from single_sheet import extract_sheet
                            data=extract_sheet(pdf,sheet_id,items,revision)
                            if layout:
                                from a101_layout import export_layout
                                data=export_layout(item["model"],revision,data,orthogonal=orthogonal)
                        else:
                            data=render_sheet_png(pdf,sheet_id,items)
                    if layout:
                        variant="-orthogonal" if orthogonal else ""
                        name=f"archi-A101-r{revision}{variant}-a3-layout.dxf"
                        self.send_bytes(data,"application/dxf",headers={"Content-Disposition":f'attachment; filename="{name}"'})
                    elif single:
                        name=f"archi-{sheet_id}-r{revision}.pdf"
                        self.send_bytes(data,"application/pdf",headers={"Content-Disposition":f'attachment; filename="{name}"'})
                    else:
                        self.send_bytes(data,"image/png")
                return
            if action=="opening-evidence":
                self.no_get_body()
                item=project_revision(self.server.data,pid,open_revision_query(u.query))
                evidence=opening_evidence.report(pid,item["revision"],item["model"])
                self.json({**evidence,"summary":opening_evidence.summarize(evidence)})
                return
            if action=="context":
                self.no_get_body()
                revision=project_revision(self.server.data,pid,open_revision_query(u.query))
                design=context_for(revision)
                self.json({"id":pid,"revision":revision["revision"],"design_context":design,
                           "open_checks":open_checks(design)}); return
            if action=="chat":
                self.no_get_body()
                if u.query: raise InputError("Project chat history does not accept query options.")
                self.json(project_chat(self.server.data,pid)); return
            if action=="history":
                self.no_get_body()
                if u.query: raise InputError("Revision history does not accept query options.")
                self.json(project_history(self.server.data,pid)); return
            if action=="compare":
                self.no_get_body()
                before,after=revision_compare_query(u.query)
                with LOCK:
                    _,_,result=saved_revision_comparison(self.server.data,pid,before,after)
                self.json(result); return
            if action and action.startswith("compare-sheet/"):
                self.no_get_body()
                first,second=revision_compare_query(u.query)
                if first==second:
                    raise InputError("Choose two different saved revisions.")
                sheet=action.rsplit("/",1)[1].removesuffix(".pdf")
                from single_sheet import extract_sheet
                from sheet_revision_pair import revision_pair_pdf

                with LOCK:
                    items=[project_revision(self.server.data,pid,n) for n in (first,second)]
                    if any(is_courtyard(item["model"]) for item in items):
                        raise InputError("Revision sheet comparison supports rectangular projects only.")
                    orthogonal=sheet=="A302"
                    catalogs=[sheet_index(item["model"],context_for(item),orthogonal=orthogonal)
                              for item in items]
                    labels=[dict(index).get(sheet) for index in catalogs]
                    if not all(labels):
                        raise FileNotFoundError("This sheet is not available in both revisions.")
                    if labels[0]!=labels[1]:
                        raise InputError("The revisions use different elevation façades. Select a plan or section.")
                    pages=[(item["revision"],extract_sheet(drawing_set_bytes(item,orthogonal=orthogonal),
                           sheet,index,item["revision"])) for item,index in zip(items,catalogs,strict=True)]
                    body=revision_pair_pdf(sheet,*pages)
                name=f"archi-{sheet}-r{first}-to-r{second}.pdf"
                self.send_bytes(body,"application/pdf",headers={"Content-Disposition":f'attachment; filename="{name}"'})
                return
            if action=="compare-section":
                self.no_get_body()
                before,after,z=compare_section_query(u.query)
                from revision_section import compare_sections

                with LOCK:
                    old=project_revision(self.server.data,pid,before)["model"]
                    new=project_revision(self.server.data,pid,after)["model"]
                    if is_courtyard(old) or is_courtyard(new):
                        raise InputError("The plan-cut overlay currently supports rectangular CAD projects only.")
                    result=compare_sections(solids(old),solids(new),from_revision=before,to_revision=after,z_mm=z)
                self.json({"id":pid,**result}); return
            if not action:
                self.no_get_body()
                requested=open_revision_query(u.query)
                item=project_revision(self.server.data,pid,requested,
                                           include_provenance=requested is None)
                self.open_response(capabilities(item)); return
            head=project_revision(self.server.data,pid)
            n=head["revision"]

            def saved_model(revision):
                return (head if revision==n else project_revision(self.server.data,pid,revision))["model"]
            if action in ("vertices","measure"):
                self.no_get_body()
                measure=action=="measure"
                revision,first,second=measurement_query(u.query,n,measure=measure)
                model=saved_model(revision)
                from measure_view import measure_vertices, vertex_catalog

                with LOCK:
                    shapes=solids(model)
                    if measure:
                        output=measure_vertices(shapes,revision=revision,first_id=first,second_id=second)
                    else:
                        output=vertex_catalog(shapes,revision=revision)
                self.json(output); return
            if action=="section":
                axis,coordinate,revision=section_query(u.query,n)
                section_record=head if revision==n else project_revision(self.server.data,pid,revision)
                model=section_record["model"]
                from section_view import cut_section
                from spanning_space_report import report as spanning_space_report

                with LOCK:
                    output=cut_section(solids(model),axis=axis,coordinate_mm=coordinate,revision=revision)
                    spaces=spanning_space_report(model,output,exterior_locked=policy_for(section_record)["exterior_locked"])
                    if spaces is not None:
                        output["space_report"]=spaces
                self.json(output); return
            if action.startswith("export/"):
                kind=action.split("/")[1]
                revision,layers,explicit_revision=export_query(u.query,n,kind)
                item=head if revision==n else project_revision(self.server.data,pid,revision)
                model=item["model"]
                require_frame_output(model,"drawing-set" if kind in ("drawing-set-orthogonal","dxf-section") else kind)
                allowed=tuple(item["id"] for item in layer_catalog(model))
                if layers is not None:
                    groups={row["id"]:tuple(row["layer_ids"]) for row in courtyard_layer_groups(model)} if is_courtyard(model) else {}
                    expanded=[item for key in layers for item in groups.get(key,(key,))]
                    if not set(expanded)<=set(allowed):
                        raise InputError("A requested layer is absent from this revision.")
                    if len(expanded)!=len(set(expanded)):
                        raise InputError("Selected layers overlap a named glazing scope.")
                    layers=tuple(k for k in allowed if k in expanded)
                name,mime=EXPORTS[kind]
                if kind=="ifc" and not ifc_supported():
                    raise InputError("IFC export is unavailable because the optional IfcOpenShell backend is not available.")
                if kind in ("drawing-set","drawing-set-orthogonal"):
                    body=drawing_set_bytes(item,orthogonal=kind=="drawing-set-orthogonal")
                elif kind=="pdf" and model.get("partitions"):
                    # Replay the validated typed graph even for revisions from
                    # before partition sheets existed. Never edit the snapshot
                    # or follow a missing/untrusted legacy asset path.
                    with LOCK, io.BytesIO() as buffer:
                        sheets(model,buffer,revision,design_context=context_for(item))
                        body=buffer.getvalue()
                elif kind in ("3dm","dxf","dxf-model","dxf-section","ifc") or kind=="step" and layers is not None:
                    with LOCK, tempfile.TemporaryDirectory(prefix="archi-export-") as tmp:
                        path=Path(tmp)/name
                        if kind=="3dm":
                            export_rhino(model,layers or allowed,path,revision)
                        elif kind=="dxf":
                            if is_courtyard(model):
                                from courtyard_dxf import write_courtyard_plan
                                write_courtyard_plan(model,path,revision)
                            else:
                                write_dxf_plan(model,path)
                        elif kind=="dxf-section":
                            write_a302(model,path,revision)
                        elif kind=="dxf-model":
                            write_dxf_exchange(model,path)
                        elif kind=="ifc":
                            ifc_export.write_ifc(model,path,project_id=pid)
                        else:
                            shapes=solids(model)
                            export_step({k:shapes[k] for k in layers},path)
                        body=path.read_bytes()
                elif kind=="glb" and layers is not None:
                    mesh=json.loads(project_asset(self.server.data,pid,revision,"mesh.json"))
                    by_layer={p.get("layer",p["name"]):p for p in mesh}
                    if any(key not in by_layer for key in layers):
                        raise InputError("A requested layer is absent from this revision.")
                    body=glb([by_layer[key] for key in layers])
                else:
                    body=project_asset(self.server.data,pid,revision,name)
                if layers is not None:
                    name=f'archi-r{revision}-{"-".join(layers)}.{kind}'
                elif kind=="step" and explicit_revision:
                    name=f"archi-r{revision}.step"
                elif kind in ("drawing-set","drawing-set-orthogonal"):
                    name=f"archi-{kind}-r{revision}.pdf"
                elif kind=="ifc":
                    name=f"archi-r{revision}.ifc"
                elif kind=="dxf-section":
                    name=f"archi-a302-r{revision}.dxf"
                elif kind=="dxf" and is_courtyard(model):
                    name=f"archi-courtyard-plan-r{revision}.dxf"
                elif kind=="dxf-model" and model.get("partitions"):
                    profile=partition_profile(model["partitions"])
                    name=f"archi-envelope-v{profile}.dxf"
                extra={"Content-Disposition":f'attachment; filename="{name}"'} if kind!="mesh" else None
                self.send_bytes(body,mime,headers=extra); return
        if method=="POST" and action=="six-room-suggestion":
            if not SIX_SUGGESTION_ENABLED:raise FileNotFoundError("Balanced measured suggestions are disabled.")
            if u.query:raise InputError("Send the explicit measured suggestion request as JSON.")
            body=self.get_json(unique_keys=True,limit=4096)
            self.json(balanced_suggestion_http.preview(self.server.data,pid,body,LOCK));return
        if method=="POST" and action=="six-room-preview":
            if u.query: raise InputError("Six-room preview accepts only exact JSON measurements.")
            from six_room_preview import review as review_six_rooms
            body=self.get_json(unique_keys=True,limit=8192)
            self.json(review_six_rooms(self.server.data,pid,body,LOCK));return
        if method=="POST" and action=="oriented-wing-review":
            if u.query: raise InputError("Wing review accepts only exact JSON measurements.")
            from oriented_wing_review import review as wing_review
            body=self.get_json(unique_keys=True,limit=4096)
            self.json(wing_review(self.server.data,pid,body,LOCK));return
        if method=="POST" and action=="west-split-review":
            if u.query: raise InputError("West split review accepts only exact JSON measurements.")
            from west_split_review import review as review_west_split
            body=self.get_json(unique_keys=True,limit=4096)
            self.json(review_west_split(self.server.data,pid,body,LOCK));return
        if method=="POST" and action=="north-split-suggestion":
            if u.query: raise InputError("Equal-split suggestion accepts only exact JSON inputs.")
            from north_split_suggestion import proposal as suggest_north
            body=self.get_json(unique_keys=True,limit=4096)
            self.json(suggest_north(self.server.data,pid,body,LOCK));return
        if method=="POST" and action=="north-split-review":
            if u.query: raise InputError("North split review accepts only an exact JSON draft.")
            from north_split_review import native_review, review
            draft=self.get_json(unique_keys=True,limit=4096)
            with LOCK:
                start=north_split_save.source(self.server.data,pid,draft)
            _,base,packet,_=start
            native,_=native_review(base,packet)
            with LOCK:
                north_split_save.exact_match(north_split_save.source(self.server.data,pid,draft),start)
            result=review(base,native)
            result["review_token"]=north_split_save.token(NORTH_SPLIT_KEY,start)
            self.json(result); return
        if method=="POST" and action=="north-split-review/apply":
            if u.query: raise InputError("Approve the reviewed North split using its exact JSON draft and token.")
            body=self.get_json(unique_keys=True,limit=4608)
            revision=north_split_save.apply(self.server.data,pid,body,NORTH_SPLIT_KEY,LOCK)
            saved=north_split_store.split_project(self.server.data,pid)
            if saved is None or saved.latest!=revision: raise FileNotFoundError("Saved revision unavailable.")
            self.json(saved.summary(),201); return
        if method=="POST" and action=="context":
            if u.query: raise InputError("Use JSON fields for project context, not query options.")
            self.context_edit(pid,project); return
        if method=="POST" and action=="layer-locks":
            if u.query: raise InputError("Use JSON fields for layer locks, not query options.")
            self.layer_lock_edit(pid,project); return
        if method=="POST" and action=="rules":
            if u.query: raise InputError("Use JSON fields for project rules, not query options.")
            self.rules_edit(pid,project); return
        if method=="POST" and action in ("chat/propose","chat/apply"):
            if u.query: raise InputError("Use JSON fields for project chat, not query options.")
            self.chat_edit(pid,project,action); return
        if method=="POST" and action and (action=="partitions" or action.startswith("partitions/")):
            body=self.get_json(unique_keys=True)
            target=integer(body.get("revision"),"revision")
            with LOCK:
                head=read_project_revision(self.server.data,pid)
                n=head["revision"]
                if target!=n:
                    self.json({"error":"Current revision has changed. Reload before editing.","revision":n},409); return
                require_structural_edits(head["model"])
                old=read_rev(project,n)
                model,op,registry=partition_edit(old,action,body)
                result=commit(project,{**old,"model":model,"revision":n+1,"operation":op,"partition_registry":registry})
                self.json(capabilities(result),201); return
        if method=="POST" and action in ("dxf-interior/propose","dxf-interior/apply"):
            if u.query: raise InputError("Use the reviewed JSON fields for DXF partition selection.")
            self.dxf_interior_review(pid,project,action=="dxf-interior/apply"); return
        if method=="POST" and action in ("underlay/propose","underlay/apply"):
            if u.query: raise InputError("Supply the control outline in the reviewed JSON request.")
            self.courtyard_underlay(pid,project,action=="underlay/apply"); return
        if method=="POST" and action in ("restore/propose","restore/apply"):
            if u.query: raise InputError("Supply restore revisions in the reviewed JSON request, not query options.")
            self.courtyard_restore(pid,project,action=="restore/apply"); return
        if method=="POST" and action in ("edit","plan","restore"):
            body=self.get_json()
            target=integer(body.get("revision"),"revision")
            with LOCK:
                head=read_project_revision(self.server.data,pid)
                n=head["revision"]
                require_structural_edits(head["model"])
                active=policy_for(head)
                if action in ("edit","plan"):
                    if target!=n:
                        self.json({"error":"Current revision has changed. Reload before editing.","revision":n},409); return
                    require_exterior_editable(active)
                    old=read_rev(project,n)
                    if action=="plan":
                        name,delta=parse_move(body.get("instruction"),head["model"])
                    else:
                        name,delta=body.get("opening"),body.get("delta_mm")
                    model,op=opening_edit(head,name,delta)
                    if action=="plan":
                        self.json({"revision":n,"operation":op,"committed":False})
                        return
                else:
                    historic=read_project_revision(self.server.data,pid,target)
                    require_restore_allowed(active,head["model"],historic["model"])
                    latest=read_rev(project,n)
                    old=read_rev(project,target)
                    # A restore restores geometry, not permission to reuse IDs
                    # already present or removed in another revision.
                    old.pop("partition_registry",None)
                    for registry in (door_aperture.REGISTRY,rect_window_aperture.REGISTRY):
                        old.pop(registry,None)
                        if registry in latest:
                            old[registry]=latest[registry]
                    old.pop("design_context",None)
                    if "design_context" in latest:
                        old["design_context"]=context_for(head)
                    if "partition_registry" in latest:
                        old["partition_registry"]=latest["partition_registry"]
                    model=historic["model"]
                    op={"type":"restore","restored_from":target}
                result=commit(project,{**old,"model":model,"revision":n+1,"operation":op,"policy":active})
                self.json(capabilities(result),201); return
        raise FileNotFoundError("Route not found.")
    def handle_request(self,method):
        # Prevent DNS-rebinding of a loopback-only service.
        host=self.headers.get("Host","").rsplit(":",1)[0]
        if host not in ("localhost","127.0.0.1","[::1]"):
            self.json({"error":"Use the loopback URL."},403); return
        try:
            scoped=re.match(r"^/api/projects/([0-9a-f]{32})(?:/|$)",urlsplit(self.path).path)
            if scoped:
                lane=int(scoped[1][:6],16)%len(PROJECT_REQUEST_LOCKS)
                with PROJECT_REQUEST_LOCKS[lane]:
                    self.dispatch(method)
            else:self.dispatch(method)
        except six_authority.CommitOutcomeUnknown as exc: self.json({"error":str(exc)},409)
        except (north_split_store._BadRecord,five_room_followon_store.LineageError): self.json({"error":"Saved revision is unavailable."},404)
        except InputError as exc: self.json({"error":str(exc)},422)
        except FileNotFoundError: self.json({"error":"Resource not found."},404)
        except (BrokenPipeError, ConnectionResetError): return
        except Exception as exc:
            self.log_error("Request failed (%s)",type(exc).__name__)
            self.json({"error":"The operation failed. The last valid revision is unchanged."},500)
    def do_GET(self): self.handle_request("GET")
    def do_POST(self): self.handle_request("POST")

def main():
    global CORRIDOR_PREVIEW_ENABLED,LOCKED_LAYOUT_ENABLED,NORTH_SIX_ENABLED,SIX_SAVE_ENABLED,NORTH_COMPOSER_ENABLED,SIX_SUGGESTION_ENABLED,SIX_DXF_ENABLED,SIX_A3_ENABLED,SIX_IFC_ENABLED,OPENINGS_CSV_ENABLED
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--host",choices=["127.0.0.1","localhost"],default="127.0.0.1")
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--data",type=Path,default=APP/"data")
    p.add_argument("--enable-scan-ruler",action="store_true",
                   help="Enable the isolated read-only scan reference tool at /ruler.")
    p.add_argument("--enable-measured-composite-save",action="store_true",
                   help="Enable the private measured six-room Save; loopback only.")
    p.add_argument("--enable-openings-csv",action="store_true",
                   help="Export saved plain rectangular shell opening dimensions as CSV.")
    p.add_argument("--enable-six-room-ifc",action="store_true",
                   help="Enable IFC4 concept export only for original terminal six-room saves (requires IfcOpenShell).")
    p.add_argument("--enable-locked-corridor-preview",action="store_true",
                   help="Preview one precisely measured three-room corridor in an eligible locked shell.")
    p.add_argument("--enable-locked-layout-preview",action="store_true",
                   help="Preview and download an unsaved two-room STEP on a newly locked rectangular brief.")
    p.add_argument("--enable-six-room-plan-a3",action="store_true",
                   help="Opt in to one native measured 1:50 A3 plan for eligible saved six-room revisions.")
    p.add_argument("--enable-six-room-plan-dxf",action="store_true",
                   help="Opt in to the measured six-room derived DXF on local saved revisions.")
    p.add_argument("--enable-north-room-composer",action="store_true",
                   help="Enable private exact-sentence previews for eligible saved North rooms.")
    p.add_argument("--enable-balanced-six-room-suggestion",action="store_true",
                   help="Enable private, reviewed measured North+West draft prefills.")
    p.add_argument("--enable-six-room-north-move",action="store_true",
                   help="Separate local six-room consent and single North divider movement.")
    args=p.parse_args()
    NORTH_SIX_ENABLED=args.enable_six_room_north_move
    SIX_SAVE_ENABLED=args.enable_measured_composite_save
    SIX_IFC_ENABLED=args.enable_six_room_ifc
    OPENINGS_CSV_ENABLED=args.enable_openings_csv
    CORRIDOR_PREVIEW_ENABLED=args.enable_locked_corridor_preview
    LOCKED_LAYOUT_ENABLED=args.enable_locked_layout_preview
    SIX_A3_ENABLED=args.enable_six_room_plan_a3
    SIX_DXF_ENABLED=args.enable_six_room_plan_dxf
    SIX_SUGGESTION_ENABLED=args.enable_balanced_six_room_suggestion
    NORTH_COMPOSER_ENABLED=args.enable_north_room_composer
    try:
        with writable_store(args.data, parents=True) as store:
            six_access.recover_at_start(store)
            with Server((args.host,args.port),Handler) as server:
                server.data=store
                server.scan_ruler_enabled=args.enable_scan_ruler
                print(f"Studio CAD at http://{args.host}:{server.server_port}",flush=True)
                server.serve_forever()

    except (ValueError,OSError) as exc:
        p.error(str(exc))

if __name__=="__main__":
    main()
