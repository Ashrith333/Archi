"""Synthetic escape regression. Run tests/v4_repeat_routes_http.py NEW_OUTPUT; never targets a live service."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
from v4_midpoint_http import server, drawing, DOORS, MOVE, PAIR, CENTER


def snapshot(folder):
    return {p.relative_to(folder):(hashlib.sha256(p.read_bytes()).digest(),p.stat().st_mtime_ns)
            for p in folder.rglob("*") if p.is_file()}


def run(out):
    out.mkdir(mode=0o700)
    original=out/"original"
    original.mkdir(mode=0o700)
    with server(original) as req:
        pid=req("/api/projects",drawing(),201)["id"]
        at="/api/projects/"+pid
        ask,save=at+"/chat/propose",at+"/chat/apply"
        for n,instruction in enumerate((*DOORS,MOVE,PAIR,CENTER),1):
            body=dict(revision=n,instruction=instruction)
            review=req(ask,body)
            if n<4:assert review["operation"]["type"]=="partition_doorway_move"
            row=req(save,dict(body,proposal_token=review["proposal_token"]),201)
            assert row["revision"]==n+1
        assert row["operation"]["type"]=="v4_door_center"
    frozen=snapshot(original)
    # Branch only closed, synthetic fixtures; preserve the same project ID.
    for branch in ("direct","restore","rules","limit"):
        folder=out/branch
        shutil.copytree(original,folder)
        with server(folder) as req:
            def refuse(n):
                before=snapshot(folder)
                for line in ("Move D65 50 mm west","Center D65","Move D66 75 mm north",
                             "Move it another 25 mm west"):
                    args=dict(revision=n,instruction=line)
                    rejected=req(ask,args,422)
                    assert "proposal_token" not in rejected and rejected.get("error")
                    if branch=="limit" and "it " not in line:assert "revision 15" in rejected["error"]
                    req(save,dict(args,proposal_token="a"*64),422)
                assert snapshot(folder)==before
            if branch=="direct":
                assert req(at+"/partitions/P26/doorway",dict(revision=7,delta_mm=-50),201)["revision"]==8
            elif branch=="restore":
                assert req(at+"/restore",dict(revision=6),201)["revision"]==8
            elif branch=="rules":
                assert req(at+"/rules",dict(revision=7,exterior_locked=False),201)["revision"]==8
            else:
                for n in range(7,16):
                    context=dict(req(at+"/context")["design_context"],occupants=n)
                    assert req(at+"/context",dict(revision=n,context=context),201)["revision"]==n+1
                    if n==14:refuse(15)
                refuse(16)
                assert req(at+"/partitions/P26/doorway",dict(revision=16,delta_mm=-50),201)["revision"]==17
                refuse(17)
                continue
            refuse(8)
            if branch=="rules":
                req(at+"/rules",dict(revision=8,exterior_locked=True),201)
            else:
                context=dict(req(at+"/context")["design_context"],occupants=7)
                req(at+"/context",dict(revision=8,context=context),201)
            refuse(9)
    # The same V4 topology at R7 without a midpoint is an ordinary project.
    other=out/"other"
    other.mkdir(mode=0o700)
    with server(other) as req:
        route="/api/projects/"+req("/api/projects",drawing(),201)["id"]
        for n in range(1,7):
            ctx=dict(req(route+"/context")["design_context"],occupants=n)
            assert req(route+"/context",dict(revision=n,context=ctx),201)["revision"]==n+1
        args=dict(revision=7,instruction="Move D65 50 mm west")
        token=req(route+"/chat/propose",args)
        assert token["operation"]["type"]=="partition_doorway_move"
        assert req(route+"/chat/apply",dict(args,proposal_token=token["proposal_token"]),201)["revision"]==8
    assert frozen==snapshot(original)
    print(json.dumps(dict(mixed_routes_refused=True,pre_r7=True,unrelated_r7=True,brief_r16=True,direct_r17=True)))


if __name__=="__main__":
    if not __debug__:raise SystemExit("Assertions required")
    run(Path(sys.argv[1]).resolve())
