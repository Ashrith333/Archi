"""Exact width intent layered on the existing confirmed native divider operation."""
import unittest

import test_north_composer_http as composer
from north_width_goal import resolve, verify, WidthRefused
from north_divider_move import ROOMS,DIVIDER
from test_dxf import read_step
from test_ifc import bounds,common_volume,volume


class TestNorthWidthGoal(unittest.TestCase):
    for name in ("setUp","request","call","reject","snapshot","split","launch"):
        locals()[name]=getattr(composer.TestNorthComposer,name)
    stop=staticmethod(composer.TestNorthComposer.stop)

    @staticmethod
    def spans(rows):
        return {r["id"]:r["rect_mm"][2]-r["rect_mm"][0] for r in rows}

    def test_exact_relative_and_absolute_preview_reuse_signed_divider_authority(self):
        self.launch(True)
        pid,at,project=self.split()
        prior=project["model"]
        widths=self.spans(prior["rooms"])
        west,east=ROOMS
        west_width,east_width=widths[west],widths[east]
        proposal_path=at+"/north-edit-chat/propose"
        def ask(command,n=3):
            return self.call(proposal_path,{"base_revision":n,"instruction":command})
        old=self.call(at+"/export/step?revision=3")
        old_plan=self.call(at+"/drawings/C101?revision=1")
        before=self.snapshot()
        relative=ask("Make the Music Room 200 mm wider.")
        abs_equiv=ask(f'Make "Music Room" {(west_width+200)/1000:g} m wide.')
        self.assertEqual(relative,abs_equiv)
        east_absolute=ask(f"Could you make the Guest Room {(east_width+150)/1000:g} m wide?")
        self.assertEqual(east_absolute["result"]["operation"]["delta_mm"],-150)
        self.assertEqual(east_absolute["width_goal"],dict(room_id=east,room_name="Guest Room",from_mm=east_width,to_mm=east_width+150))
        self.assertEqual(relative["width_goal"],dict(room_id=west,room_name="Music Room",from_mm=west_width,to_mm=west_width+200))
        self.assertEqual((relative["kind"],relative["edit_kind"],relative["committed"]),("north_chat_preview","divider",False))
        review=relative["result"]
        direct={"type":"courtyard_north_divider_move","base_revision":3,"delta_mm":200}
        self.assertEqual(review["operation"],direct)
        self.assertEqual(review["changed_layers"],[DIVIDER])
        self.assertEqual(self.spans(review["rooms"]),{west:west_width+200,east:east_width-200})
        for a,b,sign in zip(review["prior_rooms"],review["rooms"],(1,-1)):
            self.assertEqual(b["area_mm2"]-a["area_mm2"],sign*200*2820)
        ordinary=self.call(at+"/five-room-divider/propose",{"operation":direct})
        self.assertEqual(review,ordinary)
        self.assertEqual(self.snapshot(),before)
        apply_path=at+"/five-room-divider/apply"
        self.reject(at+"/north-edit-chat/apply",{"operation":direct,"review_token":review["review_token"]},404)
        self.reject(apply_path,{"operation":{**direct,"delta_mm":199},"review_token":review["review_token"]},422)
        before_stage=self.snapshot()
        next_row=self.call(apply_path,{"operation":direct,"review_token":review["review_token"]})
        self.assertEqual((next_row["id"],next_row["revision"],next_row["policy"]),
                         (pid,4,{"exterior_locked":True}))
        self.assertEqual(self.spans(next_row["model"]["rooms"])[west],west_width+200)
        self.assertEqual(next_row["model"]["portals"],prior["portals"])
        self.assertEqual(next_row["model"]["court"],prior["court"])
        self.assertEqual([x for x in next_row["model"]["walls"] if x["id"]!=DIVIDER],
                         [x for x in prior["walls"] if x["id"]!=DIVIDER])
        self.assertEqual(self.call(at+"/export/step?revision=3"),old)
        self.assertEqual(self.call(at+"/drawings/C101?revision=1"),old_plan)
        old_solids={tuple(round(v,3) for v in bounds(s)):s for s in read_step(old,self.folder)}
        new_solids={tuple(round(v,3) for v in bounds(s)):s
                    for s in read_step(self.call(at+"/export/step?revision=4"),self.folder)}
        self.assertEqual(set(old_solids)-set(new_solids),{(8040,9290,0,8220,12110,3200)})
        self.assertEqual(set(new_solids)-set(old_solids),{(8240,9290,0,8420,12110,3200)})
        for key in set(old_solids)&set(new_solids):
            self.assertAlmostEqual(common_volume(old_solids[key],new_solids[key]),volume(old_solids[key]),delta=1)
        after=self.snapshot()
        for key,stamp in before_stage.items():
            if "/revision-" in key:
                self.assertEqual(after[key],stamp)
        self.reject(apply_path,{"operation":direct,"review_token":review["review_token"]},422)
        self.reject(proposal_path,{"base_revision":3,"instruction":"Make the Music Room 200 mm wider."},422)

    def test_unproved_goals_fail_closed_without_saving_or_minting_tokens(self):
        self.launch(True)
        _,at,project=self.split()
        project=project["model"]
        before=self.snapshot()
        at+="/north-edit-chat/propose"
        want=self.spans(project["rooms"])[ROOMS[0]]
        for raw in ("Make this room 200 mm wider","Make Music 200 mm wider","Make the Music Room wider",
                    "Make the Music Room 200 wider","Make the Music Room 2 ft wider",
                    "Make the Music Room 1.2345 mm wider","Make the Music Room 0 mm wider",
                    "Make the Music Room 200 mm wider and move a door",
                    "Make Music Room and Guest Room 200 mm wider",
                    "Make the Music Room 200 mm wider to the north",
                    f"Make the Music Room {want} mm wide","Make the Music Room 900 mm wide"):
            with self.subTest(raw=raw):
                answer=self.call(at,{"base_revision":3,"instruction":raw})
                self.assertEqual(answer["kind"],"north_chat_no_action")
                self.assertIs(answer["committed"],False)
                self.assertNotIn("result",answer)
        self.reject(at,{"base_revision":3,"instruction":"Make the Music Room 4.0 m wide"},422)
        self.reject(at,{"base_revision":3,"instruction":"Make the Music Room 200 mm wider","width_goal":{}},422)
        self.assertEqual(self.snapshot(),before)
        # Duplicate exact names are refused even if another branch could produce a numeric move.
        competing=next(r for r in project["rooms"] if r["id"] not in ROOMS)
        competing["name"]="Music Room"
        with self.assertRaisesRegex(WidthRefused,"Name exactly one"):
            resolve("Make the Music Room 200 mm wider",project,3)

    def test_preview_metadata_rejects_inconsistent_native_width(self):
        self.launch(True)
        _,at,_=self.split()
        proposed=self.call(at+"/north-edit-chat/propose",{"base_revision":3,"instruction":"Make the Music Room 200 mm wider"})
        review=proposed["result"]
        goal=proposed["width_goal"]
        verify(goal,review)
        with self.assertRaises(WidthRefused):
            verify({**goal,"to_mm":goal["to_mm"]+1},review)
        review["rooms"][1]["rect_mm"][2]+=1
        with self.assertRaises(WidthRefused):
            verify(goal,review)
