"""Typed courtyard protection over exact per-solid construction inputs."""
from intake import InputError

GROUPS={"enclosure":"Enclosure","walk":"Walk walls & canopy"}


def target(raw):
    if (not isinstance(raw,dict) or raw.keys()!={"kind","id"}
            or raw["kind"] not in ("layer","group") or not isinstance(raw["id"],str)
            or not 1<=len(raw["id"])<=80):
        raise InputError("Specify one exact active layer or supported group.")
    return raw["kind"],raw["id"]


def catalog(model):
    from model import layer_catalog, is_courtyard
    if not is_courtyard(model):
        return {}
    return {**{("layer",r["id"]):r["label"] for r in layer_catalog(model)},
            **{("group",key):label for key,label in GROUPS.items()}}


def normalized(model,records):
    if not isinstance(records,list) or len(records)>34:
        raise InputError("Invalid saved layer locks.")
    keys=[target(r) for r in records]
    allowed=catalog(model) if keys else {}
    if len(set(keys))!=len(keys) or any(key not in allowed for key in keys):
        raise InputError("Layer lock target is not active in this project.")
    return [{"kind":kind,"id":ident} for kind,ident in sorted(keys)]


def coverage(model,key):
    from window_assembly import layer_id
    from courtyard_glazing import pane_ids
    kind,ident=key
    physical={r[1] for r in catalog(model) if r[0]=="layer"}
    if kind=="group":
        if ident=="walk":
            return {n for n in physical if n.startswith(("walk_wall_","canopy_"))}
        members={n for n in physical if n.startswith("outside_")} if ident=="enclosure" else set()
    else:
        members={ident} if ident in physical else set()
    hosts={w["id"]:w["host"] for w in model.get("windows",[])}
    for row in model.get("window_assemblies",[]):
        mark=row["opening"]
        if hosts[mark] in members:
            members.add(layer_id(mark))
            members.update(set(pane_ids(mark)) & physical)
    # Locking the frame itself also protects its attached panes.
    for row in model.get("glazing",[]):
        mark=row["opening"]
        if layer_id(mark) in members:
            members.update(set(pane_ids(mark)) & physical)
    return members


def describe(model,active,layers):
    allowed=catalog(model)
    locked={target(item) for item in active}
    definitions=[{"kind":k,"id":i,"label":label,"locked":(k,i) in locked}
                 for (k,i),label in allowed.items()]
    protections={key:coverage(model,key) for key in locked}
    rows=[]
    for row in layers:
        layer=row["id"]
        rows.append({**row,"protection":{"direct":("layer",layer) in locked,"inherited":[
            {"kind":k,"id":i,"label":allowed[k,i]} for (k,i),members in sorted(protections.items())
            if (k,i)!=("layer",layer) and layer in members]}})
    return definitions,rows


def _recipes(model):
    from courtyard_ring import validate_graph
    from courtyard_frame import validated_frames
    from courtyard_glazing import pane_specs
    from courtyard_roof import roof_specs
    from window_assembly import layer_id
    m=validate_graph(model)
    h=m["input"]["dimensions_mm"]["wall_height"]
    holes={w["id"]:[] for w in m["walls"]}
    for p in m["portals"]:
        lo,hi=p["station_mm"]
        holes[p["host"]].append((p["axis"],lo,hi,0,p["height_mm"]))
    for w in m.get("windows",[]):
        c,half=w["center_mm"],w["width_mm"]/2
        holes[w["host"]].append((w["axis"],c-half,c+half,w["sill_mm"],w["sill_mm"]+w["height_mm"]))
    layers={w["id"]:(w["rect_mm"],h,sorted(holes[w["id"]])) for w in m["walls"]}
    layers.update({p["id"]:(p["rect_mm"],p["bottom_mm"],p["thickness_mm"]) for p in m["panels"]})
    layers.update({layer_id(f["opening"]):(host["wall"],geom) for f,host,geom,_ in validated_frames(m)})
    layers.update(pane_specs(m))
    if m.get("room_roof"):
        layers.update({r["id"]:(r["xy"],r["bottom"],r["plane"],r["thickness_mm"]) for r in roof_specs(m).values()})
    if "interior_screen" in m:
        from courtyard_interior import LAYER, screen_rect
        p=m["interior_screen"]
        d=p.get("passage")
        layers[LAYER]=(screen_rect(p),p["height_mm"],None if d is None else
                       (p["axis"],d["station_mm"],d["width_mm"],d["height_mm"]))
    if set(layers)!={i for k,i in catalog(m) if k=="layer"}:
        raise InputError("Could not verify every named layer while protection is active.")
    return layers


def changed_layer_ids(before,after):
    a,b=_recipes(before),_recipes(after)
    return {k for k in a.keys()|b.keys() if k not in a or k not in b or a[k]!=b[k]}


def require_editable(before,after,active):
    if not active or before==after:
        return
    changed=changed_layer_ids(before,after)
    conflicts=[]
    names=catalog(before)
    for r in active:
        key=target(r)
        hit=changed & (coverage(before,key)|coverage(after,key))
        if hit:
            conflicts.append(names[key]+": "+", ".join(sorted(hit)))
    if conflicts:
        raise InputError("Protected layers would change. Unlock the controlling layer or group first ("+"; ".join(conflicts)+").")
