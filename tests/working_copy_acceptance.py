"""Opt-in native/HTTP gate. Only fresh synthetic stores under a NEW output folder."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

from v4_midpoint_http import ROOT, server, drawing, DOORS, MOVE, PAIR, CENTER


def snapshot(root):
    return {p.relative_to(root): (sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns,
                                  p.stat().st_ino) for p in root.rglob("*") if p.is_file()}


def run(out, *, tail=False):
    out.mkdir(mode=0o700)
    source, branch = out/"source", out/"branch"
    source.mkdir(mode=0o700)
    def check(src, dst, *args, refused=False):
        cmd=[sys.executable, "-B", str(ROOT/"archi/working_copy.py"), "--data", str(src),
             "--project", pid, "--new-data", str(dst), *args]
        proc=subprocess.run(cmd, capture_output=True, timeout=240, cwd=ROOT)
        if refused:
            assert proc.returncode==2 and b"Another writable Archi service" in proc.stderr,proc.stderr
            assert not dst.exists()
            return
        assert proc.returncode==0, proc.stderr
        return json.loads(proc.stdout)

    def edit(req,n,text):
        ask=dict(revision=n,instruction=text)
        token=req(at+"/chat/propose",ask)["proposal_token"]
        after=req(at+"/chat/apply",dict(ask,proposal_token=token),201)
        assert after["revision"]==n+1 and after["policy"]["exterior_locked"] is True
        return after

    def clone(src,dst,n):
        before=snapshot(src)
        plan=check(src,dst)
        assert not dst.exists() and plan["status"]=="dry-run" and plan["revision"]==n
        result=check(src,dst,"--confirm",plan["confirm"])
        assert result["status"]=="verified" and result["content_sha256"]==plan["content_sha256"]
        assert before==snapshot(src)
        receipt=(dst/".archi-working-copy-v2.json").read_bytes()
        assert sha256(receipt).hexdigest()==result["receipt_sha256"]
        assert json.loads(receipt)==dict(plan,status="staged-verified",schema="archi-working-copy-v2")
        before=snapshot(src/pid)
        copied=snapshot(dst/pid)
        assert before.keys()==copied.keys() and len(copied)==2+4*n
        for name,entry in copied.items():
            assert entry[:2]==before[name][:2] and entry[2]!=before[name][2]
        return result["content_sha256"]

    with server(source) as req:
        pid=req("/api/projects",drawing(),201)["id"]
        at="/api/projects/"+pid
        for n,text in enumerate((*DOORS,MOVE,PAIR),1):
            edit(req,n,text)
        if tail:
            edit(req,6,CENTER)
            context=dict(req(at+"/context")["design_context"],occupants=8)
            assert req(at+"/context",dict(revision=7,context=context),201)["revision"]==8
            for j,text in enumerate(("Move D65 10 cm west","Move D66 75 mm north",
                                     "Move it another 5 cm south","Center D66"),8):
                edit(req,j,text)
        n=12 if tail else 6
        title=req(at+"/display-name",dict(revision=n,version=None,name="Synthetic V4 copy"))
        check(source,branch,refused=True)
        originals=[req(at+f"?revision={i}")["model"] for i in range(1,n+1)]
        steps=[req(at+f"/export/step?revision={i}") for i in range(1,n+1)]
    frozen=snapshot(source)
    first=clone(source,branch,n)
    with server(branch) as req:
        assert req(at)["revision"]==n
        assert req("/api/projects")["projects"][0]["display_name"]==title["display_name"]
        for i in range(1,n+1):
            assert req(at+f"?revision={i}")["model"]==originals[i-1]
            assert req(at+f"/export/step?revision={i}")==steps[i-1]
        saved=edit(req,n,"Move D65 50 mm east" if tail else CENTER)
        assert saved["operation"]["type"]==("v4_door_offset" if tail else "v4_door_center")
        if tail:
            assert saved["model"]["partitions"][0]["doorway"]["center"]==3705
            assert saved["design_context"]==context
    assert snapshot(source)==frozen
    second=out/"second"
    next_hash=clone(branch,second,n+1)
    with server(second) as req:
        assert req(at)["revision"]==n+1 and req(at)["model"]==saved["model"]
        history=req(at+"/history")
        assert history["complete"] and [x["revision"] for x in history["revisions"]]==list(range(n+1,0,-1))
        for i in range(1,n+1):
            assert req(at+f"/export/step?revision={i}")==steps[i-1]
    assert snapshot(source)==frozen
    print(json.dumps({"source_unchanged":True, f"r{n}_sha256":first, f"r{n+1}_sha256":next_hash, "pinned_steps":n}))


if __name__=="__main__":
    if not __debug__ or not (len(sys.argv)==2 or (len(sys.argv)==3 and sys.argv[2]=="--tail")):
        raise SystemExit("python -B tests/working_copy_acceptance.py NEW_OUTPUT_FOLDER [--tail]")
    run(Path(sys.argv[1]).resolve(),tail=len(sys.argv)==3)
