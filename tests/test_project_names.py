"""App-owned local metadata only; no geometry builds or server needed."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import project_names as names


class DisplayNameTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.row={"id":"a"*12+"4"+"a"*19,"title":"Project AAAAAAAAAAAA","current_revision":3}
        self.dir=self.root/self.row["id"]
        self.dir.mkdir(mode=0o700)
        (self.dir/"current").write_bytes(b"3")
        self.path=self.dir/".archi-name.json"

    def put(self,name,version=None,revision=3):
        return names.rename(self.root,self.row,dict(revision=revision,version=version,name=name))

    def test_label_reset_new_generation_no_aba(self):
        self.assertEqual(names.display(self.root,self.row),self.row)
        a=self.put("  Villa   10  ·  ಉತ್ತರ ")
        self.assertEqual(a["display_name"],"Villa 10 · ಉತ್ತರ")
        self.assertEqual(a,names.display(self.root,self.row))
        self.assertEqual(self.path.stat().st_mode&0o777,0o600)
        self.assertEqual(self.put(a["display_name"],a["name_version"]),a)
        with self.assertRaises(names.StaleName):self.put("Other")
        with self.assertRaises(names.StaleName):self.put("Other",a["name_version"],2)
        b=self.put(None,a["name_version"])
        self.assertIsNone(b["display_name"])
        self.assertNotEqual(a["name_version"],b["name_version"])
        for version in (None,a["name_version"]):
            with self.assertRaises(names.StaleName):self.put("Other",version)
        self.assertEqual((self.dir/"current").read_bytes(),b"3")

    def test_invalid_name_and_payload_cannot_create_file(self):
        for bad in (" ",1,True,{},[1],"x"*73,"☂","x\n1","<img>","Hi\u202e","/etc","D:\\a","bad\ud800"):
            with self.subTest(bad=repr(bad)),self.assertRaises(names.InputError):self.put(bad)
        for body in ({},dict(revision=True,version=None,name="OK"),dict(revision=3,version=None,name="ok",data={}),
                     dict(revision=3,version=False,name="ok")):
            with self.assertRaises(names.InputError):names.rename(self.root,self.row,body)
        self.assertFalse(self.path.exists())

    def test_broken_metadata_does_not_destroy_or_hide_project(self):
        self.put("Private fixture")
        raw=self.path.read_bytes()
        for bad in (b"",b"{}",b"["*1100,b"x"*2049,b"\xff",b'{"name":"Shadow",'+raw[1:],
                    raw.replace(b"Private fixture",b" "),raw.replace(self.row["id"].encode(),b"bad")):
            self.path.write_bytes(bad)
            self.assertTrue(names.display(self.root,self.row)["name_unavailable"])
            with self.assertRaises(names.InputError):self.put("Replacement")
            self.assertEqual(self.path.read_bytes(),bad)

    def test_no_links_or_unsafe_files(self):
        external=self.root/"outside"
        external.write_text("private")
        self.path.symlink_to(external)
        with self.assertRaises(names.InputError):self.put("New")
        self.assertTrue(self.path.is_symlink())
        self.path.unlink()
        os.link(external,self.path)
        with self.assertRaises(names.InputError):self.put("New")
        self.assertEqual(external.read_text(),"private")
        self.assertEqual(self.path.stat().st_nlink,2)

    def test_failed_replace_leaves_previous_bytes_and_no_temp(self):
        a=self.put("North court")
        old=self.path.read_bytes()
        with patch.object(os,"replace",side_effect=OSError("test")),self.assertRaises(names.InputError):
            self.put("South court",a["name_version"])
        self.assertEqual(old,self.path.read_bytes())
        self.assertEqual({p.name for p in self.dir.iterdir()},{"current",".archi-name.json"})

    def test_recheck_current_pointer_and_reject_other_project_record(self):
        (self.dir/"current").write_bytes(b"4")
        with self.assertRaises(names.StaleName):self.put("Other")
        self.assertFalse(self.path.exists())
        (self.dir/"current").write_bytes(b"3")
        self.put("One")
        row={**self.row,"id":"b"*12+"4"+"b"*19}
        other=self.root/row["id"];other.mkdir(mode=0o700)
        (other/self.path.name).write_bytes(self.path.read_bytes())
        self.assertTrue(names.display(self.root,row)["name_unavailable"])
