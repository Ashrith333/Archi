"""Run Archi release acceptance on synthetic fixtures; stdout is a compact receipt."""
import argparse
import hashlib
import importlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
SMOKE = (
    "test_north_compound_save.TestNorthCompoundSave.test_http_prepare_tamper_no_write_commit_and_legacy_readers",
    "test_ifc_partition_center.IfcPartitionCenter.test_x_and_y_center_signed_unchanged_exterior_and_exchange",
)
IMPORTS = {
    "cadquery": "cadquery", "PyMuPDF": "pymupdf", "reportlab": "reportlab",
    "rhino3dm": "rhino3dm", "ezdxf": "ezdxf", "ifcopenshell": "ifcopenshell", "Pillow": "PIL",
}
NATIVE_MODULES = {
    "ifcopenshell._ifcopenshell_wrapper": "ifcopenshell",
    "rhino3dm._rhino3dm": "rhino3dm",
    "pymupdf._mupdf": "PyMuPDF",
    "PIL._imaging": "Pillow",
    "OCP": "cadquery-ocp", "OCP.OCP": "cadquery-ocp",
}
BROWSER = {"status": "not-run", "reason": "browser-harness-not-enabled-in-this-command"}


class CheckError(Exception):
    """Safe reason codes only, never a traceback from a child."""


def stop(reason):
    raise CheckError(reason)


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def get_output(args, env, timeout, cwd=ROOT):
    try:
        return subprocess.run(args, cwd=cwd, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        stop("subprocess-start-or-timeout")


def git(args, env):
    run = get_output(["git", *args], env, 25)
    if run.returncode:
        stop("git-source-unavailable")
    return run.stdout


def source(env, snapshot=None):
    if Path(os.fsdecode(git(["rev-parse", "--show-toplevel"], env).rstrip(b"\n"))).resolve() != ROOT:
        stop("expected-repository-root")
    commit = git(["rev-parse", "--verify", "HEAD"], env).strip().decode("ascii")
    tree = git(["rev-parse", "--verify", "HEAD^{tree}"], env).strip().decode("ascii")
    status = git(["status", "--porcelain=v1", "-z", "--untracked-files=all"], env)
    if not re.fullmatch(r"[a-f0-9]{40,64}", commit) or not re.fullmatch(r"[a-f0-9]{40,64}", tree):
        stop("git-source-unavailable")
    paths = git(["ls-files", "-z", "--cached"], env).split(b"\0")
    object_format = git(["rev-parse", "--show-object-format"], env).strip().decode("ascii")
    if object_format not in ("sha1", "sha256"):
        stop("unsupported-git-object-format")
    head = {}
    for entry in git(["ls-tree", "-r", "-z", "--full-tree", commit], env).split(b"\0"):
        if not entry:
            continue
        info, raw = entry.split(b"\t", 1)
        mode, kind, oid = info.split()
        if kind != b"blob" or mode not in (b"100644", b"100755") or raw in head:
            stop("unsupported-head-entry")
        head[raw] = mode, oid
    if not head:
        stop("empty-head-source-inventory")
    actual = {}
    fingerprint = hashlib.sha256()
    count = 0
    for raw in sorted(set(paths) - {b""}):
        path = ROOT / os.fsdecode(raw)
        if path.resolve() != path or not path.is_relative_to(ROOT):
            stop("unsupported-source-entry")
        if not path.is_file():
            stop("tracked-source-file-missing")
        mode = b"x" if path.stat().st_mode & 0o111 else b"-"
        data = path.read_bytes()
        digest = hashlib.sha256(data).digest()
        git_data = b"blob " + str(len(data)).encode("ascii") + b"\0" + data
        oid = hashlib.new(object_format, git_data).hexdigest().encode("ascii")
        actual[raw] = (b"100755" if mode == b"x" else b"100644", oid)
        if snapshot is not None:
            copy = snapshot / os.fsdecode(raw)
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_bytes(data)
            copy.chmod(0o700 if mode == b"x" else 0o600)
        fingerprint.update(raw + b"\0" + mode + digest)
        count += 1
    head_snapshot_equal = actual == head
    return {"commit": commit, "commit_tree": tree, "dirty": bool(status) or not head_snapshot_equal,
            "head_snapshot_equal": head_snapshot_equal,
            "working_tree_fingerprint": fingerprint.hexdigest(), "source_paths": count}



def snapshot_fingerprint(root):
    result = hashlib.sha256()
    count = 0
    for path in sorted(root.rglob("*"), key=lambda entry: os.fsencode(entry.relative_to(root))):
        if path.is_symlink():
            stop("snapshot-has-unexpected-source-entry")
        if path.is_dir():
            continue
        if not path.is_file():
            stop("snapshot-has-unexpected-source-entry")
        mode = b"x" if path.stat().st_mode & 0o111 else b"-"
        result.update(os.fsencode(path.relative_to(root)) + b"\0" + mode
                      + hashlib.sha256(path.read_bytes()).digest())
        count += 1
    return result.hexdigest(), count


def dependencies():
    pinned = {}
    failures = {}
    for filename in ("requirements.txt", "requirements-ifc.txt"):
        for line in (ROOT / filename).read_text(encoding="ascii").splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            match = re.fullmatch(r"([A-Za-z0-9_-]+)==([A-Za-z0-9.]+)", line.strip())
            if not match or match[1] in pinned or match[1] not in IMPORTS:
                stop("unsupported-requirements-format")
            pinned[match[1]] = match[2]
    if set(pinned) != set(IMPORTS):
        stop("unexpected-native-dependency-inventory")
    def checked_module(name, dist):
        paths = {str(Path(dist.locate_file(f)).resolve()) for f in (dist.files or ())}
        spec = importlib.util.find_spec(name)
        if spec is None or not spec.origin or str(Path(spec.origin).resolve()) not in paths:
            return "module-origin-mismatch"
        module = importlib.import_module(name)
        if not getattr(module, "__file__", None) or str(Path(module.__file__).resolve()) not in paths:
            return "module-origin-mismatch"
        return None

    distributions = {}
    for key, wanted in pinned.items():
        try:
            dist = distributions[key] = importlib.metadata.distribution(key)
        except importlib.metadata.PackageNotFoundError:
            failures[key] = "missing"
            continue
        if dist.version != wanted:
            failures[key] = "version-mismatch"
            continue
        try:
            failure = checked_module(IMPORTS[key], dist)
        except Exception:
            failure = "import-failed"
        if failure:
            failures[key] = failure

    # Verify loaded binding files as well as the package entry point; report the
    # OCCT distribution version, without implying its transitive pin or hash.
    bindings = {}
    if not failures:
        for name, owner in NATIVE_MODULES.items():
            try:
                dist = distributions.get(owner) or importlib.metadata.distribution(owner)
                failure = checked_module(name, dist)
                if failure:
                    failures[name] = failure
                else:
                    bindings[name] = {"distribution": owner, "version": dist.version}
            except Exception:
                failures[name] = "binding-import-failed"
    return {"pinned_versions": pinned, "bindings": bindings, "problems": failures}



def flatten(suite):
    for entry in suite:
        if isinstance(entry, unittest.TestSuite):
            yield from flatten(entry)
        else:
            yield entry


def native_worker(action, fixture_dir):
    # This worker has a private current process and test environment for each suite.
    sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "archi")]
    if wheels := os.environ.get("ARCHI_RELEASE_WHEELS"):
        sys.path.insert(2, wheels)
    action_file = fixture_dir / "out.json"
    try:
        deps = dependencies()
    except CheckError as exc:
        (fixture_dir / "dependencies.json").write_bytes(json_bytes({"problems": {"requirements": str(exc)}}))
        return 3
    (fixture_dir / "dependencies.json").write_bytes(json_bytes(deps))
    if deps["problems"]:
        return 3
    if action == "discover":
        loader = unittest.TestLoader()
        suite = loader.discover(str(ROOT / "tests"), pattern="test_*.py")
        ids = sorted(x.id() for x in flatten(suite))
        if loader.errors or not ids or len(set(ids)) != len(ids):
            return 2
        action_file.write_bytes(json_bytes(ids))
        return 0

    ids = json.loads((fixture_dir / "in.json").read_bytes())
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromNames(ids)
    if loader.errors or [x.id() for x in flatten(suite)] != ids:
        return 2

    class Result(unittest.TextTestResult):
        events = []
        def record(self, test, status):
            self.events.append([test.id(), status])

        def addSuccess(self, test):
            super().addSuccess(test)
            self.record(test, "pass")

        def addFailure(self, test, err):
            super().addFailure(test, err)
            self.record(test, "fail")

        def addError(self, test, err):
            super().addError(test, err)
            self.record(test, "error")

        def addSkip(self, test, why):
            super().addSkip(test, why)
            self.record(test, "skip")

        def addExpectedFailure(self, test, err):
            super().addExpectedFailure(test, err)
            self.record(test, "expected-failure")

        def addUnexpectedSuccess(self, test):
            super().addUnexpectedSuccess(test)
            self.record(test, "unexpected-success")

    result = unittest.TextTestRunner(resultclass=Result, verbosity=0).run(suite)
    action_file.write_bytes(json_bytes({"tests_run": result.testsRun, "events": result.events}))
    return int(not result.wasSuccessful() or result.skipped or result.expectedFailures
               or result.events != [[i, "pass"] for i in ids])


def worker_env(private):
    home = private / "home"
    cache = private / "cache"
    home.mkdir(mode=0o700)
    cache.mkdir(mode=0o700)
    return {**{k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL") if k in os.environ},
            "HOME": str(home), "TMPDIR": str(private), "XDG_CACHE_HOME": str(cache),
            "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1", "STUDIO_ASTRA_VERIFY": "0",
            "OMP_NUM_THREADS": "1", "OMP_THREAD_LIMIT": "1", "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1", "NO_PROXY": "localhost,127.0.0.1"}


def run_native(private, snapshot, env, mode, receipt, parent):
    commands = [sys.executable, "-I", "-B", str(snapshot / "tools/release_check.py")]
    discovered = private / "discovery"
    discovered.mkdir(mode=0o700)
    step = get_output(commands + ["--worker", "discover", str(discovered)], env, 180, cwd=snapshot)
    receipt["discovery_exit"] = step.returncode
    deps_file = discovered / "dependencies.json"
    if not deps_file.is_file():
        stop("native-dependency-receipt-missing")
    parent["dependencies"] = json.loads(deps_file.read_bytes())
    if step.returncode == 3:
        stop("required-native-dependency-check-failed")
    if step.returncode:
        stop("native-test-discovery-failed")
    inventory = json.loads((discovered / "out.json").read_bytes())
    if not all(isinstance(i, str) and re.fullmatch(r"test_[A-Za-z0-9_.]+", i) for i in inventory):
        stop("invalid-native-test-ids")
    receipt["discovered"] = len(inventory)
    receipt["full_inventory_sha256"] = hashlib.sha256(json_bytes(inventory)).hexdigest()
    if mode == "smoke":
        if not set(SMOKE).issubset(inventory):
            stop("required-smoke-check-missing")
        inventory = list(SMOKE)
    groups = {}
    for name in inventory:
        groups.setdefault(name.split(".")[0], []).append(name)
    receipt.update(planned=len(inventory), tests_run=0, passed=0, skipped=0,
                   failed=0, workers_exit_codes=[], test_outcomes=[])
    for index, ids in enumerate(groups.values()):
        batch = private / f"native-{index}"
        batch.mkdir(mode=0o700)
        (batch / "in.json").write_bytes(json_bytes(ids))
        step = get_output(commands + ["--worker", "run", str(batch)], env, 600, cwd=snapshot)
        receipt["workers_exit_codes"].append(step.returncode)
        dependency_report = batch / "dependencies.json"
        if (not dependency_report.is_file()
                or json.loads(dependency_report.read_bytes()) != parent["dependencies"]):
            stop("native-worker-dependency-mismatch")
        report = batch / "out.json"
        if not report.exists():
            stop("native-worker-receipt-missing")
        rows = json.loads(report.read_bytes())
        receipt["tests_run"] += rows["tests_run"]
        receipt["test_outcomes"].extend(rows["events"])
        for _, status in rows["events"]:
            key = {"pass": "passed", "skip": "skipped"}.get(status, "failed")
            receipt[key] += 1
        if step.returncode or rows["events"] != [[i, "pass"] for i in ids]:
            stop("native-check-failed-or-skipped")
    if sorted(item[0] for item in receipt["test_outcomes"]) != sorted(inventory):
        stop("native-test-inventory-does-not-match")
    receipt["status"] = "pass"


def run_js(snapshot, env, receipt):
    node = shutil.which("node", path=env.get("PATH", ""))
    files = sorted(p for p in (snapshot / "tests").iterdir() if p.suffix in {".js", ".cjs"})
    if not node or not files:
        stop("node-or-js-tests-unavailable")
    version = get_output([node, "--version"], env, 20)
    ver = version.stdout.decode("ascii", errors="ignore").strip()
    if version.returncode or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", ver):
        stop("node-version-unavailable")
    receipt.update(node=ver, source_files=len(files),
                   tracked_source_names=[p.relative_to(snapshot).as_posix() for p in files])
    result = get_output([node, "--test", "--test-reporter=tap", *map(str, files)], env, 180, cwd=snapshot)
    receipt["exit_code"] = result.returncode
    tap = result.stdout.decode("utf-8", errors="replace")
    for key in ("tests", "pass", "fail", "cancelled", "skipped", "todo"):
        count = re.findall(rf"(?m)^# {key} ([0-9]+)$", tap)
        if len(count) != 1:
            stop("javascript-receipt-incomplete")
        receipt[key] = int(count[0])
    if (result.returncode or not receipt["tests"] or receipt["pass"] != receipt["tests"]
            or any(receipt[k] for k in ("fail", "cancelled", "skipped", "todo"))):
        stop("javascript-check-failed-or-skipped")
    receipt["status"] = "pass"


def run(args):
    mode = "full" if args.full else "smoke"
    receipt = {"schema_version": 1, "mode": mode, "status": "failed",
               "python": ".".join(map(str, sys.version_info[:3])),
               "native": {"status": "not-run"}, "javascript": {"status": "not-run"},
               "browser": BROWSER}
    with tempfile.TemporaryDirectory(prefix="archi-release-") as tmp:
        root = Path(tmp).resolve()
        env = worker_env(root)
        original = None
        try:
            if not sys.flags.isolated:
                stop("invoke-python-with-I")
            if sys.version_info[:2] != (3, 12):
                stop("python-3.12-required")
            snapshot = root / "source"
            snapshot.mkdir(mode=0o700)
            original = receipt["source"] = source(env, snapshot=snapshot)
            expected_snapshot = original["working_tree_fingerprint"], original["source_paths"]
            if snapshot_fingerprint(snapshot) != expected_snapshot:
                stop("snapshot-failed-source-verification")
            if mode == "full" and not original["head_snapshot_equal"]:
                stop("full-source-does-not-match-head-objects")
            if mode == "full" and original["dirty"]:
                stop("full-requires-clean-checkout")
            if args.deps_dir:
                # Optional developer-only wheel directory; raw path never enters receipt.
                deps = args.deps_dir.resolve(strict=True)
                if not deps.is_dir():
                    stop("explicit-dependency-directory-invalid")
                env["ARCHI_RELEASE_WHEELS"] = str(deps)
                # Top-level workers use -I plus the attested directory in
                # sys.path. Native tests may launch ordinary Python localhost
                # children; they need this exact same developer wheel directory.
                # This is explicit, never copied from the caller's PYTHONPATH.
                env["PYTHONPATH"] = str(deps)
            receipt["native"]["status"] = "failed"
            run_native(root, snapshot, env, mode, receipt["native"], receipt)
            receipt["javascript"]["status"] = "failed"
            run_js(snapshot, env, receipt["javascript"])
            receipt["status"] = "pass"
        except CheckError as exc:
            receipt["reason"] = str(exc)
        except (ValueError, OSError, KeyError, TypeError):
            receipt["reason"] = "invalid-or-unavailable-check-input"
        finally:
            if original is not None:
                try:
                    receipt["source_unchanged"] = source(env) == original
                    receipt["executed_snapshot_unchanged"] = snapshot_fingerprint(snapshot) == expected_snapshot
                except (CheckError, ValueError, OSError):
                    receipt["source_unchanged"] = False
                    receipt["executed_snapshot_unchanged"] = False
                if not receipt["source_unchanged"] or not receipt["executed_snapshot_unchanged"]:
                    receipt.update(status="failed", reason="source-changed-during-check")
    receipt["exit_code"] = int(receipt["status"] != "pass")
    sys.stdout.buffer.write(json_bytes(receipt))
    return receipt["exit_code"]


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        sys.exit(native_worker(sys.argv[2], Path(sys.argv[3])))
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--smoke", action="store_true")
    modes.add_argument("--full", action="store_true")
    parser.add_argument("--deps-dir", type=Path, help="explicit preinstalled wheel directory, if not using a virtualenv")
    sys.exit(run(parser.parse_args()))
