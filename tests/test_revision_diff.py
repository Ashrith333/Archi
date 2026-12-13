"""Black-box revision differences with analytic rectangular opening intervals."""
import hashlib
import json
import shutil
import sys
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request,urlopen

repo=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(repo/"archi"))
from app import Handler,Server
from test_dxf import read_step
from test_ifc import box,common_volume,volume

# New original controlled synthetic case, deliberately not a reference-product
# export, commercial drawing or reuse of the private benchmark.
T=200
DOOR_HEIGHT=2100
DOOR_WIDTH=950
DOOR_CENTER=1825
WINDOW_HEIGHT=1125
WINDOW_WIDTH=1180
WINDOW_CENTER=2645
WINDOW_SILL=830
L=7550
D=4850
H=2980
S=173
BRIEF=(
    "Rectangular shell 7.55 m by 4.85 m; walls 200 mm thick and 2.98 m high; "
    "slab 173 mm thick; door D06 on south wall, center 1.825 m, width 950 mm, "
    "height 2100 mm, sill 0 mm; window W11 on east wall, center 2.645 m, "
    "width 1180 mm, height 1125 mm, sill 830 mm"
)
LAYERS={"south","north","east","west","slab"}
ANALYTIC_VOLUMES={
    "south":L*T*H-DOOR_WIDTH*T*DOOR_HEIGHT,
    "north":L*T*H,
    "east":(D-2*T)*T*H-WINDOW_WIDTH*T*WINDOW_HEIGHT,
    "west":(D-2*T)*T*H,
    "slab":L*D*S,
}


def intervals(lo,hi,other_lo,other_hi):
    """Exact remainder of one interval after subtracting the other."""
    if hi<=other_lo or lo>=other_hi:return [(lo,hi)]
    return [(a,b) for a,b in ((lo,min(hi,other_lo)),(max(lo,other_hi),hi)) if a<b]


def analytic_difference(before,after,width,height,sill,side):
    a,b=before-width/2,before+width/2
    c,d=after-width/2,after+width/2
    # New solid occupies old void not retained in the new opening. Conversely
    # the new void removes any old solid not already in the first opening.
    added,removed=intervals(a,b,c,d),intervals(c,d,a,b)
    def boxes(spans):
        if side=="south":
            return [(lo,0,sill,hi,T,sill+height) for lo,hi in spans]
        if side=="east":
            return [(L-T,lo,sill,L,hi,sill+height) for lo,hi in spans]
        raise AssertionError("Unsupported test orientation")
    return {
        "added":(sum((b-a)*T*height for a,b in added),boxes(added)),
        "removed":(sum((b-a)*T*height for a,b in removed),boxes(removed)),
    }


class RevisionDiffWorkflow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.store=self.folder/"projects"
        self.store.mkdir(mode=0o700)
        srv=Server(("127.0.0.1",0),Handler)
        self.addCleanup(srv.server_close)
        srv.data=self.store
        worker=threading.Thread(target=srv.serve_forever,daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(srv.shutdown)
        self.origin="http://127.0.0.1:"+str(srv.server_port)
        self.pid=self.req("/api/projects/from-brief",{"brief":BRIEF})["id"]
        self.at="/api/projects/"+self.pid

    def req(self,route,body=None,method=None):
        if isinstance(body,dict):body=json.dumps(body).encode()
        with urlopen(Request(self.origin+route,body,{"Content-Type":"application/json"},method=method),timeout=30) as response:
            raw=response.read()
            return json.loads(raw) if response.headers.get_content_type()=="application/json" else raw

    def compare(self,before,after):
        return self.req(self.at+"/compare?"+urlencode({"from_revision":before,"to_revision":after}))

    def edit(self,opening,delta,revision):
        result=self.req(self.at+"/edit",{"opening":opening,"delta_mm":delta,"revision":revision})
        self.assertEqual(result["revision"],revision+1)

    def restored(self,source,new):
        result=self.req(self.at+"/restore",{"revision":source})
        self.assertEqual(result["revision"],new)

    def snapshot(self):
        d={}
        for p in self.store.rglob("*"):
            s=p.lstat()
            if p.is_symlink():
                value=("link",str(p.readlink()))
            elif p.is_file():
                value=("file",hashlib.sha256(p.read_bytes()).hexdigest())
            else:
                value=("dir",)
            d[str(p.relative_to(self.store))]=(*value,s.st_mode,s.st_mtime_ns)
        return d

    def assert_report(self,report,before,after,expected):
        self.assertEqual((report["from_revision"],report["to_revision"]),(before,after))
        self.assertEqual(report["units"],"mm3")
        self.assertEqual(report["method"],"occt_symmetric_boolean_difference")
        layers=report["layers"]
        self.assertEqual([r["layer"] for r in layers],sorted(LAYERS))
        sums={"before_mm3":sum(ANALYTIC_VOLUMES.values()),"after_mm3":sum(ANALYTIC_VOLUMES.values()),
              "added_mm3":0,"removed_mm3":0,"net_mm3":0}
        for row in layers:
            layer=row["layer"]
            expected_row=expected.get(layer,{"added":(0,[]),"removed":(0,[])})
            self.assertEqual(row["status"],"modified" if layer in expected else "unchanged")
            self.assertGreaterEqual(row["tolerance_mm3"],1e-5)
            self.assertLessEqual(row["tolerance_mm3"],1e-2)
            self.assertAlmostEqual(row["before_mm3"],ANALYTIC_VOLUMES[layer],delta=.05)
            self.assertAlmostEqual(row["after_mm3"],ANALYTIC_VOLUMES[layer],delta=.05)
            for key in ("added","removed"):
                wanted=expected_row[key][0]
                self.assertAlmostEqual(row[key+"_mm3"],wanted,delta=.05)
                if wanted==0:
                    self.assertEqual(row[key+"_mm3"],0)
                sums[key+"_mm3"]+=wanted
            net=expected_row["added"][0]-expected_row["removed"][0]
            self.assertAlmostEqual(row["net_mm3"],net,delta=.05)
            sums["net_mm3"]+=net
        for field,expected_value in sums.items():
            self.assertAlmostEqual(report["totals"][field],expected_value,delta=.05)

    def verify_regions_from_exports(self,before,after,expected):
        a=read_step(self.req(self.at+f"/export/step?revision={before}"),self.folder)
        b=read_step(self.req(self.at+f"/export/step?revision={after}"),self.folder)
        self.assertEqual(len(a),5)
        self.assertEqual(len(b),5)
        occupied_both=sum(common_volume(x,y) for x in a for y in b)
        added_total=sum(map(volume,b))-occupied_both
        removed_total=sum(map(volume,a))-occupied_both
        for direction,first,second,total in (("added",b,a,added_total),("removed",a,b,removed_total)):
            self.assertAlmostEqual(total,sum(e[direction][0] for e in expected.values()),delta=1)
            for row in expected.values():
                for coordinates in row[direction][1]:
                    change=box(*coordinates)
                    self.assertAlmostEqual(sum(common_volume(change,s) for s in first),volume(change),delta=1)
                    self.assertAlmostEqual(sum(common_volume(change,s) for s in second),0,delta=1)

    def test_partial_move_inverse_disjoint_and_two_layers(self):
        self.edit("D06",300,1)
        self.edit("D06",1600,2)
        self.edit("W11",275,3)
        snapshot=self.snapshot()
        first=analytic_difference(DOOR_CENTER,DOOR_CENTER+300,DOOR_WIDTH,DOOR_HEIGHT,0,"south")
        self.assertEqual(first["added"][0],126_000_000)
        self.assertEqual(first["removed"][0],126_000_000)
        fwd=self.compare(1,2)
        self.assert_report(fwd,1,2,{"south":first})
        self.verify_regions_from_exports(1,2,{"south":first})
        rev=self.compare(2,1)
        self.assert_report(rev,2,1,{"south":{"added":first["removed"],"removed":first["added"]}})
        self.assertEqual(self.compare(1,2),fwd)
        separated=analytic_difference(DOOR_CENTER+300,DOOR_CENTER+1900,DOOR_WIDTH,DOOR_HEIGHT,0,"south")
        self.assertEqual(separated["added"][0],399_000_000)
        self.assert_report(self.compare(2,3),2,3,{"south":separated})
        e=analytic_difference(WINDOW_CENTER,WINDOW_CENTER+275,WINDOW_WIDTH,WINDOW_HEIGHT,WINDOW_SILL,"east")
        self.assertEqual(e["removed"][0],61_875_000)
        total_s=analytic_difference(DOOR_CENTER,DOOR_CENTER+1900,DOOR_WIDTH,DOOR_HEIGHT,0,"south")
        self.assert_report(self.compare(1,4),1,4,{"south":total_s,"east":e})
        self.verify_regions_from_exports(1,4,{"south":total_s,"east":e})
        self.assertEqual(self.req(self.at)["revision"],4)
        self.assertEqual(self.snapshot(),snapshot)

    def test_identical_and_restored_geometry_have_zero_difference(self):
        self.edit("D06",300,1)
        self.restored(1,3)
        snapshot=self.snapshot()
        for before,after in ((1,1),(2,2),(1,3),(3,1),(3,3)):
            with self.subTest(before=before,after=after):
                self.assert_report(self.compare(before,after),before,after,{})
        self.assertEqual(self.req(self.at)["revision"],3)
        self.assertEqual(self.snapshot(),snapshot)

    def reject(self,route,status,body=None,method=None):
        before=self.snapshot()
        with self.assertRaises(HTTPError) as err:
            self.req(route,body,method)
        self.assertEqual(err.exception.code,status)
        out=json.loads(err.exception.read())
        self.assertTrue(out.get("error"))
        self.assertFalse({"layers","changed_layers","added_mm3","removed_mm3","volumes"}&set(out))
        self.assertEqual(self.snapshot(),before)

    def test_invalid_and_uncommitted_revision_pairs_are_read_only(self):
        self.edit("D06",300,1)
        project=self.store/self.pid
        extra=project/"revision-3"
        shutil.copytree(project/"revision-2",extra)
        manifest=extra/"revision.json"
        data=json.loads(manifest.read_text())
        data["revision"]=3
        manifest.write_text(json.dumps(data))
        for suffix,status in (
            ("",422),("?from_revision=1",422),("?to_revision=2",422),
            ("?from_revision=&to_revision=2",422),
            ("?from_revision=0&to_revision=2",422),
            ("?from_revision=01&to_revision=2",422),
            ("?from_revision=-1&to_revision=2",422),
            ("?from_revision=1.0&to_revision=2",422),
            ("?from_revision=1&to_revision=2&to_revision=2",422),
            ("?from_revision=1&from_revision=1&to_revision=2",422),
            ("?from_revision=1&to_revision=2&layers=south",422),
            ("?from_revision=999&to_revision=2",404),
            ("?from_revision=1&to_revision=999",404),
            ("?from_revision=1&to_revision=3",404),
            ("?from_revision=3&to_revision=2",404),
        ):
            with self.subTest(suffix=suffix):
                self.reject(self.at+"/compare"+suffix,status)
        self.reject(self.at+"/compare?from_revision=1&to_revision=2",422,b"{}",method="GET")
        self.reject("/api/projects/"+uuid.uuid4().hex+"/compare?from_revision=1&to_revision=2",404)
        # Make the historical revision unsafe without altering the current
        # revision. No private data or actual external user file is involved.
        old_manifest=project/"revision-1"/"revision.json"
        external=self.folder/"same synthetic historical manifest.json"
        old_manifest.rename(external)
        old_manifest.symlink_to(external)
        self.reject(self.at+"/compare?from_revision=1&to_revision=2",404)
        self.reject(self.at+"/compare?from_revision=2&to_revision=1",404)
        self.assertEqual(self.req(self.at)["revision"],2)


class DirectionalKernelControl(unittest.TestCase):
    def test_inverse_really_swaps_unequal_directional_changes(self):
        # App-supported centre shifts preserve net volume. Separately use a
        # pair of independent primitives whose directional deltas differ, so
        # a kernel that copied the same number into both fields cannot pass.
        import cadquery as cq
        from revision_diff import compare_revisions

        left={"test-wall":cq.Solid.makeBox(120,60,10)}
        right={"test-wall":cq.Solid.makeBox(220,60,10,cq.Vector(45,0,0))}
        forward=compare_revisions(left,right,from_revision=1,to_revision=2)
        reverse=compare_revisions(right,left,from_revision=2,to_revision=1)
        for report,added,removed in ((forward,87_000,27_000),(reverse,27_000,87_000)):
            row,=report["layers"]
            self.assertEqual(row["status"],"modified")
            self.assertAlmostEqual(row["added_mm3"],added,delta=.001)
            self.assertAlmostEqual(row["removed_mm3"],removed,delta=.001)
            self.assertAlmostEqual(row["net_mm3"],added-removed,delta=.001)
            self.assertAlmostEqual(report["totals"]["net_mm3"],added-removed,delta=.001)
