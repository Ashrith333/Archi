"""Original centimetre DXF, native handoff, and signed fixed-shell interior edit."""
import io
import unittest
from urllib.error import HTTPError

import ezdxf
import fitz
from OCP.BRepCheck import BRepCheck_Analyzer

import test_courtyard_rhino as rhino
import test_dxf_partition_exchange as envelope
import test_ifc as native
import test_partition_drawings as sheets
from test_dxf import read_step

# Independent expected millimetres; no production model helpers are used.
LENGTH, DEPTH, OUTER, HEIGHT, SLAB = 8000, 6000, 200, 3000, 180
BAND = (2540, 2660)
DIVIDER_HEIGHT, DOOR_HEIGHT = 2700, 2100
OLD, NEW, HALF = 3600, 4000, 450
VOLUME = 2235600000  # 7600 × 120 × 2700 - 900 × 120 × 2100
EXCHANGE = 100800000  # 400 × 120 × 2100 on each end of the moving opening
INSTRUCTION = "Move doorway D57 400 mm east"


def original_drawing(defect=None, *, axis="x"):
    """Standalone centimetre R2010 native authored linework, not app exports."""
    doc = ezdxf.new("R2010")
    doc.units = 0 if defect == "no_units" else 5
    drawing = doc.modelspace()

    def cm(point):
        return tuple(v / 10 for v in point)

    def layer(name):
        if not doc.layers.has_entry(name):
            doc.layers.new(name)
        return {"layer": name}

    def line(name, a, b):
        # The DXF artist drew these from right to left / top to bottom.
        drawing.add_line(cm(b), cm(a), dxfattribs=layer(name))

    drawing.add_lwpolyline([cm(xy) for xy in ((0, 0), (8000, 0), (8000, 6000), (0, 6000))],
                           close=True, dxfattribs=layer("ARCHI_OUTLINE"))
    notes = [
        "ARCHI ENVELOPE V2" if defect == "legacy" else "ARCHI ENVELOPE V3",
        "FFL=0", "WALL_THICKNESS=20", "WALL_HEIGHT=300", "SLAB_THICKNESS=18",
        "OPENING D31 HOST=SOUTH HEIGHT=210 SILL=0",
        "OPENING W27 HOST=EAST HEIGHT=100 SILL=90",
        "PARTITION P17 THICKNESS=12 HEIGHT=270",
    ]
    if defect not in ("missing_opt_in", "legacy"):
        notes.append("SPANNING_PARTITION P18" if defect == "mismatched_opt_in" else "SPANNING_PARTITION P17")
    if defect == "duplicate_opt_in":
        notes.append("SPANNING_PARTITION P17")
    if defect == "mixed_profile":
        notes.append("ARCHI ENVELOPE V2")
    line("ARCHI_OPENING_D31", (2820, 0), (3780, 0))
    win = (2200, 3200) if defect == "aperture_at_contact" else (3850, 4850)
    line("ARCHI_OPENING_W27", (8000, win[0]), (8000, win[1]))

    first = 215 if defect == "free_gap" else (199 if defect == "overshoot" else 200)
    final = 7800 if axis == "x" else 5800
    if defect == "wrong_end":
        final -= 10
    cross = 2600 if axis == "x" else 4500
    here = lambda u, v: (u, v) if axis == "x" else (v, u)
    line("ARCHI_PARTITION_P17", here(first, cross), here(final, cross))
    name = "D31" if defect == "duplicate_door_mark" else "D57"
    notes.append(f"INTERIOR_DOOR {name} HOST=P17 HEIGHT=210")
    line("ARCHI_PARTITION_OPENING_" + name, here(3150, cross), here(4050, cross))
    if defect == "extra_divider":
        notes.append("PARTITION P18 THICKNESS=11 HEIGHT=250")
        line("ARCHI_PARTITION_P18", (3000, 3700), (3000, 5400))
    for ix, note in enumerate(notes):
        drawing.add_text(note, dxfattribs={**layer("ARCHI_NOTES"),
                                         "insert": (2, 4 + 8 * ix), "height": 2.6})
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode("ascii")


def door_void(center):
    return native.box(center - HALF, BAND[0], 0, center + HALF, BAND[1], DOOR_HEIGHT)


def expected_solids(center):
    gross = native.box(200, BAND[0], 0, 7800, BAND[1], DIVIDER_HEIGHT)
    return {
        "west": native.box(0, 200, 0, 200, 5800, 3000),
        "east": native.cut(native.box(7800, 200, 0, 8000, 5800, 3000),
                           native.box(7800, 3850, 900, 8000, 4850, 1900)),
        "south": native.cut(native.box(0, 0, 0, 8000, 200, 3000),
                            native.box(2820, 0, 0, 3780, 200, 2100)),
        "north": native.box(0, 5800, 0, 8000, 6000, 3000),
        "slab": native.box(0, 0, -180, 8000, 6000, 0),
        "partition_p17": native.cut(gross, door_void(center)),
    }


class SpanningDividerQA(unittest.TestCase):
    setUp = envelope.DxfPartitionExchangeQA.setUp
    req = envelope.DxfPartitionExchangeQA.req
    upload = envelope.DxfPartitionExchangeQA.upload
    snapshot = envelope.DxfPartitionExchangeQA.snapshot
    reconstruct = rhino.CourtyardRhino.reconstruct
    extract_pdf_material = sheets.PartitionDrawingQA.extract_pdf_material
    assert_occupied_material = sheets.PartitionDrawingQA.assert_occupied_material

    def rejected(self, endpoint, body, status):
        with self.assertRaises(HTTPError) as e:
            self.req(endpoint, body)
        self.assertEqual(e.exception.code, status, e.exception.read())

    def reject_upload(self, data):
        before = self.snapshot()
        with self.assertRaises(HTTPError) as e:
            self.upload(data)
        self.assertEqual(e.exception.code, 422, e.exception.read())
        self.assertEqual(self.snapshot(), before)

    def same_shape(self, first, second):
        coincident = native.common_volume(first, second)
        for p in (first, second):
            self.assertAlmostEqual(native.volume(p), coincident, delta=1)

    def reopen_step(self, raw, center):
        shapes = read_step(raw, self.folder)
        self.assertEqual(len(shapes), 6)
        expected = expected_solids(center)
        found = {}
        for label, truth in expected.items():
            one, = [solid for solid in shapes
                    if all(abs(a - b) < .01 for a, b in zip(native.bounds(solid), native.bounds(truth)))]
            self.assertTrue(BRepCheck_Analyzer(one, True).IsValid())
            self.same_shape(one, truth)
            found[label] = one
        self.assertAlmostEqual(native.volume(found["partition_p17"]), VOLUME, delta=1)
        for i, a in enumerate(shapes):
            self.assertAlmostEqual(sum(native.common_volume(a, b) for b in shapes[i + 1:]), 0, delta=1)
        self.assertAlmostEqual(sum(native.common_volume(a, door_void(center)) for a in shapes), 0, delta=1)
        return found

    def reopen_dxf(self, blob, center, *, exchange=False):
        doc = ezdxf.read(io.StringIO(blob.decode("ascii")))
        self.assertFalse(doc.audit().errors)
        self.assertEqual(doc.units, 4)
        entities = doc.modelspace()
        if exchange:
            notes = [e.dxf.text for e in entities if e.dxf.layer == "ARCHI_NOTES"]
            self.assertIn("ARCHI ENVELOPE V3", notes)
            self.assertIn("SPANNING_PARTITION P17", notes)
            marker, = [e for e in entities if e.dxf.layer == "ARCHI_PARTITION_P17"]
            self.assertEqual(marker.dxftype(), "LINE")
            self.assertEqual({tuple(marker.dxf.start), tuple(marker.dxf.end)},
                             {(200, 2600, 0), (7800, 2600, 0)})
            doorway, = [e for e in entities if e.dxf.layer == "ARCHI_PARTITION_OPENING_D57"]
            self.assertEqual(doorway.dxftype(), "LINE")
            self.assertEqual({tuple(doorway.dxf.start), tuple(doorway.dxf.end)},
                             {(center - HALF, 2600, 0), (center + HALF, 2600, 0)})
        else:
            rectangles = []
            for e in entities:
                if e.dxf.layer == "ARCHI_PARTITION_P17":
                    self.assertEqual(e.dxftype(), "LWPOLYLINE")
                    self.assertTrue(e.closed)
                    x, y = zip(*e.get_points("xy"))
                    rectangles.append((min(x), min(y), max(x), max(y)))
            self.assertCountEqual(rectangles, [(200, 2540, center - HALF, 2660),
                                               (center + HALF, 2540, 7800, 2660)])

    def reopen_pdf(self, raw, center):
        # At A301's x=3300 cut the old aperture is open below 2100, while
        # the moved opening exposes a full-height solid at that cut station.
        plan_expected = [(0, 0, 2820, 200), (3780, 0, 8000, 200),
                         (0, 5800, 8000, 6000), (0, 200, 200, 5800),
                         (7800, 200, 8000, 3850), (7800, 4850, 8000, 5800),
                         (200, 2540, center - HALF, 2660), (center + HALF, 2540, 7800, 2660)]
        section_expected = [(0, -SLAB, DEPTH, 0), (0, 2100, 200, HEIGHT),
                            (5800, 0, 6000, HEIGHT),
                            (2540, 2100 if center == OLD else 0, 2660, DIVIDER_HEIGHT)]
        scale = 72 / (25.4 * 50)
        with fitz.open(stream=raw, filetype="pdf") as pdf:
            self.assertEqual(len(pdf), 2)
            for page, extent, base, want in ((pdf[0], LENGTH, 0, plan_expected),
                                              (pdf[1], DEPTH, SLAB, section_expected)):
                self.assertFalse(page.get_images())
                self.assertIn("1:50", page.get_text())
                fills = self.extract_pdf_material(page)
                points = [p for group in fills for contour in group for p in contour]
                left, floor = min(x for x, _ in points), max(y for _, y in points) - base * scale
                self.assertAlmostEqual((max(x for x, _ in points) - left) / scale, extent, delta=.05)
                material = [[[((x - left) / scale, (floor - y) / scale) for x, y in ring]
                              for ring in group] for group in fills]
                self.assert_occupied_material(material, want)
            self.assertIn("X = 3300 mm", pdf[1].get_text())

    def test_authored_spanning_divider_and_exact_locked_shell_edit(self):
        p = self.upload(original_drawing())
        at = "/api/projects/" + p["id"]
        export = lambda kind, r: self.req(at + f"/export/{kind}?revision={r}")[1]
        self.assertEqual(p["revision"], 1)
        first = p["model"]["partitions"][0]
        self.assertEqual((first["id"], first["axis"], first["start"], first["end"],
                          first["centerline"], first["thickness"], first["height"]),
                         ("P17", "x", 200, 7800, 2600, 120, 2700))
        self.assertEqual(first["topology"], "spanning")
        self.assertEqual(first["doorway"], {"id": "D57", "center": OLD, "width": 900, "height": 2100})
        # Two physical room-area witnesses; no assertion that Archi exposes
        # room semantics, habitable area, building approval or code checks.
        self.assertEqual(7600 * (2540 - 200) / 1e6, 17.784)
        self.assertEqual(7600 * (5800 - 2660) / 1e6, 23.864)
        step_before, pdf_before = export("step", 1), export("pdf", 1)
        old = self.reopen_step(step_before, OLD)
        self.reopen_pdf(pdf_before, OLD)
        self.reopen_dxf(export("dxf", 1), OLD)
        self.assertTrue(p["policy"]["exterior_locked"])
        current_rev = p["revision"]
        raw = {"revision": current_rev, "instruction": INSTRUCTION}
        freeze = self.snapshot()
        self.rejected(at + "/chat/propose", {**raw, "instruction": "Move doorway D31 100 mm east"}, 422)
        self.rejected(at + "/chat/propose", {**raw, "instruction": "Move doorway D57 4 m west"}, 422)
        draft = self.req(at + "/chat/propose", raw)[1]
        self.assertEqual(draft["operation"]["type"], "partition_doorway_move")
        self.assertEqual(draft["operation"]["to_mm"], NEW)
        self.assertEqual(draft["preview"]["layer_id"], "partition_p17")
        signed = {**raw, "proposal_token": draft["proposal_token"]}
        self.rejected(at + "/chat/apply", {**signed, "instruction": INSTRUCTION.replace("400", "401")}, 422)
        self.rejected(at + "/chat/apply", {**signed, "revision": current_rev + 1}, 409)
        self.assertEqual(self.snapshot(), freeze)
        status, edited = self.req(at + "/chat/apply", signed)
        self.assertEqual(status, 201)
        self.assertEqual((edited["id"], edited["revision"]), (p["id"], current_rev + 1))
        self.assertEqual(edited["policy"], p["policy"])
        self.assertEqual(edited["model"]["openings"], p["model"]["openings"])
        after = edited["model"]["partitions"][0]
        self.assertEqual(after, {**first, "doorway": {**first["doorway"], "center": NEW}})
        self.rejected(at + "/chat/apply", signed, 409)
        revision = edited["revision"]
        new = self.reopen_step(export("step", revision), NEW)
        self.reopen_pdf(export("pdf", revision), NEW)
        self.reopen_dxf(export("dxf", revision), NEW)
        shared = native.common_volume(old["partition_p17"], new["partition_p17"])
        for host in (old["partition_p17"], new["partition_p17"]):
            self.assertAlmostEqual(native.volume(host) - shared, EXCHANGE, delta=1)
        for layer in set(old) - {"partition_p17"}:
            self.same_shape(old[layer], new[layer])
        self.assertEqual(export("step", 1), step_before)
        self.assertEqual(export("pdf", 1), pdf_before)
        compare = self.req(at + f"/compare?from_revision=1&to_revision={revision}")[1]
        for k in ("added_mm3", "removed_mm3"):
            self.assertAlmostEqual(compare["totals"][k], EXCHANGE, delta=1)
        self.assertEqual([x["layer"] for x in compare["layers"] if x["added_mm3"] or x["removed_mm3"]],
                         ["partition_p17"])
        native_exchange = export("dxf-model", revision)
        self.reopen_dxf(native_exchange, NEW, exchange=True)
        roundtrip = self.upload(native_exchange)
        self.assertNotEqual(roundtrip["id"], p["id"])
        self.assertEqual(roundtrip["model"], edited["model"])
        self.reopen_step(self.req("/api/projects/" + roundtrip["id"] + "/export/step?revision=1")[1], NEW)

    def test_fail_closed_unproven_contacts_and_profile_limits(self):
        # A green rejection suite must also accept the same fixture untouched.
        good = self.upload(original_drawing())
        for defect in ("no_units", "missing_opt_in", "mismatched_opt_in", "duplicate_opt_in",
                       "mixed_profile", "free_gap", "wrong_end", "overshoot", "legacy",
                       "aperture_at_contact", "extra_divider", "duplicate_door_mark"):
            with self.subTest(defect=defect):
                self.reject_upload(original_drawing(defect))
        self.assertEqual(self.req("/api/projects/" + good["id"])[1]["revision"], 1)

    def test_north_south_centerline_attaches_only_at_the_two_actual_inner_faces(self):
        p = self.upload(original_drawing(axis="y"))
        at = "/api/projects/" + p["id"]
        part, = p["model"]["partitions"]
        self.assertEqual((part["topology"], part["axis"], part["start"], part["end"],
                          part["centerline"], part["doorway"]["center"]),
                         ("spanning", "y", 200, 5800, 4500, OLD))
        solids = read_step(self.req(at + "/export/step?revision=1")[1], self.folder)
        self.assertEqual(len(solids), 6)
        div, = [s for s in solids if abs(native.bounds(s)[0] - 4440) < .01]
        expected = native.cut(native.box(4440, 200, 0, 4560, 5800, 2700),
                              native.box(4440, 3150, 0, 4560, 4050, 2100))
        self.same_shape(div, expected)
        for name, outline in expected_solids(OLD).items():
            if name != "partition_p17":
                self.assertAlmostEqual(native.common_volume(div, outline), 0, delta=1)

    @unittest.skipIf(native.ifcopenshell is None or rhino.rh is None, "Optional IFC/Rhino native dependencies unavailable")
    def test_ifc_and_rhino_native_handoff_preserves_shapes_and_host_ids(self):
        p = self.upload(original_drawing())
        at = "/api/projects/" + p["id"]
        raw = {"revision": 1, "instruction": INSTRUCTION}
        draft = self.req(at + "/chat/propose", raw)[1]
        edited = self.req(at + "/chat/apply", {**raw, "proposal_token": draft["proposal_token"]})[1]
        ids = []
        for rev, dx in ((1, OLD), (edited["revision"], NEW)):
            exp = expected_solids(dx)
            pull = lambda f: self.req(at + f"/export/{f}?revision={rev}")[1]
            cad = rhino.rh.File3dm.FromByteArray(pull("3dm"))
            self.assertIsNotNone(cad)
            self.assertEqual(cad.Settings.ModelUnitSystem, rhino.rh.UnitSystem.Millimeters)
            shapes = [self.reconstruct(o.Geometry) for o in cad.Objects]
            self.assertEqual(len(shapes), 6)
            for truth in exp.values():
                one, = [a for a in shapes
                        if all(abs(x-y) < .01 for x,y in zip(native.bounds(a), native.bounds(truth)))]
                self.same_shape(one, truth)

            model = native.ifcopenshell.file.from_string(pull("ifc").decode("ascii"))
            self.assertEqual(model.schema, "IFC4")
            partitions = [w for w in model.by_type("IfcWall") if w.PredefinedType == "PARTITIONING"]
            partition, = partitions
            self.assertEqual(partition.Tag, "P17")
            cut, = [obj for obj in model.by_type("IfcRelVoidsElement")
                    if obj.RelatingBuildingElement.id() == partition.id()]
            hole = cut.RelatedOpeningElement
            self.assertEqual(hole.Tag, "D57")
            self.assertFalse(hole.HasFillings)
            self.same_shape(native.read_brep(hole, native.settings()), door_void(dx))
            self.same_shape(native.read_brep(partition, native.settings()), exp["partition_p17"])
            ids.append((partition.GlobalId, hole.GlobalId, cut.GlobalId))
        self.assertEqual(ids[0], ids[1])
