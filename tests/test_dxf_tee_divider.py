"""Independent native acceptance for a measured V4 T-joined divider assembly."""
import io
import unittest
from urllib.error import HTTPError

import ezdxf
import fitz
from OCP.BRepCheck import BRepCheck_Analyzer

import test_courtyard_rhino as rhino
import test_dxf_spanning_divider as single
import test_ifc as native
from test_dxf import read_step

MAIN, BRANCH, DOOR = "P17", "P18", "D58"
LOW, HIGH = 5450, 5550
OLD, NEW, HALF = 4450, 4750, 400
EXCHANGE = 60000000  # 300 mm shift × 100 mm wall × 2000 mm aperture
VOLUME = 656400000  # 3140 mm span × 100 × 2600, minus 800 × 100 × 2000
MOVE = "Move doorway D58 300 mm north"


def original_tee(defect=None, *, mirror=False):
    """Write V4 centimetre entities outside Archi; V3 supplies the exact shell/main."""
    doc = ezdxf.read(io.StringIO(single.original_drawing().decode("ascii")))
    msp = doc.modelspace()

    def add_line(layer, a, b):
        if not doc.layers.has_entry(layer):
            doc.layers.new(layer)
        msp.add_line(tuple(v / 10 for v in b), tuple(v / 10 for v in a),
                     dxfattribs={"layer": layer})

    for e in msp:
        if e.dxftype() == "TEXT" and e.dxf.text == "ARCHI ENVELOPE V3":
            if defect != "legacy":
                e.dxf.text = "ARCHI ENVELOPE V4"
            break
    x = 4000 if defect == "aperture_at_butt" else 4100 if defect == "touch_aperture_at_butt" else 5500
    lo, hi = (200, 2540) if mirror else (2660, 5800)
    if defect == "short_at_butt":
        lo += 5
    if defect == "into_host":
        lo -= 120
    if defect == "short_at_outer":
        hi -= 5
    if defect == "into_outer":
        hi += 5
    if defect == "same_axis":
        add_line("ARCHI_PARTITION_P18", (200, lo), (7800, lo))
    else:
        add_line("ARCHI_PARTITION_P18", (x, lo), (x, hi))
    y = 1450 if mirror else OLD
    add_line("ARCHI_PARTITION_OPENING_D58", (x, y - HALF), (x, y + HALF))
    notes = [f"PARTITION P18 THICKNESS=10 HEIGHT={275 if defect == 'branch_too_high' else 260}",
             "INTERIOR_DOOR D58 HOST=P18 HEIGHT=200"]
    if defect != "missing_branch_declaration":
        notes.append({"wrong_host": "BRANCH_PARTITION P18 HOST=P27",
                      "self_host": "BRANCH_PARTITION P18 HOST=P18",
                      "reversed_host": "BRANCH_PARTITION P17 HOST=P18"
                      }.get(defect, "BRANCH_PARTITION P18 HOST=P17"))
    if defect == "duplicate_branch":
        notes.append("BRANCH_PARTITION P18 HOST=P17")
    if defect == "outer_aperture":
        add_line("ARCHI_OPENING_W28", (5100, 6000), (5900, 6000))
        notes.append("OPENING W28 HOST=NORTH HEIGHT=110 SILL=85")
    for ix, note in enumerate(notes):
        msp.add_text(note, dxfattribs={"layer": "ARCHI_NOTES", "insert": (20, 120 + 15 * ix),
                                      "height": 3})
    stream = io.StringIO()
    doc.write(stream)
    return stream.getvalue().encode("ascii")


def branch_void(center):
    return native.box(LOW, center - HALF, 0, HIGH, center + HALF, 2000)


def expected(center, *, mirror=False):
    a, b = (200, 2540) if mirror else (2660, 5800)
    old = single.expected_solids(single.OLD)
    old["partition_p18"] = native.cut(native.box(LOW, a, 0, HIGH, b, 2600), branch_void(center))
    return old


class TeeDividerQA(unittest.TestCase):
    helper = single.SpanningDividerQA
    setUp = helper.setUp
    req = helper.req
    upload = helper.upload
    snapshot = helper.snapshot
    rejected = helper.rejected
    reject_upload = helper.reject_upload
    same_shape = helper.same_shape
    reconstruct = helper.reconstruct
    extract_pdf_material = helper.extract_pdf_material
    assert_occupied_material = helper.assert_occupied_material

    def shape_exact(self, account, truth):
        self.assertEqual(len(account), len(truth))
        out = {}
        for layer, solid in truth.items():
            got, = [x for x in account
                    if all(abs(a - b) < .01 for a, b in zip(native.bounds(x), native.bounds(solid)))]
            self.assertTrue(BRepCheck_Analyzer(got, True).IsValid())
            self.same_shape(got, solid)
            out[layer] = got
        return out

    def step(self, raw, center, *, mirror=False):
        doc = self.shape_exact(read_step(raw, self.folder), expected(center, mirror=mirror))
        for i, shape in enumerate(doc.values()):
            self.assertAlmostEqual(sum(native.common_volume(shape, x) for x in list(doc.values())[i + 1:]),
                                   0, delta=1)
        self.assertAlmostEqual(sum(native.common_volume(x, branch_void(center)) for x in doc.values()),
                               0, delta=1)
        if not mirror:
            self.assertAlmostEqual(native.volume(doc["partition_p18"]), VOLUME, delta=1)
        return doc

    def pdf_plan(self, raw, center):
        # Measured nominal footprint polygons, did not read app room labels.
        self.assertEqual([a * b / 1e6 for a, b in ((7600, 2340), (5250, 3140), (2250, 3140))],
                         [17.784, 16.485, 7.065])
        wanted = [(0, 0, 2820, 200), (3780, 0, 8000, 200), (0, 5800, 8000, 6000),
                  (0, 200, 200, 5800), (7800, 200, 8000, 3850), (7800, 4850, 8000, 5800),
                  (200, 2540, 3150, 2660), (4050, 2540, 7800, 2660),
                  (LOW, 2660, HIGH, center - HALF), (LOW, center + HALF, HIGH, 5800)]
        scale = 72 / (25.4 * 50)
        with fitz.open(stream=raw, filetype="pdf") as pdf:
            self.assertEqual(len(pdf), 2)
            page = pdf[0]
            self.assertFalse(page.get_images())
            self.assertIn("1:50", page.get_text())
            fills = self.extract_pdf_material(page)
            pts = [p for group in fills for ring in group for p in ring]
            left, floor = min(x for x, _ in pts), max(y for _, y in pts)
            self.assertAlmostEqual((max(x for x, _ in pts) - left) / scale, 8000, delta=.05)
            material = [[[((x - left) / scale, (floor - y) / scale) for x, y in ring]
                         for ring in group] for group in fills]
            self.assert_occupied_material(material, wanted)

    def dxf(self, raw, center, *, exchange):
        doc = ezdxf.read(io.StringIO(raw.decode("ascii")))
        self.assertEqual(doc.units, 4)
        self.assertFalse(doc.audit().errors)
        msp = doc.modelspace()
        if exchange:
            notes = [e.dxf.text for e in msp if e.dxf.layer == "ARCHI_NOTES"]
            self.assertIn("ARCHI ENVELOPE V4", notes)
            self.assertIn("SPANNING_PARTITION P17", notes)
            self.assertIn("BRANCH_PARTITION P18 HOST=P17", notes)
            for mark, stations in (("ARCHI_PARTITION_P18", (2660, 5800)),
                                   ("ARCHI_PARTITION_OPENING_D58", (center - HALF, center + HALF))):
                e, = [entity for entity in msp if entity.dxf.layer == mark]
                self.assertEqual(e.dxftype(), "LINE")
                self.assertEqual({tuple(e.dxf.start), tuple(e.dxf.end)},
                                 {(5500, stations[0], 0), (5500, stations[1], 0)})
        else:
            bounds = []
            for e in msp:
                if e.dxf.layer == "ARCHI_PARTITION_P18":
                    self.assertEqual(e.dxftype(), "LWPOLYLINE")
                    self.assertTrue(e.closed)
                    x, y = zip(*e.get_points("xy"))
                    bounds.append((min(x), min(y), max(x), max(y)))
            self.assertCountEqual(bounds, [(LOW, 2660, HIGH, center - HALF),
                                           (LOW, center + HALF, HIGH, 5800)])

    def test_tee_branch_signed_edit_preserves_shell_and_pinned_exports(self):
        base = self.upload(original_tee())
        at = "/api/projects/" + base["id"]
        get_asset = lambda fmt, rev: self.req(at + f"/export/{fmt}?revision={rev}")[1]
        self.assertEqual(base["revision"], 1)
        self.assertTrue(base["policy"]["exterior_locked"])
        by_id = {component["id"]: component for component in base["model"]["partitions"]}
        self.assertEqual(set(by_id), {MAIN, BRANCH})
        self.assertEqual(by_id[MAIN]["topology"], "spanning")
        p = by_id[BRANCH]
        self.assertEqual((p["topology"], p["host"], p["axis"], p["start"], p["end"],
                          p["centerline"], p["thickness"], p["height"]),
                         ("branch", MAIN, "y", 2660, 5800, 5500, 100, 2600))
        self.assertEqual(p["doorway"], {"id": DOOR, "center": OLD, "width": 800, "height": 2000})
        pinned = {kind: get_asset(kind, 1) for kind in ("step", "pdf", "dxf-model")}
        old = self.step(pinned["step"], OLD)
        self.pdf_plan(pinned["pdf"], OLD)
        self.dxf(get_asset("dxf", 1), OLD, exchange=False)
        ask = {"revision": 1, "instruction": MOVE}
        freeze = self.snapshot()
        for invalid in ("Move doorway D31 100 mm east", "Move doorway D58 3 m north",
                        "Move doorway D57 1900 mm east", "Move doorway D57 1400 mm east"):
            self.rejected(at + "/chat/propose", {**ask, "instruction": invalid}, 422)
        draft = self.req(at + "/chat/propose", ask)[1]
        self.assertEqual(draft["operation"]["type"], "partition_doorway_move")
        self.assertEqual(draft["operation"]["to_mm"], NEW)
        self.assertEqual(draft["preview"]["layer_id"], "partition_p18")
        payload = {**ask, "proposal_token": draft["proposal_token"]}
        self.rejected(at + "/chat/apply", {**payload, "instruction": MOVE.replace("300", "301")}, 422)
        self.rejected(at + "/chat/apply", {**payload, "revision": 2}, 409)
        self.assertEqual(self.snapshot(), freeze)
        status, saved = self.req(at + "/chat/apply", payload)
        self.assertEqual(status, 201)
        self.assertEqual((saved["id"], saved["revision"], saved["policy"]), (base["id"], 2, base["policy"]))
        self.assertEqual(saved["model"]["openings"], base["model"]["openings"])
        updated = {comp["id"]: comp for comp in saved["model"]["partitions"]}
        self.assertEqual(updated[MAIN], by_id[MAIN])
        self.assertEqual(updated[BRANCH], {**p, "doorway": {**p["doorway"], "center": NEW}})
        self.rejected(at + "/chat/apply", payload, 409)
        new = self.step(get_asset("step", 2), NEW)
        self.pdf_plan(get_asset("pdf", 2), NEW)
        self.dxf(get_asset("dxf", 2), NEW, exchange=False)
        common = native.common_volume(old["partition_p18"], new["partition_p18"])
        for a in (old["partition_p18"], new["partition_p18"]):
            self.assertAlmostEqual(native.volume(a) - common, EXCHANGE, delta=1)
        for name in old.keys() - {"partition_p18"}:
            self.same_shape(old[name], new[name])
        for kind, body in pinned.items():
            if kind != "dxf-model":  # Exchange DXF can contain regeneration timestamps.
                self.assertEqual(get_asset(kind, 1), body)
        self.dxf(get_asset("dxf-model", 1), OLD, exchange=True)
        compare = self.req(at + "/compare?from_revision=1&to_revision=2")[1]
        self.assertEqual([a["layer"] for a in compare["layers"] if a["added_mm3"] or a["removed_mm3"]],
                         ["partition_p18"])
        for direction in ("added_mm3", "removed_mm3"):
            self.assertAlmostEqual(compare["totals"][direction], EXCHANGE, delta=1)
        exchange = get_asset("dxf-model", 2)
        self.dxf(exchange, NEW, exchange=True)
        reopened = self.upload(exchange)
        self.assertNotEqual(reopened["id"], base["id"])
        self.assertEqual(reopened["model"], saved["model"])
        self.step(self.req("/api/projects/" + reopened["id"] + "/export/step?revision=1")[1], NEW)

    def test_conflicting_profile_faces_and_apertures_fail_without_writes(self):
        v3 = self.upload(single.original_drawing())
        self.assertEqual(len(v3["model"]["partitions"]), 1)
        self.assertEqual(v3["model"]["partitions"][0]["topology"], "spanning")
        for case in ("legacy", "missing_branch_declaration", "duplicate_branch", "wrong_host",
                     "self_host", "reversed_host", "same_axis", "short_at_butt", "short_at_outer",
                     "into_host", "into_outer", "branch_too_high", "aperture_at_butt",
                     "touch_aperture_at_butt", "outer_aperture"):
            with self.subTest(case=case):
                self.reject_upload(original_tee(case))
        self.assertEqual(self.req("/api/projects/" + v3["id"])[1]["revision"], 1)

    def test_mirror_branch_attaches_to_the_other_host_face(self):
        p = self.upload(original_tee(mirror=True))
        part, = [r for r in p["model"]["partitions"] if r["id"] == BRANCH]
        self.assertEqual((part["start"], part["end"], part["doorway"]["center"]), (200, 2540, 1450))
        step = self.req("/api/projects/" + p["id"] + "/export/step?revision=1")[1]
        self.step(step, 1450, mirror=True)

    def test_normalized_export_refuses_unproven_precision_without_writes(self):
        source = original_tee().replace(b"PARTITION P18 THICKNESS=10 HEIGHT=260",
                                        b"PARTITION P18 THICKNESS=10.012345678901234 HEIGHT=260")
        p = self.upload(source)
        part, = [row for row in p["model"]["partitions"] if row["id"] == BRANCH]
        self.assertEqual(part["thickness"], 100.12345678901234)
        at = "/api/projects/" + p["id"]
        readback = self.req(at + "/export/step?revision=1")[1]
        self.assertEqual(len(read_step(readback, self.folder)), 7)
        before = self.snapshot()
        with self.assertRaises(HTTPError) as err:
            self.req(at + "/export/dxf-model?revision=1")
        self.assertEqual(err.exception.code, 422)
        self.assertIn(b"cannot preserve the exact authored graph", err.exception.read())
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.req(at + "/export/step?revision=1")[1], readback)

    @unittest.skipIf(native.ifcopenshell is None or rhino.rh is None, "Optional IFC/Rhino dependencies unavailable")
    def test_ifc_and_rhino_readback_real_solids_and_hosted_passage_guids(self):
        p = self.upload(original_tee())
        at = "/api/projects/" + p["id"]
        ask = {"revision": 1, "instruction": MOVE}
        draft = self.req(at + "/chat/propose", ask)[1]
        saved = self.req(at + "/chat/apply", {**ask, "proposal_token": draft["proposal_token"]})[1]
        self.assertEqual(saved["revision"], 2)
        stable = []
        for rev, c in ((1, OLD), (2, NEW)):
            fetch = lambda ext: self.req(at + f"/export/{ext}?revision={rev}")[1]
            file3dm = rhino.rh.File3dm.FromByteArray(fetch("3dm"))
            self.assertIsNotNone(file3dm)
            self.assertEqual(file3dm.Settings.ModelUnitSystem, rhino.rh.UnitSystem.Millimeters)
            self.shape_exact([self.reconstruct(o.Geometry) for o in file3dm.Objects], expected(c))
            ifc = native.ifcopenshell.file.from_string(fetch("ifc").decode("ascii"))
            self.assertEqual(ifc.schema, "IFC4")
            parts = {x.Tag: x for x in ifc.by_type("IfcWall") if x.PredefinedType == "PARTITIONING"}
            self.assertEqual(set(parts), {MAIN, BRANCH})
            openings = {r.RelatedOpeningElement.Tag: r for r in ifc.by_type("IfcRelVoidsElement")}
            for opening, key in (("D57", MAIN), (DOOR, BRANCH)):
                record = openings[opening]
                self.assertEqual(record.RelatingBuildingElement.id(), parts[key].id())
                self.assertFalse(record.RelatedOpeningElement.HasFillings)
                solid = native.read_brep(parts[key], native.settings())
                self.same_shape(solid, expected(c)["partition_" + key.lower()])
            self.same_shape(native.read_brep(openings[DOOR].RelatedOpeningElement, native.settings()),
                            branch_void(c))
            stable.append({mark: (parts[mark].GlobalId, openings[door].RelatedOpeningElement.GlobalId,
                                  openings[door].GlobalId)
                           for mark, door in ((MAIN, "D57"), (BRANCH, DOOR))})
        self.assertEqual(stable[0], stable[1])
