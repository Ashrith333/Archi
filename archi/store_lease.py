"""Local single-service lease for a trusted, owner-controlled POSIX store."""
from contextlib import contextmanager
import errno
import os
from pathlib import Path
import stat

EXPERIMENTAL_MARKERS = (
    "measured-l-store-v1.json", "measured-l-v2-archive.json", "two-level-shell-store.json",
)


@contextmanager
def writable_store(path, *, parents=False, experimental=False, shared=False, create=True):
    """Hold the actual directory; standard and unrelated launchers remain exclusive."""
    if shared and not experimental:
        raise ValueError("Only a separately marked experimental profile may share a lease.")
    try:
        import fcntl
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    except (ImportError, AttributeError) as exc:
        raise ValueError("A local POSIX directory lease is required for writable stores.") from exc
    target = Path(path)
    if experimental and not target.is_absolute():
        raise ValueError("Use an absolute path for the separate experimental store.")
    try:
        # Canonicalize ancestors, but never follow a symlink in the data root itself.
        canonical = target.parent.resolve() / target.name
        if create:
            canonical.mkdir(mode=0o700, parents=parents, exist_ok=True)
        fd = os.open(canonical, flags)
    except OSError as exc:
        raise ValueError("Use a real private, owner-controlled local data directory.") from exc
    try:
        st = os.fstat(fd)
        if st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) & 0o022:
            raise ValueError("The data directory must be owned by you and not group/world writable.")
        try:
            # L-v2/U's existing create-only archive owns its own competing
            # same-profile operations. It may share this physical fence, never
            # with a standard or different experimental launcher.
            fcntl.flock(fd, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                raise ValueError("Another writable Archi service is using this data directory.") from exc
            raise ValueError("Cannot lock this directory; use a supported local filesystem.") from exc
        actual = canonical.stat(follow_symlinks=False)
        if not stat.S_ISDIR(actual.st_mode) or (st.st_dev, st.st_ino) != (actual.st_dev, actual.st_ino):
            raise ValueError("The data directory changed during startup.")
        if not experimental and any((canonical / name).exists() or (canonical / name).is_symlink()
                                    for name in EXPERIMENTAL_MARKERS):
            raise ValueError("Use a separate data directory for standard Archi, not an experimental store.")
        yield canonical.resolve()
    finally:
        os.close(fd)


def preflight_existing_store(*, experimental=False, shared=False):
    """Fast CLI rejection only. Never authorize startup or initialize a directory.

    Release the provisional lease before CAD imports. The real launcher must
    still acquire and hold its normal lease across all initialization and use.
    """
    import argparse
    import sys

    args = sys.argv[1:]
    if "-h" in args or "--help" in args or "--" in args:
        return
    # Unclear or abbreviated arguments belong to the full CLI parser.
    matches = [i for i, arg in enumerate(args) if arg == "--data" or arg.startswith("--data=")]
    if len(matches) != 1 or any(arg.split("=", 1)[0] in ("--d", "--da", "--dat") for arg in args):
        return
    i = matches[0]
    if args[i] == "--data":
        if i + 1 == len(args) or args[i + 1].startswith("-"):
            return
        value = args[i + 1]
    else:
        value = args[i][7:]
    if not value:
        return
    path = Path(value)
    try:
        path.lstat()
    except OSError:
        return  # missing/inaccessible: leave handling to the full launcher
    try:
        with writable_store(path, experimental=experimental, shared=shared, create=False):
            pass
    except (ValueError, OSError) as exc:
        argparse.ArgumentParser(usage="%(prog)s [options] --data DATA").error(str(exc))
