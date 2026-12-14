"""Synthetic cold R7 gate. Run: python -B tests/v4_midpoint_http.py NEW_OUTPUT_DIR [--v16-root FROZEN_V16B]

Requires native project dependencies. Never points to a running service or existing store.
"""
import argparse
import shutil
import hashlib
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from select import select
from urllib.error import HTTPError
from urllib.request import Request,build_opener,ProxyHandler
from v4_shift_browser import drawing,MOVE,DOORS

ROOT=Path(__file__).resolve().parents[1]
PAIR="Move D65 10 cm east and D66 150 mm north."
CENTER="Put D66 in the middle of its wall."
BAD=("Center it.","Center the door.","Center W21.","Center D41.","Center D65 and move D66.",
     "Center D65 but widen it.","Don't center D65.","Center D65 on P27.","Center the doorway on the left divider.",
     "Move D65 100 mm east, then center it.","Move D65 to the center and unlock the exterior.",
     "Center D65\n","Move D65 a bit and center D66.","Move the first doorway another 5 cm west.")


@contextmanager
def server(store,code=ROOT):
    env=dict(os.environ,STUDIO_ASTRA_VERIFY="0")
    env["PYTHONPATH"]=os.pathsep.join(filter(None,(str(code/"archi"),env.get("PYTHONPATH"))))
    proc=subprocess.Popen([sys.executable,"-Bu",str(code/"archi/app.py"),"--port","0","--data",str(store)],
                          stdout=subprocess.PIPE,text=True,cwd=code,env=env)
    try:
        assert select([proc.stdout],[],[],120)[0]
        origin=proc.stdout.readline().strip().split()[-1]
        assert origin.startswith("http://127.0.0.1:") and origin.split(":")[-1].isdigit()
        opener=build_opener(ProxyHandler({}))
        def req(path,body=None,status=200):
            mime="application/json"
            if isinstance(body,bytes):
                mime="multipart/form-data; boundary=Meter"
                body=(b'--Meter\r\nContent-Disposition: form-data; name="dxf"; filename="test.dxf"\r\n'
                      b'Content-Type: application/dxf\r\n\r\n'+body+b'\r\n--Meter--\r\n')
            elif body is not None:
                body=json.dumps(body).encode()
            try:
                response=opener.open(Request(origin+path,body,{"Origin":origin,"Content-Type":mime}),timeout=240)
            except HTTPError as e:
                response=e
            with response:
                result=response.read()
                assert response.status==status,(path,response.status,status)
                return json.loads(result) if response.headers.get_content_type()=="application/json" else result
        yield req
    finally:
        proc.terminate()
        proc.wait(timeout=60)


def cad(data,out,station,main=3755):
    from test_ifc import box,bounds,common_volume,volume,cut
    from test_dxf import read_step
    from OCP.BRepCheck import BRepCheck_Analyzer
    truth=[box(0,0,-180,9000,6500,0),box(0,6300,0,9000,6500,3100),box(0,200,0,200,6300,3100),
           cut(box(0,0,0,9000,200,3100),box(2900,0,0,3900,200,2100)),
           cut(box(8800,200,0,9000,6300,3100),box(8800,4000,900,9000,5100,2000)),
           cut(box(200,3190,0,8800,3310,2800),box(main-450,3190,0,main+450,3310,2100)),
           cut(box(6200,3310,0,6300,6300,2600),box(6200,station-400,0,6300,station+400,2000))]
    key=lambda s:tuple(round(x,4) for x in bounds(s))
    expected={key(s):s for s in truth}
    for actual in read_step(data,out):
        assert BRepCheck_Analyzer(actual,True).IsValid()
        target=expected.pop(key(actual))
        common=common_volume(actual,target)
        assert abs(volume(actual)-common)<1 and abs(volume(target)-common)<1
    assert not expected


def main(out,v16=None):
    if v16:
        digest=hashlib.sha256(b"".join(p.name.encode()+b"\0"+hashlib.sha256(p.read_bytes()).digest()
                                        for p in sorted((v16/"archi").glob("*.py")))).hexdigest()
        assert digest=="f59744b9bd9573800ac7b51be4cde075f35834bc28aaaaf806550554712f0675","Expected frozen V16b Python modules"
    out.mkdir(mode=0o700)
    store=out/"store"
    store.mkdir(mode=0o700)
    def snapshot(folder=store):
        return {p.relative_to(folder):(hashlib.sha256(p.read_bytes()).digest(),p.stat().st_mtime_ns)
                if p.is_file() else None for p in folder.rglob("*")}
    legacy=out/"pre-upgrade" if v16 else store
    if v16:
        legacy.mkdir(mode=0o700)
    with server(legacy,v16 or ROOT) as req:
        imported=req("/api/projects",drawing(),201)
        at="/api/projects/"+imported["id"]
        for n,text in enumerate((*DOORS,MOVE,PAIR),1):
            ask=dict(revision=n,instruction=text)
            token=req(at+"/chat/propose",ask)["proposal_token"]
            saved=req(at+"/chat/apply",dict(ask,proposal_token=token),201)
            assert saved["revision"]==n+1
        base=saved["model"]
        protected={n:{fmt:req(at+f"/export/{fmt}?revision={n}") for fmt in ("step","pdf")} for n in range(1,7)}
        baseline=snapshot(legacy)
    if v16:
        shutil.copytree(legacy,store,dirs_exist_ok=True)
    assert snapshot()==baseline
    with server(store) as req:
        reopened=req(at)
        assert reopened["id"]==imported["id"] and reopened["revision"]==6
        assert reopened["operation"]==saved["operation"] and reopened["model"]==base
        assert reopened["policy"]=={"exterior_locked":True}
        timeline=req(at+"/history")
        assert timeline["complete"] and [x["revision"] for x in timeline["revisions"]]==list(range(6,0,-1))
        assert req(at+"/chat")["turns"][-1]["operation"]==saved["operation"]
        for n,formats in protected.items():
            for fmt,data in formats.items():
                assert req(at+f"/export/{fmt}?revision={n}")==data
        ask=dict(revision=6,instruction=CENTER)
        expired=req(at+"/chat/propose",ask)["proposal_token"]
        assert snapshot()==baseline
    with server(store) as req:
        req(at+"/chat/apply",dict(ask,proposal_token=expired),422)
        for text in BAD:
            invalid=dict(ask,instruction=text)
            assert "proposal_token" not in req(at+"/chat/propose",invalid,422),text
            req(at+"/chat/apply",dict(invalid,proposal_token=expired),422)
        preview=req(at+"/chat/propose",ask)
        assert preview["committed"] is False and preview["operation"]["type"]=="v4_door_center"
        assert preview["operation"]["steps"]==[dict(partition_id="P27",opening="D66",axis="y",
                                                       from_mm=4900,to_mm=4805,delta_mm=-95)]
        assert [m["layer"] for m in preview["preview"]["meshes"]]==["partition_p27"]
        body=dict(ask,proposal_token=preview["proposal_token"])
        req(at+"/chat/apply",dict(body,instruction="Center D66"),422)
        req(at+"/chat/apply",dict(body,instruction="Center D65"),422)
        req(at+"/chat/apply",dict(body,revision=5),409)
        assert snapshot()==baseline
        result=req(at+"/chat/apply",body,201)
        wanted=deepcopy(base)
        assert wanted["partitions"][1]["id"]=="P27"
        wanted["partitions"][1]["doorway"]["center"]=4805.
        assert result["revision"]==7 and result["model"]==wanted
        assert result["policy"]=={"exterior_locked":True} and result["operation"]==preview["operation"]
        after=snapshot()
        req(at+"/chat/apply",body,409)
        req(at+"/chat/propose",dict(ask,revision=7),422)
        assert snapshot()==after
        assert all(after[k]==v for k,v in baseline.items() if k.name!="current")
    if v16:
        # Diagnostic only: never start the older binary against the V17 working store.
        copy=out/"disposable-r7"
        shutil.copytree(store,copy)
        with server(copy,v16) as req:
            for suffix in ("","?revision=6","/export/step?revision=6","/history"):
                req(at+suffix,status=404)
        assert snapshot(copy)==after
    with server(store) as req:
        current=req(at)
        assert current["id"]==imported["id"] and current["revision"]==7 and current["model"]==wanted
        assert current["policy"]=={"exterior_locked":True} and current["operation"]==preview["operation"]
        assert [x["revision"] for x in req(at+"/history")["revisions"]]==list(range(7,0,-1))
        assert req(at+"/chat")["turns"][-1]["operation"]==preview["operation"]
        for n,formats in protected.items():
            for fmt,data in formats.items():
                assert data==req(at+f"/export/{fmt}?revision={n}")
        changes=req(at+"/compare?from_revision=6&to_revision=7")["layers"]
        assert len(changes)==7
        assert {r["layer"] for r in changes if r["status"]!="unchanged"}=={"partition_p27"}
        for row in changes:
            expected=19000000 if row["layer"]=="partition_p27" else 0
            assert all(abs(row[k]-expected)<1 for k in ("added_mm3","removed_mm3"))
        cad(protected[6]["step"],out,4900)
        last=req(at+"/export/step?revision=7")
        cad(last,out,4805)
        (out/"R7.step").write_bytes(last)
        raw=req(at+"/export/dxf-model?revision=7")
        assert snapshot()==after
        pdf=req(at+"/export/pdf?revision=7")
        context=dict(req(at+"/context")["design_context"],occupants=8)
        updated=req(at+"/context",dict(revision=7,context=context),201)
        assert updated["revision"]==8 and updated["model"]==wanted
        final=snapshot()
        assert all(final[k]==v for k,v in after.items() if k.name!="current")
    with server(store) as req:
        head=req(at)
        assert head["id"]==imported["id"] and head["revision"]==8 and head["model"]==wanted
        assert head["policy"]==current["policy"] and head["design_context"]==context
        assert head["operation"]=={"type":"design_context_update"}
        history=req(at+"/history")
        assert history["complete"] and [r["revision"] for r in history["revisions"]]==list(range(8,0,-1))
        assert history["revisions"][1]["operation"]=="v4_door_center"
        chat=req(at+"/chat")
        assert chat["complete"] and chat["turns"][-2]["operation"]==preview["operation"]
        archived=req(at+"?revision=7")
        assert archived["revision"]==7 and archived["operation"]==preview["operation"] and archived["model"]==wanted
        assert req(at+"/export/step?revision=7")==last and req(at+"/export/pdf?revision=7")==pdf
        assert snapshot()==final
        fresh=req("/api/projects",raw,201)
        assert fresh["id"]!=current["id"] and fresh["model"]==wanted and fresh["policy"]==current["policy"]
        assert req(at)["model"]==wanted
    if v16:
        assert snapshot(legacy)==baseline
    print(json.dumps(dict(revision=8,archived_center=7,unsupported=len(BAD),cold_restarts=4,prior_files=12,
                          v16_upgrade_checked=bool(v16),old_reader_r7_refusal_checked=bool(v16),
                          valid_solids_each=7,dxf_roundtrip=True,center_mm=4805)))


if __name__=="__main__":
    if not __debug__:raise SystemExit("Assertions required.")
    parser=argparse.ArgumentParser()
    parser.add_argument("out",type=Path)
    parser.add_argument("--v16-root",type=Path)
    args=parser.parse_args()
    main(args.out.resolve(),args.v16_root.resolve() if args.v16_root else None)
