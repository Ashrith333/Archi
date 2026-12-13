"""Native Rhino topology and scope checked against independently reopened STEP."""
from pathlib import Path
import subprocess
import sys
import unittest

import cadquery as cq
import test_courtyard_workflow as base
import test_ifc as occ
from test_dxf import read_step

try:
    import rhino3dm as rh
except ImportError:
    rh=None


class CourtyardRhino(unittest.TestCase):
    request=base.CourtyardWorkflow.request
    setUp=base.CourtyardWorkflow.setUp
    launch=base.CourtyardWorkflow.launch
    stop=staticmethod(base.CourtyardWorkflow.stop)
    call=base.CourtyardWorkflow.call
    reject=base.CourtyardWorkflow.reject
    snapshot=base.CourtyardWorkflow.snapshot

    def create(self,brief):
        offer=self.call('/api/brief/preview',{'brief':brief})
        return self.call('/api/projects/from-brief',{'brief':brief,'review_token':offer['review_token']})

    def reconstruct(self,geometry):
        self.assertTrue(geometry.IsValid and geometry.IsSolid)
        self.assertEqual(geometry.SolidOrientation,rh.BrepSolidOrientation.Outward)
        faces=[]
        for face in geometry.Faces:
            self.assertTrue(face.IsPlanar())
            outer_index=face.OuterLoop.LoopIndex
            def wire(loop):
                ok,poly=loop.To3dCurve().TryGetPolyline()
                self.assertTrue(ok)
                return cq.Wire.makePolygon([cq.Vector(p.X,p.Y,p.Z) for p in poly])
            faces.append(cq.Face.makeFromWires(wire(face.OuterLoop),
                         [wire(loop) for loop in face.Loops if loop.LoopIndex!=outer_index]))
        solid=cq.Solid.makeSolid(cq.Shell.makeShell(faces))
        self.assertTrue(solid.isValid())
        return solid.wrapped

    def download(self,at,rev,want):
        suffix=f'?revision={rev}'
        if len(want)!=20:
            suffix+='&layers='+','.join(sorted(want))
        data,headers=self.request(at+'/export/3dm'+suffix)
        self.assertEqual(headers.get_content_type(),'application/octet-stream')
        self.assertIn('.3dm',headers['Content-Disposition'])
        doc=rh.File3dm.FromByteArray(data)
        self.assertIsNotNone(doc)
        self.assertEqual(doc.Settings.ModelUnitSystem,rh.UnitSystem.Millimeters)
        self.assertEqual(doc.Strings.GetValue('archi:revision'),str(rev))
        records={}
        for obj in doc.Objects:
            self.assertIsInstance(obj.Geometry,rh.Brep)
            name=doc.Layers[obj.Attributes.LayerIndex].Name
            self.assertNotIn(name,records)
            self.assertEqual(name,obj.Attributes.GetUserString('archi:layer'))
            records[name]=self.reconstruct(obj.Geometry)
        self.assertEqual(set(records),want)
        self.assertEqual({layer.Name for layer in doc.Layers},want)
        reference=read_step(self.call(at+'/export/step'+suffix),self.folder)
        self.assertEqual(len(reference),len(records))
        for solid in records.values():
            match,=[q for q in reference if all(abs(a-b)<.01 for a,b in zip(occ.bounds(solid),occ.bounds(q)))]
            common=occ.common_volume(solid,match)
            self.assertAlmostEqual(common,abs(occ.volume(solid)),delta=1)
            self.assertAlmostEqual(common,occ.volume(match),delta=1)
        return records

    @unittest.skipIf(rh is None,'native Rhino dependency unavailable')
    def test_full_and_scoped_native_3dm_preserve_old_and_new_entries(self):
        self.launch()
        for (dims,brief),target in zip(base.CASES,('north','south')):
            p=self.create(brief)
            self.assertIn('3dm',p['export_formats'])
            at='/api/projects/'+p['id']
            req={'revision':1,'instruction':f'Move the entrance to the {target} side'}
            preview=self.call(at+'/chat/propose',req)
            r2=self.call(at+'/chat/apply',{**req,'proposal_token':preview['proposal_token']})
            self.assertEqual(r2['revision'],2)
            frozen=self.snapshot()
            layers={row['id'] for row in r2['layers']}
            self.assertEqual(len(layers),20)
            L,D,_,_,_,t,_,_,_,_,dw,dh,old=dims
            x0,x1=(L-dw)/2,(L+dw)/2
            y0,y1=(D-dw)/2,(D+dw)/2
            probes={'east':occ.box(L-t,y0,0,L,y1,dh),'west':occ.box(0,y0,0,t,y1,dh),
                    'north':occ.box(x0,D-t,0,x1,D,dh),'south':occ.box(x0,0,0,x1,t,dh)}
            scope={f'outside_{old}',f'outside_{target}'}
            for rev,open_side,closed_side in ((2,target,old),(1,old,target)):
                full=self.download(at,rev,layers)
                scoped=self.download(at,rev,scope)
                for records in (full,scoped):
                    for side,wanted in ((open_side,0),(closed_side,t*dw*dh)):
                        actual=occ.common_volume(records[f'outside_{side}'],probes[side])
                        self.assertAlmostEqual(actual,wanted,delta=1)
            for unsupported in ('pdf','dxf','dxf-model'):
                self.assertNotIn(unsupported,r2['export_formats'])
                self.reject(at+'/export/'+unsupported,None,422)
            self.reject(at+'/export/3dm?layers=unknown_layer',None,422)
            self.reject(at+'/export/3dm?revision=99',None,404)
            self.assertEqual(self.snapshot(),frozen)

    def test_dependency_unavailable_stays_fail_closed(self):
        app=Path(__file__).resolve().parents[1]/'archi'/'app.py'
        code='''import importlib.abc,runpy,sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        if fullname == 'rhino3dm': raise ImportError('optional backend disabled in test')
sys.meta_path.insert(0,Block())
sys.argv=sys.argv[1:]
sys.path.insert(0,str(__import__('pathlib').Path(sys.argv[0]).parent))
runpy.run_path(sys.argv[0],run_name='__main__')
'''
        server=subprocess.Popen([sys.executable,'-c',code,str(app),'--port','0','--data',str(self.store)],
                                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
        self.addCleanup(self.stop,server)
        startup=server.stdout.readline().strip()
        self.assertIn('http://127.0.0.1:',startup)
        self.origin=startup.split()[-1]
        p=self.create(base.CASES[0][1])
        at='/api/projects/'+p['id']
        frozen=self.snapshot()
        self.assertNotIn('3dm',p['export_formats'])
        self.reject(at+'/export/3dm',None,422)
        self.assertEqual(len(read_step(self.call(at+'/export/step'),self.folder)),20)
        self.assertEqual(self.snapshot(),frozen)
