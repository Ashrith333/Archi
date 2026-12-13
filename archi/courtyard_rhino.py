"""Native Rhino B-rep reconstruction and readback for reviewed courtyard layers."""
from intake import InputError


ROOM_ROOF_SUPPORTED = True
INTERIOR_SCREEN_SUPPORTED = True
ROOM_LINK_SUPPORTED = True
OFFSET_COURT_SUPPORTED = True


def build_brep(r, graph, name):
    if name.startswith("roof_"):
        from courtyard_roof import native_rhino, roof_specs
        spec = roof_specs(graph).get(name) if graph.get("room_roof") else None
        if spec is None:
            raise InputError("The requested native room roof wing is absent.")
        return native_rhino(r, spec)
    if name.startswith("glazing_"):
        from courtyard_glazing import pane_specs
        spec=pane_specs(graph).get(name)
        if spec is None:
            raise InputError("The requested native glazing pane is absent.")
        (x,y,z),(w,d,h)=spec
        profile=r.PolylineCurve([r.Point3d(a,b,0) for a,b in ((0,0),(w,0),(w,d),(0,d),(0,0))])
        ext=r.Extrusion.Create(profile,r.Plane.WorldXY,h,True)
        pane=ext.ToBrep(True) if ext is not None else None
        if pane is None or not pane.Transform(r.Transform.Translation(x,y,z)):
            raise InputError("Could not construct the native Rhino glazing pane.")
        return pane
    if name.startswith("assembly_"):
        return _frame_brep(r,graph,name)
    inner=[]
    panel=next((p for p in graph["panels"] if p["id"]==name),None)
    if panel is not None:
        x,y,X,Y=panel["rect_mm"]
        plane=r.Plane(r.Point3d(x,y,panel["bottom_mm"]),r.Vector3d(1,0,0),r.Vector3d(0,1,0))
        rise=panel["thickness_mm"]
        profile=((0,0),(X-x,0),(X-x,Y-y),(0,Y-y))
    else:
        screen=graph.get("interior_screen") if name=="partition_p01" else None
        if screen:
            from courtyard_interior import screen_rect
            x,y,X,Y=screen_rect(screen)
            horizontal=screen["axis"]=="x"
            door=screen.get("passage")
            portal={"station_mm":[door["station_mm"]-door["width_mm"]/2,door["station_mm"]+door["width_mm"]/2],
                    "height_mm":door["height_mm"]} if door else None
        else:
            wall=next((w for w in graph["walls"] if w["id"]==name),None)
            if wall is None:
                raise InputError("A requested Rhino layer is absent from this courtyard revision.")
            x,y,X,Y=wall["rect_mm"]
            portal=next((p for p in graph["portals"] if p["host"]==name),None)
            horizontal=(portal["axis"]=="x") if portal is not None else X-x>=Y-y
        if horizontal:
            # Profile Y is vertical Z, so positive extrusion moves south.
            plane=r.Plane(r.Point3d(x,Y,0),r.Vector3d(1,0,0),r.Vector3d(0,0,1))
            start,span,rise=x,X-x,Y-y
        else:
            # Profile Y is vertical Z, so positive extrusion moves east.
            plane=r.Plane(r.Point3d(x,y,0),r.Vector3d(0,1,0),r.Vector3d(0,0,1))
            start,span,rise=y,Y-y,X-x
        height=screen["height_mm"] if screen else graph["input"]["dimensions_mm"]["wall_height"]
        profile=[(0,0)]
        if portal is not None:
            a,b=(u-start for u in portal["station_mm"])
            h=portal["height_mm"]
            profile.extend(((a,0),(a,h),(b,h),(b,0)))
        profile.extend(((span,0),(span,height),(0,height)))
        for row in graph.get("windows",()):
            if row["host"]!=name:
                continue
            center=row["center_mm"]-start
            a,b=center-row["width_mm"]/2,center+row["width_mm"]/2
            sill,head=row["sill_mm"],row["sill_mm"]+row["height_mm"]
            # Opposite winding to the outer cap profile: an exact through-void.
            inner.append(((a,sill),(a,head),(b,head),(b,sill)))
    curve=r.PolylineCurve([r.Point3d(u,v,0) for u,v in (*profile,profile[0])])
    ext=r.Extrusion.Create(curve,r.Plane.WorldXY,rise,True)
    if ext is not None and any(not ext.AddInnerProfile(r.PolylineCurve(
            [r.Point3d(u,v,0) for u,v in (*loop,loop[0])])) for loop in inner):
        raise InputError(f"Could not retain a native Rhino window void for {name}.")
    brep=ext.ToBrep(True) if ext is not None else None
    if brep is None or not brep.Transform(r.Transform.PlaneToPlane(r.Plane.WorldXY,plane)):
        raise InputError(f"Could not construct the native Rhino B-rep for {name}.")
    return brep


def _frame_brep(r,graph,name):
    from courtyard_frame import validated_frames
    from window_assembly import layer_id

    match=next((row for row in validated_frames(graph) if layer_id(row[0]["opening"])==name),None)
    if match is None:
        raise InputError("A requested Rhino frame is absent from this courtyard revision.")
    _,host,geometry,info=match
    u,n,z,w,d,h,panes=geometry
    pw,ph=info["pane_width_mm"],info["pane_height_mm"]
    if host["wall"] in ("north","south"):
        position,axis=(u,n+d,z),(1,0,0)
    else:
        position,axis=(n,u,z),(0,1,0)
    plane=r.Plane(r.Point3d(*position),r.Vector3d(*axis),r.Vector3d(0,0,1))

    def curve(loop):
        return r.PolylineCurve([r.Point3d(a,b,0) for a,b in (*loop,loop[0])])

    ext=r.Extrusion.Create(curve(((0,0),(w,0),(w,h),(0,h))),r.Plane.WorldXY,d,True)
    if ext is None or len(panes)!=6:
        raise InputError("Could not construct the closed courtyard frame profile.")
    for a,b in panes:
        a,b=a-u,b-z
        if not ext.AddInnerProfile(curve(((a,b),(a,b+ph),(a+pw,b+ph),(a+pw,b)))):
            raise InputError("Could not retain a native Rhino pane void.")
    brep=ext.ToBrep(True)
    if brep is None or not brep.Transform(r.Transform.PlaneToPlane(r.Plane.WorldXY,plane)):
        raise InputError("Could not position the native Rhino timber-grid frame.")
    return brep


def check_readback(r, geometry, canonical, name):
    """Match straight boundary edges to the canonical OCCT solid (millimetres)."""
    if (not isinstance(geometry,r.Brep) or not geometry.IsValid or not geometry.IsSolid
            or geometry.SolidOrientation!=r.BrepSolidOrientation.Outward):
        raise InputError(f"Rhino readback lacks a valid outward courtyard solid for {name}.")
    if len(geometry.Faces)!=len(canonical.Faces()) or any(not face.IsPlanar(1e-6) for face in geometry.Faces):
        raise InputError(f"Rhino readback changed the exact courtyard faces for {name}.")
    native=list(geometry.Edges)
    source=canonical.Edges()
    if len(native)!=len(source) or any(not edge.IsLinear(1e-6) for edge in native):
        raise InputError(f"Rhino readback changed the exact courtyard edges for {name}.")

    def point(p):
        return (p.X,p.Y,p.Z)

    def nearby(a,b):
        return all(abs(u-v)<=1e-5 for u,v in zip(a,b))

    for edge in source:
        a,b=(corner.toTuple() for corner in edge.Vertices())
        candidates=[]
        for i,target in enumerate(native):
            c,d=point(target.PointAtStart),point(target.PointAtEnd)
            if (nearby(a,c) and nearby(b,d)) or (nearby(a,d) and nearby(b,c)):
                candidates.append(i)
        if len(candidates)!=1:
            raise InputError(f"Rhino readback did not retain the canonical courtyard boundary for {name}.")
        native.pop(candidates[0])
