"""Real six-room North+West read-only preview from a single sealed source."""
from copy import deepcopy
import unittest

import test_north_split_review_http as reference
from test_west_split_review import PACKET

class TestSixRoomPreview(unittest.TestCase):
    for method in ("request","setUp","launch","call","reject","snapshot"):
        locals()[method]=getattr(reference.TestReview,method)
    stop=staticmethod(reference.TestReview.stop)

    def test_typed_same_source_and_no_archive_mutation(self):
        self.launch()
        def locked(brief=reference.BASE):
            p=reference.create(self,brief)
            at="/api/projects/"+p["id"]
            head=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
            return at,head
        at,h=locked()
        result_path=at+"/six-room-preview"
        north=reference.draft(h)
        west={**PACKET,"revision":h["revision"],"fingerprint":h["project_features"]["west_split_review"]["fingerprint"]}
        body={"north":north,"west":west}
        frozen=self.snapshot()
        prior={k:self.call(at+"/export/"+k+"?revision=2") for k in ("step","mesh","drawing-set")}
        history=self.call(at+"/history")
        page=self.call(at+"/drawings/C101?revision=1")
        review=self.call(result_path,body)
        self.assertEqual(review["kind"],"six_room_north_west_preview")
        self.assertFalse(review["committed"])
        self.assertNotIn("review_token",review)
        self.assertEqual(review["revision"],2)
        self.assertEqual(len(review["rooms"]),6)
        self.assertEqual(review["section"]["plane"]["coordinate_mm"],1000)
        self.assertEqual(review["section"]["scope"],"unsaved_six_room_candidate")
        self.assertEqual(review["court"],h["model"]["court"])
        self.assertEqual(set(review["changed_layers"]),{"walk_wall_north","walk_wall_west","room_divider_north_split","room_divider_west_split"})
        spans={door["id"]:door["station_mm"] for door in review["doors"]}
        self.assertEqual(spans,{"portal_north_west":[5735,6665],"portal_north_east":[9635,10565],
                                "portal_west_south":[4850,5750],"portal_west_north":[6550,7450]})
        duplicate=deepcopy(body)
        duplicate["west"]["rooms"][0]["name"]=north["rooms"][0]["name"]
        self.reject(result_path,duplicate,422)
        self.reject(result_path,{**body,"west":{**west,"revision":1}},422)
        self.reject(result_path+"/apply",body,404)
        self.reject(at+"/export/six-room-step?revision=2",None,404)
        self.assertEqual(history,self.call(at+"/history"))
        self.assertEqual(page,self.call(at+"/drawings/C101?revision=1"))
        self.assertEqual({k:self.call(at+"/export/"+k+"?revision=2") for k in prior},prior)
        self.assertEqual(self.snapshot(),frozen)
        other,foreign=locked()
        self.reject(other+"/six-room-preview",{"north":reference.draft(foreign),"west":west},422)
        wrong,changed=locked(reference.BASE.replace("entrance south","entrance east"))
        packet={**PACKET,"revision":changed["revision"],"fingerprint":changed["project_features"]["west_split_review"]["fingerprint"]}
        self.reject(wrong+"/six-room-preview",{"north":reference.draft(changed),"west":packet},422)
