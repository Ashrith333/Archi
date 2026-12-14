"""Create-only archive bundles for the explicitly separate measured-L v2 app."""
from __future__ import annotations

import base64
import binascii
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import stat

from measured_l_app import encoded, InputError

MARKER="measured-l-v2-archive.json"
STORE={"schema":"archi_measured_l_native_archive","store_version":2}
LIMIT=4*1024*1024
FILE=re.compile(r"[0-9a-f]{32}\.r[123]\.json",re.ASCII)
TEMP=re.compile(r"\.l-v2-stage-[0-9a-f]{32}",re.ASCII)


def hash_bytes(raw):
    return sha256(raw).hexdigest()


class Archive:
    def __init__(self,path):
        path=Path(path)
        if not path.is_absolute():
            raise ValueError("Choose an absolute path to a new private L v2 archive.")
        try:
            path.mkdir(mode=0o700,parents=False,exist_ok=True)
            self.fd=os.open(path,os.O_DIRECTORY|os.O_NOFOLLOW|os.O_RDONLY)
        except OSError as e:
            raise ValueError("Choose a real directory rather than a symlink or unrelated store.") from e
        try:
            checked=os.fstat(self.fd)
            if checked.st_uid!=os.getuid() or checked.st_mode&0o077:
                raise ValueError("Measured-L v2 requires a private owner-only (0700) archive.")
            entries=set(os.listdir(self.fd))
            if MARKER not in entries:
                if entries:
                    raise ValueError("No automatic migration: choose a new or empty L v2 archive.")
                self.publish(MARKER,encoded(STORE))
                entries=set(os.listdir(self.fd))
            if self.read(MARKER,512)!=encoded(STORE):
                raise ValueError("Unsupported L v2 archive marker.")
            if len(entries)>8193:
                raise ValueError("The archive exceeds the current entry-count limit.")
            for entry in entries:
                if entry!=MARKER and not (FILE.fullmatch(entry) or TEMP.fullmatch(entry)):
                    raise ValueError("Refusing foreign entries in the L v2 archive.")
                self.entry_stat(entry)
                revision=int(entry[-6]) if FILE.fullmatch(entry) else 1
                if revision>1 and entry[:32]+f".r{revision-1}.json" not in entries:
                    raise ValueError("Refusing orphan L v2 revision bundle.")
        except BaseException:
            self.close()
            raise

    def close(self):
        os.close(self.fd)

    def entry_stat(self,name):
        info=os.stat(name,dir_fd=self.fd,follow_symlinks=False)
        self.check(info)
        return info

    @staticmethod
    def check(info):
        if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid()
                or info.st_mode&0o077 or not 0<=info.st_size<=LIMIT):
            raise ValueError("The existing entry is not a bounded private archive file.")

    def read(self,name,limit=LIMIT):
        try:
            fd=os.open(name,os.O_NOFOLLOW|os.O_NONBLOCK|os.O_RDONLY,dir_fd=self.fd)
        except FileNotFoundError:
            raise
        except OSError as e:
            raise ValueError("Refusing a linked or unreadable archive entry.") from e
        try:
            with os.fdopen(fd,"rb") as file:
                before=os.fstat(file.fileno())
                self.check(before)
                if not 0<before.st_size<=limit: raise ValueError("Invalid archive size.")
                data=file.read(limit+1)
                after=os.fstat(file.fileno())
                if (len(data)!=before.st_size or after.st_size!=before.st_size
                        or after.st_mtime_ns!=before.st_mtime_ns):
                    raise ValueError("The archive changed while being read.")
                return data
        except OSError as e:
            raise ValueError("Unable to verify the archive entry.") from e

    def publish(self,name,data):
        if (name!=MARKER and not FILE.fullmatch(name)) or not 0<len(data)<=LIMIT:
            raise ValueError("Invalid archive target or payload size.")
        tmp=".l-v2-stage-"+secrets.token_hex(16)
        fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=self.fd)
        try:
            with os.fdopen(fd,"wb") as file:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            try:
                os.link(tmp,name,src_dir_fd=self.fd,dst_dir_fd=self.fd,follow_symlinks=False)
            except FileExistsError:
                return False
            os.fsync(self.fd)
            return True
        finally:
            os.unlink(tmp,dir_fd=self.fd)
            os.fsync(self.fd)


def bundle(record,assets):
    return encoded({"record":record,"files":{name:{"sha256":hash_bytes(raw),
              "base64":base64.b64encode(raw).decode("ascii")} for name,raw in assets.items()}})


def unpack(data,formats):
    try:
        decoded=json.loads(data)
        if encoded(decoded)!=data or decoded.keys()!={"record","files"} or set(decoded["files"])!=formats:
            raise ValueError
        files={}
        for key,row in decoded["files"].items():
            if row.keys()!={"sha256","base64"}:
                raise ValueError
            raw=base64.b64decode(row["base64"],validate=True)
            if not raw or hash_bytes(raw)!=row["sha256"]:
                raise ValueError
            if key=="step" and not (raw.startswith(b"ISO-10303-21;") and raw.strip().endswith(b"END-ISO-10303-21;")):
                raise ValueError
            files[key]=raw
        if not isinstance(decoded["record"],dict):
            raise ValueError
        return decoded["record"],files
    except (ValueError,TypeError,KeyError,AttributeError,binascii.Error,RecursionError):
        raise InputError("Saved L v2 archive manifest or artifact hash is invalid.") from None
