"""Private core proof. No app routes. The tested files are temporary synthetic archives."""
from copy import deepcopy
from hashlib import sha256
from threading import Lock
import unittest
import composite_authority as authority
from composite_access import open_access
from composite_authority import ACK, FORMAT, CommitOutcomeUnknown, Leases, apply, cancel, exact_registry, prepare, source_ref
from north_split_adapter import json_bytes
from north_split_save import write_sync
from unittest.mock import patch
import os
from courtyard_local_authority import Interrupted, PENDING_PATH, recover_locked, writer
from courtyard_lineage import LineageError
from intake import InputError
from store_lease import writable_store
from test_north_split_review_http import create,draft
import test_six_room_preview_http as fixture
from test_west_split_review import PACKET

def refuse(f,error=InputError):
    try:f()
    except error:return
    raise AssertionError(f"Unexpected success, wanted {error.__name__}")

def same(root):
    return {str(f.relative_to(root)):sha256(f.read_bytes()).hexdigest() for f in root.rglob("*") if f.is_file()}

class TestCompositeStoreAuthority(unittest.TestCase):
    def test_crash_boundaries_and_single_terminal_commit(self):
        if not __debug__:
            raise AssertionError("Run exact assertion-based native fixtures without Python optimization.")
        h=fixture.TestSixRoomPreview("test_typed_same_source_and_no_archive_mutation");h.setUp()
        try:
            server=h.launch()
            def seed():
                row=create(h);pid=row["id"];at="/api/projects/"+pid
                head=h.call(at+"/rules",{"revision":1,"exterior_locked":True})
                nw=draft(head)
                west={**PACKET,"revision":2,"fingerprint":head["project_features"]["west_split_review"]["fingerprint"]}
                old={n:h.call(at+f"/export/step?revision={n}") for n in (1,2)}
                north_legacy=h.call(at+"/north-split-review",nw)
                return pid,{"north":nw,"west":west},old
            pid,packet,old=seed(); other,foreign,_=seed(); cleanup_id,cleanup_draft,_=seed()
            h.stop(server)
            with writable_store(h.store) as root:
                folder=root/pid; freeze=same(root); lock=Lock(); book=Leases()
                offer=prepare(root,pid,packet,lock,book)
                assert offer["base_revision"]==2 and offer["committed"] is False and offer["receipt"]["body_count"]==22
                def payload(which,request=packet):return {"draft":request,"approval":which["approval"],ACK:True}
                refuse(lambda:apply(root,pid,payload(offer),lock,Leases()))
                refuse(lambda:apply(root,other,payload(offer,foreign),lock,book))
                refuse(lambda:apply(root,pid,{**payload(offer),ACK:False},lock,book))
                tamper=deepcopy(packet);tamper["west"]["rooms"][0]["name"]="changed"
                refuse(lambda:apply(root,pid,payload(offer,tamper),lock,book))
                cancel(pid,offer["approval"],lock,book)
                refuse(lambda:apply(root,pid,payload(offer),lock,book))
                assert freeze==same(root)
                offered=prepare(root,pid,packet,lock,book)
                refuse(lambda:apply(root,pid,payload(offered),lock,book,interrupt="after-install"),Interrupted)
                assert (folder/"revision-3").exists() and (folder/PENDING_PATH).exists()
                assert exact_registry(root,pid).latest==2
                waiting=open_access(root,pid)
                assert waiting.pending and waiting.latest==2 and waiting.summary()["lineage_read_only"] is True
                assert waiting.listing()[1]["current_revision"]==2
                assert len(waiting.timeline()["revisions"])==2
                refuse(lambda:exact_registry(root,pid).read(3),LineageError)
                for n in old: assert exact_registry(root,pid).asset(n,"model.step")==old[n]
                # Trusted separate maintenance, during the same single-service lease.
                with lock,writer(root,pid) as anchor:
                    assert recover_locked(anchor,pid,read=source_ref)=="old-kept"
                assert exact_registry(root,pid).latest==2 and not (folder/"revision-3").exists()
                assert len(list(folder.glob(".lineage-aborted-3-*")))==1
                # New process-scoped book invalidates the earlier approval.
                book=Leases()
                refuse(lambda:apply(root,pid,payload(offered),lock,book))
                offered=prepare(root,pid,packet,lock,book)
                refuse(lambda:apply(root,pid,payload(offered),lock,book,interrupt="after-pointer"),Interrupted)
                new=exact_registry(root,pid)
                assert new.latest==3 and new.read()["format"]==FORMAT and (folder/PENDING_PATH).exists()
                assert [x["stage"] for x in new.history()]==["legacy","legacy","composite"]
                for n in old:assert new.asset(n,"model.step")==old[n]
                assert all(same(root)[k]==v for k,v in freeze.items() if "/revision-" in k)
                with lock,writer(root,pid) as anchor:
                    assert recover_locked(anchor,pid,read=source_ref)=="new-kept"
                assert not (folder/PENDING_PATH).exists()
                assert exact_registry(root,pid).asset(3,"model.step")==new.asset(3,"model.step")
                refuse(lambda:prepare(root,pid,packet,lock,book))
                refuse(lambda:apply(root,pid,payload(offered),lock,book))
                step=folder/"revision-3/model.step"; original=step.read_bytes()
                step.write_bytes(original+b"tampered synthetic fixture")
                refuse(lambda:exact_registry(root,pid).asset(3,"model.step"),LineageError)
                step.write_bytes(original)
                assert exact_registry(root,pid).asset(3,"model.step")==original
                assert exact_registry(root,other).latest==2
                saved=open_access(root,pid)
                assert saved.latest==3 and saved.summary()["export_formats"]==["step","glb","split-plan"]
                assert saved.timeline()["revisions"][0]["revision"]==3
                assert saved.archive_asset(2,"model.step")==old[2]
                assert saved.get_asset("split-plan",3)[0]==saved.registry.asset(3,"plan-z1000.svg")
                refuse(lambda:saved.get_asset("split-plan-a3",3),LineageError)
                refuse(lambda:saved.get_asset("step",2),LineageError)
                pending=prepare(root,other,foreign,lock,book)
                before_write=authority.atomic_record
                def after_replace_no_sync(directory,project,name,payload):
                    if name!="current":return before_write(directory,project,name,payload)
                    scratch=".synthetic-injected-pointer"
                    write_sync(directory/scratch,json_bytes(payload))
                    os.replace(scratch,name,src_dir_fd=project,dst_dir_fd=project)
                    raise OSError("Synthetic failure before directory fsync")
                with patch.object(authority,"atomic_record",after_replace_no_sync):
                    refuse(lambda:apply(root,other,payload(pending,foreign),lock,book),CommitOutcomeUnknown)
                assert exact_registry(root,other).latest==3
                refuse(lambda:apply(root,other,payload(pending,foreign),lock,book))
                with lock,writer(root,other) as anchor:assert recover_locked(anchor,other,read=source_ref)=="new-kept"
                pending=prepare(root,cleanup_id,cleanup_draft,lock,book)
                recovery=authority.recover_locked
                def cleanup_fails(project,pid,**kw):
                    if authority.source_ref(project,pid)[0]["revision"]==3:
                        raise OSError("Synthetic failure during journal cleanup after durable pointer")
                    return recovery(project,pid,**kw)
                with patch.object(authority,"recover_locked",cleanup_fails):
                    assert apply(root,cleanup_id,payload(pending,cleanup_draft),lock,book)==3
                assert (root/cleanup_id/PENDING_PATH).exists()
                assert exact_registry(root,cleanup_id).latest==3
                with lock,writer(root,cleanup_id) as anchor:assert recover_locked(anchor,cleanup_id,read=source_ref)=="new-kept"
                with patch.object(authority,"monotonic",return_value=10):
                    expiry=book.open(pid,exact_registry(root,pid).head_ref,packet,exact_registry(root,pid).read()["model"])
                with patch.object(authority,"monotonic",return_value=191):
                    refuse(lambda:book.lookup(expiry,pid))
            # Open new independent writable lifetime and cold check exact saved bytes.
            with writable_store(h.store) as root:
                assert exact_registry(root,pid).latest==3
                assert exact_registry(root,pid).asset(3,"model.step")==original
        finally:
            h.doCleanups()
