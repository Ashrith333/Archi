"""Plain rectangular shell openings. Only accept read_project_revision output.
Caller must enforce the ordinary (non-split) lineage and explicit revision.
No title, brief, path, untyped label, original file or arbitrary text exported.
"""
import csv
import io
import math
import re
from decimal import Context, Decimal, localcontext

HEADER = ('profile','project_ref','revision','source_kind','mark','host_wall',
          'station_datum','center_mm','jamb_min_mm','jamb_max_mm','width_mm',
          'base_above_ffl_mm','head_above_ffl_mm','height_mm')
DIMS = ('length','depth','thickness','height','slab')
FIELDS = ('center','width','base','height')

def require(ok):
    if not ok:
        raise ValueError('Requires a validated, explicitly selected plain rectangular revision with unfilled exterior openings.')

def mm(n):
    require(type(n) in (int,float) and 0<=n<1000000 and math.isfinite(n))
    return Decimal(str(n)) if n else Decimal(0)

def schedule(doc, *, project, revision):
    require(type(project) is str and re.fullmatch('[a-f0-9]{32}',project) and
            type(revision) is int and 1<=revision<=99999999999)
    require(type(doc) is dict and doc.get('id')==project and type(doc.get('revision')) is int
            and doc['revision']==revision and type(doc.get('current_revision')) is int
            and revision<=doc['current_revision']<=99999999999)
    src=doc.get('source')
    require(type(src) is dict and src.get('kind') in ('pdf','dxf','ifc'))
    m=doc.get('model')
    require(type(m) is dict and set(m)=={*DIMS,'openings'} and
            type(m['openings']) is list and 1<=len(m['openings'])<=60)
    out=io.StringIO(newline='')
    writer=csv.writer(out,lineterminator='\r\n')
    writer.writerow(HEADER)
    rows={}
    with localcontext(Context(prec=350)):
        length,depth,t,h,slab=(mm(m[k]) for k in DIMS)
        require(min(t,h,slab)>0 and min(length,depth)>2*t)
        for o in m['openings']:
            require(type(o) is dict and set(o)=={'id','wall',*FIELDS})
            key,wall=o['id'],o['wall']
            require(type(key) is str and re.fullmatch('[DW][0-9]{1,4}',key) and key not in rows)
            require(wall in ('north','south','west','east'))
            c,w,b,y=(mm(o[k]) for k in FIELDS)
            lo,hi,top=c-w/2,c+w/2,b+y
            along_x=wall in ('north','south')
            require(t<lo<hi<(length if along_x else depth)-t and b<top<h)
            for other,_,_,left,right,_,low,high,_ in rows.values():
                require(other!=wall or hi<left or lo>right or top<low or b>high)
            rows[key]=(wall,'west_to_east' if along_x else 'south_to_north',c,lo,hi,w,b,top,y)
    for key,(wall,axis,*dims) in sorted(rows.items()):
        writer.writerow(('archi_exterior_openings_v1','project_'+project,revision,src['kind'],
                         key,wall,axis,*(format(v,'f') for v in dims)))
    return out.getvalue().encode('utf-8')
