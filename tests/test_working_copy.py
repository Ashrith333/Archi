"""Lightweight file/lease protocol tests only. No CAD or running server."""
from contextlib import redirect_stdout
from io import StringIO
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import working_copy as wc
from store_lease import writable_store

PID = "a"*12 + "4" + "a"*19
FAIL = (OSError, ValueError)


def snapshot(root):
    return {p.relative_to(root): (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_ino)
            for p in root.rglob("*") if p.is_file()}


class Offline(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.source = self.base/"source"
        self.dest = self.base/"working"
        self.project = self.source/PID
        self.project.mkdir(parents=True)
        (self.project/"current").write_bytes(b"7")
        (self.project/".archi-name.json").write_bytes(b"synthetic display record")
        (self.source/"unrelated").write_bytes(b"ignored")
        for i in range(1,8):
            folder = self.project/f"revision-{i}"
            folder.mkdir()
            (folder/"model.step").write_bytes(b"ISO-10303-21;\nfixture\nEND-ISO-10303-21;\n")
            for name in ("mesh.json", "model.glb", "revision.json"):
                (folder/name).write_bytes((name+str(i)).encode())
        # Deliberately not real CAD files. Exercise the file protocol alone.
        self.real_validate = wc._validate
        stub = patch.object(wc, "_validate")
        self.validator = stub.start()
        self.addCleanup(stub.stop)

    def run_copy(self, token=None, dest=None):
        return wc.working_copy(self.source, PID, dest or self.dest, confirm=token)

    def test_dry_run_then_one_new_store(self):
        before = snapshot(self.source)
        dry = self.run_copy()
        self.assertFalse(self.dest.exists())
        self.assertEqual(dry["files"],30)
        self.assertEqual(dry["status"],"dry-run")
        self.assertEqual(before,snapshot(self.source))
        result = self.run_copy(dry["confirm"])
        self.assertEqual(result["content_sha256"], dry["content_sha256"])
        self.assertEqual(result["status"],"verified")
        self.assertEqual({p.name for p in self.dest.iterdir()},{PID,wc._RECEIPT})
        after = snapshot(self.dest)
        receipt=after.pop(Path(wc._RECEIPT))[0]
        self.assertEqual(sha256(receipt).hexdigest(),result["receipt_sha256"])
        self.assertEqual(json.loads(receipt),dict(dry,status="staged-verified",schema="archi-working-copy-v2"))
        self.assertEqual(len(after),30)
        for name,(data,mtime,inode) in after.items():
            self.assertEqual((data,mtime),before[name][:2])
            self.assertNotEqual(inode,before[name][2])
            self.assertEqual(stat.S_IMODE((self.dest/name).stat().st_mode),0o600)
        (self.dest/PID/"current").write_bytes(b"8")
        self.assertEqual(before,snapshot(self.source))
        self.assertRaises(ValueError,self.run_copy,dry["confirm"])

    def tail_fixture(self, n):
        from shutil import copytree
        from unittest.mock import Mock
        import v4_door_pair as door
        tags=list(wc._TYPES)+[door.OFFSET, door.RECENTER, "design_context_update"]*3
        tags[n-1]="design_context_update"
        for i in range(8,n+1):
            copytree(self.project/"revision-7",self.project/f"revision-{i}")
        (self.project/"current").write_text(str(n))
        def manifest(fd,pid,i,*,include_provenance):
            self.assertTrue(include_provenance)
            return dict(model={},policy=dict(exterior_locked=True),operation=dict(type=tags[i-1]),
                        source=dict(dxf=dict(profile="ARCHI ENVELOPE V4"))),None
        replay=Mock()
        # Mock the native reader boundary only. Exercise real _validate dispatch,
        # tag policy, private file reads, leases and copying through the Brief head.
        self.enterContext(patch.dict(sys.modules,{
            "project_library":SimpleNamespace(_manifest=manifest,_door_tail=replay),
            "project_names":SimpleNamespace(_read=lambda *a: (None,1)),
        }))
        self.enterContext(patch.object(wc,"_assets"))
        self.validator.side_effect=self.real_validate
        return tags,replay

    def test_tail_full_replay_through_final_brief(self):
        _,replay=self.tail_fixture(15)
        before=snapshot(self.source)
        dry=self.run_copy()
        self.assertEqual(dry["files"],62)
        result=self.run_copy(dry["confirm"])
        self.assertEqual(result["revision"],15)
        self.assertEqual(snapshot(self.source),before)
        self.assertEqual(replay.call_count,6)
        for call in replay.call_args_list:
            self.assertEqual(call.args[1:],(PID,15))
        self.assertEqual(len(snapshot(self.dest/PID)),62)

    def test_tail_reject_unsupported_ancestor_and_refused_replay(self):
        tags,replay=self.tail_fixture(12)
        for tag in ("partition_doorway_move","restore","rules_update","unknown","v4_door_center"):
            tags[8]=tag
            self.assertRaises(ValueError,self.run_copy)
        tags[8]="v4_door_offset"
        replay.side_effect=ValueError("bad parent digest")
        self.assertRaisesRegex(ValueError,"bad parent digest",self.run_copy)
        self.assertFalse(self.dest.exists())

    def test_tail_limit_and_changed_early_revision(self):
        tags,replay=self.tail_fixture(16)
        self.assertRaises(ValueError,self.run_copy)
        replay.assert_not_called()
        (self.project/"revision-16").rename(self.base/"excluded")
        (self.project/"current").write_text("15")
        key=self.run_copy()["confirm"]
        (self.project/"revision-8"/"mesh.json").write_bytes(b"changed")
        self.assertRaisesRegex(ValueError,"saved bytes changed",self.run_copy,key)
        self.assertFalse(self.dest.exists())

    def test_cli_dry_run(self):
        args=["--data",str(self.source),"--project",PID,"--new-data",str(self.dest)]
        out=StringIO()
        with redirect_stdout(out):
            wc.main(args)
        self.assertEqual(json.loads(out.getvalue()),self.run_copy())
        self.assertFalse(self.dest.exists())

    def test_stop_both_services_and_reject_unsupported_profile(self):
        with writable_store(self.source,create=False):
            self.assertRaises(ValueError,self.run_copy)
        (self.source/"measured-l-store-v1.json").write_text("{}")
        self.assertRaises(ValueError,self.run_copy)
        self.assertFalse(self.dest.exists())

    def test_require_review_of_current_content_and_path(self):
        key = self.run_copy()["confirm"]
        self.assertRaises(ValueError,self.run_copy,key,self.base/"other")
        (self.project/"revision-1"/"model.glb").write_bytes(b"changed")
        self.assertRaises(ValueError,self.run_copy,key)
        self.assertFalse(self.dest.exists())

    def test_bad_paths(self):
        for d in (self.source,self.project/"nested",Path("relative"),self.base/".."):
            self.assertRaises(FAIL,self.run_copy,None,d)
        self.dest.mkdir()
        self.assertRaises(FAIL,self.run_copy)
        self.dest.rmdir()
        self.dest.symlink_to(self.base/"absent")
        self.assertRaises(FAIL,self.run_copy)
        self.assertRaises(FAIL,wc.working_copy,self.source,"../other",self.base/"other")

    def test_unknown_files_and_missing_or_orphan_revisions(self):
        extra=self.project/"revision-2"/".unknown"
        extra.write_text("not allowed")
        self.assertRaises(ValueError,self.run_copy)
        extra.unlink()
        ptr=self.project/"current"
        for value in (b"6",b"8",b"{}",b"07",b"0"):
            ptr.write_bytes(value)
            self.assertRaises(ValueError,self.run_copy)
        ptr.write_bytes(b"7")
        (self.project/"revision-4"/"model.glb").unlink()
        self.assertRaises(ValueError,self.run_copy)
        self.assertFalse(self.dest.exists())

    def test_unsafe_files_and_linked_folder(self):
        folder=self.project/"revision-3"
        asset=folder/"model.step"
        os.link(asset,self.base/"alias")
        self.assertRaises(ValueError,self.run_copy)
        asset.unlink()
        asset.symlink_to(self.base/"alias")
        self.assertRaises(ValueError,self.run_copy)
        asset.unlink()
        os.mkfifo(asset)
        self.assertRaises(ValueError,self.run_copy)
        asset.unlink()
        asset.write_bytes(b"not STEP")
        self.assertRaises(ValueError,self.run_copy)
        folder.rename(self.base/"other")
        folder.symlink_to(self.base/"other")
        self.assertRaises(FAIL,self.run_copy)
        self.assertFalse(self.dest.exists())

    def test_bad_ancestry_or_staging_error(self):
        key=self.run_copy()["confirm"]
        self.validator.side_effect=ValueError("bad ancestry")
        self.assertRaises(ValueError,self.run_copy,key)
        self.assertFalse(self.dest.exists())
        self.validator.side_effect=None
        before=snapshot(self.source)
        with patch.object(wc,"_save",side_effect=OSError("simulated write failure")):
            self.assertRaises(OSError,self.run_copy,key)
        self.assertEqual([],list(self.dest.iterdir()))
        self.assertEqual(snapshot(self.source),before)

    def test_corrupt_copy_not_published(self):
        key=self.run_copy()["confirm"]
        save=wc._save
        def changed(path,data,modified):
            save(path,data+b"!" if path.name=="model.glb" else data,modified)
        with patch.object(wc,"_save",side_effect=changed):
            self.assertRaises(ValueError,self.run_copy,key)
        self.assertEqual([],list(self.dest.iterdir()))

    def test_staged_reader_refusal_before_install(self):
        key=self.run_copy()["confirm"]
        self.validator.side_effect=[None,None,ValueError("bad staged ancestry")]
        self.assertRaisesRegex(ValueError,"bad staged ancestry",self.run_copy,key)
        self.assertEqual([],list(self.dest.iterdir()))

    def test_receipt_corruption_blocks_publication(self):
        key=self.run_copy()["confirm"]
        save=wc._save
        def fault(path,data,modified):
            save(path,b"{}" if path.name==wc._RECEIPT else data,modified)
        with patch.object(wc,"_save",side_effect=fault):
            self.assertRaisesRegex(ValueError,"Receipt mismatch",self.run_copy,key)
        self.assertFalse((self.dest/PID).exists())

    def test_failed_install_has_only_staging_receipt(self):
        key=self.run_copy()["confirm"]
        with patch.object(Path,"rename",side_effect=OSError("rename failed")):
            self.assertRaisesRegex(OSError,"rename failed",self.run_copy,key)
        self.assertEqual([wc._RECEIPT],[p.name for p in self.dest.iterdir()])
        self.assertEqual(json.loads((self.dest/wc._RECEIPT).read_bytes())["status"],"staged-verified")

    def test_changed_after_install_never_deleted_or_reported_successful(self):
        key=self.run_copy()["confirm"]
        before=snapshot(self.source)
        rename=Path.rename
        def fault(stage,dest):
            self.assertTrue((self.dest/wc._RECEIPT).is_file())
            rename(stage,dest)
            (dest/"revision-1"/"model.glb").write_bytes(b"later change")
        with patch.object(Path,"rename",fault):
            self.assertRaisesRegex(ValueError,"final verification",self.run_copy,key)
        self.assertEqual((self.dest/PID/"revision-1"/"model.glb").read_bytes(),b"later change")
        self.assertEqual(snapshot(self.source),before)
        self.assertRaises(ValueError,self.run_copy,key)

    def test_no_source_writes_on_failure_or_success_without_name(self):
        (self.project/".archi-name.json").unlink()
        before=snapshot(self.source)
        key=self.run_copy()["confirm"]
        result=self.run_copy(key)
        self.assertEqual(result["files"],29)
        self.assertEqual(snapshot(self.source),before)


class AssetGate(unittest.TestCase):
    def test_bad_mesh_and_glb(self):
        lib=SimpleNamespace(_pairs=dict,_constant=lambda s: None)
        graph=dict(partitions=[dict(id="P26"),dict(id="P27")])
        names=["west","south","north","east","slab","partition_p26","partition_p27"]
        mesh=[dict(name=k,layer=k,vertices=[[0,0,0],[1,0,0],[0,1,0],[0,0,1]],
                   triangles=[[0,1,2],[1,2,3],[0,2,3],[0,1,3]]) for k in names]
        with patch.dict(sys.modules,{"model":SimpleNamespace(glb=lambda m:b"test"),"project_library":lib}):
            raw=json.dumps(mesh).encode()
            wc._assets(raw,b"test",graph)
            self.assertRaises(ValueError,wc._assets,raw,b"changed",graph)
            mesh[0]["triangles"][0][0]=4
            self.assertRaises(ValueError,wc._assets,json.dumps(mesh).encode(),b"test",graph)
