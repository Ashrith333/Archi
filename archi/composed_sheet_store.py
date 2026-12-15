"""One saved custom layout for each supported, immutable revision in a local store."""
from contextlib import contextmanager
import json
import os
import re
import secrets

from composed_sheet import layout
from project_library import InputError, _directory, _pairs, _read_regular, _require_id, _root

_FOLDER = ".archi-composed-layouts-v1"
_SCHEMA = "archi-composed-layout-v1"
_VERSION = re.compile(r"[a-f0-9]{32}", re.ASCII)


class StaleLayout(ValueError):
    """A newer or mismatching layout is not overwritten."""


def _valid_version(value):
    return isinstance(value, str) and _VERSION.fullmatch(value) is not None


def save_query(body):
    if body.keys() != {"layout", "current_revision", "layout_version"}:
        raise InputError("Send the exact drawing layout, observed latest revision, and layout version.")
    packet, head, version = (body[k] for k in ("layout", "current_revision", "layout_version"))
    n, _, _, _, _ = layout(packet)
    if type(head) is not int or not n <= head <= 99999999999 or version is not None and not _valid_version(version):
        raise InputError("The observed latest revision or layout version is invalid.")
    return n, packet, head, version


@contextmanager
def _bucket(root, *, create=False):
    # A separate store namespace deliberately leaves project manifests, CAD,
    # old readers and strict offline working-copy inventories untouched.
    with _root(root) as store:
        try:
            os.stat(_FOLDER, dir_fd=store, follow_symlinks=False)
        except FileNotFoundError:
            if not create:
                yield None
                return
            os.mkdir(_FOLDER, mode=0o700, dir_fd=store)
            os.fsync(store)
        with _directory(_FOLDER, store) as folder:
            if os.fstat(folder).st_mode & 0o077:
                raise ValueError("Layout directory is not private.")
            yield folder


def _name(info):
    pid, rev = info["id"], info["revision"]
    _require_id(pid)
    if type(rev) is not int or not 1 <= rev <= 99999999999:
        raise InputError("A saved revision is required.")
    return f"{pid}-r{rev}.json"


def _read(folder, name, info):
    if folder is None:
        return None, None
    try:
        st = os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return None, None
    if st.st_mode & 0o077:
        raise ValueError("Layout file is not private.")
    raw, _ = _read_regular(folder, name, 4096)
    record = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs)
    if (type(record) is not dict or record.keys() != {"schema", "id", "layout_version", "layout"}
            or record["schema"] != _SCHEMA or record["id"] != info["id"]
            or not _valid_version(record["layout_version"])):
        raise ValueError("Malformed layout record.")
    draft = record["layout"]
    n, pin, _, views, _ = layout(draft)
    if (n != info["revision"] or pin != info["pin"]
            or not set(views) <= {v["id"] for v in info["views"]}):
        raise ValueError("Layout belongs to other revision data.")
    return draft, record["layout_version"]


def read(root, info):
    name = _name(info)
    try:
        with _bucket(root) as folder:
            return _read(folder, name, info)
    except (OSError, InputError, ValueError, RecursionError) as exc:
        raise InputError("The saved local layout is unavailable or does not match these drawings.") from exc


def write(root, info, packet, expected):
    """Call only under the server writer lock, after validating current head."""
    name = _name(info)
    n, pin, _, views, _ = layout(packet)
    if (n != info["revision"] or pin != info["pin"]
            or not set(views) <= {v["id"] for v in info["views"]}):
        raise StaleLayout("The drawing layout no longer matches this saved revision. Close and reopen the composer.")
    try:
        with _bucket(root) as folder:
            previous, version = _read(folder, name, info)
            if version != expected:
                raise StaleLayout("This project layout changed in another tab. Close and reopen the composer before saving.")
            if previous == packet:
                return previous, version
        with _bucket(root, create=True) as folder:
            previous, version = _read(folder, name, info)
            if version != expected:
                raise StaleLayout("This project layout changed in another tab. Close and reopen the composer before saving.")
            if previous == packet:
                return previous, version
            version = secrets.token_hex(16)
            payload = {"schema": _SCHEMA, "id": info["id"], "layout_version": version, "layout": packet}
            raw = (json.dumps(payload, sort_keys=True, allow_nan=False, separators=(",", ":"))+"\n").encode()
            tmp = ".layout-" + version
            fd = os.open(tmp, os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC, 0o600, dir_fd=folder)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(tmp, name, src_dir_fd=folder, dst_dir_fd=folder)
                os.fsync(folder)
            finally:
                try:
                    os.unlink(tmp, dir_fd=folder)
                except FileNotFoundError:
                    pass
    except StaleLayout:
        raise
    except (OSError, InputError, ValueError, RecursionError) as exc:
        raise InputError("The local project layout could not be safely saved.") from exc
    return packet, version
