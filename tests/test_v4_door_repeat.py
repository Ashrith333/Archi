"""Synthetic R7+ model/replay contract only. No disk, CAD or runtime claims."""
from copy import deepcopy
import unittest
from design_context import context_for
from intake import InputError
from intent import move_context,operation_summary
from test_v4_door_center import saved
import v4_door_pair as door


def advance(head, proposal):
    row=dict(head,revision=head["revision"]+1,operation=proposal["operation"],model=proposal["model"])
    return door.replay(head,row)


def seven():
    h=saved()
    return advance(h,door.center(h,"d66"))


def brief(h):
    return door.replay_context(h,dict(h,revision=h["revision"]+1,
        operation={"type":"design_context_update"},design_context=dict(context_for(h),occupants=8)))


class RepeatedDoors(unittest.TestCase):
    def test_ordinary_requests_in_both_orders_after_r7_or_context(self):
        lines=["Could you please move door D65 10 cm to the west?", "Move D66 75 mm north."]
        for h in (seven(),brief(seven())):
            for order in (lines,lines[::-1]):
                row=h
                expected=deepcopy(h["model"])
                for line in order:
                    before=door.packed(row)
                    p=door.continue_request(row,line)
                    self.assertEqual(door.packed(row),before)
                    step=p["operation"]["steps"][0]
                    index=int("D66" in line)
                    expected["partitions"][index]["doorway"]["center"]+=75 if index else -100
                    self.assertEqual(door.packed(p["model"]),door.packed(expected))
                    self.assertEqual(step["opening"],"D66" if index else "D65")
                    self.assertEqual(step["axis"],"y" if index else "x")
                    self.assertEqual(p["layers"]["partition_p27" if index else "partition_p26"]["added_mm3"],
                                     15000000 if index else 25200000)
                    row=advance(row,p)
                    self.assertEqual(context_for(h),context_for(row))
                    self.assertIn(step["opening"],operation_summary(row["operation"]))
                    self.assertRaises(InputError,door.replay,row,row)
                self.assertEqual(row["revision"],h["revision"]+2)

    def test_described_host_matches_mark_and_canonical_replay(self):
        h=brief(seven())
        lines=(
            ("Could you move the door on the longer divider 5 cm west?", "Move D65 50 mm west"),
            ("Please shift the doorway in partition P27 by 75 mm to the north.", "Move D66 75 mm north"),
            ("Move the door on the north-south divider 0.05 m south", "Move D66 50 mm south"),
            ("Move the door on the spanning partition 3 cm east", "Move D65 30 mm east"),
        )
        for natural,exact in lines:
            with self.subTest(natural=natural):
                before=door.packed(h)
                proposal=door.continue_request(h,natural)
                self.assertEqual(proposal,door.continue_request(h,exact))
                self.assertEqual(door.packed(h),before)
                h=advance(h,proposal)

    def test_described_host_refuses_ambiguous_or_unsafe_edits(self):
        h=seven()
        lines=("Move the door on the divider 5 cm west",
               "Move both doors on the longer divider 5 cm west",
               "Move the door on the longer divider 5 cm left",
               "Move the door on the longer divider 5 cm north",
               "Move the door on the shorter divider 0.5 mm north",
               "Move the door on divider P99 50 mm east",
               "Move the door on the longer divider 5 cm west and unlock",
               "Move the door on the longer divider 5 cm west\n",
               "Move the door on the longer divider 5 mm west, then D66 north",
               "Move the door on the longer divider 0 mm west")
        before=door.packed(h)
        for line in lines:
            with self.subTest(line=line):
                self.assertRaises(InputError,door.continue_request,h,line)
        for unsafe in (dict(policy={"exterior_locked":False}),dict(revision=16),
                       dict(operation={"type":"restore"})):
            self.assertRaises(InputError,door.continue_request,dict(h,**unsafe),
                              "Move the door on the longer divider 50 mm west")
        tie=deepcopy(h)
        tie["model"]["depth"]=12110.
        tie["model"]["partitions"][1]["end"]=11910.
        for selector in ("longer","shorter"):
            with self.assertRaisesRegex(InputError,"Name one interior door"):
                door.continue_request(tie,f"Move the door on the {selector} divider 5 cm west")
        self.assertEqual(door.packed(h),before)

    def test_recenter_and_latest_only(self):
        h=brief(seven())
        h=advance(h,door.continue_request(h,"Move D66 100 mm north."))
        self.assertEqual(move_context(h["model"],h["operation"])["opening"],"D66")
        h=advance(h,door.continue_request(h,"Move it another 5 cm south."))
        self.assertEqual(h["operation"]["steps"][0]["from_mm"],4905)
        for line,index,target in (("Center D66",1,4805),("Center D65",0,4500)):
            h=advance(h,door.continue_request(h,line))
            self.assertEqual(h["model"]["partitions"][index]["doorway"]["center"],target)
            self.assertIsNone(move_context(h["model"],h["operation"]))
            self.assertRaises(InputError,door.continue_request,h,line)
            self.assertRaises(InputError,door.continue_request,h,"Move it another 50 mm south")

    def test_no_partial_or_unsafe(self):
        h=brief(seven())
        for line in ("Move it another 5 cm south","Move D65 0.5 mm west","Move D65 5.1 m east",
                     "Move D65 100 mm east and D66 50 mm north","Move D65 3.5 m east",
                     "Move D66 2 m north","Move D66 1 m west","Move D41 100 mm east",
                     "Move D65 100 mm east\n","Center D65 and unlock","Center D66",
                     "Center the door", "Move the first door 50 mm east","Move D65 a bit"):
            with self.subTest(line=line):
                self.assertRaises(InputError,door.continue_request,h,line)
        for bad in (dict(policy=dict(exterior_locked=False)),dict(policy=dict(exterior_locked=True,layer_locks=[1])),
                    dict(operation=dict(type="restore")),dict(revision=6)):
            self.assertRaises(InputError,door.continue_request,dict(h,**bad),"Center D65")

    def test_exact_parent_and_context(self):
        h=seven()
        ctx=brief(h)
        row=advance(ctx,door.continue_request(ctx,"Move D65 75 mm west"))
        for change in (dict(model={}),dict(id="other"),dict(revision=20),dict(source={}),
                       dict(policy={}),dict(extra=1),dict(checks=dict(solids=7,volume_mm3=1.0))):
            self.assertRaises(InputError,door.replay_context,h,dict(ctx,**change))
            self.assertRaises(InputError,door.replay,ctx,dict(row,**change))
        self.assertRaises(InputError,door.replay,dict(ctx,design_context=dict(ctx["design_context"],occupants=9)),row)
        for k,v in (("axis","y"),("partition_id","P27"),("opening","D66"),("delta_mm",-75.),("from_mm",3754)):
            wrong=deepcopy(row)
            wrong["operation"]["steps"][0][k]=v
            self.assertRaises(InputError,door.replay,ctx,wrong)

    def test_last_reviewed_revision(self):
        h=brief(seven())
        for n in range(9,16):
            h=advance(h,door.continue_request(h,"Move D65 10 mm west"))
            self.assertEqual(h["revision"],n)
        with self.assertRaisesRegex(InputError,"revision 15"):
            door.continue_request(h,"Center D65")

    def test_route_pinned_to_r7_not_latest_or_current_lock(self):
        base=seven()
        for tag in ("partition_doorway_move","rules_update","restore","design_context_update",door.OFFSET):
            head=dict(base,revision=8,operation=dict(type=tag),policy=dict(exterior_locked=tag!="rules_update"))
            def read(i):
                self.assertEqual(i,7)
                return dict(base,current_revision=8)
            self.assertTrue(door.anchored(head,read))
            if tag not in ("design_context_update",door.OFFSET):
                self.assertRaises(InputError,door.check_tail_tag,8,tag)
                self.assertRaises(InputError,door.continue_request,head,"Move D65 50 mm west")
                self.assertRaises(InputError,door.continue_request,head,"Center D65")
        for i in (7,8,9,15):
            head=dict(base,revision=i)
            self.assertTrue(door.anchored(head,lambda r:dict(base,current_revision=i)))
        capped=dict(brief(base),revision=16)
        self.assertTrue(door.anchored(capped,lambda r:dict(base,current_revision=16)))
        for line in ("Center D65","Move D65 75 mm west"):
            with self.assertRaisesRegex(InputError,"revision 15"):
                door.continue_request(capped,line)

    def test_other_projects_and_legacy_route(self):
        base=seven()
        forbidden=lambda r:self.fail("Unexpected archive lookup")
        for h in (saved(),dict(base,source={"kind":"brief"}),dict(base,model={"partitions":[]})):
            self.assertFalse(door.anchored(h,forbidden))
        for tag in ("partition_doorway_move","design_context_update","restore"):
            other=dict(base,operation=dict(type=tag),current_revision=7)
            self.assertFalse(door.anchored(other,lambda r:other))
        for bad in (dict(id="other"),dict(revision=8),dict(current_revision=9),
                    dict(policy={"exterior_locked":False}),dict(source={"kind":"pdf"})):
            anchor=dict(base,current_revision=7)
            anchor.update(bad)
            self.assertRaises(InputError,door.anchored,base,lambda r:anchor)

    def test_it_requires_last_typed_offset_for_followup(self):
        h=seven()
        shifted=advance(h,door.continue_request(h,"Move D65 100 mm west"))
        line="Move it another 25 mm west"
        door.continue_request(shifted,line)
        for row in (h,brief(shifted),dict(shifted,operation={"type":"restore"}),
                    dict(shifted,operation={"type":"partition_doorway_move","opening":"D65",
                            "partition_id":"P26","from_mm":3755.,"to_mm":3655.,"delta_mm":-100.})):
            self.assertRaises(InputError,door.continue_request,row,line)
