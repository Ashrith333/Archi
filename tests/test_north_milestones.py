"""Local metadata CAS, corruption boundaries and immutable North drawings."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from urllib.error import HTTPError
import unittest

import test_north_composer_http as harness

BUCKET=".archi-north-milestones-v1"


class TestNorthMilestones(unittest.TestCase):
    for name in ("setUp","request","call","reject","snapshot","split","launch"):
        locals()[name]=getattr(harness.TestNorthComposer,name)
    stop=staticmethod(harness.TestNorthComposer.stop)

    def row(self,route,n):
        return next(r for r in self.call(route)["revisions"] if r["revision"]==n)

    def edit(self,route,row,value):
        return self.call(route,self.payload(row,value))["row"]

    @staticmethod
    def payload(row,value):
        return {"revision":row["revision"],"pin":row["pin"],"version":row["version"],"milestone":value}

    @staticmethod
    def prior_files(folder):
        return {str(p.relative_to(folder)):(sha256(p.read_bytes()).hexdigest(),p.stat().st_mtime_ns)
                for p in folder.rglob("*") if p.is_file()}

    def advance(self,at,text,n,kind):
        packet=self.call(at+"/north-edit-chat/propose",{"base_revision":n,"instruction":text})["result"]
        return self.call(at+f"/five-room-{kind}/apply",{"operation":packet["operation"],"review_token":packet["review_token"]})

    def test_save_rename_remove_stale_cross_project_and_exact_model_bytes(self):
        server=self.launch(True)
        pid,at,_=self.split()
        _,other,_=self.split()
        self.advance(at,"Make the Music Room 200 mm wider",3,"divider")
        route=at+"/north-milestones"
        before=self.prior_files(self.store/pid)
        plain=self.row(route,4)
        self.assertEqual(plain["pin"],sha256((self.store/pid/"revision-4/revision.json").read_bytes()).hexdigest())
        self.assertIsNone(plain["milestone"])
        self.assertIsNone(plain["version"])
        self.assertFalse((self.store/BUCKET).exists())
        item={"title":"Courtyard layout for review","rationale":"Review owner approval <stage> & dimensions."}
        self.reject(other+"/north-milestones",self.payload(plain,item),422) # no R4 in that project
        other4=self.advance(other,"Make the Music Room 200 mm wider",3,"divider")
        self.reject(other+"/north-milestones",self.payload(plain,item),409)
        self.reject(route,self.payload(plain,{"title":"Bad\nname","rationale":""}),422)
        self.reject(route,self.payload(plain,{"title":"x"*73,"rationale":""}),422)
        self.assertFalse((self.store/BUCKET).exists())
        saved=self.edit(route,plain,item)
        self.assertEqual(saved["milestone"],item)
        self.assertRegex(saved["version"],r"^[a-f0-9]{32}$")
        self.assertEqual(saved["open_url"],f"/?project={pid}&revision=4")
        self.assertEqual(self.prior_files(self.store/pid),before)
        self.assertIsNone(self.row(other+"/north-milestones",other4["revision"])["milestone"])
        only_sidecar=self.store/BUCKET/f"{pid}-r4.json"
        self.assertTrue(only_sidecar.is_file())
        self.assertEqual(only_sidecar.stat().st_mode&0o777,0o600)
        self.assertEqual(only_sidecar.parent.stat().st_mode&0o777,0o700)
        plan=self.call(at+"/export/split-plan?revision=4")
        step=self.call(at+"/export/step?revision=4")
        self.stop(server);self.launch(True)
        self.assertEqual(self.row(route,4),saved)
        self.advance(at,"Move the North walk doorway for Music Room 10 cm east",4,"door")
        self.assertEqual(self.row(route,4),saved)
        self.assertIsNone(self.row(route,5)["milestone"])
        before5=self.prior_files(self.store/pid)
        def rename(title):
            try:
                return 200,self.edit(route,saved,{"title":title,"rationale":"Pinned review notes."})
            except HTTPError as error:
                error.close()
                return error.code,None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(rename,("Review ready","Review notes")))
        self.assertCountEqual([status for status,_ in results],[200,409])
        changed=next(row for status,row in results if status==200)
        self.assertNotEqual(changed["version"],saved["version"])
        self.reject(route,self.payload(saved,item),409)
        removed=self.edit(route,changed,None)
        self.assertIsNone(removed["milestone"])
        self.assertNotEqual(removed["version"],changed["version"])
        self.reject(route,self.payload(plain,item),409) # no ABA resurrection after removal
        self.reject(route,self.payload(changed,None),409)
        self.assertIsNone(self.row(route,4)["milestone"])
        self.assertEqual(self.row(route,4)["version"],removed["version"])
        unicode_item={"title":"🏡"*40+" review","rationale":"😀"*122+" rationale"}
        self.assertEqual(self.edit(route,removed,unicode_item)["milestone"],unicode_item)
        self.assertEqual(self.row(route,4)["milestone"],unicode_item)
        self.reject(route,self.payload(self.row(route,4),{**unicode_item,"title":"🏡"*73}),422)
        self.assertEqual(self.prior_files(self.store/pid),before5)
        self.assertEqual(self.call(at+"/export/split-plan?revision=4"),plan)
        self.assertEqual(self.call(at+"/export/step?revision=4"),step)

    def test_corrupt_symlink_or_misbound_metadata_never_breaks_normal_history(self):
        self.launch(True)
        pid,at,_=self.split()
        self.advance(at,"Make the Music Room 200 mm wider",3,"divider")
        route=at+"/north-milestones"
        original_history=self.call(at+"/history")
        r3=self.edit(route,self.row(route,3),{"title":"Unrelated good milestone","rationale":""})
        base=self.row(route,4)
        entry=self.edit(route,base,{"title":"Bad fixture later","rationale":""})
        path=self.store/BUCKET/f"{pid}-r4.json"
        good=path.read_bytes()
        outside=self.folder/"outside.txt"
        outside.write_text("unrelated sentinel")
        before=self.prior_files(self.store/pid)
        def prove():
            self.assertFalse(self.row(route,4)["available"])
            self.assertEqual(self.row(route,3),r3)
            self.reject(route,self.payload(entry,{"title":"Do not overwrite","rationale":""}),422)
            self.assertEqual(self.call(at+"/history"),original_history)
            self.assertEqual(self.prior_files(self.store/pid),before)
        path.write_bytes(b"{")
        prove()
        self.assertEqual(path.read_bytes(),b"{")
        path.unlink();path.symlink_to(outside)
        prove()
        self.assertTrue(path.is_symlink())
        self.assertEqual(outside.read_text(),"unrelated sentinel")
        path.unlink()
        bad=json.loads(good)
        bad["pin"]="0"*64
        path.touch(mode=0o600);path.write_text(json.dumps(bad))
        prove()
        path.write_bytes(good)
        self.assertEqual(self.row(route,4),entry)
