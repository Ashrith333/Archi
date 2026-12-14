"""Independent fixture readback using test-side OCP and IfcOpenShell, not the app writer."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile

def receipt(payload,step):
    from test_dxf import read_step
    from test_ifc import bounds,common_volume,ifcopenshell,read_brep,settings,volume
    from ifcopenshell.util.unit import calculate_unit_scale
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"reopen.ifc"
        path.write_bytes(payload)
        f=ifcopenshell.open(str(path))
        bodies=read_step(step,Path(tmp))
    log=ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f,log)
    assert not log.statements,log.statements
    assert f.schema=="IFC4" and calculate_unit_scale(f)==0.001
    project,=f.by_type("IfcProject")
    assert project.Description=="archi-six-r3-"+sha256(step).hexdigest()
    counts={k:len(f.by_type(k)) for k in ("IfcSpace","IfcWall","IfcSlab","IfcOpeningElement","IfcRelVoidsElement","IfcDoor","IfcRelFillsElement")}
    assert list(counts.values())==[6,14,8,7,7,0,0],counts
    key=lambda solid:tuple(round(x,4) for x in bounds(solid))
    by_bounds={key(shape):shape for shape in bodies}
    assert len(bodies)==len(by_bounds)==22
    cuts=settings()
    names={}
    for item in f.by_type("IfcWall")+f.by_type("IfcSlab"):
        shape=read_brep(item,cuts)
        original=by_bounds.pop(key(shape))
        common=common_volume(shape,original)
        assert abs(volume(original)-common)<.01 and abs(volume(shape)-common)<.01,item.Tag
        names[item.Tag]=item.GlobalId
    assert not by_bounds and len(names)==22
    rooms={}
    for entity in f.by_type("IfcSpace"):
        dims=key(read_brep(entity,cuts))
        rooms[entity.LongName]=[entity.GlobalId,dims]
    assert set(rooms)=={"Music Room","Guest Room","Common Room","Library","Reading Room","Craft Studio"}
    assert rooms["Music Room"][1]==(190,9290,0,8040,12110,3200)
    assert rooms["Guest Room"][1]==(8220,9290,0,16110,12110,3200)
    portals={}
    for link in f.by_type("IfcRelVoidsElement"):
        body=link.RelatedOpeningElement
        portals[body.Tag]=[body.GlobalId,link.RelatingBuildingElement.Tag,key(read_brep(body,cuts))]
    assert len(portals)==7
    for suffix,x in (("west",5735),("east",9635)):
        assert portals["portal_north_"+suffix][1:]==["walk_wall_north",(x,9100,0,x+930,9290,2130)]
    for suffix,y in (("south",4850),("north",6550)):
        assert portals["portal_west_"+suffix][1:]==["walk_wall_west",(4310,y,0,4500,y+900,2100)]
    return {"schema":f.schema,"length":"mm","sha256":sha256(payload).hexdigest(),"source":project.Description,
            "counts":counts,"materials":names,"spaces":rooms,"openings":portals}

if __name__=="__main__":
    import sys
    print(json.dumps(receipt(Path(sys.argv[1]).read_bytes(),Path(sys.argv[2]).read_bytes()),indent=2))
