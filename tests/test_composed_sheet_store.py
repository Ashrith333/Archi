"""Layout metadata persists separately from immutable CAD, history and working copies."""
import json
import os
import stat
import unittest

import test_orthogonal_sheet_set as baseline

BUCKET = ".archi-composed-layouts-v1"


class ComposedSheetStore(unittest.TestCase):
    request=baseline.OrthogonalSheetSet.request
    setUp=baseline.OrthogonalSheetSet.setUp
    launch=baseline.OrthogonalSheetSet.launch
    stop=staticmethod(baseline.OrthogonalSheetSet.stop)
    call=baseline.OrthogonalSheetSet.call
    reject=baseline.OrthogonalSheetSet.reject
    snapshot=baseline.OrthogonalSheetSet.snapshot

    def project(self):
        return "/api/projects/"+self.call("/api/projects/from-brief",{"brief":baseline.RECT})["id"]

    def body(self, cat, title="Drawing review"):
        return {"layout":{"revision":cat["revision"],"pin":cat["pin"],"title":title,
                          "views":["A302","A401","A101"],"layout":"grid"},
                "current_revision":cat["current_revision"],"layout_version":cat["layout_version"]}

    def test_store_reopen_export_identity_stale_and_archived_pin(self):
        server=self.launch()
        at=self.project()
        twin=self.project()
        get=at+"/compose-sheet?revision=1"
        path=at+"/compose-sheet/layout"
        fixed_url=at+"/drawings/orthogonal/A302.pdf?revision=1"
        initial=self.snapshot()
        fixed=self.call(fixed_url)
        cat=self.call(get)
        self.assertEqual(cat["current_revision"],1)
        self.assertIsNone(cat["saved_layout"])
        self.assertIsNone(cat["layout_version"])
        draft=self.body(cat)
        self.reject(twin+"/compose-sheet/layout",draft,409)
        self.reject(path,{**draft,"layout_version":"a"*32},409)
        self.reject(path,{**draft,"current_revision":2},409)
        self.assertNotIn(BUCKET,{p.name for p in self.store.iterdir()})
        self.assertEqual(initial,self.snapshot())
        expected_pdf=self.call(at+"/compose-sheet.pdf",draft["layout"])
        result=self.call(path,draft)
        self.assertEqual(result["saved_layout"],draft["layout"])
        self.assertRegex(result["layout_version"],r"^[0-9a-f]{32}$")
        additions=set(self.snapshot())-set(initial)
        pid=at.rsplit("/",1)[-1]
        self.assertEqual(additions,{f"{BUCKET}/{pid}-r1.json"})
        for key,value in initial.items():
            self.assertEqual(self.snapshot()[key],value)
        metadata=self.store/next(iter(additions))
        self.assertEqual(stat.S_IMODE(metadata.stat().st_mode),0o600)
        self.assertEqual(stat.S_IMODE(metadata.parent.stat().st_mode),0o700)
        frozen=self.snapshot()
        self.assertEqual(self.call(at+"/compose-sheet.pdf",draft["layout"]),expected_pdf)
        opened=self.call(get)
        self.assertEqual(opened["saved_layout"],result["saved_layout"])
        self.assertEqual(self.call(path,self.body(opened)),result) # verified generation, no-op
        self.reject(path,draft,409)
        self.assertEqual(self.snapshot(),frozen)
        self.stop(server)
        self.launch()
        self.assertEqual(self.call(get),opened)
        self.assertEqual(self.call(fixed_url),fixed)
        self.assertEqual(self.snapshot(),frozen)

        edit={"revision":1,"instruction":"Move D38 800 mm north"}
        review=self.call(at+"/chat/propose",edit)
        self.call(at+"/chat/apply",{**edit,"proposal_token":review["proposal_token"]})
        before=self.snapshot()
        self.reject(path,self.body(opened,"Stale write"),409)
        self.assertEqual(self.snapshot(),before)
        archive=self.call(get)
        self.assertEqual((archive["revision"],archive["current_revision"]),(1,2))
        self.assertIsNone(self.call(at+"/compose-sheet?revision=2")["saved_layout"])
        updated=self.call(path,self.body(archive,"Retitled archive"))
        self.assertEqual(updated["saved_layout"]["title"],"Retitled archive")
        self.assertNotEqual(updated["layout_version"],archive["layout_version"])
        self.assertEqual(self.call(at)["revision"],2)
        self.assertEqual({k:v for k,v in self.snapshot().items() if k not in additions},
                         {k:v for k,v in before.items() if k not in additions})
        self.assertEqual(self.call(fixed_url),fixed)

    def test_bad_metadata_is_rejected_without_read_or_write_through_link(self):
        self.launch()
        at=self.project()
        pid=at.rsplit("/",1)[-1]
        get=at+"/compose-sheet?revision=1"
        path=at+"/compose-sheet/layout"
        cat=self.call(get)
        draft=self.body(cat)
        outside=self.folder/"unrelated"
        outside.mkdir(mode=0o700)
        marker=outside/"not-a-layout"
        marker.write_text("private synthetic sentinel")
        bucket=self.store/BUCKET
        bucket.symlink_to(outside,target_is_directory=True)
        self.reject(get,None,422)
        self.reject(path,draft,422)
        self.assertEqual(list(outside.iterdir()),[marker])
        self.assertTrue(bucket.is_symlink())
        bucket.unlink()
        bucket.mkdir(mode=0o700)
        record=bucket/f"{pid}-r1.json"
        record.symlink_to(marker)
        self.reject(get,None,422)
        self.reject(path,draft,422)
        self.assertTrue(record.is_symlink())
        self.assertEqual(marker.read_text(),"private synthetic sentinel")
        record.unlink()
        record.write_text(json.dumps({"schema":"not-the-layout-schema"}))
        os.chmod(record,0o600)
        self.reject(get,None,422)
        self.reject(path,draft,422)
        self.assertEqual(json.loads(record.read_text()),{"schema":"not-the-layout-schema"})
        self.assertTrue(self.call(at+"/drawings/A101.pdf?revision=1").startswith(b"%PDF-"))
