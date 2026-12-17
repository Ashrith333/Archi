"""Reviewed synthetic single-member linear analysis; no design checks."""
import argparse
from contextlib import redirect_stdout
from hashlib import sha256
from importlib.metadata import version
import io
import json
from math import isclose, isfinite
import sys


PROFILE = "reviewed-linear-beam-v1"
MAX_INPUT_BYTES = 4096


def _fields(obj, fields):
    if type(obj) is not dict or obj.keys() != set(fields):
        raise ValueError("Missing or unexpected input fields.")


def _positive(value, lower, upper, label):
    if type(value) not in (int, float) or not lower <= value <= upper or not isfinite(value):
        raise ValueError(f"{label} must be a finite numeric value in [{lower}, {upper}].")
    return float(value)


def _prepare(data):
    _fields(data, ("profile", "units", "review", "support", "span_mm", "elastic_modulus_N_per_mm2",
                   "section", "load"))
    _fields(data["units"], ("force", "length"))
    if data["profile"] != PROFILE or data["units"] != {"force": "N", "length": "mm"}:
        raise ValueError("Use the reviewed beam profile, explicit N force and mm length.")
    if data["review"] != "confirmed_synthetic_linear_elastic":
        raise ValueError("Explicitly confirm synthetic, linear-elastic inputs.")
    support = data["support"]
    if support not in ("pin_roller", "fixed_free"):
        raise ValueError("Support must be pin_roller or fixed_free; unsupported or unstable cases are refused.")
    span = _positive(data["span_mm"], 100., 100000., "Span (mm)")
    elastic = _positive(data["elastic_modulus_N_per_mm2"], 10., 1000000., "Elastic modulus (N/mm²)")
    section = data["section"]
    _fields(section, ("area_mm2", "iy_mm4", "iz_mm4", "j_mm4"))
    properties = tuple(_positive(section[key], low, high, key) for key, low, high in
                       (("area_mm2", 1., 1e8), ("iy_mm4", 1., 1e14),
                        ("iz_mm4", 1., 1e14), ("j_mm4", 1., 1e14)))
    load = data["load"]
    if support == "pin_roller":
        _fields(load, ("type", "downward_N_per_mm"))
        if load["type"] != "full_span_udl":
            raise ValueError("Pin-roller requires an explicit full-span uniform load.")
        magnitude = _positive(load["downward_N_per_mm"], .01, 10000., "Uniform load (N/mm)")
        expected = (magnitude*span/2, magnitude*span/2, magnitude*span**2/8,
                    5*magnitude*span**4/(384*elastic*properties[2]))
    else:
        _fields(load, ("type", "downward_N"))
        if load["type"] != "free_end_point":
            raise ValueError("Fixed-free requires an explicit free-end point load.")
        magnitude = _positive(load["downward_N"], 1., 1e8, "Point load (N)")
        expected = (magnitude, 0., magnitude*span, magnitude*span**3/(3*elastic*properties[2]))
    if expected[3] > span/50:
        raise ValueError("Deflection exceeds this demonstration's small-displacement test envelope (L/50).")
    return support, span, elastic, properties, magnitude, expected


def _solve(data):
    support, span, elastic, properties, magnitude, expected = _prepare(data)
    try:
        from Pynite import FEModel3D
    except (ImportError, OSError) as exc:
        raise ValueError("This optional analysis requires PyNiteFEA 3.1.0 and its dependencies in a usable Python environment.") from exc
    if version("PyNiteFEA") != "3.1.0":
        raise ValueError("This benchmark has only been verified with PyNiteFEA 3.1.0.")
    model = FEModel3D()
    model.add_node("A", 0., 0., 0.)
    model.add_node("B", span, 0., 0.)
    poisson = .3
    model.add_material("section_material", elastic, elastic/(2*(1+poisson)), poisson, 0.)
    model.add_section("section", *properties)
    model.add_member("beam", "A", "B", "section_material", "section")
    model.def_support("A", True, True, True, True, support == "fixed_free", support == "fixed_free")
    if support == "pin_roller":
        model.def_support("B", False, True, True, False, False, False)
        model.add_member_dist_load("beam", "Fy", -magnitude, -magnitude, case="reviewed")
        x_moment = x_deflection = span/2
    else:
        model.add_node_load("B", "FY", -magnitude, "reviewed")
        x_moment, x_deflection = 0., span
    model.add_load_combo("reviewed_only", {"reviewed": 1.})
    model.analyze_linear(check_statics=False)
    member = model.members["beam"]
    got = (float(model.nodes["A"].RxnFY["reviewed_only"]),
           float(model.nodes["B"].RxnFY["reviewed_only"]),
           abs(float(member.moment("Mz", x_moment, "reviewed_only"))),
           -float(member.deflection("dy", x_deflection, "reviewed_only")))
    if not all(isfinite(a) and isclose(a, b, rel_tol=1e-8, abs_tol=1e-6) for a, b in zip(got, expected)):
        raise ValueError("Numerical result did not match the independent closed-form benchmark.")
    fields = ("left_reaction_up_N", "right_reaction_up_N", "moment_magnitude_Nmm",
              "downward_deflection_mm")
    digest = sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
                    .encode("utf-8")).hexdigest()
    return {"profile": PROFILE, "status": "benchmark_only", "input_sha256": digest,
            "solver": "PyNiteFEA 3.1.0", "units": {"force": "N", "length": "mm"},
            "support": support, "span_mm": span, "moment_station_mm": x_moment,
            "deflection_station_mm": x_deflection, "solver_results": dict(zip(fields, got)),
            "independent_reference": dict(zip(fields, expected)),
            "excluded": ["self_weight", "load_combinations", "design_code_checks", "construction_use"]}


def _unique(pairs):
    row = {}
    for key, value in pairs:
        if key in row:
            raise ValueError("Duplicate JSON key.")
        row[key] = value
    return row


def _constant(_value):
    raise ValueError("Non-finite JSON numbers are not accepted.")


def read_input(stream):
    raw = stream.read(MAX_INPUT_BYTES+1)
    if not raw or len(raw) > MAX_INPUT_BYTES:
        raise ValueError("Supply 1–4096 bytes of UTF-8 JSON on stdin.")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_constant)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-reviewed-beam-benchmark", required=True, action="store_true")
    parser.parse_args(argv)
    try:
        data = read_input(sys.stdin.buffer)
        with redirect_stdout(io.StringIO()):
            result = _solve(data)
    except (ValueError, KeyError, RuntimeError, RecursionError, ArithmeticError, ImportError) as exc:
        print(f"Beam benchmark refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
