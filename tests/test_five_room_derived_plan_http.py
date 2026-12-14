"""The derived five-room export reads one explicit sealed geometry revision."""
from io import StringIO
import unittest

import ezdxf
import test_five_room_divider_save as scenario
import test_north_split_review_http as trial
import test_project_chat as harness

DIVIDER="ARCHI_CUT_ROOM_DIVIDER_NORTH_SPLIT"
WALK="ARCHI_CUT_WALK_WALL_NORTH"

class TestDerivedFiveRoomPlan(unittest.TestCase):
    for f in ("request","setUp","launch","call","reject","snapshot"):
        locals()[f]=getattr(harness.ProjectChatWorkflow,f)
    stop=staticmethod(harness.ProjectChatWorkflow.stop)
    split=scenario.TestDividerSave.split

    def read(self, at, revision):
        raw=self.call(at+"/export/split-plan-dxf?revision="+str(revision))
        d=ezdxf.read(StringIO(raw.decode("utf-8")))
        self.assertEqual(d.dxfversion,"AC1032")
        self.assertEqual(d.units,4)
        out={}
        for e in d.modelspace():
            self.assertEqual(e.dxftype(),"LWPOLYLINE")
            self.assertTrue(e.closed)
            self.assertEqual(e.dxf.elevation,0)
            out.setdefault(e.dxf.layer,[]).append(tuple(e.get_points("xy")))
        return out

    def test_explicit_archived_geometry_and_older_format_scope(self):
        server=self.launch()
        pid,at,_=self.split()
        route=at+"/five-room-divider/"
        before=self.snapshot()
        plan=self.read(at,3)
        self.assertEqual(sum(map(len,plan.values())),19)
        self.assertEqual(len(plan),13)
        self.assertEqual(len(plan[WALK]),3)
        self.assertEqual(self.snapshot(),before)
        token=self.call(route+"propose",{"operation":scenario.MOVE})["review_token"]
        self.assertEqual(self.call(route+"apply",{"operation":scenario.MOVE,"review_token":token})["revision"],4)
        sealed=self.snapshot()
        original_step=self.call(at+"/export/step?revision=3")
        updated_step=self.call(at+"/export/step?revision=4")
        self.stop(server);self.launch()
        old=self.read(at,3)
        updated=self.read(at,4)
        self.assertEqual(old,plan)
        self.assertEqual([k for k in old if old[k]!=updated[k]],[DIVIDER])
        self.assertEqual(len(updated[DIVIDER]),1)
        self.assertEqual(set(updated[DIVIDER][0]),{(8460,9290),(8640,9290),(8640,12110),(8460,12110)})
        self.assertEqual(updated[WALK],old[WALK])
        self.assertEqual(self.call(at+"/export/step?revision=3"),original_step)
        self.assertEqual(self.call(at+"/export/step?revision=4"),updated_step)
        for query,status in (("",422),("?revision=2",404),("?revision=5",404),
                             ("?revision=3&layers="+WALK,422),("?revision=3&revision=4",422)):
            self.reject(at+"/export/split-plan-dxf"+query,None,status)
        self.reject(at+"/export/dwg?revision=4",None,404)
        self.assertEqual(self.snapshot(),sealed)

    def test_eligibility_is_measured_profile_not_absolute_number(self):
        self.launch()
        p=trial.create(self)
        at="/api/projects/"+p["id"]
        for n,value in ((1,True),(2,False),(3,True)):
            head=self.call(at+"/rules",{"revision":n,"exterior_locked":value})
        self.reject(at+"/export/split-plan-dxf?revision=3",None,404)
        packet=trial.draft(head)
        token=self.call(at+"/north-split-review",packet)["review_token"]
        self.assertEqual(self.call(at+"/north-split-review/apply",{"draft":packet,"review_token":token,
            "acknowledge_read_only":True})["revision"],5)
        frozen=self.snapshot()
        self.assertEqual(sum(map(len,self.read(at,5).values())),19)
        self.reject(at+"/export/split-plan-dxf?revision=3",None,404)
        self.assertEqual(self.snapshot(),frozen)
