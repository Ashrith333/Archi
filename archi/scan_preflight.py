"""In-memory preflight for a narrow scan-only PDF profile. No scale or model.

Use in an isolated, single-task worker with external memory/CPU/time limits.
MuPDF parsing precedes structural checks; its warnings are process-global.
The returned PNG already honors /Rotate. scan_ruler.Sheet takes source,
width, height, rotation; click coordinates use display_width/display_height.
"""
from dataclasses import dataclass, field
from decimal import Decimal, Context, localcontext
from hashlib import sha256
import re
import zlib

import fitz

MAX_BYTES = 8 * 1024**2
MAX_PIXELS = 8_000_000
MAX_PREVIEW = 4_000_000
MAX_SIDE = 8192
MAX_PAGE_PT = 14400


class ScanError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Preview:
    png: bytes = field(repr=False)
    source: str
    pdf_sha256: str
    png_sha256: str
    image_width: int
    image_height: int
    width: int
    height: int
    rotation: int
    display_width: int
    display_height: int


def _need(ok, reason="Unsupported or damaged raster PDF."):
    if not ok:
        raise ScanError(reason)


def _number(doc, ref, name):
    kind, text = doc.xref_get_key(ref, name)
    _need(kind == "int" and re.fullmatch(r"-?[0-9]{1,9}", text))
    return int(text)


def _only(doc, ref, keys):
    _need(not set(doc.xref_get_keys(ref)).difference(keys.split()),
          "This scan contains unsupported PDF features or overlays.")


def _raw(doc, ref):
    length = _number(doc, ref, "Length")
    _need(doc.xref_is_stream(ref) and 0 < length <= MAX_BYTES)
    data = doc.xref_stream_raw(ref)
    _need(data and len(data) == length)
    return data


def _bounded(doc, ref, limit):
    data = _raw(doc, ref)
    codec = doc.xref_get_key(ref, "Filter")[1]
    if codec == "/FlateDecode":
        dec = zlib.decompressobj()
        data = dec.decompress(data, limit + 1)
        _need(dec.eof and not dec.unconsumed_tail and not dec.unused_data,
              "Compressed stream exceeds its declared profile or is incomplete.")
    else:
        _need(codec == "null", "Only raw or Flate streams are allowed here.")
    _need(0 < len(data) <= limit)
    return data


def _jpeg(data, width, height, channels):
    # Restrict DCT to a single 8-bit frame and at most twelve scans.
    _need(data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9"))
    at, frame, scans = 2, None, 0
    for _ in range(128):
        _need(at + 4 <= len(data) and data[at] == 255)
        marker = data[at+1]
        length = int.from_bytes(data[at+2:at+4], "big")
        end = at + 2 + length
        _need(length >= 2 and end <= len(data)-2)
        if marker in (0xc0,0xc2):
            _need(not frame and length == 8+3*channels and data[at+4] == 8)
            _need((int.from_bytes(data[at+5:at+7], "big"),
                   int.from_bytes(data[at+7:at+9], "big"), data[at+9]) == (height,width,channels),
                  "JPEG dimensions disagree with the PDF.")
            frame = marker
        elif marker == 0xda:
            scans += 1
            _need(frame and length>=8 and 1<=data[at+4]<=channels and length==6+2*data[at+4])
            _need(scans<=(12 if frame==0xc2 else 1))
            m=re.compile(rb"\xff[^\x00\xd0-\xd7]").search(data,end)
            _need(m and m.start()>end)
            if m.start()==len(data)-2:
                return
            at=m.start()
            continue
        else:
            _need(marker in (0xdb,0xc4,0xdd,0xfe) or 0xe0<=marker<=0xef,
                  "Use a supported single-frame JPEG.")
        at = end
    raise ScanError("Unsupported JPEG header.")


def _channels(doc, ref):
    kind, name = doc.xref_get_key(ref, "ColorSpace")
    if kind == "name" and name in ("/DeviceGray","/DeviceRGB"):
        return 1 if name == "/DeviceGray" else 3
    if kind == "xref":
        name = doc.xref_object(int(name.split()[0]),compressed=True)
    m = re.fullmatch(r"\[\s*/ICCBased\s+(\d{1,3}) 0 R\s*\]",name)
    _need(m, "Use an opaque grayscale or RGB scan.")
    icc = int(m[1])
    _only(doc,icc,"N Alternate Filter Length")
    n = _number(doc,icc,"N")
    _need(n in (1,3))
    profile = _bounded(doc,icc,256*1024)
    _need(len(profile)>=128 and int.from_bytes(profile[:4],"big")==len(profile)
          and profile[36:40]==b"acsp" and profile[16:20]==(b"RGB " if n==3 else b"GRAY"))
    return n


def _pixel_grid(w,h):
    _need(1<=w<=MAX_SIDE and 1<=h<=MAX_SIDE and w*h<=MAX_PIXELS,"Scan exceeds image budget.")
    factor=2 if w*h>MAX_PREVIEW else 1
    _need(w%factor==h%factor==0,"For large scans, use even pixel dimensions to preserve scale.")
    _need(0<(w//factor)*(h//factor)<=MAX_PREVIEW)
    return w//factor,h//factor


def _geometry(doc):
    _need(doc.is_pdf and not doc.needs_pass and doc.xref_get_key(-1,"Encrypt")[0]=="null",
          "Use an unlocked, unencrypted PDF.")
    _need(not doc.is_repaired and 1 < doc.xref_length() <= 128 and doc.version_count == 1,
          "Use a simple intact PDF without incremental revisions.")
    _need(doc.page_count==1, "Choose exactly one scanned page.")
    _only(doc,doc.pdf_catalog(),"Type Pages Metadata Lang Version")
    page=doc[0]
    p=page.xref
    _only(doc,p,"Type Parent MediaBox Resources Rotate Contents")
    parent=int(doc.xref_get_key(p,"Parent")[1].split()[0])
    _only(doc,parent,"Type Count Kids")
    _need(_number(doc,parent,"Count")==1 and
          doc.xref_get_key(parent,"Kids")[1]==f"[{p} 0 R]" and
          doc.xref_get_key(doc.pdf_catalog(),"Pages")[1]==f"{parent} 0 R")
    turn=0 if doc.xref_get_key(p,"Rotate")[0]=="null" else _number(doc,p,"Rotate")
    _need(turn%90==0 and page.rotation==turn%360,"Use a quarter-turn page rotation.")
    media=doc.xref_get_key(p,"MediaBox")[1]
    box=re.fullmatch(r"\[0 0 ([0-9.]{1,18}) ([0-9.]{1,18})\]",media)
    _need(box,"Use a page with a zero origin and no cropping.")
    pw,ph=map(Decimal,box.groups())
    _need(1<=pw<=MAX_PAGE_PT and 1<=ph<=MAX_PAGE_PT,"Unsupported physical page size.")
    # Accept only a single named image draw, not a generic display list.
    resource=doc.xref_get_key(p,"Resources")
    if resource[0]=="xref":
        _only(doc,int(resource[1].split()[0]),"XObject ProcSet")
    else:
        _need(resource[0]=="dict" and re.fullmatch(r"<</XObject\s*<<[^<>]*>>>>",resource[1]))
    images=doc.xref_get_key(p,"Resources/XObject")[1]
    match=re.fullmatch(r"<</([A-Za-z0-9_.-]{1,64}) (\d{1,3}) 0 R>>",images)
    _need(match,"Use one image only; no additional images or forms.")
    name,ref=match[1],int(match[2])
    _need([r for r in range(1,doc.xref_length()) if doc.xref_get_key(r,"Subtype")[1]=="/Image"]==[ref])
    _only(doc,ref,"Type Subtype Width Height BitsPerComponent ColorSpace Length Filter DecodeParms Interpolate")
    _need(doc.xref_get_key(ref,"DecodeParms")[1] in ("null","<<>>"))
    _need(_number(doc,ref,"BitsPerComponent")==8)
    w,h=_number(doc,ref,"Width"),_number(doc,ref,"Height")
    _pixel_grid(w,h)
    _need(pw*h==ph*w,"Page and scan aspect ratios must match exactly.")
    contents=page.get_contents()
    _need(len(contents)==1,"Use a single image draw with no extra content streams.")
    _only(doc,contents[0],"Filter Length")
    ops=_bounded(doc,contents[0],4096).decode("ascii").split()
    _need(len(ops)==11 and ops[0]=="q" and ops[7:]==["cm","/"+name,"Do","Q"],
          "Use an image-only scan without text, OCR, overlays or vector marks.")
    _need(all(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",v) and len(v)<=20 for v in ops[1:7]))
    _need(list(map(Decimal,ops[1:7]))==[pw,0,0,ph,0,0],
          "The image must cover the entire page without cropping or stretching.")
    channels=_channels(doc,ref)
    if doc.xref_get_key(ref,"Filter")[1]=="/DCTDecode":
        _jpeg(_raw(doc,ref),w,h,channels)
    else:
        expected=w*h*channels
        _need(len(_bounded(doc,ref,expected))==expected,"Image sample length mismatch.")
    return page,w,h,turn%360


def _render(page,dx,dy):
    area=page.rect
    transform=fitz.Matrix(dx/area.width,dy/area.height)
    _need((area*transform).irect==fitz.IRect(0,0,dx,dy),"Preview pixel grid would be ambiguous.")
    pix=page.get_pixmap(matrix=transform,colorspace=fitz.csRGB,alpha=False,annots=False)
    _need((pix.width,pix.height,pix.n)==(dx,dy,3))
    return pix.tobytes("png")


def preview_pdf(data:bytes)->Preview:
    """Return a transient PNG, not an inferred physical scale, plan or download."""
    _need(type(data) is bytes and 0<len(data)<=MAX_BYTES,"Supply one PDF up to 8 MiB.")
    _need(data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF"))
    # Single, conventional cross-reference table. No packed object streams.
    end=re.search(rb"startxref\s+([0-9]{1,8})\s+%%EOF\s*\Z",data[-256:])
    _need(end and data.startswith(b"xref",int(end[1])),"Use a conventional single-revision PDF.")
    try:
        fitz.TOOLS.mupdf_warnings(reset=True)
        with fitz.open(stream=data,filetype="pdf") as doc:
            with localcontext(Context(prec=48)):
                page,iw,ih,turn=_geometry(doc)
            w,h=_pixel_grid(iw,ih)
            dx,dy=(h,w) if turn in (90,270) else (w,h)
            _need(0<dx*dy<=MAX_PREVIEW)
            _need(not fitz.TOOLS.mupdf_warnings(reset=True))
            png=_render(page,dx,dy)
            _need(not fitz.TOOLS.mupdf_warnings(reset=True))
        pdf_hash,png_hash=sha256(data).hexdigest(),sha256(png).hexdigest()
        identity=("full-page-scan-v1",pdf_hash,png_hash,iw,ih,w,h,turn,dx,dy)
        return Preview(png,sha256(repr(identity).encode("ascii")).hexdigest(),pdf_hash,png_hash,
                       iw,ih,w,h,turn,dx,dy)
    except ScanError:
        raise
    except Exception:
        raise ScanError("Cannot verify this scan as a single intact image.") from None
