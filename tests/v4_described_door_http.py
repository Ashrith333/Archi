"""Real local chat propose/apply/reopen for one host-described doorway on synthetic CAD."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from v4_midpoint_http import server, drawing, DOORS, MOVE, PAIR, CENTER, cad
from v4_repeat_routes_http import snapshot

NATURAL="Could you move the door on the longer divider 5 cm west?"
EXACT="Move D65 50 mm west"
BAD=("Move the door on the divider 5 cm west",
     "Move the door on the longer divider 50 mm north",
     "Move the door on the longer divider 0.5 mm west",
     "Move the door on the longer divider 5 cm west and unlock",
     "Move the door on the longer divider 3.5 m east",
     "Move the door on divider P99 5 cm west")


def run(out):
    out.mkdir(mode=0o700)
    store=out/"store"
    store.mkdir(mode=0o700)
    with server(store) as req:
        imported=req("/api/projects",drawing(),201)
        at="/api/projects/"+imported["id"]
        ask,apply=at+"/chat/propose",at+"/chat/apply"
        refused=req(ask,dict(revision=1,instruction=NATURAL),422)
        assert "proposal_token" not in refused and "midpoint" in refused["error"]
        for n,line in enumerate((*DOORS,MOVE,PAIR,CENTER),1):
            body=dict(revision=n,instruction=line)
            review=req(ask,body)
            result=req(apply,dict(body,proposal_token=review["proposal_token"]),201)
            assert result["revision"]==n+1
        original=snapshot(store)
        body={"revision":7,"instruction":NATURAL}
        preview=req(ask,body)
        canonical=req(ask,dict(body,instruction=EXACT))
        assert preview["committed"] is False and preview["operation"]==canonical["operation"]
        assert preview["proposal_token"]!=canonical["proposal_token"]
        assert preview["operation"]["steps"]==[
            dict(partition_id="P26",opening="D65",axis="x",from_mm=3755,to_mm=3705,delta_mm=-50)]
        assert [m["layer"] for m in preview["preview"]["meshes"]]==["partition_p26"]
        for text in BAD:
            args=dict(body,instruction=text)
            assert "proposal_token" not in req(ask,args,422)
            req(apply,dict(args,proposal_token=preview["proposal_token"]),422)
        req(apply,dict(body,proposal_token=canonical["proposal_token"]),422)
        old_step=req(at+"/export/step?revision=7")
        assert snapshot(store)==original
        saved=req(apply,dict(body,proposal_token=preview["proposal_token"]),201)
        assert saved["revision"]==8 and saved["policy"]=={"exterior_locked":True}
        expected=deepcopy(result["model"])
        expected["partitions"][0]["doorway"]["center"]=3705
        assert saved["model"]==expected
        req(apply,dict(body,proposal_token=preview["proposal_token"]),409)
    with server(store) as req:
        live=req(at)
        assert (live["model"],live["revision"],live["operation"])==(expected,8,saved["operation"])
        hist=req(at+"/history")
        assert hist["complete"] and [row["revision"] for row in hist["revisions"]]==list(range(8,0,-1))
        assert req(at+"/export/step?revision=7")==old_step
        cad_output=out/"r8-cad"
        cad_output.mkdir(mode=0o700)
        cad(req(at+"/export/step?revision=8"),cad_output,4805,3705)
    print(json.dumps({"native_r8_cold_reopen":True,"protected_r7_step_bytes":True,
                      "reviewed_host":"P26","doorway":"D65","delta_mm":-50,"unsafe_refusals":len(BAD)}))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    run(Path(sys.argv[1]).resolve())
