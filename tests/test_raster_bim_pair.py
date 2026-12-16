import json, threading, tempfile, unittest
from ifc_export import ifcopenshell
from base64 import b64encode
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from hashlib import sha256
import app, raster_bim_pair
from ifc_import import read_ifc
from raster_pair_fixture import img,M,G
from raster_bim_fixture import image_bytes,MEASURE
@unittest.skipIf(ifcopenshell is None,"Optional IfcOpenShell unavailable")
class RasterPairHttp(unittest.TestCase):
 def test_pair_signed_local_api_and_legacy_round_trip(self):
    tmp=tempfile.TemporaryDirectory()
    self.addCleanup(tmp.cleanup)
    root=Path(tmp.name)
    def boot():
     s=app.Server(('127.0.0.1',0),app.Handler); s.data=root
     t=threading.Thread(target=s.serve_forever,daemon=True);t.start()
     return s,t
    s,t=boot()
    def req(path,body=None):
     base=f'http://127.0.0.1:{s.server_port}'
     try:
      with urlopen(Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json'})) as r:return r.status,r.read()
     except HTTPError as e:return e.code,e.read()
    def post(path,body,code):
     status,raw=req(path,body); assert status==code,(path,status,raw)
     return json.loads(raw)
    try:
     inspect,review,create='/api/raster-bim-pair/inspect','/api/raster-bim-pair/review','/api/projects/from-raster-bim-pair-review'
     body={'png_base64':img(),'measurements':M,'confirmed_gaps_px':G}
     h=req('/')[1].decode(); assert all(k in h for k in ['raster-bim-profile','raster-bim-second','D02'])
     e=post(inspect,{'png_base64':img()},200);assert e['gaps_px']==G and not e['committed'] and 'model' not in e
     for bad in ('text','joined','touches_shell','gray_mark','offset','collinear'):
      post(inspect,{'png_base64':img(bad)},422)
     for change in ({'confirmed_gaps_px':G[:1]},{'confirmed_gaps_px':True},{'measurements':{**M,'depth_mm':5999}},
                    {'png_base64':img('crossed'),'confirmed_gaps_px':[[80,62,100,68],[86,58,92,78]]}):
      post(review,{**body,**change},422)
     r=post(review,body,200); token=r['review_token']; proposed=token[:32]
     assert req(f'/api/projects/{proposed}/export/ifc?revision=1')[0]==404
     assert not list(root.iterdir()) and r['evidence']['dimension_basis']['vertical']=='reviewed_non_image_values'
     post(create,{**body,'confirmed_gaps_px':G[::-1],'review_token':token},422)
     post(create,{**body,'measurements':{**M,'wall_height_mm':2780},'review_token':token},422)
     assert not list(root.iterdir())
     saved=post(create,{**body,'review_token':token},201)
     assert saved['source']['raster_bim']==r['evidence'] and saved['policy']['exterior_locked']
     assert saved['source']['raster_bim']['profile']==raster_bim_pair.PROFILE
     rid=saved['id']; at='/api/projects/'+rid
     code,ifc=req(at+'/export/ifc?revision=1'); assert code==200,ifc
     f=ifcopenshell.file.from_string(ifc.decode()); assert f.schema=='IFC4' and len(f.by_type('IfcWall'))==6
     assert {r.RelatedOpeningElement.Tag:r.RelatingBuildingElement.Tag for r in f.by_type('IfcRelVoidsElement')}=={'D01':'P01','D02':'P02'}
     assert read_ifc(ifc)['model']['partitions']==saved['model']['partitions']
     single=dict(png_base64=b64encode(image_bytes()).decode(),measurements=MEASURE,confirmed_hosted_doorway=True)
     single_review=post('/api/raster-bim/review',single,200)
     legacy=post('/api/projects/from-raster-bim-review',{**single,'review_token':single_review['review_token']},201)
     s.shutdown();t.join();s.server_close();s,t=boot()
     reopened=json.loads(req(at)[1]); assert reopened['source']==saved['source']
     assert json.loads(req('/api/projects/'+legacy['id'])[1])['source']==legacy['source']
     before=reopened['source']
     revised=post(at+'/partitions/P02/doorway',{'revision':1,'delta_mm':150},201)
     assert revised['revision']==2 and revised['source']==before
     assert revised['model']['partitions'][1]['doorway']['center']==2950
     assert req(at+'/export/ifc?revision=1')[0]==200
     print('PASS pair inspect/review/signature/create/typed IFC4 export & reimport/legacy and pair reopen; negatives fail closed.')
    finally:
     s.shutdown();t.join();s.server_close()
