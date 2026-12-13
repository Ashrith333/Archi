#!/usr/bin/env python3
"""Synthetic, loopback-only developer acceptance for the measured courtyard."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DEPENDENCIES = {
    "cadquery": "cadquery",
    "PyMuPDF": "fitz",
    "reportlab": "reportlab",
    "ezdxf": "ezdxf",
    "rhino3dm": "rhino3dm",
    "ifcopenshell": "ifcopenshell",
}
MANDATORY = frozenset({"cadquery", "PyMuPDF", "reportlab", "ezdxf"})
NATIVE = frozenset({"rhino3dm", "ifcopenshell"})

CORE = {
    "measured_authoring_and_locked_passage":
        ("test_courtyard_authoring_intake.CourtyardAuthoringIntake."
         "test_original_two_unit_authoring_signed_and_exterior_stays_exact",),
    "signed_resize_and_immutable_restore":
        ("test_courtyard_authored_resize.CourtyardAuthoredResize."
         "test_authored_signed_resize_native_same_enclosure_restore_and_limits",),
    "locked_interior_native_geometry":
        ("test_courtyard_interior_screen.CourtyardInteriorScreen."
         "test_edit_interior_under_external_lock_and_honor_direct_lock",),
    "restore_authority_and_cross_project_isolation": (
        "test_courtyard_restore.CourtyardRestore.test_signed_restore_keeps_original_layers_current_policies_and_design_context",
        "test_courtyard_restore.CourtyardRestore.test_signed_restore_is_bound_to_the_project_even_at_same_revision",
    ),
    "vector_drawings_and_scope": (
        "test_courtyard_drawings.CourtyardDrawings.test_scaled_true_plan_sections_and_actual_entrance_move",
        "test_courtyard_drawings.CourtyardDrawings.test_large_model_uses_real_one_to_two_hundred_scale",
        "test_courtyard_dxf.CourtyardDxf.test_true_material_and_projection_in_pinned_editable_drawings",
        "test_sheet_gallery.SheetGallery.test_real_sheet_pixels_revision_bounds_and_no_side_effects",
    ),
    "facade_geometry_and_glb": (
        "test_courtyard_workflow.CourtyardWorkflow.test_review_reopen_and_unsupported_routes_on_two_metric_cases",
        "test_courtyard_facades.CourtyardFacades.test_native_multi_facade_revisions",
    ),
}
FULL = {
    "ifc4_native_hosted_voids": (
        "test_courtyard_ifc.CourtyardIfc.test_optional_backend_and_ifc_scope_policy",
        "test_courtyard_ifc.CourtyardIfc.test_saved_ifc4_handoff_before_and_after_entrance_move",
    ),
    "rhino_native_closed_breps": (
        "test_courtyard_rhino.CourtyardRhino.test_full_and_scoped_native_3dm_preserve_old_and_new_entries",
        "test_courtyard_rhino.CourtyardRhino.test_dependency_unavailable_stays_fail_closed",
    ),
    "separate_copy_and_reference_flows": (
        "test_courtyard_portable.CourtyardPortable.test_transfer_selected_revision_preserves_geometry_rules_and_original",
        "test_courtyard_underlay.CourtyardUnderlay.test_signed_cross_project_isolation_preserves_solids_and_locks",
    ),
}


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def fingerprint():
    files = [ROOT / "requirements.txt", ROOT / "requirements-ifc.txt"]
    for directory, suffixes in (
        ("archi", {".py"}),
        ("archi/static", {".js", ".css", ".html"}),
        ("tests", {".py"}),
    ):
        source_dir=ROOT/directory
        if source_dir.is_symlink():
            raise ValueError("A source directory must not be a symlink.")
        files.extend(p for p in source_dir.iterdir()
                     if p.suffix in suffixes and p.is_file() and not p.is_symlink())
    if any(p.is_symlink() for p in files):
        raise ValueError("Source fingerprint does not accept symlinked inputs.")
    h = hashlib.sha256()
    for path in sorted(files):
        relative = path.relative_to(ROOT).as_posix()
        # Combine unambiguously delimited logical paths and file digests.
        h.update(relative.encode("utf-8") + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return {"sha256": h.hexdigest(), "file_count": len(files), "scope": "requirements and test/application source"}


def inspect_dependencies():
    result = {}
    for dist, module in DEPENDENCIES.items():
        try:
            version = importlib.metadata.version(dist)
        except importlib.metadata.PackageNotFoundError:
            result[dist] = {"status": "not_installed", "version": None}
            continue
        try:
            importlib.import_module(module)
        except Exception:
            status = "import_failed"
        else:
            status = "available"
        result[dist] = {"status": status, "version": version}
    return result


class ReceiptResult(unittest.TextTestResult):
    def __init__(self, *args):
        super().__init__(*args)
        self.evidence = {}

    def addSuccess(self, test):
        self.evidence[test.id()] = "pass"
        super().addSuccess(test)

    def addFailure(self, test, err):
        self.evidence[test.id()] = "fail"
        super().addFailure(test, err)

    def addError(self, test, err):
        self.evidence[test.id()] = "error"
        super().addError(test, err)

    def addSkip(self, test, reason):
        self.evidence[test.id()] = "skip"
        super().addSkip(test, reason)

    def addExpectedFailure(self, test, err):
        self.evidence[test.id()] = "expected_failure"
        super().addExpectedFailure(test, err)

    def addUnexpectedSuccess(self, test):
        self.evidence[test.id()] = "unexpected_success"
        super().addUnexpectedSuccess(test)

    def addSubTest(self, test, subtest, err):
        if err is not None:
            self.evidence[test.id()] = "fail" if issubclass(err[0], test.failureException) else "error"
        super().addSubTest(test, subtest, err)


def claim_status(names, observed, selected, dependency_missing=False):
    if dependency_missing:
        return "unavailable"
    if not selected:
        return "not_selected"
    statuses = {observed.get(n, "not_run") for n in names}
    if statuses == {"pass"}:
        return "verified"
    if statuses.intersection({"fail", "error", "unexpected_success"}):
        return "failed"
    return "not_verified"


def run(profile):
    groups = {**CORE, **FULL}
    selected_groups = set(CORE) | (set(FULL) if profile == "full" else set())
    selected = list(dict.fromkeys(n for k, names in groups.items() if k in selected_groups for n in names))
    report = {
        "schema": "archi-local-courtyard-acceptance-v1",
        "started_utc": utc(),
        "profile": profile,
        "source": fingerprint(),
        "runtime": {
            "implementation": platform.python_implementation(),
            "python": platform.python_version(),
            "system": platform.system(),
            "machine": platform.machine(),
        },
        "only_synthetic_fixtures": True,
        "application_binding": "loopback",
        "model_api_enabled": False,
        "release_scope": "local developer acceptance only; no hosting, owner QA, external CAD application or construction verification",
    }
    observed = {}
    failure = None
    with tempfile.TemporaryDirectory(prefix="archi-acceptance-cache-") as cache:
        os.environ.pop("OPENAI_API_KEY", None)
        os.environ["STUDIO_ASTRA_VERIFY"] = "0"
        os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
        os.environ["XDG_CACHE_HOME"] = cache
        # Do not let inherited proxy configuration send loopback tests elsewhere.
        os.environ["NO_PROXY"] = os.environ["no_proxy"] = "localhost,127.0.0.1,::1"
        sys.dont_write_bytecode = True
        dependencies = inspect_dependencies()
        unavailable = {name for name, metadata in dependencies.items() if metadata["status"] != "available"}
        required = MANDATORY | (NATIVE if profile == "full" else frozenset())
        if sys.version_info[:2] != (3,12) or platform.python_implementation() != "CPython":
            failure = "requires_cpython_3_12"
        elif unavailable & required:
            failure = "required_dependency_unavailable"
        else:
            suite = unittest.TestLoader().loadTestsFromNames(selected)
            result = unittest.TextTestRunner(verbosity=2,resultclass=ReceiptResult).run(suite)
            observed = result.evidence
            if not result.wasSuccessful() or any(observed.get(name)!="pass" for name in selected):
                failure = "selected_acceptance_not_verified"
    report["dependencies"] = dependencies
    report["missing_required_dependencies"] = sorted(unavailable & required)
    report["tests"] = [{"id": n, "status": observed.get(n,"not_run")} for n in selected]
    report["unmatched_runner_result_count"] = len(set(observed)-set(selected))
    report["counts"] = {state:sum(row["status"]==state for row in report["tests"]) for state in (
        "pass","fail","error","skip","expected_failure","unexpected_success","not_run"
    )}
    report["claims"] = {
        k: {"status": claim_status(names,observed,k in selected_groups,
                                   (k=="ifc4_native_hosted_voids" and "ifcopenshell" in unavailable)
                                   or (k=="rhino_native_closed_breps" and "rhino3dm" in unavailable)),
            "tests": list(names)} for k,names in groups.items()
    }
    report["result"] = "pass" if failure is None else "not_verified"
    report["failure_reason"] = failure
    report["finished_utc"] = utc()
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile",choices=("core","full"),default="core")
    parser.add_argument("--receipt",type=Path,required=True,
                        help="new JSON file in an existing directory; never overwrites")
    args=parser.parse_args(argv)
    if args.receipt.exists() or args.receipt.is_symlink():
        parser.error("receipt already exists; choose a new JSON filename")
    if not args.receipt.parent.is_dir():
        parser.error("receipt directory must already exist")
    report=run(args.profile)
    try:
        # Use an exclusive owner-only write. Do not overwrite prior evidence.
        fd=os.open(args.receipt,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,"w",encoding="utf-8") as out:
            json.dump(report,out,indent=2,sort_keys=True,allow_nan=False)
            out.write("\n")
    except OSError:
        parser.exit(2,"Could not exclusively create the requested receipt.\n")
    print(f"Local {args.profile} acceptance: {report['result']} ({report['counts']['pass']} passing).")
    if report["failure_reason"]:
        print(report["failure_reason"], file=sys.stderr)
    return 0 if report["result"]=="pass" else 1


if __name__=="__main__":
    raise SystemExit(main())
