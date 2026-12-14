"""One missing slot is tied to one current sealed source, not one approval."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from five_room_divider_save import PendingSlots
import test_five_room_divider_save as d

BASE="Move the divider between Music Room and Guest Room"
ASK_UNIT=BASE+" 420 east"
ASK_DIRECTION=BASE+" 42 cm"

class DividerClarification(unittest.TestCase):
    for f in ("request","setUp","launch","call","reject","snapshot","split"):
        locals()[f]=getattr(d.TestDividerSave,f)
    stop=staticmethod(d.TestDividerSave.stop)

    def test_live_short_reply_never_applies_and_pinned_cad_is_immutable(self):
        server=self.launch()
        one=self.split()[1]; two=self.split()[1]
        review=one+"/five-room-divider/propose"
        apply=one+"/five-room-divider/apply"
        old=self.call(one+"/export/step?revision=3")
        history=self.call(one+"/history"); before=self.snapshot()
        def ask(phrase):
            obj=self.call(review,{"instruction":phrase})
            self.assertEqual(obj["kind"],"clarification")
            self.assertFalse(obj["committed"])
            self.assertNotIn("review_token",obj)
            self.assertNotIn("operation",obj)
            self.assertRegex(obj["clarification_token"],r"^[0-9a-f]{48}$")
            return obj["clarification_token"]
        def reply(token,text): return {"clarification_token":token,"answer":text}
        nolease=self.call(review,{"instruction":BASE+" east"})
        self.assertEqual(nolease["required"],["distance","unit"])
        self.assertNotIn("clarification_token",nolease)
        token=ask(ASK_UNIT)
        self.reject(two+"/five-room-divider/propose",reply(token,"millimetres"),422)
        self.reject(apply,reply(token,"mm"),422)
        self.reject(apply,{"operation":d.MOVE,"review_token":token},422)
        obj=self.call(review,reply(token,"Millimetres."))
        self.assertEqual(obj["operation"],d.MOVE)
        self.assertEqual(obj["changed_layers"],["room_divider_north_split"])
        self.assertFalse(obj["committed"])
        self.assertRegex(obj["review_token"],r"^[0-9a-f]{64}$")
        self.reject(review,reply(token,"mm"),422)
        save={"operation":obj["operation"],"review_token":obj["review_token"]}
        token=ask(ASK_DIRECTION)
        off=self.call(review,reply(token,"West"))
        self.assertEqual(off["operation"],{**d.MOVE,"delta_mm":-420})
        token=ask(ASK_UNIT)
        cancelled=self.call(review,{"cancel_clarification":token})
        self.assertEqual(cancelled,{"kind":"clarification_cancelled","committed":False})
        self.reject(review,reply(token,"mm"),422)
        token=ask(ASK_UNIT)
        self.assertEqual(self.call(review,reply(token,"mm and move the door"))["kind"],"unsupported")
        self.reject(review,reply(token,"mm"),422)
        token=ask(ASK_UNIT); newer=ask(ASK_DIRECTION)
        self.reject(review,reply(token,"mm"),422)
        self.call(review,{"instruction":"Move the door instead"})
        self.reject(review,reply(newer,"east"),422)
        token=ask(ASK_UNIT); self.stop(server); self.launch()
        self.reject(review,reply(token,"mm"),422)
        self.assertEqual(before,self.snapshot())
        self.assertEqual(old,self.call(one+"/export/step?revision=3"))
        self.assertEqual(history,self.call(one+"/history"))
        # A different, approved native move changes the sealed head.
        checked=self.call(review,{"operation":d.MOVE})
        stale=ask(ASK_UNIT)
        saved=self.call(apply,{"operation":checked["operation"],"review_token":checked["review_token"]})
        self.assertEqual(saved["revision"],4)
        self.assertEqual(saved["policy"],{"exterior_locked":True})
        frozen=self.snapshot()
        self.reject(review,reply(stale,"mm"),422)
        self.reject(apply,save,422)
        self.assertEqual(frozen,self.snapshot())
        self.assertEqual(old,self.call(one+"/export/step?revision=3"))

    def test_lease_cannot_move_between_sources_and_expires_in_memory(self):
        slots=PendingSlots(); a=("/root","first"); b=("/root","second")
        with patch("five_room_divider_save.time.monotonic",return_value=0):
            tok=slots.open(a,{"revision":3,"sha256":"x"},"example original")
            tok2=slots.open(b,{"revision":4,"sha256":"y"},"other original")
        with patch("five_room_divider_save.time.monotonic",return_value=179):
            with self.assertRaises(ValueError): slots.take(b,tok)
            self.assertEqual(slots.take(b,tok2)[0]["revision"],4)
        with patch("five_room_divider_save.time.monotonic",return_value=180):
            with self.assertRaises(ValueError): slots.take(a,tok)
