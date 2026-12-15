"""Studio checklist live local HTTP, exact recorded geometry and no writes."""
import json
import unittest

import test_north_composer_http as harness

TEMPLATE={"schema":"archi-studio-review","version":1,"checks":[
    {"id":"recorded_exterior_lock"},{"id":"recorded_exterior_court_match"},
    {"id":"min_north_room_width","minimum_mm":7800},
    {"id":"min_north_walk_opening_span","minimum_mm":930}]}
INSPECT="/api/north-checklist/template"


class TestNorthChecklist(unittest.TestCase):
    for name in ("setUp","request","call","reject","snapshot","split","launch"):
        locals()[name]=getattr(harness.TestNorthComposer,name)
    stop=staticmethod(harness.TestNorthComposer.stop)

    def template(self,value=TEMPLATE):
        raw=json.dumps(value,indent=2)
        response=self.call(INSPECT,{"template_json":raw})
        self.assertEqual(response["template"],value)
        self.assertEqual(set(response),{"template","template_fingerprint"})
        self.assertRegex(response["template_fingerprint"],r"^[a-f0-9]{64}$")
        return {"template_json":raw,"template_fingerprint":response["template_fingerprint"]}

    def widen(self,at):
        review=self.call(at+"/north-edit-chat/propose",{
            "base_revision":3,"instruction":"Make the Music Room 200 mm wider"})["result"]
        self.call(at+"/five-room-divider/apply",{"operation":review["operation"],"review_token":review["review_token"]})

    def test_exact_revision_measurements_thresholds_baselines_and_read_only(self):
        self.launch(True)
        pid,at,_=self.split()
        url=at+"/north-checklist"
        old_step=self.call(at+"/export/step?revision=3")
        old_plan=self.call(at+"/export/split-plan?revision=3")
        pre3=self.snapshot()
        r3,=self.call(url)["revisions"]
        template=self.template()
        a=self.call(url,{**template,"selected":r3,"baseline":None})
        self.assertEqual((a["project_id"],a["selected"],a["baseline"]),(pid,r3,None))
        self.assertEqual(a["template_fingerprint"],template["template_fingerprint"])
        self.assertEqual([x["status"] for x in a["results"]],["pass","unknown","pass","pass"])
        self.assertEqual([m["mm"] for m in a["results"][2]["measure"]],[7850,7890])
        self.assertEqual([m["mm"] for m in a["results"][3]["measure"]],[930,930])
        self.assertEqual(a["plan_url"],at+"/export/split-plan?revision=3")
        self.assertEqual(self.call(a["plan_url"]),old_plan)
        self.assertEqual(self.snapshot(),pre3)
        self.widen(at)
        pre4=self.snapshot()
        r4,same_r3=self.call(url)["revisions"]
        self.assertEqual(same_r3,r3)
        self.assertEqual(self.call(url,{**template,"selected":r3,"baseline":None}),a)
        b=self.call(url,{**template,"selected":r4,"baseline":r3})
        self.assertEqual([x["status"] for x in b["results"]],["pass","pass","fail","pass"])
        self.assertEqual(b["results"][1]["measure"],{"exterior_matches":True,"court_matches":True})
        self.assertEqual([m["mm"] for m in b["results"][2]["measure"]],[8050,7690])
        self.assertEqual(b["plan_url"],at+"/export/split-plan?revision=4")
        self.assertNotEqual(self.call(b["plan_url"]),old_plan)
        harder=self.template({**TEMPLATE,"checks":[{**TEMPLATE["checks"][3],"minimum_mm":931}]})
        c=self.call(url,{**harder,"selected":r4,"baseline":r3})
        self.assertEqual(c["results"][0]["status"],"fail")
        self.assertEqual(self.call(at+"/export/step?revision=3"),old_step)
        self.assertEqual(self.snapshot(),pre4)

    def test_portable_order_and_invalid_inputs_never_mutate_projects(self):
        self.launch(True)
        pid,at,_=self.split()
        other,other_at,_=self.split()
        self.assertNotEqual(pid,other)
        url=at+"/north-checklist"; other_url=other_at+"/north-checklist"
        self.widen(at)
        pre=self.snapshot()
        r4,r3=self.call(url)["revisions"]
        other_r3,=self.call(other_url)["revisions"]
        portable={**TEMPLATE,"checks":list(reversed(TEMPLATE["checks"]))}
        template=self.template(portable)
        self.assertNotIn(pid,template["template_json"])
        self.assertNotIn(other,template["template_json"])
        self.assertEqual(self.call(INSPECT,{"template_json":json.dumps(portable,separators=(",",":"))})[
            "template_fingerprint"],template["template_fingerprint"])
        valid={**template,"selected":other_r3,"baseline":None}
        padding=template["template_json"]+"\t"*(2830-len(template["template_json"]))
        self.assertGreater(len(json.dumps({**valid,"template_json":padding})),4096)
        self.assertEqual(self.call(INSPECT,{"template_json":padding})["template_fingerprint"],template["template_fingerprint"])
        self.assertEqual(self.call(other_url,{**valid,"template_json":padding}),self.call(other_url,valid))
        self.reject(INSPECT,{"template_json":padding+" "*(3001-len(padding))},422)
        actual=self.call(other_url,valid)
        self.assertEqual([x["id"] for x in actual["results"]],[x["id"] for x in portable["checks"]])
        self.assertEqual(actual["project_id"],other)
        for invalid,status in [
            ({"selected":r3},409),({"template_fingerprint":"0"*64},409),
            ({"baseline":other_r3},422),({"baseline":r3},409),({"selected":r4},422),
            ({"selected":{"revision":2,"pin":r3["pin"]}},422),({"project_id":pid},422),
        ]:
            self.reject(other_url,{**valid,**invalid},status)
        for change in ("run_shell",True,930.0,30001):
            raw=json.dumps({**TEMPLATE,"checks":[{"id":"min_north_walk_opening_span","minimum_mm":change}]})
            self.reject(INSPECT,{"template_json":raw},422)
        for raw in ('{"schema":"archi-studio-review","version":1,"version":1,"checks":[{"id":"recorded_exterior_lock"}]}',
                    json.dumps({**TEMPLATE,"checks":[TEMPLATE["checks"][0]]*2}),
                    json.dumps({**TEMPLATE,"project_id":pid}),
                    json.dumps({**TEMPLATE,"checks":[{"id":"execute"}]})):
            self.reject(INSPECT,{"template_json":raw},422)
        self.assertEqual(self.snapshot(),pre)
