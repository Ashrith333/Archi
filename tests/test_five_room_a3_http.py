"""Fixed physical A3 size and native scale for exact selected five-room files."""
import unittest
import fitz
from reportlab.lib.units import mm
import test_five_room_divider_save as scenario
import test_north_split_review_http as trial
import test_project_chat as harness

class TestFiveRoomA3(unittest.TestCase):
    for f in ("request","setUp","launch","call","reject","snapshot"):
        locals()[f]=getattr(harness.ProjectChatWorkflow,f)
    stop=staticmethod(harness.ProjectChatWorkflow.stop)
    split=scenario.TestDividerSave.split

    def plan(self,at,n,divider_x_mm):
        raw,headers=self.request(at+"/export/split-plan-a3?revision="+str(n))
        self.assertEqual(headers.get_content_type(),"application/pdf")
        self.assertIn(f"archi-five-room-r{n}-a3-1-50-measured-plan.pdf",headers["Content-Disposition"])
        with fitz.open(stream=raw,filetype="pdf") as doc:
            self.assertEqual(len(doc),1)
            page=doc[0]
            self.assertAlmostEqual(page.rect.width/mm,420,places=3)
            self.assertAlmostEqual(page.rect.height/mm,297,places=3)
            self.assertFalse(page.get_images(full=True))
            text=page.get_text()
            for label in (f"REVISION {n}","1:50","16,300 overall","12,300 overall","Print at actual size (100%)"):
                self.assertIn(label,text)
            self.assertEqual(text.count("930 clear"),2)
            geometry=[p for p in page.get_drawings() if p["color"] and
                      all(abs(x-y)<.002 for x,y in zip(p["color"],(.13,.32,.45)))]
            self.assertEqual(len(geometry),1)
            self.assertAlmostEqual(geometry[0]["rect"].x0/mm,52+divider_x_mm/50,places=2)
        return raw

    def test_actual_vector_plan_at_one_to_fifty_without_archive_writes(self):
        server=self.launch()
        pid,at,_=self.split()
        before=self.snapshot()
        self.assertIn("split-plan-a3",self.call(at)["export_formats"])
        a=self.plan(at,3,8040)
        original=self.call(at+"/export/step?revision=3")
        self.assertEqual(self.snapshot(),before)
        move=at+"/five-room-divider/"
        token=self.call(move+"propose",{"operation":scenario.MOVE})["review_token"]
        self.assertEqual(self.call(move+"apply",{"operation":scenario.MOVE,"review_token":token})["revision"],4)
        frozen=self.snapshot()
        self.stop(server);self.launch()
        self.assertEqual(self.plan(at,3,8040),a)
        self.assertNotEqual(self.plan(at,4,8460),a)
        self.assertEqual(self.call(at+"/export/step?revision=3"),original)
        self.reject(at+"/export/split-plan-a3",None,422)
        self.reject(at+"/export/split-plan-a3?revision=1",None,404)
        self.reject(at+"/export/split-plan-a3?revision=3&scale=100",None,422)
        self.assertEqual(self.snapshot(),frozen)

    def test_valid_native_project_outside_paper_fit_does_not_scale(self):
        self.launch()
        base=trial.create(self,trial.BASE.replace("12.3 m north-south","13.4 m north-south"))
        at="/api/projects/"+base["id"]
        head=self.call(at+"/rules",{"revision":1,"exterior_locked":True})
        packet=trial.draft(head)
        ticket=self.call(at+"/north-split-review",packet)["review_token"]
        r3=self.call(at+"/north-split-review/apply",{"draft":packet,
             "review_token":ticket,"acknowledge_read_only":True})
        self.assertEqual(r3["checks"]["solids"],21)
        self.assertIn("split-plan-dxf",r3["export_formats"])
        self.assertNotIn("split-plan-a3",r3["export_formats"])
        before=self.snapshot()
        self.reject(at+"/export/split-plan-a3?revision=3",None,422)
        self.assertEqual(self.snapshot(),before)
