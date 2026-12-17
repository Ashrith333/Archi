"""Read-only evidence for a bounded, explicitly marked multi-level vector sheet."""
from fractions import Fraction
from hashlib import sha256
import re

import fitz

PROFILE = "reviewed-vector-stack-v1"
MAX_PDF_BYTES = 256 * 1024
MAX_MANIFEST_BYTES = 32 * 1024
MAX_PAGE_PT = 2400
_EPS = 1e-4  # point-space extraction noise only; not a survey tolerance
_DECIMAL = re.compile(r"-?[0-9]{1,8}(?:\.[0-9]{1,6})?", re.ASCII)
_DIGEST = re.compile(r"[a-f0-9]{64}", re.ASCII)
_LEVELS = tuple(f"L{i}" for i in range(1, 6))
_TEMPLATES = ("A", "B", "C")


class ReviewDiscrepancy(ValueError):
    """The local sheet or the reviewed manifest did not prove the requested profile."""


def _need(condition, why):
    if not condition:
        raise ReviewDiscrepancy(why)


def _fields(record, *keys):
    _need(type(record) is dict and record.keys() == set(keys),
          "Missing or unexpected evidence fields.")


def _decimal(value):
    _need(type(value) is str and _DECIMAL.fullmatch(value),
          "Use an explicit bounded decimal string for each coordinate or dimension.")
    return Fraction(value)


def _series(values, count):
    _need(type(values) is list and len(values) == count, "Incorrect coordinate count.")
    return tuple(map(_decimal, values))


def _box(values):
    a, b, c, d = _series(values, 4)
    _need(a < c and b < d, "Degenerate rectangle.")
    return a, b, c, d


def _contains(big, small, *, strict=False):
    a, b, c, d = big
    A, B, C, D = small
    return (a < A < C < c and b < B < D < d if strict
            else a <= A < C <= c and b <= B < D <= d)


def _near(a, b):
    return len(a) == len(b) and all(abs(x - y) <= _EPS for x, y in zip(a, b))


def _manifest(sheet):
    _fields(sheet, "profile", "pdf_sha256", "page", "page_box_pt", "grid_mm",
            "templates", "levels", "void")
    _need(sheet["profile"] == PROFILE and type(sheet["page"]) is int and sheet["page"] == 1,
          "This review accepts one explicitly marked sheet, page 1 only.")
    _need(type(sheet["pdf_sha256"]) is str and _DIGEST.fullmatch(sheet["pdf_sha256"]),
          "The exact source PDF digest is required.")
    page = _box(sheet["page_box_pt"])
    _need(page[:2] == (0, 0) and max(page) <= MAX_PAGE_PT,
          "The supported PDF page has a zero origin and bounded dimensions.")
    _fields(sheet["grid_mm"], "x", "y")
    world = {axis: _series(sheet["grid_mm"][axis], 3) for axis in "xy"}
    _need(all(values[0] == 0 < values[1] < values[2] <= 100_000
              for values in world.values()),
          "Shared grid axes must start at local zero and have two positive spans.")

    _fields(sheet["templates"], *_TEMPLATES)
    templates = {}
    for ident in _TEMPLATES:
        template = sheet["templates"][ident]
        _fields(template, "crop_pt", "grid_pt", "dimensions_mm")
        crop = _box(template["crop_pt"])
        _need(_contains(page, crop), "A template crop is outside the page.")
        for old in templates.values():
            a, b, c, d = old["crop"]
            _need(crop[2] <= a or c <= crop[0] or crop[3] <= b or d <= crop[1],
                  "Template crops overlap.")
        _fields(template["grid_pt"], "x", "y")
        _fields(template["dimensions_mm"], "x", "y")
        grid = {}
        ratios = []
        for i, axis in enumerate("xy"):
            points = _series(template["grid_pt"][axis], 3)
            printed = _series(template["dimensions_mm"][axis], 2)
            _need(crop[i] <= points[0] < points[1] < points[2] <= crop[i+2],
                  "A grid station is outside its crop or reversed.")
            for j in range(2):
                delta = world[axis][j+1] - world[axis][j]
                _need(delta == printed[j], "A printed span conflicts with the shared grid.")
                ratios.append(delta / (points[j+1] - points[j]))
            grid[axis] = points
        _need(len(set(ratios)) == 1,
              "Calibration disagreement: both axes and both spans must agree exactly.")
        _need(1 <= ratios[0] <= 500, "The plotted calibration is outside the supported scale range.")
        footprint = (grid["x"][0], grid["y"][0], grid["x"][-1], grid["y"][-1])
        _need(_contains(crop, footprint, strict=True),
              "Every slab footprint must be strictly inside its panel crop.")
        templates[ident] = {"crop": crop, "footprint": footprint, "grid": grid, "scale": ratios[0],
                           "written": template["dimensions_mm"], "levels": []}

    _need(type(sheet["levels"]) is list and len(sheet["levels"]) == len(_LEVELS),
          "Five explicit reviewed level elevations and slab thicknesses are required.")
    normalized = []
    previous = None
    for ident, item in zip(_LEVELS, sheet["levels"]):
        _fields(item, "id", "template", "elevation_mm", "slab_thickness_mm")
        source = item["template"]
        _need(item["id"] == ident and type(source) is str and source in templates,
              "A level ID or panel binding is invalid.")
        z, t = _decimal(item["elevation_mm"]), _decimal(item["slab_thickness_mm"])
        _need(0 < t <= 1000 and (z == 0 if previous is None else z-t > previous)
              and z <= 100_000,
              "Review zero ground elevation and nonoverlapping slab intervals.")
        previous = z
        templates[source]["levels"].append(ident)
        normalized.append({"id": ident, "template": source, "elevation_mm": str(z),
                           "slab_thickness_mm": str(t)})
    _need(all(t["levels"] for t in templates.values()), "A template has no level binding.")

    void = sheet["void"]
    _fields(void, "level", "box_pt")
    _need(void["level"] in _LEVELS, "One explicit void level ID is required.")
    panel = templates[normalized[_LEVELS.index(void["level"])]["template"]]
    _need(panel["levels"] == [void["level"]],
          "The void must be on a panel bound to just its stated level.")
    void_pt = _box(void["box_pt"])
    _need(_contains(panel["crop"], void_pt, strict=True), "The void is outside its panel.")
    local = tuple((v-panel["grid"]["xy"[i % 2]][0])*panel["scale"]
                  for i, v in enumerate(void_pt))
    _need(_contains((0, 0, world["x"][-1], world["y"][-1]), local, strict=True),
          "The void must be strictly inside the shared footprint.")
    return page, world, templates, normalized, void_pt, local


def _marks(doc, page, reviewed_box):
    _need(not doc.is_repaired and not doc.is_encrypted and not doc.needs_pass and
          not doc.get_ocgs() and doc.embfile_count() == 0,
          "The PDF must be intact, unlocked and free of optional layers or attachments.")
    _need(page.rotation == 0 and page.mediabox == page.cropbox and
          _near(tuple(page.rect), reviewed_box),
          "Actual page bounds differ, or the page is cropped or rotated.")
    _need(not page.get_images() and not page.get_xobjects() and not page.get_links() and
          not any(page.annots() or ()) and not any(page.widgets() or ()),
          "Images, forms, links and annotations are outside this vector profile.")
    _need(doc.xref_length() <= 64 and len(page.get_contents()) == 1,
          "Use one bounded PDF content stream.")
    for xref, ext, kind, face, _name, encoding, *rest in page.get_fonts(full=True):
        encoding_key = doc.xref_get_key(xref, "Encoding")
        _need(ext == "n/a" and kind == "Type1" and face in ("Helvetica", "Courier") and
              encoding in ("WinAnsiEncoding", "StandardEncoding", "") and
              encoding_key in (("null", "null"), ("name", "/WinAnsiEncoding"),
                               ("name", "/StandardEncoding")) and
              doc.xref_get_key(xref, "ToUnicode")[0] == "null" and
              doc.xref_get_key(xref, "Widths")[0] == "null" and
              doc.xref_get_key(xref, "FontDescriptor")[0] == "null",
              "Use a standard unembedded Helvetica or Courier font for evidence captions.")
    h = page.rect.height
    def rect(b):
        x, y, X, Y = b
        return x, h - Y, X, h - y
    def point(q):
        return q.x, h - q.y

    events = page.get_bboxlog(layers=True)
    _need(len(events) <= 64 and all(k in ("stroke-path", "fill-text") and not layer
                                   for k, _, layer in events),
          "Only visible outline strokes and solid text marks are accepted.")
    seen = set()
    def event(row, kind):
        key = row.get("seqno")
        _need(type(key) is int and 0 <= key < len(events) and key not in seen and
              events[key][0] == kind,
              "A drawing event is duplicate, unaccounted or invisible.")
        seen.add(key)

    rects, lines, labels = [], [], []
    paths = page.get_drawings(extended=True)
    _need(len(paths) <= 64, "Too many path records.")
    for path in paths:
        _need(path.get("type") == "s" and path.get("level") == 0 and not path.get("layer") and
              path.get("color") == (0.0, 0.0, 0.0) and path.get("stroke_opacity") == 1 and
              0 < path.get("width", 0) <= 2 and path.get("dashes") == "[] 0" and
              len(path["items"]) == 1, "Only simple visible black outline strokes are supported.")
        event(path, "stroke-path")
        item = path["items"][0]
        if item[0] == "re":
            rects.append(rect(item[1]))
        elif item[0] == "l":
            lines.append(tuple(sorted((point(item[1]), point(item[2])))))
        else:
            raise ReviewDiscrepancy("An unsupported vector mark is present.")
    spans = page.get_texttrace()
    _need(0 < len(spans) <= 16, "Use bounded, separate evidence captions.")
    for row in spans:
        chars = row["chars"]
        _need(row.get("type") == 0 and row.get("opacity") == 1 and
              row.get("color") == (0.0, 0.0, 0.0) and not row.get("layer") and
              row.get("wmode") == 0 and row.get("dir") == (1.0, 0.0) and
              4 <= row.get("size", 0) <= 36 and 1 <= len(chars) <= 80 and
              all(32 <= c[0] <= 126 for c in chars),
              "Use readable, horizontal opaque ASCII text evidence captions.")
        event(row, "fill-text")
        bounds = rect(row["bbox"])
        _need(_contains(reviewed_box, bounds, strict=True),
              "An evidence caption is clipped or outside the page.")
        x, y, X, Y = bounds
        _need(not any(min(X, B[2])-max(x, B[0]) > _EPS and
                      min(Y, B[3])-max(y, B[1]) > _EPS for _, B in labels),
              "Evidence text overlaps another caption and is not independently readable.")
        labels.append(("".join(chr(c[0]) for c in chars).strip(), bounds))
    _need(len(seen) == len(events), "Unexpected unreconciled drawing event.")
    return rects, lines, labels


def _consume(items, want, match, why):
    hits = [i for i, candidate in enumerate(items) if match(candidate, want)]
    _need(len(hits) == 1, why)
    items.pop(hits[0])


def review_vector_stack(pdf, manifest):
    """Report source-backed planar evidence and separate reviewed heights; never save."""
    page_box, grid, templates, levels, void_pt, void_mm = _manifest(manifest)
    _need(type(pdf) is bytes and 0 < len(pdf) <= MAX_PDF_BYTES and pdf.startswith(b"%PDF-"),
          "Supply a bounded, original vector PDF.")
    source_digest = sha256(pdf).hexdigest()
    _need(source_digest == manifest["pdf_sha256"], "The reviewed PDF digest does not match.")
    try:
        with fitz.open(stream=pdf, filetype="pdf") as doc:
            _need(not doc.needs_pass and len(doc) == 1, "Use one unencrypted PDF page.")
            rects, lines, labels = _marks(doc, doc[0], page_box)

        def label(want, bounds):
            _consume(labels, want,
                     lambda item, desired: item[0] == desired and
                     _contains(bounds, item[1], strict=True),
                     "A required caption or printed dimension is missing, duplicated or in the wrong panel.")
        for ident, t in templates.items():
            crop = t["crop"]
            x, y, X, Y = crop
            _consume(rects, crop, _near, "A marked panel outline is missing or duplicated.")
            _consume(rects, t["footprint"], _near, "The closed slab footprint is missing, moved or duplicated.")
            label("SLAB FOOTPRINT", t["footprint"])
            label(f"PLAN {ident} LEVELS " + ",".join(t["levels"]), crop)
            for axis in "xy":
                label(f"{axis.upper()} MM " + " ".join(t["written"][axis]), crop)
                for v in t["grid"][axis]:
                    want = ((v, y), (v, Y)) if axis == "x" else ((x, v), (X, v))
                    _consume(lines, want, lambda got, needed: _near(got[0], needed[0]) and
                             _near(got[1], needed[1]), "A grid stroke is absent, moved or duplicated.")
        _consume(rects, void_pt, _near, "The closed void outline is missing or duplicated.")
        void_level = manifest["void"]["level"]
        label(f"VOID {void_level}", void_pt)
        _need(not rects and not lines and not labels, "Unexpected drawn or printed evidence remains.")
    except ReviewDiscrepancy:
        raise
    except (RuntimeError, ValueError, KeyError, IndexError, TypeError, OverflowError):
        raise ReviewDiscrepancy("The marked vector PDF could not be read reliably.") from None

    return {"kind": "multi_level_vector_review", "profile": PROFILE, "status": "evidence_only",
            "pdf_sha256": source_digest, "page": 1, "can_generate_geometry": False,
            "grid_mm": {axis: list(map(str, values)) for axis, values in grid.items()},
            "levels": levels, "footprint_mm": ["0", "0", str(grid["x"][-1]), str(grid["y"][-1])],
            "void": {"level": void_level, "box_mm": list(map(str, void_mm))},
            "authority": {"plan": "matched_visible_vector_marks_printed_mm_and_closed_slab_footprints",
                          "vertical": "explicit_reviewed_input_not_source_extracted"},
            "panels": {ident: {"levels": t["levels"], "mm_per_pdf_point": str(t["scale"])}
                       for ident, t in templates.items()}}
