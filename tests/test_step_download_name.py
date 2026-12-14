"""Explicit revision downloads vary only the STEP filename, never the geometry."""
import unittest
import test_project_chat as harness
import test_ifc as occ
from test_dxf import read_step


class StepDownloadName(unittest.TestCase):
    setUp=harness.ProjectChatWorkflow.setUp
    launch=harness.ProjectChatWorkflow.launch
    stop=staticmethod(harness.ProjectChatWorkflow.stop)
    request=harness.ProjectChatWorkflow.request
    call=harness.ProjectChatWorkflow.call
    snapshot=harness.ProjectChatWorkflow.snapshot
    reject=harness.ProjectChatWorkflow.reject

    def load(self,path,expected_name):
        data,headers=self.request(path)
        self.assertTrue(data.startswith(b"ISO-10303-21;"))
        self.assertEqual(headers["Content-Disposition"],f'attachment; filename="{expected_name}"')
        return data

    def test_explicit_archived_and_latest_filenames_use_original_pinned_bytes(self):
        self.launch()
        project=self.call('/api/projects/from-brief',{'brief':harness.BRIEF})
        at='/api/projects/'+project['id']
        endpoint=at+'/export/step'
        first=self.load(endpoint,'model.step')
        self.assertEqual(self.load(endpoint+'?revision=1','archi-r1.step'),first)
        self.assertEqual(self.call(at+'/edit',{'revision':1,'opening':'D31','delta_mm':300})['revision'],2)
        frozen=self.snapshot()
        latest=self.load(endpoint,'model.step')
        self.assertNotEqual(first,latest)
        self.assertEqual(self.load(endpoint+'?revision=1','archi-r1.step'),first)
        self.assertEqual(self.load(endpoint+'?revision=2','archi-r2.step'),latest)
        self.assertEqual(self.load(endpoint+'?%72evision=2','archi-r2.step'),latest)
        self.assertEqual(self.load(endpoint+'?&&','model.step'),latest)
        old_scoped=self.load(endpoint+'?revision=1&layers=south','archi-r1-south.step')
        now_scoped=self.load(endpoint+'?layers=south','archi-r2-south.step')
        self.assertNotEqual(old_scoped,now_scoped)
        for blob,base in ((first,2180),(latest,2480),(old_scoped,2180),(now_scoped,2480)):
            shapes=read_step(blob,self.folder)
            self.assertEqual(len(shapes),5 if blob in (first,latest) else 1)
            south,=[shape for shape in shapes if tuple(round(v,2) for v in occ.bounds(shape))==(0,0,0,8150,217,3140)]
            model=occ.box(0,0,0,8150,217,3140)
            hole=occ.box(base-456,0,0,base+456,217,2065)
            expected=occ.cut(model,hole)
            self.assertAlmostEqual(occ.volume(south),occ.volume(expected),delta=1)
            self.assertAlmostEqual(occ.common_volume(south,expected),occ.volume(expected),delta=1)
        for bad in ("0","-1","01","1.0","","９","2&revision=2","1&project=other"):
            self.reject(endpoint+"?revision="+bad if bad!="９" else endpoint+"?revision=%EF%BC%99",None,422)
        for absent in ("3","999"):
            self.reject(endpoint+"?revision="+absent,None,404)
        self.assertEqual(self.snapshot(),frozen)
