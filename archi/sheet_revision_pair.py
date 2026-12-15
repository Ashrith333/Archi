"""Combine two saved, independently extracted A3 vector sheets without rescaling."""
from intake import InputError

SHEET_IDS = frozenset(("A101", "A301", "A302", "A401"))


def revision_pair_pdf(sheet, first, second):
    import fitz

    old_revision, old_pdf = first
    new_revision, new_pdf = second
    if (sheet not in SHEET_IDS or type(old_revision) is not int
            or type(new_revision) is not int
            or min(old_revision, new_revision) < 1 or old_revision == new_revision):
        raise InputError("Choose one supported sheet and two different saved revisions.")
    marks = [(old_revision, old_pdf), (new_revision, new_pdf)]
    bookmarks = [[1, f"From · R{old_revision} · {sheet}", 1],
                 [1, f"To · R{new_revision} · {sheet}", 2]]

    def verified_page(page, revision):
        rect = page.rect
        text = page.get_text()
        compact = " ".join(text.split())
        if (page.rotation or abs(rect.width - 420*72/25.4) > .05
                or abs(rect.height - 297*72/25.4) > .05
                or not compact.startswith(sheet+" ")
                or f"ARCHI / REV {revision} / A3 " not in compact+" "
                or page.get_images() or not page.get_drawings()):
            raise InputError("The selected revision sheet is not a verified A3 vector drawing.")
        return (rect, text, page.read_contents())

    try:
        checks = []
        with fitz.open() as output:
            for revision, raw in marks:
                with fitz.open(stream=raw, filetype="pdf") as source:
                    if len(source) != 1:
                        raise InputError("Expected exactly one saved sheet per revision.")
                    checks.append(verified_page(source[0], revision))
                    output.insert_pdf(source, links=False, annots=False, widgets=False)
            output.set_toc(bookmarks)
            output.set_metadata({"title":f"Archi {sheet} - R{old_revision} to R{new_revision}"})
            result = output.tobytes(garbage=4, deflate=True, no_new_id=True)
        with fitz.open(stream=result, filetype="pdf") as reopened:
            if (len(reopened) != 2 or reopened.embfile_count()
                    or reopened.get_toc() != bookmarks
                    or [verified_page(page, revision) for page, (revision, _) in zip(
                      reopened, marks, strict=True)] != checks):
                raise InputError("The two revision sheets did not reopen intact.")
        return result
    except InputError:
        raise
    except (RuntimeError, ValueError, IndexError, TypeError, OverflowError) as exc:
        raise InputError("The revision sheet comparison could not be exported.") from exc
