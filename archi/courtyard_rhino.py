"""Native Rhino B-rep reconstruction and readback for reviewed courtyard layers."""
from intake import InputError


def build_brep(r, graph, name):
    if graph.get("window_assemblies"):
        raise InputError("Courtyard Rhino export does not yet represent window framing.")
    inner=[]
    panel=next((p for p in graph["panels"] if p["id"]==name),None)
    if panel is not None:
        x,y,X,Y=panel["rect_mm"]
        plane=r.Plane(r.Point3d(x,y,panel["bottom_mm"]),r.Vector3d(1,0,0),r.Vector3d(0,1,0))
        rise=panel["thickness_mm"]
        profile=((0,0),(X-x,0),(X-x,Y-y),(0,Y-y))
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
        height=graph["input"]["dimensions_mm"]["wall_height"]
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
