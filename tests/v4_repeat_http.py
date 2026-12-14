"""Opt-in synthetic integration. Run tests/v4_repeat_http.py NEW_DIRECTORY. No directed input."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
from v4_midpoint_http import drawing, DOORS, MOVE, PAIR, CENTER, server, cad


def run(out):
    out.mkdir(mode=0o700)
    store=out/"store"
    store.mkdir(mode=0o700)
    def snapshot():
        return {p.relative_to(store):(hashlib.sha256(p.read_bytes()).digest(),p.stat().st_mtime_ns)
                for p in store.rglob("*") if p.is_file()}
    with server(store) as req:
        pid=req("/api/projects",drawing(),201)["id"]
        at="/api/projects/"+pid
        ask=at+"/chat/propose"
        save=at+"/chat/apply"
        for n,line in enumerate((*DOORS,MOVE,PAIR,CENTER),1):
            body=dict(revision=n,instruction=line)
            t=req(ask,body)["proposal_token"]
            seven=req(save,dict(body,proposal_token=t),201)
            assert seven["revision"]==n+1
        stale=dict(revision=7,instruction="Center D65")
        token=req(ask,stale)["proposal_token"]
        context=dict(req(at+"/context")["design_context"],occupants=8)
        assert req(at+"/context",dict(revision=7,context=context),201)["revision"]==8
        req(save,dict(stale,proposal_token=token),409)
        title="Synthetic follow-up"
        req(at+"/display-name",dict(revision=8,version=None,name=title))
        assert req(at)["revision"]==8
        before=snapshot()
        for line in ("Center D66","Center D65 and move D66","Move D41 10 cm east","Move D65 3.5 m east",
                     "Move it another 100 mm east","Move D66 4.5 mm south","Move D66 75 mm west"):
            req(ask,dict(revision=8,instruction=line),422)
        assert snapshot()==before
        target=deepcopy(seven["model"])
        for n,(line,k,to,delta) in enumerate((("Move D65 10 cm west",0,3655,25200000),
            ("Move D66 75 mm north",1,4880,15000000),("Move it another 5 cm south",1,4830,10000000),
            ("Center D66",1,4805,5000000)),8):
            body=dict(revision=n,instruction=line)
            preview=req(ask,body)
            assert preview["committed"] is False
            layer=("partition_p26","partition_p27")[k]
            assert [m["layer"] for m in preview["preview"]["meshes"]]==[layer]
            body["proposal_token"]=preview["proposal_token"]
            req(save,dict(body,instruction="Center D65"),422)
            assert snapshot()==before
            result=req(save,body,201)
            target["partitions"][k]["doorway"]["center"]=to
            assert result["id"]==pid and result["revision"]==n+1 and result["model"]==target
            assert result["policy"]=={"exterior_locked":True} and result["design_context"]==context
            assert result["operation"]==preview["operation"]
            req(save,body,409)
            changes=req(at+f"/compare?from_revision={n}&to_revision={n+1}")["layers"]
            assert len(changes)==7 and {r["layer"] for r in changes if r["status"]!="unchanged"}=={layer}
            for r in changes:
                assert all(abs(r[key]-(delta if r["layer"]==layer else 0))<1 for key in ("added_mm3","removed_mm3"))
            new=snapshot()
            assert all(new[key]==v for key,v in before.items() if key.name!="current")
            before=new
    with server(store) as req:
        h=req(at)
        assert h["revision"]==12 and h["model"]==target and h["display_name"]==title and h["design_context"]==context
        history=req(at+"/history")
        assert history["complete"] and [r["revision"] for r in history["revisions"]]==list(range(12,0,-1))
        assert req(at+"/chat")["complete"]
        assert req(at+"?revision=7")["model"]==seven["model"]
        for n,x,y in ((7,3755,4805),(9,3655,4805),(10,3655,4880),(11,3655,4830),(12,3655,4805)):
            cad(req(at+f"/export/step?revision={n}"),out,y,x)
        assert snapshot()==before
    print(json.dumps(dict(revision=12,verified_steps=5,history=12,display_name=True,context=True)))


if __name__=="__main__":
    if not __debug__:raise SystemExit("Assertions required")
    run(Path(sys.argv[1]).resolve())
