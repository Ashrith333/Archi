"""Actual synthetic North+West prefill: both or none, no approval or writes."""
from pathlib import Path
import subprocess,sys,unittest
import test_six_room_save_http as seed_use

class TestBalancedPrefill(unittest.TestCase):
    for name in ("setUp","request","call","reject","snapshot","seed"):
        locals()[name]=getattr(seed_use.SaveSix,name)
    stop=staticmethod(seed_use.SaveSix.stop)

    def launch(self,enabled):
        app=Path(__file__).resolve().parents[1]/"archi"/"app.py"
        args=[sys.executable,str(app),"--port","0","--data",str(self.store)]
        if enabled:args+=["--enable-balanced-six-room-suggestion"]
        child=subprocess.Popen(args,stdout=subprocess.PIPE,text=True)
        self.addCleanup(self.stop,child)
        text=child.stdout.readline().strip()
        self.assertIn("http://127.0.0.1:",text)
        self.origin=text.split()[-1]
        return child

    def test_two_validated_balanced_drafts_without_any_writes(self):
        server=self.launch(False)
        pid,base,old,_=self.seed()
        path=base+"/six-room-suggestion"
        req={"revision":2,"objective":"equal_clear_area_per_wing","room_names":{
            "north_west":"Music Room","north_east":"Guest Room",
            "west_south":"Reading Room","west_north":"Craft Studio"},"divider_thickness_mm":180,
            "clear_door_width_mm":930,"clear_door_head_mm":2100}
        self.assertNotIn("six_room_suggestion",old["project_features"])
        self.reject(path,req,404)
        self.stop(server);self.launch(True)
        self.assertTrue(self.call(base)["project_features"]["six_room_suggestion"])
        archive=self.call(base+"/export/step?revision=2")
        digest=self.snapshot()
        suggested=self.call(path,req)
        self.assertEqual((suggested["kind"],suggested["project_id"],suggested["revision"],suggested["committed"]),
                         ("balanced_north_west_draft_suggestion",pid,2,False))
        self.assertNotIn("source_sha256",suggested);self.assertNotIn("review_token",suggested)
        self.assertEqual(suggested["area_difference_mm2"],{"north":0.0,"west":0.0})
        self.assertEqual(suggested["native_evidence"]["solid_count"],22)
        self.assertEqual(len(suggested["native_evidence"]["door_access"]),4)
        pair=suggested["drafts"]
        self.assertEqual(pair["north"]["divider"]["center_mm"],8150)
        self.assertEqual(pair["west"]["divider"]["center_mm"],6150)
        preview=self.call(base+"/six-room-preview",pair)
        self.assertFalse(preview["committed"])
        self.assertEqual(len(preview["doors"]),4)
        self.reject(path,{**req,"revision":1},422)
        self.reject(path,{**req,"clear_door_width_mm":2000},422)
        self.reject(path,{**req,"room_names":{**req["room_names"],"west_south":"Music Room"}},422)
        self.reject(path,{**req,"source_sha256":"0"*64},422)
        self.reject(path+"/apply",suggested,404)
        self.assertEqual(self.snapshot(),digest)
        self.assertEqual(self.call(base+"/export/step?revision=2"),archive)
        self.assertEqual(self.call(base)["revision"],2)
