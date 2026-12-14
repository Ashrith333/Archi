"""Terminal-only concept handoff. Caller holds the selected project lock."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from composite_ifc_contract import FORMAT, identity, require, verified_contract

def derive_ifc(store,pid,n):
    import ifcopenshell as ifc
    from composite_access import open_access
    from composite_authority import preflight
    from composite_derived_plan import select_native_parts
    from ifc_export import _scene, _courtyard_products
    access=open_access(store,pid)
    require(access and access.can_export_ifc(n),'Choose committed terminal composite only')
    entry=access.registry.read(n)
    require(entry['format']==FORMAT,'No opt-in or moved successors')
    raw,_,_=access.get_asset('step',n)
    spec=verified_contract(entry,pid,n,sha256(raw).hexdigest())
    _,expected,_=preflight(access.registry.read(n-1),entry['request'])
    actual=select_native_parts(raw,expected)
    require(set(actual)==spec['parts'],'Sealed body mismatch')
    f,e,root,place,rep,level,body=_scene(pid,True)
    f.header.file_description.description=('Archi IFC4 six-room concept; unfilled apertures',)
    project,=f.by_type('IfcProject')
    project.Description=spec['revision_key']
    _courtyard_products(entry['model'],e,root,place,rep,level,body)
    spaces=[]
    for tag,(label,offset,size) in sorted(spec['spaces'].items()):
        spaces.append(root('IfcSpace',name=tag,identity=tag,LongName=label,
                           ObjectPlacement=place(level.ObjectPlacement,offset),
                           Representation=rep(*size),CompositionType='ELEMENT',
                           PredefinedType='INTERNAL',Description='Concept room to wall head, not a surveyed enclosure'))
    root('IfcRelAggregates',name='Ground room zones',RelatingObject=level,RelatedObjects=spaces)
    with TemporaryDirectory() as tmp:
        path=Path(tmp)/'handoff.ifc'
        f.write(str(path))
        reopened=ifc.open(str(path))
        verify(reopened,entry['model'],spec,pid,actual)
        payload=path.read_bytes()
    require(access.can_export_ifc(n) and access.get_asset('step',n)[0]==raw,'Changed source')
    return payload

def verify(f,g,spec,pid,actual):
    import ifcopenshell
    from ifc_export import _check_courtyard_readback, _courtyard_specs
    from ifcopenshell.util.placement import get_local_placement
    from math import isclose
    def same(a,b):
        return len(a)==len(b) and all(isclose(x,y,rel_tol=0,abs_tol=1e-6) for x,y in zip(a,b))
    def guid(entity,tag):
        require(ifcopenshell.guid.expand(entity.GlobalId)==identity(pid,entity.is_a(),tag),'GUID drift')
    level,=f.by_type('IfcBuildingStorey')
    project,=f.by_type('IfcProject')
    guid(project,'Archi project')
    require(project.Description==spec['revision_key'],'Revision mismatch')
    spaces=f.by_type('IfcSpace')
    require(len(spaces)==6 and {s.Name for s in spaces}==set(spec['spaces']),'Missing or repeated room')
    group,=level.IsDecomposedBy
    require(len(group.RelatedObjects)==6 and set(group.RelatedObjects)==set(spaces),'Wrong spatial parent')
    for s in spaces:
        guid(s,s.Name)
        name,origin,size=spec['spaces'][s.Name]
        body,=s.Representation.Representations
        solid,=body.Items
        p=solid.SweptArea
        matrix=get_local_placement(s.ObjectPlacement)
        require(s.LongName==name and s.ObjectPlacement.PlacementRelTo==level.ObjectPlacement
                and s.PredefinedType=='INTERNAL' and same(matrix[:3,3],origin)
                and same(matrix[:3,:3].flatten(),(1,0,0,0,1,0,0,0,1))
                and solid.is_a()=='IfcExtrudedAreaSolid' and p.is_a()=='IfcRectangleProfileDef'
                and same((p.XDim,p.YDim,solid.Depth),size)
                and same(p.Position.Location.Coordinates,(size[0]/2,size[1]/2))
                and same(solid.Position.Location.Coordinates,(0,0,0))
                and same(solid.ExtrudedDirection.DirectionRatios,(0,0,1)),'Space placement drift')
    _check_courtyard_readback(g,f,verified_spaces=spaces)
    parts,openings=_courtyard_specs(g)
    require(openings==spec['gaps'] and set(parts)==set(actual),'Lost or altered material')
    for item in f.by_type('IfcElement'):
        guid(item,item.Tag)
    for link in f.by_type('IfcRelVoidsElement'):
        require(link.RelatedOpeningElement.ObjectPlacement.PlacementRelTo==link.RelatingBuildingElement.ObjectPlacement,
                'Opening must be host-relative')
    compare_material(f,actual)

def compare_material(f,actual):
    """Reopen IFC products with void subtraction, compare each to its sealed STEP solid."""
    import io
    import cadquery as cq
    from ifcopenshell import geom, ifcopenshell_wrapper
    from OCP.BRep import BRep_Builder
    from OCP.BRepTools import BRepTools
    from OCP.TopoDS import TopoDS_Shape
    from six_room_preview import match
    settings=geom.settings()
    settings.set('use-world-coords',True)
    settings.set('convert-back-units',True)
    settings.set('disable-opening-subtractions',False)
    settings.set('iterator-output',ifcopenshell_wrapper.SERIALIZED)
    for element in f.by_type('IfcWall')+f.by_type('IfcSlab'):
        result=geom.create_shape(settings,element)
        data=result.geometry.brep_data
        reader=TopoDS_Shape()
        BRepTools.Read_s(reader,io.BytesIO(data.encode('ascii') if isinstance(data,str) else data),BRep_Builder())
        require(not reader.IsNull(),'Lost product geometry')
        shape,=cq.Shape.cast(reader).Solids()
        require(shape.isValid() and match(shape,actual[element.Tag]),'Cut material differs from sealed STEP')
