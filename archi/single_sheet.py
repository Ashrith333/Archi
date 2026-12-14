"""One vector sheet copied directly from a server-generated, revision-pinned set."""
from intake import InputError


def extract_sheet(pdf, sheet_id, items, revision):
    import fitz

    ids = [sid for sid, _ in items]
    if ids.count(sheet_id) != 1 or type(revision) is not int or revision < 1:
        raise InputError("Select one saved drawing sheet.")
    index = ids.index(sheet_id)

    def verify(page):
        rect = page.rect
        if (page.rotation or abs(rect.width - 420*72/25.4) > .05
                or abs(rect.height - 297*72/25.4) > .05):
            raise InputError("Expected a landscape A3 sheet.")
        text = " ".join(page.get_text().split())
        if (not text.startswith(sheet_id+" ") or f"ARCHI / REV {revision} / A3 " not in text+" "
                or page.get_images() or not page.get_drawings()):
            raise InputError("Cannot verify the selected vector sheet and revision.")
        return text

    try:
        with fitz.open(stream=pdf, filetype="pdf") as source, fitz.open() as output:
            if len(source) != len(ids):
                raise InputError("The drawing set does not match the sheet list.")
            text = verify(source[index])
            # Do not scale, rasterize, or retain unselected pages as hidden objects.
            output.insert_pdf(source, from_page=index, to_page=index,
                              links=False, annots=False, widgets=False)
            data = output.tobytes(garbage=4, deflate=True, no_new_id=True)
        with fitz.open(stream=data, filetype="pdf") as result:
            if len(result) != 1 or result.embfile_count() or verify(result[0]) != text:
                raise InputError("The individual sheet did not reopen intact.")
        return data
    except InputError:
        raise
    except (RuntimeError, ValueError, IndexError, OverflowError) as exc:
        raise InputError("The individual drawing sheet could not be exported.") from exc
