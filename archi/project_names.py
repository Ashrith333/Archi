"""Optional local display names; never modify saved CAD or revision manifests."""
import json
import os
import re
import secrets
import unicodedata

from project_library import (_BadRecord, _current, _directory, _pairs, _read_regular,
                             _require_id, _root, InputError)

_FILE = ".archi-name.json"


class StaleName(ValueError):
    pass


def normalized(value):
    if not isinstance(value, str) or any(
            c in "/\\<>" or unicodedata.category(c)[0] == "C" or
            unicodedata.category(c) in {"Zl", "Zp"} for c in value):
        raise InputError("Use a short name without markup, slashes or control characters.")
    value = " ".join(unicodedata.normalize("NFC", value).split())
    if not value or len(value.encode("utf-16-le")) > 144 or not any(c.isalnum() for c in value):
        raise InputError("Use a name of up to 72 characters with a letter or number.")
    return value


def _read(folder, pid):
    try:
        os.stat(_FILE, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return None, None
    data, _ = _read_regular(folder, _FILE, 2048)
    record = json.loads(data.decode("utf-8"), object_pairs_hook=_pairs)
    if (type(record) is not dict or record.keys() != {"id", "version", "name"}
            or record["id"] != pid or not isinstance(record["version"], str)
            or not re.fullmatch("[a-f0-9]{32}", record["version"])
            or record["name"] is not None and normalized(record["name"]) != record["name"]):
        raise _BadRecord("Invalid name record.")
    return record["name"], record["version"]


def display(root, row):
    """For gallery and reopens only. A broken name must never hide a project."""
    pid = row["id"]
    _require_id(pid)
    with _root(root) as store:
        try:
            with _directory(pid, store) as folder:
                name, version = _read(folder, pid)
        except (OSError, InputError, ValueError, RecursionError):
            return dict(row, name_unavailable=True)
    if version is None:
        return row
    return dict(row, display_name=name, name_version=version)


def _head(folder, pid):
    # Ordinary projects have integer pointers; opt-in composite lineages have
    # an immutable manifest reference. Never treat a prepared head as current.
    if _read_regular(folder, "current", 1024)[0].lstrip().startswith(b"{"):
        from courtyard_local_authority import committed_reference, LineageError
        try:
            committed, _ = committed_reference(folder, pid)
            return committed["revision"]
        except LineageError as exc:
            raise _BadRecord("Unavailable project head.") from exc
    return _current(folder)


def rename(root, row, body):
    """Under the app writer lock, for a validated listing row. Reset retains a generation."""
    pid = row["id"]
    _require_id(pid)
    if (body.keys() != {"revision", "version", "name"} or type(body["revision"]) is not int
            or body["version"] is not None and not (
                isinstance(body["version"], str) and re.fullmatch("[a-f0-9]{32}", body["version"]))):
        raise InputError("Send the current revision, name version and display name only.")
    name = normalized(body["name"]) if body["name"] is not None else None
    with _root(root) as store:
        try:
            with _directory(pid, store) as folder:
                try:
                    old, version = _read(folder, pid)
                except (OSError, InputError, ValueError, RecursionError) as exc:
                    raise InputError("The local name record is unavailable.") from exc
                if body["revision"] != row["current_revision"] or _head(folder, pid) != body["revision"] or body["version"] != version:
                    raise StaleName("The project or name changed. Reopen Projects before renaming.")
                if name != old:
                    version = secrets.token_hex(16)
                    record = {"id": pid, "name": name, "version": version}
                    temp = ".archi-name-" + version
                    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=folder)
                    try:
                        with os.fdopen(fd, "wb") as f:
                            f.write(json.dumps(record, ensure_ascii=False).encode("utf-8"))
                            f.flush()
                            os.fsync(f.fileno())
                        os.replace(temp, _FILE, src_dir_fd=folder, dst_dir_fd=folder)
                    except BaseException:
                        os.unlink(temp, dir_fd=folder)
                        raise
        except (_BadRecord, OSError) as exc:
            raise InputError("Could not update this local project name.") from exc
    return dict(row, display_name=name, name_version=version)
