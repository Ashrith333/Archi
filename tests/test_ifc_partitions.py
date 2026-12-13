"""Independently reopen native IFC4 partitions from a synthetic model."""
import hashlib
import unittest
from urllib.error import HTTPError

from test_dxf import read_step
import test_ifc as q

BRIEF = ('Rectangular shell 8.61 m by 5.47 m; walls 213 mm thick and 3.27 m high; '
         'slab 177 mm thick; Door D14 on south wall, center 2.14 m, width 932 mm, '
         'height 2134 mm, sill 0 mm; Window W25 on east wall, center 3.11 m, '
         'width 1142 mm, height 1046 mm, sill 850 mm')
X = dict(id='P71', axis='x', start=714, end=3731, centerline=1475,
         thickness=146, height=2675, doorway=dict(id='D73', center=1938, width=873, height=2056))
Y = dict(id='P82', axis='y', start=1173, end=4361, centerline=5695,
         thickness=122, height=2781, doorway=dict(id='D84', center=2613, width=813, height=2013))
N = dict(id='P93', axis='x', start=6317, end=7839, centerline=4233, thickness=119, height=2444)


@unittest.skipIf(q.ifcopenshell is None, 'Optional IfcOpenShell is unavailable')
class IfcPartitions(unittest.TestCase):
    setUp = q.IfcWorkflow.setUp
    request = q.IfcWorkflow.request

    def same_volume(self, a, b):
        shared = q.common_volume(a,b)
        self.assertAlmostEqual(q.volume(a),shared,delta=1)
        self.assertAlmostEqual(q.volume(b),shared,delta=1)

    def snapshot(self):
        return {str(p.relative_to(self.store)):hashlib.sha256(p.read_bytes()).digest()
                for p in self.store.rglob('*') if p.is_file()}

    def check_revision(self, at, rev, shift):
        raw, headers = self.request(at+f'/export/ifc?revision={rev}')
        self.assertEqual(headers['Content-Disposition'],f'attachment; filename="archi-r{rev}.ifc"')
        path=self.folder/f'r{rev}.ifc'
        path.write_bytes(raw)
        f=q.ifcopenshell.open(str(path))
        self.assertEqual(f.schema,'IFC4')
        log=q.ifcopenshell.validate.json_logger()
        q.ifcopenshell.validate.validate(f,log)
        self.assertEqual([m['message'] for m in log.statements if m['level']=='error'],[])
        project,=f.by_type('IfcProject')
        site,=f.by_type('IfcSite')
        building,=f.by_type('IfcBuilding')
        storey,=f.by_type('IfcBuildingStorey')
        self.assertCountEqual([(r.RelatingObject.id(),e.id()) for r in f.by_type('IfcRelAggregates')
                               for e in r.RelatedObjects],[(project.id(),site.id()),(site.id(),building.id()),
                                                          (building.id(),storey.id())])
        unit,=[u for u in project.UnitsInContext.Units if u.UnitType=='LENGTHUNIT']
        self.assertEqual((unit.is_a(),unit.Prefix,unit.Name),('IfcSIUnit','MILLI','METRE'))
        walls=f.by_type('IfcWall')
        slab,=f.by_type('IfcSlab')
        parts={w.Tag:w for w in walls if w.PredefinedType=='PARTITIONING'}
        self.assertEqual(len(walls),7)
        self.assertEqual(set(parts),{'P71','P82','P93'})
        outer={w.Name for w in walls if w.PredefinedType=='STANDARD'}
        self.assertEqual(outer,{s+' wall' for s in ('North','South','West','East')})
        spatial,=f.by_type('IfcRelContainedInSpatialStructure')
        self.assertEqual(spatial.RelatingStructure.id(),storey.id())
        self.assertCountEqual([e.id() for e in spatial.RelatedElements],[e.id() for e in [*walls,slab]])
        typed,=f.by_type('IfcRelDefinesByType')
        self.assertTrue(typed.RelatingType.is_a('IfcWallType'))
        self.assertEqual(typed.RelatingType.PredefinedType,'PARTITIONING')
        self.assertCountEqual([e.id() for e in typed.RelatedObjects],[e.id() for e in parts.values()])
        for host in parts.values():
            pset,=[r.RelatingPropertyDefinition for r in host.IsDefinedBy
                   if r.RelatingPropertyDefinition.Name=='Pset_WallCommon']
            props={p.Name:p.NominalValue.wrappedValue for p in pset.HasProperties}
            self.assertIs(props['IsExternal'],False)
            self.assertIs(props['LoadBearing'],False)
        rels=f.by_type('IfcRelVoidsElement')
        self.assertCountEqual([r.RelatedOpeningElement.id() for r in rels],
                              [e.id() for e in f.by_type('IfcOpeningElement')])
        self.assertEqual({r.RelatedOpeningElement.Name:r.RelatingBuildingElement.Name for r in rels},
                         {'D14':'South wall','W25':'East wall','D73':'Partition P71','D84':'Partition P82'})
        self.assertFalse(f.by_type('IfcRelFillsElement'))
        solids={e.Name:q.read_brep(e,q.settings()) for e in [*walls,slab]}
        steps=read_step(self.request(at+f'/export/step?revision={rev}')[0],self.folder)
        self.assertEqual(len(steps),8)
        for s in solids.values():
            matching=[t for t in steps if all(abs(a-b)<.01 for a,b in zip(q.bounds(s),q.bounds(t)))]
            self.assertEqual(len(matching),1)
            self.same_volume(s,matching[0])
        self.assertAlmostEqual(sum(q.common_volume(a,b) for i,a in enumerate(solids.values())
                                   for b in list(solids.values())[i+1:]),0,delta=1)
        truth={
            'D73':('P71',(714,1402,0,3731,1548,2675),
                   (1501.5+shift,1402,0,2374.5+shift,1548,2056)),
            'D84':('P82',(5634,1173,0,5756,4361,2781),
                   (5634,2206.5,0,5756,3019.5,2013)),
        }
        self.same_volume(solids['Partition P93'],q.box(6317,4173.5,0,7839,4292.5,2444))
        for relation in rels:
            opening=relation.RelatedOpeningElement
            if opening.Name not in truth:
                continue
            tag, envelope, clear=truth[opening.Name]
            self.assertEqual((opening.Tag,opening.ObjectType,opening.PredefinedType),
                             (opening.Name,'Door void','OPENING'))
            host=parts[tag]
            gross,void=q.box(*envelope),q.box(*clear)
            self.same_volume(q.read_brep(opening,q.settings()),void)
            self.same_volume(q.read_brep(host,q.settings(voids=False)),gross)
            self.same_volume(solids[host.Name],q.cut(gross,void))
            self.assertAlmostEqual(sum(q.common_volume(s,void) for s in solids.values()),0,delta=1)
        roots=f.by_type('IfcRoot')
        guids={(e.is_a(),e.Name,e.GlobalId) for e in roots}
        self.assertEqual(len({e.GlobalId for e in roots}),len(roots))
        return raw,guids,solids

    def test_exact_typed_partitions_across_immutable_revisions(self):
        project,_=self.request('/api/projects/from-brief',{'brief':BRIEF})
        at='/api/projects/'+project['id']
        for i,part in enumerate((X,Y,N),1):
            latest,_=self.request(at+'/partitions',{'revision':i,'partition':part})
            self.assertIn('ifc',latest['export_formats'])
        result,_=self.request(at+'/partitions/P71/doorway',{'revision':4,'delta_mm':316.5})
        self.assertEqual(result['revision'],5)
        before=self.snapshot()
        old_bytes,ids_old,old=self.check_revision(at,4,0)
        _,ids_new,new=self.check_revision(at,5,316.5)
        self.assertEqual(ids_old,ids_new)
        for name in old:
            if name!='Partition P71':
                self.same_volume(old[name],new[name])
        shared=q.common_volume(old['Partition P71'],new['Partition P71'])
        for part in (old['Partition P71'],new['Partition P71']):
            self.assertAlmostEqual(q.volume(part)-shared,316.5*146*2056,delta=1)
        with self.assertRaises(HTTPError) as err:
            self.request(at+'/export/ifc?revision=4&layers=partition_p71')
        self.assertEqual(err.exception.code,422)
        boundary='archi-original-ifc-partitions'
        form=(f'--{boundary}\r\nContent-Disposition: form-data; name="ifc"; filename="partitions.ifc"\r\n'
              'Content-Type: application/octet-stream\r\n\r\n').encode()+old_bytes+f'\r\n--{boundary}--\r\n'.encode()
        with self.assertRaises(HTTPError) as err:
            self.request('/api/projects',form,f'multipart/form-data; boundary={boundary}')
        self.assertEqual(err.exception.code,422)
        self.assertEqual(self.request(at)[0]['revision'],5)
        self.assertEqual(self.snapshot(),before)
