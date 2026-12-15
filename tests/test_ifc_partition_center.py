"""Two exact IFC-origin host axes through native midpoint, preview, save and exchange."""
from copy import deepcopy
from hashlib import sha256
import unittest

import test_ifc_partition_import as common
import test_ifc_partition_pair_import as pair


@unittest.skipIf(pair.q.ifcopenshell is None,"Optional IfcOpenShell is unavailable")
class IfcPartitionCenter(unittest.TestCase):
    for name in ("setUp","req","upload","reject","snapshot","same","equal_graph","json_call","verify_exchange_geometry"):
        locals()[name]=getattr(pair.IfcPartitionPairImport,name)
    readback=staticmethod(pair.IfcPartitionPairImport.readback)

    def fixture(self,extra=None):
        return self.upload(common.make_partition_source(extra_parts=(extra or pair.METER_P79,)))

    def edit(self,at,n,mark):
        body={"revision":n,"instruction":"Center "+mark}
        return body,self.json_call(at+"/chat/propose",body)

    def test_x_and_y_center_signed_unchanged_exterior_and_exchange(self):
        imported=self.fixture();at="/api/projects/"+imported["id"]
        specs=[deepcopy(common.X),deepcopy(pair.METER_P79)]
        first,ids=self.verify_exchange_geometry(at,1,specs)
        step1=self.req(at+"/export/step?revision=1")
        plan1=self.req(at+"/drawings/orthogonal/A101.pdf?revision=1")
        live_before=imported
        prior=self.snapshot()
        for n,mark,host,axis,old,target in ((1,"D47","P47","x",2300,2475),(2,"D79","P79","y",3480,3515)):
            before=self.snapshot()
            plan_path=at+f"/drawings/orthogonal/A101.pdf?revision={n}"
            step_path=at+f"/export/step?revision={n}"
            ifc_path=at+f"/export/ifc?revision={n}"
            saved_hashes=(sha256(self.req(plan_path)).hexdigest(),sha256(self.req(step_path)).hexdigest(),
                          sha256(self.req(ifc_path).split(b"DATA;\n",1)[1]).hexdigest())
            body,review=self.edit(at,n,mark)
            self.assertEqual(review["kind"],"ifc_partition_center_review")
            self.assertFalse(review["committed"])
            raw_before=next(x for x in imported["model"]["partitions"] if x["id"]==host)["doorway"]["center"]
            self.assertAlmostEqual(raw_before,old,places=7)
            self.assertEqual(review["operation"],{"type":"partition_doorway_move","partition_id":host,"opening":mark,
                       "from_mm":raw_before,"to_mm":target,"delta_mm":target-raw_before,"origin":"chat"})
            p=specs[n-1]
            self.assertEqual(review["center_evidence"],{"axis":axis,"start_mm":p["start"],"end_mm":p["end"],"center_mm":target})
            self.assertEqual(review["preview"]["layer_id"],"partition_"+host.lower())
            self.assertEqual(self.snapshot(),before)
            bad={**body,"instruction":"Center "+("D79" if mark=="D47" else "D47"),"proposal_token":review["proposal_token"]}
            self.reject(lambda:self.json_call(at+"/chat/apply",bad))
            patch={**body,"proposal_token":review["proposal_token"]}
            saved=self.json_call(at+"/chat/apply",patch)
            self.assertEqual(saved["revision"],n+1)
            self.assertEqual((sha256(self.req(plan_path)).hexdigest(),sha256(self.req(step_path)).hexdigest(),
                            sha256(self.req(ifc_path).split(b"DATA;\n",1)[1]).hexdigest()),saved_hashes)
            self.assertEqual([p for p in saved["model"]["partitions"] if p["id"]!=host],
                             [p for p in live_before["model"]["partitions"] if p["id"]!=host])
            live_before=saved
            self.assertEqual(saved["source"],imported["source"])
            self.assertIs(saved["policy"]["exterior_locked"],True)
            self.equal_graph({k:v for k,v in saved["model"].items() if k!="partitions"},
                             {k:v for k,v in imported["model"].items() if k!="partitions"})
            p["doorway"]["center"]=target
            self.equal_graph(saved["model"]["partitions"],specs)
            exported,new_ids=self.verify_exchange_geometry(at,n+1,specs)
            self.assertEqual(ids,new_ids)
            delta=self.req(at+f"/compare?from_revision={n}&to_revision={n+1}")
            self.assertEqual([x["layer"] for x in delta["layers"] if x["added_mm3"] or x["removed_mm3"]],
                             ["partition_"+host.lower()])
            self.reject(lambda:self.json_call(at+"/chat/apply",patch),(409,))
            self.reject(lambda:self.edit(at,n+1,mark))
        repeat=self.upload(exported)
        self.assertNotEqual(repeat["id"],imported["id"])
        self.equal_graph(repeat["model"]["partitions"],specs)
        _,walls,rels=self.readback(exported)
        self.assertEqual(repeat["source"]["ifc"]["partition_global_ids"],{p:w.GlobalId for p,w in walls.items()})
        self.assertEqual(repeat["source"]["ifc"]["partition_opening_global_ids"],
                         {d:r.RelatedOpeningElement.GlobalId for d,r in rels.items()})
        self.assertEqual(self.req(at+"/export/step?revision=1"),step1)
        self.assertEqual(self.req(at+"/drawings/orthogonal/A101.pdf?revision=1"),plan1)
        self.assertEqual(self.req(at+"/export/ifc?revision=1").split(b"DATA;\n",1)[1],first.split(b"DATA;\n",1)[1])
        post=self.snapshot()
        self.assertEqual({k:post[k] for k in prior if "/revision-1/" in k},
                         {k:v for k,v in prior.items() if "/revision-1/" in k})

    def test_half_mm_foreign_lock_and_nonpair_are_refused_without_project_writes(self):
        a,b=(self.fixture() for _ in range(2))
        at="/api/projects/"+a["id"];twin="/api/projects/"+b["id"]
        body,review=self.edit(at,1,"D47")
        self.reject(lambda:self.json_call(twin+"/chat/apply",{**body,"proposal_token":review["proposal_token"]}))
        half=self.fixture({**pair.METER_P79,"end":4181})
        half_at="/api/projects/"+half["id"]
        failure=self.reject(lambda:self.edit(half_at,1,"D79"))
        self.assertIn("whole-millimetre midpoint",failure["error"])
        self.reject(lambda:self.edit(at,1,"D03"))
        self.reject(lambda:self.edit(at,1,"P47"))
        self.reject(lambda:self.edit(at,1,"D47 and move D79"))
        # Rectangular IFC has an exterior lock, not the separate courtyard
        # per-layer lock interface. This feature must not add that interface.
        self.reject(lambda:self.json_call(at+"/layer-locks",{
            "revision":1,"target":{"kind":"layer","id":"partition_p47"},"locked":True}))
        unlock=self.json_call(at+"/rules",{"revision":1,"exterior_locked":False})
        self.assertEqual(unlock["revision"],2)
        self.reject(lambda:self.edit(at,2,"D47"))
        relock=self.json_call(at+"/rules",{"revision":2,"exterior_locked":True})
        self.assertEqual(relock["revision"],3)
        self.assertEqual(self.edit(at,3,"D79")[1]["operation"]["to_mm"],3515)
        unlocked_twin=self.json_call(twin+"/rules",{"revision":1,"exterior_locked":False})
        exterior=next(o for o in unlocked_twin["model"]["openings"] if o["id"]=="D03")
        axis_move="east" if exterior["wall"] in ("north","south") else "north"
        exterior_order={"revision":2,"instruction":"Move D03 25 mm "+axis_move}
        ext_review=self.json_call(twin+"/chat/propose",exterior_order)
        ext=self.json_call(twin+"/chat/apply",{**exterior_order,"proposal_token":ext_review["proposal_token"]})
        self.assertEqual(ext["revision"],3)
        self.json_call(twin+"/rules",{"revision":3,"exterior_locked":True})
        rejected=self.reject(lambda:self.edit(twin,4,"D47"))
        self.assertIn("no longer matches",rejected["error"])
        solo=self.upload(common.make_partition_source())
        self.reject(lambda:self.edit("/api/projects/"+solo["id"],1,"D47"))
