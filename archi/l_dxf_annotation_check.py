"""Read-only diagnosis of a declared, plain TEXT annotation layer."""
import re
from hashlib import sha256
import json

import dxf_inspection as src
from dxf_shell_review import _bytes
from intake import InputError

TEXT_CODES={1,5,8,10,20,30,40,41,50,51,62,67,71,72,73,100,210,220,230,330,410}
PLAIN=re.compile(r"[A-Za-z0-9 .,;:_()+'/-]{1,120}")


def check(body):
    if not isinstance(body,dict) or set(body)!={"dxf_base64","annotation_layer"}:
        raise InputError("Supply the exact DXF and one reviewer-declared annotation layer.")
    name=body["annotation_layer"]
    if not isinstance(name,str) or not src._NAME.fullmatch(name):
        raise InputError("Name one exact annotation-only layer.")
    data=_bytes(body["dxf_base64"])
    sections=src._sections(data)
    unit=src._int(src._required_header(sections["HEADER"],"$INSUNITS",70))
    if unit not in src.UNITS:
        raise InputError("Explicit source units are required; no units are inferred.")
    _,factor=src.UNITS[unit]
    layers,blocks=src._tables(sections["TABLES"])
    layer=layers.get(name.casefold())
    if layer is None or layer["name"]!=name or layer["source_off"] or layer["source_frozen"]:
        raise InputError("Name one exact, visible and thawed annotation-only layer.")
    records=list(src._records(sections["ENTITIES"]))
    if not 1<=len(records)<=src.MAX_ENTITIES:
        raise InputError("Annotation check requires 1 to 250 model-space entities.")
    labels=[]
    geometry=[]
    handles=set()
    for i,(kind,tags) in enumerate(records,1):
        handle=src._one(tags,5).upper()
        key=src._one(tags,8).casefold()
        row=layers.get(key)
        if (row is None or row["source_off"] or row["source_frozen"] or not src._HEX.fullmatch(handle) or handle in handles
            or src._int(src._one(tags,60,"0"))!=0 or src._int(src._one(tags,62,"256"))<0
            or src._int(src._one(tags,67,"0"))!=0 or src._one(tags,410,"Model").casefold()!="model"
            or src._one(tags,330).upper()!=blocks["*model_space"]):
            raise InputError("Every entity must use a declared visible layer and unique model-space handle.")
        handles.add(handle)
        if key!=name.casefold():
            if kind not in src.FORMATS:
                raise InputError("Unselected layers must contain only supported linework; other text, blocks and dimensions are unresolved.")
            geometry.append((kind,tags))
            continue
        if kind!="TEXT" or any(c not in TEXT_CODES for c,v in tags):
            raise InputError("The declared layer must contain plain TEXT only, not mixed geometry, MTEXT, blocks or dimensions.")
        subclasses=[v for c,v in tags if c==100]
        if subclasses!=["AcDbEntity","AcDbText","AcDbText"] or not PLAIN.fullmatch(src._one(tags,1)):
            raise InputError("Only simple unformatted ASCII TEXT is supported by this diagnosis.")
        for c in {c for c,_ in tags}-{100}:
            src._one(tags,c)
        for c in (10,20,30,40,41,50,51,210,220,230):
            default={41:"1",230:"1"}.get(c,"0") if c not in (10,20,40) else None
            n=src._decimal(src._one(tags,c,default))
            if abs(n*(factor if c in (10,20,30,40) else 1))>src.MAX_MM or (c in (40,41) and n<=0) or (c in (30,210,220) and n!=0) or (c==230 and n!=1):
                raise InputError("TEXT must be bounded, nondegenerate and in the visible XY model plane.")
        if any(src._int(src._one(tags,c,"0"))!=0 for c in (71,72,73)):
            raise InputError("Only plain, left-baseline TEXT is supported by this diagnosis.")
        labels.append({"index":i,"handle":handle,"record_sha256":sha256(json.dumps([kind,tags],separators=(",",":")).encode("ascii")).hexdigest()})
    if not labels:
        raise InputError("The declared annotation-only layer has no supported TEXT records.")
    # Validate the remaining linework in memory only. No byte sequence, contour
    # pick, authority, or review token for a derived file can leave this check.
    doc=[]
    for section,tags in sections.items():
        doc.extend([(0,"SECTION"),(2,section)])
        if section=="ENTITIES":
            for kind,row in geometry:
                doc.append((0,kind));doc.extend(row)
        else:
            doc.extend(tags)
        doc.append((0,"ENDSEC"))
    doc.append((0,"EOF"))
    report=src.inspect("\n".join(str(v) for row in doc for v in row).encode("ascii")+b"\n")
    inventory={"layer":name,"entities":labels}
    return {"kind":"measured-l-annotation-layer-evidence","committed":False,"geometry_review_available":False,
            "original_sha256":sha256(data).hexdigest(),"source_length_unit":report["original_units"],
            "dxf_version":report["version"],"linework_count":report["entity_count"],
            "annotation_count":len(labels),"inventory":inventory,
            "inventory_sha256":sha256(json.dumps(inventory,sort_keys=True,separators=(",",":")).encode("ascii")).hexdigest()}
