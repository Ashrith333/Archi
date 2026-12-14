"""V4 locked DXF import + zero to three exact V13 doorway operations.
Call under app.LOCK and lease. Trust R1 unless supplied original DXF bytes.
No signatures, asset readback, revision publication or CAS implemented here.
"""
import hashlib
import json
import math

from intake import InputError


def _need(ok):
    if not ok:
        raise InputError("Expected locked V4 import and at most three exact doorway edits.")


def _same(x, y):
    # Unlike dict equality, True, 1 and 1.0 are distinct.
    def pack(obj):
        return json.dumps(obj, sort_keys=True, allow_nan=False, separators=(',', ':'))
    _need(pack(x) == pack(y))


def _volume(m):
    L,D,T,H,S = (m[k] for k in ('length','depth','thickness','height','slab'))
    volume=L*D*S + 2*T*(L+D-2*T)*H
    volume-=sum(T*o['width']*o['height'] for o in m['openings'])
    for p in m['partitions']:
        d=p['doorway']
        volume+=p['thickness']*((p['end']-p['start'])*p['height']-d['width']*d['height'])
    return volume


def _initial(pid, doc, source_bytes):
    import project_library as lib
    m=doc['model']
    _need(set(m)=={'length','depth','thickness','height','slab','openings','partitions'})
    src=lib._source(doc['source'],m,include_provenance=True)
    _need(src['kind']=='dxf' and set(src)=={'kind','sha256','dxf'}
          and src['dxf']['profile']=='ARCHI ENVELOPE V4'
          and lib.partition_profile(m['partitions'])==4)
    unit=src['dxf']['source_length_unit']
    _need(type(src['dxf']['mm_per_source_unit']) is float)
    for group in ('openings','partitions'):
        marks=[item['id'] for item in m[group]]
        _need(marks==sorted(marks))
    planner='Deterministic ASCII DXF Envelope V4 import'
    warnings=[
        f"DXF coordinates and declared elevations normalized from {unit} to mm.",
        "Exterior southwest is WCS (0,0); finished floor and slab top are Z=0.",
        "Opening width and centerline come from the LINE endpoints; host, height, and sill are explicit notes.",
        "Interior partitions and doorway gaps come from native LINE markers and matching explicit height/thickness/host notes.",
        "An explicit perpendicular branch meets the spanning divider and the exterior at exact faces; no room names or door leaves are inferred.",
    ]
    if source_bytes is not None:
        from dxf_import import parse_dxf
        _need(type(source_bytes) is bytes and hashlib.sha256(source_bytes).hexdigest()==src['sha256'])
        parsed, w, p, dx=parse_dxf(source_bytes,include_provenance=True)
        _same([parsed,w,p,dx],[m,warnings,planner,src['dxf']])
    return dict(id=pid, revision=1, model=m, source=src, warnings=warnings,
                policy={'exterior_locked':True},planner=planner,operation={'type':'import'})


def _next(prev, op):
    from app import partition_edit
    _need(op['type']=='partition_doorway_move')
    chat='origin' in op
    if chat:
        _need(type(op['delta_mm']) is float)
    position={'delta_mm':op['delta_mm']} if chat else {'center_mm':op['to_mm']}
    model,operation,registry=partition_edit(prev,'partitions/'+op['partition_id']+'/doorway',
                                            dict(revision=prev['revision'],**position))
    out=dict(prev,revision=prev['revision']+1,model=model,operation=operation)
    if chat:
        operation['origin']='chat'
    else:
        out['partition_registry']=registry
    return out


def _read(project,pid,revision,*,head,source_bytes):
    import project_library as lib
    _need(type(revision) is int and 1<=revision<=4)
    lib._require_id(pid)
    pointer=lib._current(project)
    _need(pointer==revision if head else pointer>=revision)
    for n in range(1,revision+1):
        with lib._directory('revision-'+str(n),project) as folder:
            raw,_=lib._read_regular(folder,'revision.json',lib._MAX_MANIFEST)
        doc=json.loads(raw.decode('utf8'),object_pairs_hook=lib._pairs,parse_constant=lib._constant)
        # Refuse recursive shift ancestry before entering archive validation.
        _need(doc['operation']['type']==('import' if n==1 else 'partition_doorway_move'))
        checked,_=lib._manifest(project,pid,n,include_provenance=True)
        for key in ('id','revision','model','policy','checks','operation','source'):
            _same(doc[key],checked[key])
        expected=_initial(pid,doc,source_bytes) if n==1 else _next(prev,doc['operation'])
        volume=doc['checks']['volume_mm3']
        _need(type(volume) is float and math.isclose(volume,_volume(expected['model']),
                                                    rel_tol=1e-12,abs_tol=1e-5))
        expected['checks']={'solids':7,'volume_mm3':volume}
        _same(doc,expected)
        prev=expected
    _need(lib._current(project)==pointer)
    return prev


_BAD=(ValueError,KeyError,TypeError,AttributeError,OverflowError,RecursionError,IndexError)


def verified_prefix(project,pid,revision,*,source_bytes=None):
    """Read-only archive replay on a pinned open project dir FD. NEVER for edits."""
    try:
        return _read(project,pid,revision,head=False,source_bytes=source_bytes)
    except _BAD as exc:
        raise InputError("Cannot verify archived V4 doorway history.") from exc


def verified_head(root,pid,revision,*,source_bytes=None):
    """Mutable entry point pins both current pointer reads to supplied revision."""
    import project_library as lib
    lib._require_id(pid)
    try:
        with lib._root(root) as store, lib._directory(pid,store) as project:
            return _read(project,pid,revision,head=True,source_bytes=source_bytes)
    except _BAD as exc:
        raise InputError("Cannot verify current V4 doorway history.") from exc

