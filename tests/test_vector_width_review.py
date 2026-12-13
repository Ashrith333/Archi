"""Independent born-digital PDF conflict evidence, signed import and native readback."""
import hashlib
import io
import unittest
from urllib.error import HTTPError

import ezdxf
import fitz
from OCP.BRepCheck import BRepCheck_Analyzer
from reportlab.lib.pagesizes import A3, landscape
from reportlab.pdfgen import canvas

import test_dxf_spanning_divider as shared
import test_ifc as native
from test_dxf import read_step

REVIEW = "/api/pdf-width-review"
CREATE = "/api/projects/from-pdf-width-review"
NORMAL = "/api/projects"
LENGTH, DEPTH, THICK, WALL, SLAB = 8400, 5900, 185, 3010, 170
MAIN_ID, CENTER, HEIGHT = "D17", 2350, 2110
MEASURE = (980, 940)
BOOK = ("A142", "A517")
DELTA = 15614000  # |980 - 940| × 185 × 2110 cubic millimetres
WINDOW = {"id": "W24", "wall": "west", "width": 1260, "height": 1100, "base": 850, "center": 3900}


def original_vector(defect=None):
    """Two original labeled A3 sheets. Text, rectangles and lines are native PDF."""
    buf = io.BytesIO()
    paper = landscape(A3)
    doc = canvas.Canvas(buf, pagesize=paper, invariant=1, pageCompression=1)
    doc.setTitle("Independent synthetic rectangular workshop")
    doc.setAuthor("Original acceptance fixture")
    cm_plan = [
        "A142 | GROUND-FLOOR PLAN", "Drawing units: mm",
        "Local origin: exterior southwest corner", "FFL: 0 mm",
        "8400 OVERALL E-W", "5900 OVERALL N-S", "EXTERIOR WALLS: 185 mm thick",
        "3010 mm WALL HEIGHT", "SL01 | 170 mm thick",
        "D17 C/L 2350 mm from west end", "W24 C/L 3900 mm from south end",
        "D17 | North wall | clear width: 980 mm | clear height: 2110 mm | no threshold",
        "W24 | West wall | 1260 mm W x 1100 mm H | sill 850 mm",
    ]
    schedule = [
        "A517 | OPENING SCHEDULE", "Drawing units: cm",
        "Local origin: exterior southwest corner", "FFL: 0",
        "840 cm OVERALL E-W", "590 cm OVERALL N-S", "EXTERIOR WALLS: 18.5 cm thick",
        "3.010 m WALL HEIGHT", "SL01 | 17 cm thick",
        "D17 C/L 235 cm from west end", "W24 C/L 390 cm from south end",
        "D17 | North wall | clear width: 94 cm | clear height: 2.110 m | no threshold",
        "W24 | West wall | 126 cm W x 110 cm H | sill 0.85 m",
    ]
    if defect == "unlabeled_width_evidence":
        cm_plan[-2] = "D17 | North wall | 980 mm W x 2110 mm H | no threshold"
        schedule[-2] = "D17 | North wall | 94 cm W x 2.110 m H | no threshold"
    if defect == "no_conflict":
        schedule[-2] = schedule[-2].replace("94 cm", "98 cm")
    if defect in ("punctuation", "punctuation_agrees", "malformed_grouping"):
        cm_plan[9] = "D17 center 2.35 m,"
        cm_plan[-2] = ("D17 | North wall | clear width 98 cm, clear height 2,110 mm; no threshold"
                       if defect != "malformed_grouping" else
                       "D17 | North wall | clear width 9,80 cm, clear height 2,110 mm; no threshold")
        width = "0.98 m" if defect == "punctuation_agrees" else "94 cm"
        schedule[-2] = f"D17 | North wall | clear width {width}; clear height 2.110 m, no threshold"
    if defect == "same_page":
        cm_plan.append("D17 width: 996 mm")
    if defect == "duplicate_label":
        schedule[0] = "A142 | OPENING SCHEDULE"
    if defect == "no_label":
        schedule[0] = "DIMENSIONAL OPENING SCHEDULE"
    if defect == "two_labels_same_page":
        schedule.insert(1, "A528 | ALTERNATIVE OPENING SCHEDULE")
    if defect == "envelope_conflict":
        schedule[4] = "842 cm OVERALL E-W"
    if defect == "height_conflict":
        schedule[-2] = schedule[-2].replace("2.110 m", "2.120 m")
    if defect == "second_mark_conflict":
        schedule[-1] = schedule[-1].replace("126 cm", "127 cm")
    if defect == "invalid_width":
        schedule[-2] = schedule[-2].replace("94 cm", "5.20 m")
    if defect == "host_conflict":
        schedule[-2] = schedule[-2].replace("North wall", "South wall")
    if defect == "center_conflict":
        schedule[-4] = "D17 C/L 237 cm from west end"
    if defect == "unit_conflict":
        schedule.insert(2, "Drawing units: feet")
    if defect in ("unknown_spaced_unit", "unknown_attached_unit"):
        raw = "98 furlongs" if defect == "unknown_spaced_unit" else "98qq"
        cm_plan[-2] = cm_plan[-2].replace("980 mm", raw)
    if defect == "missing_opening_fact":
        cm_plan[9] = ""
        schedule[9] = ""

    for num, lines in enumerate((cm_plan, schedule), 1):
        doc.setLineWidth(.7)
        doc.rect(24, 24, paper[0] - 48, paper[1] - 48)
        doc.setFont("Helvetica", 12)
        for index, text in enumerate(lines):
            doc.drawString(48, paper[1] - 52 - index * 19, text)
        x, y, k = 600, 185, .05
        if num == 1:
            doc.rect(x, y, LENGTH * k, DEPTH * k)
            doc.rect(x + THICK * k, y + THICK * k, (LENGTH - 2 * THICK) * k, (DEPTH - 2 * THICK) * k)
            doc.line(x + CENTER * k, y + DEPTH * k, x + CENTER * k, y + DEPTH * k + 20)
        else:
            doc.line(x, y, x + LENGTH * k, y)
            doc.rect(x + (CENTER - 470) * k, y, 940 * k, HEIGHT * k)
        if defect == "file_changed":
            doc.drawString(52, 47, "Independent issue note, dimensions unchanged.")
        doc.showPage()
    doc.save()
    result = buf.getvalue()
    if defect == "mixed_raster":
        with fitz.open(stream=result, filetype="pdf") as source:
            with fitz.open() as hybrid:
                hybrid.insert_pdf(source, from_page=0, to_page=0)
                raster = source[1].get_pixmap()
                preview = hybrid.new_page(width=source[1].rect.width, height=source[1].rect.height)
                preview.insert_image(preview.rect, pixmap=raster)
                result = hybrid.tobytes()
    if defect == "too_many_sheet_values":
        with fitz.open(stream=result, filetype="pdf") as source:
            with fitz.open() as revised:
                revised.insert_pdf(source)
                page = revised.new_page(width=paper[0], height=paper[1])
                page.insert_text((40, 40), "A602 | EXTERIOR DOOR SCHEDULE")
                page.insert_text((40, 64), "D17 width: 966 mm")
                result = revised.tobytes()
    return result


def multipart(pdf, fields=(), *, field_name="pdf", extras=()):
    boundary = "IndependentArchiVectorWidthA142A517"
    header = lambda stem: f"--{boundary}\r\nContent-Disposition: form-data; name={stem}\r\n".encode()
    out = header(f'"{field_name}"; filename="original-rectangular-workshop.pdf"')
    out += b"Content-Type: application/pdf\r\n\r\n" + pdf + b"\r\n"
    for key, value in fields:
        out += header(f'"{key}"') + b"\r\n" + str(value).encode("utf8") + b"\r\n"
    for name, content in extras:
        out += header(f'"{name}"; filename="unexpected.dxf"')
        out += b"Content-Type: application/dxf\r\n\r\n" + content + b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return out, f"multipart/form-data; boundary={boundary}"


def north_void(w):
    return native.box(CENTER - w / 2, DEPTH - THICK, 0, CENTER + w / 2, DEPTH, HEIGHT)


def true_world(w):
    return {
        "south": native.box(0, 0, 0, LENGTH, THICK, WALL),
        "north": native.cut(native.box(0, DEPTH - THICK, 0, LENGTH, DEPTH, WALL), north_void(w)),
        "west": native.cut(native.box(0, THICK, 0, THICK, DEPTH - THICK, WALL),
                           native.box(0, 3270, 850, THICK, 4530, 1950)),
        "east": native.box(LENGTH - THICK, THICK, 0, LENGTH, DEPTH - THICK, WALL),
        "slab": native.box(0, 0, -SLAB, LENGTH, DEPTH, 0),
    }


class VectorWidthReviewQA(unittest.TestCase):
    helper = shared.SpanningDividerQA
    setUp = helper.setUp
    req = helper.req
    snapshot = helper.snapshot
    same_shape = helper.same_shape
    extract_pdf_material = helper.extract_pdf_material
    assert_occupied_material = helper.assert_occupied_material

    def post(self, path, pdf, fields=(), **options):
        data, ct = multipart(pdf, fields, **options)
        return self.req(path, data, ct)

    def rejects(self, path, pdf, fields=(), *, code=422, **opts):
        before = self.snapshot()
        with self.assertRaises(HTTPError) as err:
            self.post(path, pdf, fields, **opts)
        self.assertEqual(err.exception.code, code, err.exception.read())
        self.assertEqual(self.snapshot(), before)

    def graph(self, doc, width):
        self.assertEqual(tuple(doc[x] for x in ("length", "depth", "thickness", "height", "slab")),
                         (LENGTH, DEPTH, THICK, WALL, SLAB))
        d, w = sorted(doc["openings"], key=lambda obj: obj["id"])
        self.assertEqual(d, {"id": MAIN_ID, "wall": "north", "width": width, "height": HEIGHT,
                             "base": 0, "center": CENTER})
        self.assertEqual(w, WINDOW)

    def step(self, raw, width):
        shapes = read_step(raw, self.folder)
        self.assertEqual(len(shapes), 5)
        recovered = {}
        for layer, truth in true_world(width).items():
            part, = [s for s in shapes
                     if all(abs(a - b) < .01 for a, b in zip(native.bounds(s), native.bounds(truth)))]
            self.assertTrue(BRepCheck_Analyzer(part, True).IsValid())
            self.same_shape(part, truth)
            recovered[layer] = part
        self.assertAlmostEqual(sum(native.common_volume(s, north_void(width)) for s in shapes), 0, delta=1)
        return recovered

    def paper_and_dxf(self, pdf, dxf, width):
        lo, hi = CENTER - width / 2, CENTER + width / 2
        plan = [(0, 0, LENGTH, THICK), (0, DEPTH - THICK, lo, DEPTH),
                (hi, DEPTH - THICK, LENGTH, DEPTH), (0, THICK, THICK, 3270),
                (0, 4530, THICK, DEPTH - THICK), (LENGTH - THICK, THICK, LENGTH, DEPTH - THICK)]
        with fitz.open(stream=pdf, filetype="pdf") as doc:
            page = doc[0]
            self.assertFalse(page.get_images())
            self.assertIn("1:50", page.get_text())
            self.assertIn("D17", page.get_text())
            fills = self.extract_pdf_material(page)
            pts = [p for group in fills for contour in group for p in contour]
            left, floor = min(x for x, _ in pts), max(y for _, y in pts)
            scale = 72 / (25.4 * 50)
            self.assertAlmostEqual((max(x for x, _ in pts) - left) / scale, LENGTH, delta=.05)
            actual = [[[((x - left) / scale, (floor - y) / scale) for x, y in ring]
                       for ring in group] for group in fills]
            self.assert_occupied_material(actual, plan)
        d = ezdxf.read(io.StringIO(dxf.decode("ascii")))
        self.assertFalse(d.audit().errors)
        self.assertEqual(d.units, 4)
        fills = []
        for e in d.modelspace().query("LWPOLYLINE"):
            if e.dxf.layer == "ARCHI_WALL_NORTH":
                self.assertTrue(e.closed)
                x, y = zip(*e.get_points("xy"))
                fills.append((min(x), min(y), max(x), max(y)))
        self.assertCountEqual(fills, plan[1:3])

    def review_page(self, source, page, width):
        before = self.snapshot()
        code, preview = self.post(REVIEW, source, (("pdf_width_page", page),))
        self.assertEqual(code, 200)
        self.assertEqual((preview["kind"], preview["selected_page"]), ("pdf_width_preview", page))
        self.assertEqual(preview["opening"], MAIN_ID)
        self.assertEqual(preview["choices"], self.expected_choices())
        token = preview["review_token"]
        self.assertIsInstance(token, str)
        self.assertGreater(len(token), 32)
        self.assertFalse(preview.get("committed", False))
        self.graph(preview["model"], width)
        self.assertEqual(self.snapshot(), before)
        return token

    @staticmethod
    def expected_choices():
        return [{"page": i, "sheet": designation, "width_mm": width}
                for i, (designation, width) in enumerate(zip(BOOK, MEASURE), 1)]

    def test_one_born_digital_discrepancy_produces_exact_page_bound_geometries(self):
        source = original_vector()
        self.rejects(NORMAL, source)
        before = self.snapshot()
        code, choices = self.post(REVIEW, source)
        self.assertEqual(code, 200)
        self.assertEqual((choices["kind"], choices["opening"]), ("pdf_width_choices", MAIN_ID))
        self.assertEqual(choices["choices"], self.expected_choices())
        self.assertIs(choices["committed"], False)
        self.assertNotIn("review_token", choices)
        self.assertNotIn("model", choices)
        self.assertEqual(self.snapshot(), before)
        first = self.review_page(source, 1, 980)
        second = self.review_page(source, 2, 940)
        self.assertNotEqual(first, second)
        self.rejects(CREATE, source, (("pdf_width_page", 2), ("review_token", first)))
        self.rejects(CREATE, original_vector("file_changed"), (("pdf_width_page", 1), ("review_token", first)))
        changed = first[:-1] + ("a" if first[-1] != "a" else "b")
        self.rejects(CREATE, source, (("pdf_width_page", 1), ("review_token", changed)))
        self.rejects(CREATE, source, (("pdf_width_page", 1),))
        worlds = []
        ids = []
        for page, token, width in ((1, first, 980), (2, second, 940)):
            fields = (("pdf_width_page", page), ("review_token", token))
            status, final = self.post(CREATE, source, fields)
            self.assertEqual(status, 201)
            self.assertEqual(final["revision"], 1)
            ids.append(final["id"])
            self.graph(final["model"], width)
            at = "/api/projects/" + final["id"]
            saved = self.req(at)[1]
            self.graph(saved["model"], width)
            evidence = {"kind": "pdf", "sha256": hashlib.sha256(source).hexdigest(),
                        "pdf_width_review": {"opening": MAIN_ID, "choices": self.expected_choices(),
                                             "selected_page": page}}
            self.assertEqual(final["source"], evidence)
            self.assertEqual(saved["source"], evidence)
            immutable = self.snapshot()
            retry_status, retry = self.post(CREATE, source, fields)
            self.assertIn(retry_status, (200, 201))
            self.assertEqual((retry["id"], retry["revision"]), (final["id"], 1))
            self.assertEqual(self.snapshot(), immutable)
            pull = lambda ext: self.req(at + f"/export/{ext}?revision=1")[1]
            worlds.append(self.step(pull("step"), width))
            self.paper_and_dxf(pull("pdf"), pull("dxf"), width)
        self.assertEqual(len(set(ids)), 2)
        a, b = worlds
        for key in a.keys() - {"north"}:
            self.same_shape(a[key], b[key])
        self.assertAlmostEqual(native.common_volume(a["north"], b["north"]), native.volume(a["north"]), delta=1)
        self.assertAlmostEqual(native.volume(b["north"]) - native.volume(a["north"]), DELTA, delta=1)

    def test_non_candidate_documents_invalid_page_and_mixed_parts_never_write(self):
        good = original_vector()
        for mode in ("no_conflict", "same_page", "duplicate_label", "no_label", "two_labels_same_page",
                     "envelope_conflict", "height_conflict", "second_mark_conflict", "invalid_width", "host_conflict",
                      "center_conflict", "unit_conflict", "missing_opening_fact", "mixed_raster",
                     "too_many_sheet_values", "malformed_grouping", "unlabeled_width_evidence"):
            with self.subTest(mode=mode):
                self.rejects(REVIEW, original_vector(mode))
        for invalid in ("", "0", "-1", "01", "1.0", "٣", "9"):
            with self.subTest(page=invalid):
                self.rejects(REVIEW, good, (("pdf_width_page", invalid),))
        self.rejects(REVIEW, good, (("pdf_width_page", 1), ("pdf_width_page", 2)))
        self.rejects(REVIEW, good, (("review_token", "unexpected"),))
        self.rejects(REVIEW, good, extras=(("dxf", b"unrelated fixture"),))
        self.rejects(REVIEW, b"- not a PDF -")
        for mode in ("malformed_grouping", "unknown_spaced_unit", "unknown_attached_unit"):
            with self.subTest(number=mode):
                malformed = original_vector(mode)
                self.rejects(REVIEW, malformed)
                self.rejects(NORMAL, malformed)
        # Equivalent labels/units resolve through the previous normal route.
        status, resolved = self.post(NORMAL, original_vector("no_conflict"))
        self.assertEqual(status, 201)
        self.graph(resolved["model"], 980)

    def test_explicit_unit_comma_semicolon_and_grouping_keep_the_same_dimensions(self):
        source = original_vector("punctuation")
        before = self.snapshot()
        code, spec = self.post(REVIEW, source)
        self.assertEqual(code, 200)
        self.assertEqual([(c["page"], c["width_mm"]) for c in spec["choices"]], [(1, 980), (2, 940)])
        self.review_page(source, 1, 980)
        self.review_page(source, 2, 940)
        self.assertEqual(self.snapshot(), before)
        status, resolved = self.post(NORMAL, original_vector("punctuation_agrees"))
        self.assertEqual(status, 201)
        self.graph(resolved["model"], 980)

    @unittest.skipIf(native.ifcopenshell is None, "Optional IfcOpenShell is unavailable")
    def test_ifc_retains_the_actual_selected_host_void(self):
        source = original_vector()
        for page, width in enumerate(MEASURE, 1):
            token = self.review_page(source, page, width)
            status, item = self.post(CREATE, source, (("pdf_width_page", page), ("review_token", token)))
            self.assertEqual(status, 201)
            raw = self.req("/api/projects/" + item["id"] + "/export/ifc?revision=1")[1]
            file = native.ifcopenshell.file.from_string(raw.decode("ascii"))
            self.assertEqual(file.schema, "IFC4")
            rel = {r.RelatedOpeningElement.Name: r for r in file.by_type("IfcRelVoidsElement")}
            self.assertEqual(set(rel), {"D17", "W24"})
            door, host = rel["D17"].RelatedOpeningElement, rel["D17"].RelatingBuildingElement
            self.assertEqual(host.Name, "North wall")
            self.assertFalse(door.HasFillings)
            cutter = native.read_brep(door, native.settings())
            # IFC deliberately extends the cutter across wall thickness; the
            # intersected wall void and measured clear X/Z stay exact.
            x0, _, z0, x1, _, z1 = native.bounds(cutter)
            for actual, expected in zip((x0, z0, x1, z1),
                                        (CENTER - width / 2, 0, CENTER + width / 2, HEIGHT)):
                self.assertAlmostEqual(actual, expected, delta=.01)
            self.assertAlmostEqual(native.common_volume(cutter, north_void(width)),
                                   native.volume(north_void(width)), delta=1)
            self.same_shape(native.read_brep(host, native.settings()), true_world(width)["north"])
