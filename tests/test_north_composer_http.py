"""Actual local sentence-to-native preview, separate typed approval, pinned archive."""
from pathlib import Path
import json, subprocess, sys, unittest
from urllib.request import Request, urlopen

import test_five_room_divider_save as direct

class TestNorthComposer(unittest.TestCase):
    for n in ("setUp","call","reject","snapshot","split"):
        locals()[n]=getattr(direct.TestDividerSave,n)
    stop=staticmethod(direct.TestDividerSave.stop)

    def request(self,path,raw=None,content_type="application/json"):
        # Gate correctness and explicit approval, not a timing SLA while
        # multiple isolated native subprocesses compete for shared CPUs.
        if isinstance(raw,dict):raw=json.dumps(raw).encode()
        with urlopen(Request(self.origin+path,raw,{"Content-Type":content_type}),timeout=100) as res:
            body=res.read()
            return (json.loads(body) if res.headers.get_content_type()=="application/json" else body),res.headers

    def launch(self,enable):
        entry=Path(__file__).resolve().parents[1]/"archi"/"app.py"
        args=[sys.executable,str(entry),"--port","0","--data",str(self.store)]
        if enable:args+=["--enable-north-room-composer"]
        p=subprocess.Popen(args,text=True,stdout=subprocess.PIPE)
        self.addCleanup(self.stop,p)
        line=p.stdout.readline().strip()
        self.assertIn("http://127.0.0.1:",line)
        self.origin=line.split()[-1]
        return p

    def test_door_and_divider_keep_distinct_approval_domains(self):
        server=self.launch(False)
        pid,at,project=self.split()
        prefix=at+"/north-edit-chat"
        self.assertNotIn("north_edit_chat",project["project_features"])
        self.reject(prefix+"/propose",{"base_revision":3,"instruction":"yes"},404)
        self.stop(server);self.launch(True)
        self.assertTrue(self.call(at)["project_features"]["north_edit_chat"])
        old=self.call(at+"/export/step?revision=3")
        c101=self.call(at+"/drawings/C101?revision=1")
        source=self.snapshot()
        def propose(text,n=3):return self.call(prefix+"/propose",{"base_revision":n,"instruction":text})
        for text in ("yes","Move the walk doorway for West Room 10 cm east.","Move the exterior entrance east.","Move the walk doorway 10 cm west."):
            out=propose(text)
            self.assertEqual(out["kind"],"north_chat_no_action")
            self.assertFalse(out["committed"])
            self.assertNotIn("result",out)
        ask=propose("Nudge the shared wall between Music Room and Guest Room eastward by 420.")
        self.assertEqual(ask["kind"],"north_chat_clarification")
        self.assertEqual(ask["edit_kind"],"divider")
        self.assertFalse(ask["committed"])
        token=ask["result"]["clarification_token"]
        divider=at+"/five-room-divider"
        door=at+"/five-room-door"
        cut=self.call(divider+"/propose",{"clarification_token":token,"answer":"millimetres"})
        self.assertEqual(cut["operation"],direct.MOVE)
        for placeholder in (prefix+"/apply",prefix+"/cancel"):
            self.reject(placeholder,{"operation":cut["operation"],"review_token":cut["review_token"]},404)
        door_phrase="Move the North walk doorway for Music Room 10 cm east."
        wrap=propose(door_phrase)
        self.assertEqual(wrap["kind"],"north_chat_preview")
        self.assertEqual(wrap["edit_kind"],"door")
        self.assertFalse(wrap["committed"])
        opening=wrap["result"]
        self.assertEqual(opening["operation"],{"type":"courtyard_north_walk_door_move","base_revision":3,"opening":"portal_north_west","delta_mm":100})
        self.assertEqual(opening["door"]["station_mm"],[5835,6765])
        self.reject(door+"/apply",{"operation":opening["operation"],"review_token":cut["review_token"]},422)
        self.reject(divider+"/apply",{"operation":cut["operation"],"review_token":opening["review_token"]},422)
        self.assertEqual(self.snapshot(),source)
        new1=self.call(divider+"/apply",{"operation":cut["operation"],"review_token":cut["review_token"]})
        self.assertEqual(new1["revision"],4)
        self.assertEqual(new1["model"]["portals"],project["model"]["portals"])
        self.reject(prefix+"/propose",{"base_revision":3,"instruction":door_phrase},422)
        live=propose(door_phrase,n=4)["result"]
        new2=self.call(door+"/apply",{"operation":live["operation"],"review_token":live["review_token"]})
        self.assertEqual(new2["revision"],5)
        self.assertEqual(new2["policy"],{"exterior_locked":True})
        self.assertEqual(new2["model"]["court"],project["model"]["court"])
        self.assertEqual(self.call(at+"/export/step?revision=3"),old)
        self.assertEqual(self.call(at+"/drawings/C101?revision=1"),c101)
        self.assertEqual([row["revision"] for row in self.call(at+"/history")["revisions"]],[5,4,3,2,1])
