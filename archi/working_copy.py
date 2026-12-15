"""Offline, opt-in working copy of one locked Envelope V4 project.

Trusted private POSIX stores only, under the same writer leases as app.py.
No remote transport, no extraction of bundles, no database merge or rekeying.
"""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import stat
import tempfile
import time

from store_lease import writable_store


_ID = re.compile(r"[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}")
_RECEIPT = ".archi-working-copy-v2.json"
_NAME = ".archi-name.json"
_FILES = {"revision.json": 262144, "mesh.json": 4 << 20, "model.glb": 8 << 20,
          "model.step": 32 << 20}
_MAX_BYTES = 128 << 20
_TYPES = ("import", "partition_doorway_move", "partition_doorway_move",
          "partition_doorway_move", "v4_spanning_shift", "v4_door_pair", "v4_door_center")


def _need(condition, reason):
    if not condition:
        raise ValueError(reason)


def _owned(s):
    return s.st_uid == os.geteuid() and not s.st_mode & 0o022


@contextmanager
def _folder(name, parent=None):
    fd = os.open(name, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY | os.O_CLOEXEC,
                 dir_fd=parent)
    try:
        _need(_owned(os.fstat(fd)), "Use only owner-controlled local folders.")
        yield fd
    finally:
        os.close(fd)


def _entries(fd, allowed, *, optional=()):
    seen = set()
    with os.scandir(fd) as files:
        for f in files:
            _need(f.name in allowed or f.name in optional,
                  "Unexpected file or unfinished transaction in the selected project.")
            seen.add(f.name)
    _need(set(allowed) <= seen, "Incomplete project or missing revision asset.")
    return seen


def _read(fd, name, cap):
    before = os.stat(name, dir_fd=fd, follow_symlinks=False)
    _need(_owned(before) and stat.S_ISREG(before.st_mode) and before.st_nlink == 1
          and 0 < before.st_size <= cap, "Unsafe, empty or oversized project file.")
    raw = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, dir_fd=fd)
    with os.fdopen(raw, "rb") as f:
        def stamp(s):
            return s.st_dev, s.st_ino, s.st_size, s.st_ctime_ns, s.st_mtime_ns
        _need(stamp(os.fstat(raw)) == stamp(before), "Project changed before read.")
        data = f.read(cap + 1)
        _need(len(data) == before.st_size and stamp(os.fstat(raw)) == stamp(before),
              "Project changed during read.")
    return data, before.st_mtime_ns


def _assets(mesh_bytes, glb_bytes, model):
    # No native CAD generation. Confirm expected layer identities and GLB/mesh
    # consistency, not a geometric certification of the underlying STEP.
    import project_library as lib
    from model import glb
    mesh = json.loads(mesh_bytes.decode("utf8"), object_pairs_hook=lib._pairs,
                      parse_constant=lib._constant)
    names = {"south", "north", "west", "east", "slab"}
    names.update("partition_" + p["id"].lower() for p in model["partitions"])
    _need(type(mesh) is list and len(mesh) == 7 and {m["name"] for m in mesh} == names,
          "Unexpected CAD layer set.")
    for m in mesh:
        _need(m.keys() == {"name", "layer", "vertices", "triangles"} and m["name"] == m["layer"],
              "Unexpected mesh record.")
        vertices, triangles = m["vertices"], m["triangles"]
        _need(type(vertices) is list and 4 <= len(vertices) <= 50000 and all(
            type(v) is list and len(v) == 3 and
            all(type(c) in (int, float) and math.isfinite(c) and abs(c) <= 1e6 for c in v)
            for v in vertices), "Invalid mesh vertices.")
        _need(type(triangles) is list and 4 <= len(triangles) <= 50000 and all(
            type(t) is list and len(t) == 3 and len(set(t)) == 3 and
            all(type(i) is int and 0 <= i < len(vertices) for i in t)
            for t in triangles), "Invalid mesh indices.")
    _need(glb(mesh) == glb_bytes, "Saved GLB does not match the mesh in this reader.")


def _validate(folder, pid, n, named):
    # Load the installed reader only after the source lease and file safety checks.
    import project_library as lib
    import project_names
    import v4_chain
    if n > 7:
        # Replay through the last row even for a Brief head. The generic
        # context reader alone would allow mixed and restored histories.
        lib._door_tail(folder, pid, n)
    else:
        v4_chain.verified_prefix(folder, pid, min(n, 4))
    if named:
        _need(project_names._read(folder, pid)[1] is not None, "Invalid display name.")
    for i in range(1, n + 1):
        row, _ = lib._manifest(folder, pid, i, include_provenance=True)
        if i > 7:
            from v4_door_pair import check_tail_tag
            check_tail_tag(i, row["operation"]["type"])
        else:
            _need(row["operation"]["type"] == _TYPES[i-1], "Unsupported V4 sequence.")
        _need(row["policy"]["exterior_locked"] is True
              and row["source"]["dxf"]["profile"] == "ARCHI ENVELOPE V4",
              "Expected a locked V4 import and its supported edit sequence.")
        with _folder("revision-" + str(i), folder) as rev:
            _assets(_read(rev, "mesh.json", _FILES["mesh.json"])[0],
                    _read(rev, "model.glb", _FILES["model.glb"])[0], row["model"])


def _save(path, data, modified):
    with path.open("xb") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(data)
        f.flush()
        os.utime(f.fileno(), ns=(modified, modified))
        os.fsync(f.fileno())


def _inventory(root, pid, stage=None):
    hashes = {}
    total = 0
    def record(folder, name, cap, prefix=""):
        nonlocal total
        data, modified = _read(folder, name, cap)
        total += len(data)
        _need(total <= _MAX_BYTES, "Selected project exceeds 128 MiB.")
        if name == "model.step":
            _need(data.startswith(b"ISO-10303-21;") and data.rstrip().endswith(b"END-ISO-10303-21;"),
                  "Expected a complete STEP container.")
        key = prefix + name
        hashes[key] = [len(data), sha256(data).hexdigest()]
        if stage is not None:
            _save(stage / key, data, modified)
        return data
    with _folder(root) as store, _folder(pid, store) as folder:
        pointer = record(folder, "current", 16)
        _need(re.fullmatch(rb"(?:[1-9]|1[0-5])\n?", pointer), "Only the locked V4 sequence through revision 15 is supported.")
        n = int(pointer)
        revisions = ["revision-" + str(i) for i in range(1, n + 1)]
        entries = _entries(folder, {"current", *revisions}, optional=(_NAME,))
        if _NAME in entries:
            record(folder, _NAME, 2048)
        for revision in revisions:
            with _folder(revision, folder) as rev:
                _entries(rev, _FILES)
                if stage is not None:
                    (stage / revision).mkdir(mode=0o700)
                for name, limit in _FILES.items():
                    record(rev, name, limit, revision + "/")
        _validate(folder, pid, n, _NAME in entries)
        _need(_read(folder, "current", 16)[0] == pointer, "Current revision changed.")
    return dict(project=pid, revision=n, files=len(hashes), bytes=total,
                content_sha256=sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest())


def working_copy(source, pid, destination, *, confirm=None):
    source, destination = Path(source), Path(destination)
    _need(_ID.fullmatch(pid), "Use the exact 32-character project ID.")
    _need(source.is_absolute() and destination.is_absolute() and source.parent == destination.parent
          and source != destination and source.name not in ("", "..") and destination.name not in ("", "..")
          and source.parent.resolve(strict=True) == source.parent and _owned(source.parent.stat()),
          "Use absolute sibling paths beneath a trusted, real, owner-controlled parent.")
    _need(not os.path.lexists(destination), "Destination must not exist. Choose a new sibling store.")
    with writable_store(source, create=False) as locked:
        reviewed = _inventory(locked, pid)
        payload = ["archi-working-copy-v2", str(locked), str(destination), reviewed]
        token = sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        if confirm is None:
            return dict(reviewed, status="dry-run", confirm=token)
        _need(confirm == token, "Paths or saved bytes changed. Run the dry-run again.")
        # Reserve a private, non-existing store. Do not merge or overwrite. The
        # temporary directory is not a visible project; publish by one rename.
        destination.mkdir(mode=0o700)
        with writable_store(destination, create=False) as dest:
            with tempfile.TemporaryDirectory(prefix=".working-", dir=dest) as tmp:
                stage = Path(tmp) / pid
                stage.mkdir(mode=0o700)
                _need(_inventory(locked, pid, stage) == reviewed, "Source changed during copy.")
                _need(_inventory(Path(tmp), pid) == reviewed, "Staged data did not verify.")
                _need(_inventory(locked, pid) == reviewed, "Source changed before publication.")
                with _folder(dest) as target:
                    _entries(target, {Path(tmp).name})
                    # A separate store-level receipt deliberately describes
                    # *staging*, never final installation or later edits.
                    receipt = dict(reviewed, schema="archi-working-copy-v2",
                                   status="staged-verified", confirm=token)
                    raw = (json.dumps(receipt, sort_keys=True) + "\n").encode()
                    _save(dest / _RECEIPT, raw, time.time_ns())
                    _need(_read(target, _RECEIPT, 2048)[0] == raw, "Receipt mismatch.")
                    os.fsync(target)
                    stage.rename(dest / pid)
                    os.fsync(target)
            _need(_inventory(dest, pid) == reviewed, "Working copy failed final verification.")
            with _folder(dest) as target:
                _entries(target, {pid, _RECEIPT})
                _need(_read(target, _RECEIPT, 2048)[0] == raw, "Installed receipt mismatch.")
            return dict(reviewed, status="verified", new_data=str(dest),
                        receipt_sha256=sha256(raw).hexdigest())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--new-data", type=Path, required=True)
    parser.add_argument("--confirm", help="Exact fingerprint from a dry-run with these paths.")
    args = parser.parse_args(argv)
    try:
        result = working_copy(args.data, args.project, args.new_data, confirm=args.confirm)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, IndexError,
            RecursionError, ImportError, RuntimeError) as exc:
        # Avoid echoing project contents on malformed input.
        reason = str(exc) if type(exc) is ValueError and not isinstance(exc.__cause__, UnicodeError) else "Check the local reader, project files and paths."
        parser.error("Not verified. " + reason + " Do not use a partial destination.")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
