"""Native IFC4 representation for the exact, concept-only four-wing room roof."""
import math

from intake import InputError

ROOF_TAG = 'courtyard_room_roof'
ROOF_LABEL = 'Four-wing concept room roof; structure and drainage not verified'


def wing_specs(model):
    if not model.get('room_roof'):
        return {}
    from cadquery import Vector
    from courtyard_roof import roof_specs

    result = {}
    for tag, spec in roof_specs(model).items():
        first, second = spec['bottom'][:2]
        dx, dy, _ = spec['plane']
        n = Vector(-dx, -dy, 1).normalized()
        u = (Vector(*second) - Vector(*first)).normalized()
        v = n.cross(u)
        p = Vector(*first)
        offsets = (Vector(*xyz) - p for xyz in spec['bottom'])
        outline = tuple((u.dot(q), v.dot(q)) for q in offsets)
        result[tag] = (first, u.toTuple(), v.toTuple(), n.toTuple(), outline, (u.z, v.z, n.z),
                       spec['thickness_mm'])
    return result


def write_roof(wings, e, root, place, storey, body):
    parent = root('IfcRoof', name=ROOF_TAG, Tag=ROOF_TAG, PredefinedType='USERDEFINED',
                  ObjectType=ROOF_LABEL, Description=ROOF_LABEL, ObjectPlacement=place(storey.ObjectPlacement))

    def point(coords):
        return e('IfcCartesianPoint', Coordinates=tuple(map(float, coords)))

    def direction(ratios):
        return e('IfcDirection', DirectionRatios=tuple(map(float, ratios)))

    leaves = []
    for tag, (pos, u, v, n, outline, sweep_dir, depth) in wings.items():
        poly = e('IfcPolyline', Points=[point(p) for p in (*outline, outline[0])])
        profile = e('IfcArbitraryClosedProfileDef', ProfileType='AREA', OuterCurve=poly)
        solid = e('IfcExtrudedAreaSolid', SweptArea=profile, Position=e('IfcAxis2Placement3D', Location=point((0, 0, 0))),
                  ExtrudedDirection=direction(sweep_dir), Depth=float(depth))
        axis = e('IfcAxis2Placement3D', Location=point(pos), Axis=direction(n), RefDirection=direction(u))
        placement = e('IfcLocalPlacement', PlacementRelTo=parent.ObjectPlacement, RelativePlacement=axis)
        shape = e('IfcShapeRepresentation', ContextOfItems=body, RepresentationIdentifier='Body',
                  RepresentationType='SweptSolid', Items=[solid])
        leaves.append(root('IfcSlab', name=tag, Tag=tag, PredefinedType='ROOF', ObjectPlacement=placement,
                           Representation=e('IfcProductDefinitionShape', Representations=[shape])))
    root('IfcRelAggregates', name='Courtyard concept room roof wings', RelatingObject=parent, RelatedObjects=leaves)
    return parent


def verify_roof(tags, wings, storey, equal, same_wire):
    from ifcopenshell.util.placement import get_axis2placement, get_local_placement

    parent = tags[ROOF_TAG]
    groups = parent.IsDecomposedBy
    place = parent.ObjectPlacement
    transform = get_local_placement(place)
    identity = (1, 0, 0, 0, 1, 0, 0, 0, 1)
    if (not parent.is_a('IfcRoof') or parent.PredefinedType != 'USERDEFINED'
            or parent.ObjectType != ROOF_LABEL or parent.Description != ROOF_LABEL or parent.Representation is not None
            or place.PlacementRelTo.id() != storey.ObjectPlacement.id() or not equal(transform[:3, 3], (0, 0, 0))
            or not equal(transform[:3, :3].flatten(), identity) or len(groups) != 1
            or len(groups[0].RelatedObjects) != 4 or {leaf.Tag for leaf in groups[0].RelatedObjects} != set(wings)):
        raise InputError('IFC courtyard readback changed the room-roof aggregate.')
    for tag, (pos, u, v, n, outline, sweep_dir, depth) in wings.items():
        leaf = tags[tag]
        body, = leaf.Representation.Representations
        solid, = body.Items
        profile = solid.SweptArea
        transform = get_local_placement(leaf.ObjectPlacement)
        sweep = get_axis2placement(solid.Position)
        if (not leaf.is_a('IfcSlab') or leaf.PredefinedType != 'ROOF' or len(leaf.Decomposes) != 1
                or leaf.Decomposes[0].id() != groups[0].id() or leaf.ObjectPlacement.PlacementRelTo.id() != place.id()
                or body.RepresentationIdentifier != 'Body' or body.RepresentationType != 'SweptSolid'
                or not solid.is_a('IfcExtrudedAreaSolid') or not profile.is_a('IfcArbitraryClosedProfileDef')
                or profile.ProfileType != 'AREA' or not same_wire(profile.OuterCurve, outline)
                or not equal(transform[:3, 3], pos) or not equal(transform[:3, 0], u)
                or not equal(transform[:3, 1], v) or not equal(transform[:3, 2], n)
                or not equal(sweep[:3, 3], (0, 0, 0)) or not equal(sweep[:3, :3].flatten(), identity)
                or not equal(solid.ExtrudedDirection.DirectionRatios, sweep_dir)
                or not math.isclose(solid.Depth, depth, rel_tol=0, abs_tol=1e-6)):
            raise InputError(f'IFC courtyard readback changed the native room roof wing for {tag}.')
