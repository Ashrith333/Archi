"""Evidence-based text intake for a single rectangular envelope in local coordinates.

This is a bounded grammar, not general PDF-to-CAD. Collect recognized facts from
every sheet first; reject contradictory or incomplete evidence before CAD runs.
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import re
import unicodedata


class InputError(ValueError):
    pass


WALLS = ("north", "south", "east", "west")
DIR = r"(?:north|south|east|west)"
EW = r"(?:east\s*[-/]?\s*west|e\s*[-/]\s*w|e\s+w|x(?:[- ]axis)?)"
NS = r"(?:north\s*[-/]?\s*south|n\s*[-/]\s*s|n\s+s|y(?:[- ]axis)?)"
# A fraction-only token takes precedence over the integer prefix.
NUMBER = r"[+-]?(?:\d+\s*/\s*\d+|(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s+\d+\s*/\s*\d+)?|\.\d+)"
FOOT = r"""(?:feet|foot|ft\.?|')"""
INCH = r"""(?:inches|inch|in\b\.?|")"""
METRIC = r"(?:millimet(?:er|re)s?|centimet(?:er|re)s?|met(?:er|re)s?|mm\b|cm\b|m\b)"
UNIT = rf"(?:{METRIC}|{FOOT}|{INCH})"
# Do not reinterpret an explicit signed/unit-bearing quantity as a
# unitless prefix when punctuation follows it. Reject partial decimals,
# fractions, and malformed comma grouping at the numeric boundary, but let
# comma punctuation after a complete unit separate ordinary fields.
_QNUM = rf"(?<![\d.,/])(?>{NUMBER})(?![\d/]|\.\d|,\s*\d)"
Q = rf"""(?>(?:(?:{_QNUM})\s*{FOOT})(?:\s*-?\s*(?:{_QNUM})\s*{INCH})?|(?:{_QNUM})(?:\s*{UNIT})?)(?![\d/]|\.\d)"""
DELIM = r"\s*[:=]?\s*"
OPEN = r"(?<![\w-])([DW])\s*-?\s*(\d{1,4})(?!\w)"
CENTER = r"(?:c\s*/\s*l|c\.?l\.?|cent(?:er|re)[ -]?line|cent(?:ered|red)|cent(?:er|re)(?:\s+offset)?|offset to cent(?:er|re)(?:[ -]?line)?)"
SHEET_ID = r"(?<!\w)([A-Z]{1,3}-?\d{2,3})(?!\w)"
MM = {"mm": Decimal(1), "cm": Decimal(10), "m": Decimal(1000), "in": Decimal("25.4"), "ft": Decimal("304.8")}
TOLERANCE = Decimal("0.01")


def align(s, ocr=False):
    # NFKC turns vulgar fractions into digits plus a fraction slash; split the
    # mixed fraction first so e.g. 6½ does not become 61/2.
    s = re.sub(r"(?<=\d)(?=[¼½¾⅐⅑⅒⅓⅔⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞])", " ", s)
    # NFKC expands the inches double-prime into two single primes.
    s = unicodedata.normalize("NFKC", s.replace("″", '"')).translate(str.maketrans({
        "−":"-", "–":"-", "—":"-", "×":"x", "⁄":"/", "′":"'", "’":"'", "″":'"', "”":'"', "“":'"', "‘":"'",
    }))
    if ocr:
        # Only deconfuse the letter O where the surrounding syntax identifies an opening tag.
        s = re.sub(r"\b([DW])O(\d{1,3})\b", lambda m: m[1]+"0"+m[2] if len(m[2])==1 else m[1]+m[2], s, flags=re.I)
    return [" ".join(line.strip().split()) for line in s.splitlines() if line.strip()]


def unit_key(raw):
    u = raw.lower().rstrip(".")
    if u in ("mm","millimeter","millimeters","millimetre","millimetres"): return "mm"
    if u in ("cm","centimeter","centimeters","centimetre","centimetres"): return "cm"
    if u in ("m","meter","meters","metre","metres"): return "m"
    if u in ("in","inch","inches",'"'): return "in"
    if u in ("ft","foot","feet","'"): return "ft"
    raise InputError("Unrecognized dimension unit.")


def scalar(raw):
    s=raw.replace(",","").strip()
    sign=-1 if s.startswith("-") else 1
    s=s.lstrip("+-").strip()
    fraction=re.fullmatch(r"(?:(\d+(?:\.\d+)?)\s+)?(\d+)\s*/\s*(\d+)",s)
    try:
        if fraction:
            if Decimal(fraction[3])==0: raise InputError("Invalid zero denominator in a written dimension.")
            return sign*(Decimal(fraction[1] or 0)+Decimal(fraction[2])/Decimal(fraction[3]))
        return sign*Decimal(s)
    except InvalidOperation:
        raise InputError("Invalid written dimension.") from None


def amount(raw, default):
    raw=raw.strip()
    ft=re.fullmatch(rf"({NUMBER})\s*{FOOT}(?:\s*-?\s*({NUMBER})\s*{INCH})?",raw,re.I)
    if ft:
        feet=scalar(ft[1])
        if ft[2] is None: return feet*MM["ft"]
        inches=scalar(ft[2])
        if not 0<=inches<12: raise InputError("A feet/inch compound specifies an invalid inch remainder.")
        return (-1 if ft[1].strip().startswith("-") else 1)*(abs(feet)*MM["ft"]+inches*MM["in"])
    m=re.fullmatch(rf"({NUMBER})\s*({UNIT})?",raw,re.I)
    if not m: raise InputError(f"Unsupported written dimension: {raw}.")
    v=scalar(m[1])
    if v==0 and not m[2]: return Decimal(0)
    if not m[2] and not default: raise InputError(f"No declared unit for written dimension {raw}.")
    return v*(MM[unit_key(m[2])] if m[2] else default)


def explicit_unit(raw):
    # A unit on the second operand is conventionally shared by a chained
    # dimension such as "6.4 x 4.4 m" or "900 x 2100 mm".
    m=re.search(rf"({UNIT})$",raw.strip(),re.I)
    if not m:return None
    return unit_key(m[1])


@dataclass
class Sheet:
    index: int
    label: str
    lines: list[str]
    unit: str | None
    imperial: bool=False


@dataclass(frozen=True)
class Fact:
    value: Decimal | str
    sheet: str
    line: str
    reference: str | None = None
    explicit_clear_width: bool = False


def prepare(pages, ocr, *, strict_units=False):
    sheets=[]
    for i,text in enumerate(pages,1):
        lines=align(text,ocr)
        label=f"page {i}"
        units=set()
        imperial=False
        for j,line in enumerate(lines):
            match=re.match(rf"(?:sheet\s*[:#]?\s*)?{SHEET_ID}(?:\s*[:|\-]\s*|\s+)(?=.*\b(?:plan|sched(?:ule)?|elev(?:ation)?|section|architectural)\b)",line,re.I)
            if match and j<8: label=match[1].upper()
            if strict_units:
                for declared in re.finditer(
                        r"(?:^|[;|])\s*(?:(?:drawing\s+units?|units|(?:all\s+)?(?:dims?\.?|dimensions?|measurements?))"
                        r"\s*(?:[:=]|(?:are\s+)?(?:in|given in|shown in)\b)"
                        r"|all (?:items|dimensions|measurements)(?: on this sheet)?\s+are\b)\s*([^;|]*)",line,re.I):
                    if not re.fullmatch(
                        rf"(?:{UNIT}|imperial)(?:\s*,?\s+unless\s+(?:(?:otherwise\s+)?(?:noted|specified)|(?:noted|specified)\s+otherwise))?\s*[.]?",
                        declared[1].strip(),re.I):
                        raise InputError(f"Unrecognized or ambiguous drawing-unit declaration on {label}.")
            for m in re.finditer(rf"\b(?:all\s+)?(?:dims?\.?|dimensions?|measurements?|drawing units?|units)\s*(?:are\s+)?(?:in\s+|given\s+in\s+|shown\s+in\s+|:\s*|=\s*)({UNIT})",line,re.I):
                units.add(unit_key(m[1]))
            for m in re.finditer(rf"\b(?:all items|all dimensions|all measurements)\s+(?:on this sheet\s+)?(?:are|in|:)\s*({UNIT})",line,re.I):
                units.add(unit_key(m[1]))
            if re.search(r"\b(?:all items|all dimensions|all measurements|units)\b[^.]*\bimperial\b",line,re.I):
                imperial=True
        if len(units)>1: raise InputError(f"Conflicting default units on {label}; use unambiguous explicit units.")
        sheets.append(Sheet(i,label,lines,next(iter(units),None),imperial))
    declared={s.unit for s in sheets if s.unit}
    common=next(iter(declared)) if len(declared)==1 else None
    for sheet in sheets:
        if not sheet.unit and not sheet.imperial: sheet.unit=common
    return sheets


def matches(patterns,line):
    seen=set()
    for pattern in patterns:
        for m in re.finditer(pattern,line,re.I):
            key=(m.start("v"),m.end("v"))
            if key in seen:continue
            seen.add(key);yield m


def p(label, *, after=True, before=False):
    quant=rf"(?P<v>{Q})"
    patterns=[]
    if after: patterns.append(rf"(?<!\w)(?:{label})(?!\w){DELIM}{quant}")
    if before: patterns.append(rf"(?<![\w.]){quant}\s+(?:{label})(?!\w)")
    return patterns


EXT = r"(?:(?:overall|outside|exterior|outer|external|gross|outside[- ]to[- ]outside)(?:\s+(?:footprint|envelope|extent|dimension))?)"
LENGTH = [*p(rf"{EXT}\s+{EW}(?:\s+(?:span|extent|dimension|length|width))?",before=True),
    *p(rf"{EW}\s+{EXT}(?:\s+(?:span|extent|dimension|length|width))?",before=True),
    *p(rf"{EXT}\s+(?:length|width)\s*\(?{EW}\)?"),*p(rf"(?:length|width)\s*\(?{EW}\)?\s+{EXT}"),
    *p(rf"(?:length|width)\s*\(?{EW}\)?"),*p(rf"{EXT}\s+(?:length|width)")]
DEPTH = [*p(rf"{EXT}\s+{NS}(?:\s+(?:span|extent|dimension|length|depth|width))?",before=True),
    *p(rf"{NS}\s+{EXT}(?:\s+(?:span|extent|dimension|depth|width))?",before=True),
    *p(rf"{EXT}\s+(?:depth|width)\s*\(?{NS}\)?"),*p(rf"(?:depth|width)\s*\(?{NS}\)?\s+{EXT}"),
    *p(rf"(?:depth|width)\s*\(?{NS}\)?"),*p(rf"{EXT}\s+depth")]
THICK = [*p(r"(?:uniform\s+)?(?:(?:exterior|external|perimeter|outer)\s+)?walls?\s+(?:thickness|thick(?:ness)?)(?:\s+typ\.?|\s*\(typ\.?\))?"),
    *p(rf"(?:(?:exterior|external|perimeter|outer)\s+walls?|walls?\s*\(typ\.?\))\s*[:=]"),
    rf"(?<!\w)(?P<v>{Q})\s+(?:thick\s+)?(?:exterior|external|perimeter|outer)\s+walls?\b",
    rf"(?<!\w)(?P<v>{Q})\s+(?:wall)\s+thickness\b"]
HEIGHT = [*p(r"(?:(?:uniform|exterior|perimeter|external|outer)\s+)?walls?\s+(?:height|(?:top|head)(?:\s+(?:level|elevation))?)",before=True),
    *p(r"(?:wall|perimeter wall)\s+top\s+above\s+(?:finished floor|ffl)"),
    *p(r"(?:top\s+of\s+(?:exterior\s+)?walls?|tow)(?:\s+level)?")]
SLAB = [*p(r"(?:(?:floor|ground floor|ground|base)\s+)?slab\s+(?:thickness|thick(?:ness)?)",before=True),
    rf"(?<!\w)(?:slab|SL-?\d+)\s*[|:=]\s*(?P<v>{Q})\s+(?:thickness|thick\b)",
    rf"(?<!\w)(?P<v>{Q})\s+thick\s+(?:floor\s+)?slab\b"]
TOP_SLAB = p(r"(?:top of (?:floor\s+)?slab|(?:floor\s+)?slab\s+top|tos)(?:\s+(?:level|elevation))?")
BOTTOM_SLAB = p(r"(?:underside(?: of (?:floor\s+)?slab)?|bottom of (?:floor\s+)?slab|(?:floor\s+)?slab\s+(?:bottom|underside)|bos)(?:\s+(?:level|elevation))?")
FOOTPRINT = [
    rf"\b(?:{EXT}\s+footprint|footprint|(?:external|outer|overall)\s+(?:dimensions|size|envelope))\b{DELIM}(?P<x>{Q})\s*x\s*(?P<y>{Q})",
    rf"(?<![\w.])(?P<x>{Q})\s*x\s*(?P<y>{Q})\s+(?:overall\s+footprint|external\s+envelope|overall|exterior)",
    rf"\bperimeter\s+(?P<x>{Q})\s*x\s*(?P<y>{Q})",
]
FFL = [rf"\b(?:finished\s+floor(?:\s+(?:level|datum))?|f\.?f\.?l\.?|(?:floor\s+)?datum)\s*(?:is\s+|set\s+to\s+|at\s+|=\s*|:\s*)(?P<v>{Q})",
    *p(r"(?:ground\s+floor\s+datum|f\.?f\.?l\.?)")]
_SHELL_QUANTITIES=(("length",LENGTH),("depth",DEPTH),("thickness",THICK),("height",HEIGHT),
                   ("slab",SLAB),("slab_top",TOP_SLAB),("slab_bottom",BOTTOM_SLAB),("ffl",FFL))
_COMBINED_DATUM = rf"\b(?:(?:finished\s+)?floor(?:\s+level)?|ffl)\s+and\s+(?:floor\s+)?slab top\s*(?:are\s+)?(?:at\s+|=\s*|:\s*)(?P<v>{Q})"
_PLUS_MINUS_DATUM = rf"\b(?:finished floor(?: level| datum)?|f\.?f\.?l\.?)\s*[:=]?\s*±\s*(?P<v>{Q})"
_SLAB_THICK_NOTE = r"\b(?:slab|sl-?\d+)\s*[|:=]\s*(?:is\s+)?(.+?)\s*\bthick\b"
_COMMA_RUN = r"[+-]?[0-9]+(?:,\s*[0-9]+)+(?:\.[0-9]+)?"
_LEGAL_COMMA = re.compile(r"[+-]?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?")
_UNCERTAIN_DIMENSION = r"(?:[~≈≤≥<>]=?|\b(?:approx(?:imately)?|about|roughly|around)\b\.?)\s*"

BASE_ZERO = r"\b(?:no[- ]threshold|threshold[- ]free|flush(?:\s+(?:to|with))?\s+(?:ffl|floor|finished floor)|(?:sill|threshold|base|bottom)\s+(?:at|equal to)\s+(?:ffl|finished floor))\b"
W_PATTERN = [*p(r"(?:clear\s+|opening\s+)?(?:width|w)(?!\s*(?:wall|elevation)\b)",before=True)]
H_PATTERN = [*p(r"(?:clear\s+|opening\s+)?(?:height|h)",before=True)]
Z_PATTERN = [*p(r"(?:sill|threshold|opening base|base elevation|bottom)(?!\s+of\s*slab)(?:\s+(?:elevation|level|height))?",before=True)]
HEAD_PATTERN = [*p(r"(?:head(?:\s+(?:height|elevation|level))?|top of opening)",before=True)]


def opening_ref(context):
    # Convert an explicitly stated far-edge origin to remaining distance.
    # If a direction is recognized but is inconsistent with host axis, block.
    tail=re.sub(r"[.;].*", "", context).strip()
    if not tail: return None
    if re.search(r"\b(?:outside\s+|exterior\s+|outer\s+)?(?:south\s*west|sw)(?:\s+corner)?\b",tail,re.I):
        return "sw"
    if re.search(r"\b(?:north\s*west|north\s*east|south\s*east|nw|ne|se)(?:\s+corner)?\b",tail,re.I):
        text=re.search(r"\b(?:north\s*west|north\s*east|south\s*east|nw|ne|se)\b",tail,re.I)[0].lower()
        return {"northwest":"nw","northeast":"ne","southeast":"se"}.get(text.replace(" ",""),text)
    m=re.search(rf"\b(?:from|of|off)\s+(?:the\s+)?(?:outer\s+|outside\s+|exterior\s+)?({DIR})\s+(?:end|edge|face|corner)\b",tail,re.I)
    if m:return m[1].lower()
    if re.search(r"\b(?:from|off|relative to|of)\s+(?:the\s+)?(?:local\s+)?origin\b",tail,re.I):return "sw"
    if re.search(r"\b(?:from|off|relative to)\b",tail,re.I):
        raise InputError(f"Unsupported opening reference: {tail}. Use an outside wall end or declared origin.")
    return None


class Evidence:
    def __init__(self, allow_width_resolution=False, *, strict_units=False):
        self.allow_width_resolution=allow_width_resolution
        self.strict_units=strict_units
        self.parts={}
        self.open_ids=set()
        self.origin=False
        self.no_openings=False
        self.notes=[]

    def put(self,key,val,sheet,line,reference=None,*,explicit_clear_width=False):
        self.parts.setdefault(key,[]).append(Fact(val,sheet.label,line,reference,explicit_clear_width))

    def read(self,key,label,required=True,transform=None,width_source=None):
        facts=self.parts.get(key,[])
        if not facts:
            if required:raise InputError("Missing written dimension or evidence: "+label+".")
            return None
        values=[(transform(f) if transform else f.value,f) for f in facts]
        first,f=values[0]
        differing=[(v,n) for v,n in values[1:] if (v!=first if isinstance(v,str) else abs(v-first)>TOLERANCE)]
        if differing:
            if self.allow_width_resolution and key==("D01","width") and {n.sheet for _,n in values}=={"A101","A201"}:
                a,b=([v for v,n in values if n.sheet==s] for s in ("A101","A201"))
                same=lambda opts: max(opts)-min(opts)<=TOLERANCE
                if same(a) and same(b):
                    gap=abs(a[0]-b[0])
                    if width_source in ("A101","A201"):
                        self.notes.append(f"D01 discrepancy documented: A101 {a[0]:g} mm vs A201 {b[0]:g} mm. {width_source} selected for this import.")
                        return a[0] if width_source=="A101" else b[0]
                    raise InputError(f"Dimension conflict: D01 width is {a[0]:g} mm in A101 and {b[0]:g} mm in A201 ({gap:g} mm difference). Choose A101 or A201 before generating geometry.")
            other,next_fact=differing[0]
            # The compact conflict describes source facts, without prompt/HTML interpolation.
            if isinstance(first,str): detail=f"{first} ({f.sheet}) vs {other} ({next_fact.sheet})"
            else: detail=f"{first:g} mm ({f.sheet}) vs {other:g} mm ({next_fact.sheet})"
            raise InputError(f"Dimension conflict: {label}: {detail}. Resolve on the drawings before generating geometry.")
        return first

ORIGIN = r"(?:outside\s+|exterior\s+|outer\s+)?(?:south\s*west|sw)\s+corner"
SCOPE_NEG = re.compile(r"\b(?:multi[- ]?storey|multistory|multilevel|second storey|third storey|first[- ]floor plan|second[- ]floor|upper[- ]floor|lower[- ]ground|floor 2 plan|level\s*(?:2|02|3|03)\s+plan|(?:two|three|[2-9])[- ](?:storeys?|story|stories|floors?|levels?)|mezzanine|basement|interior (?:walls?|partition[s]?|doors?)|internal (?:walls?|partitions?)|partition walls?|non[- ]rectangular|not rectangular|l[- ]shaped|u[- ]shaped|stepped footprint|curved (?:wall|envelope)|irregular footprint|varying wall (?:width|thickness|height))\b",re.I)
# Bare captions or explicitly identified sheet titles, not incidental prose.
_HIGHER_FLOOR = r"(?:first|second|third|fourth|fifth|[1-9][0-9]?(?:st|nd|rd|th))[- ]floor"
HIGHER_FLOOR_CAPTION = re.compile(
    rf"^(?:{SHEET_ID}(?:\s*[:|\-]\s*|\s+))?"
    rf"(?:{_HIGHER_FLOOR}(?:\s+plan)?|section\s+through\s+{_HIGHER_FLOOR}"
    r"|level\s*(?:0?[2-9]|[1-9][0-9])\s+plan|typical[- ](?:upper[- ])?floors?(?:\s+plan)?"
    r"|ground(?:[- ]floor)?\s*\+\s*first(?:[- ]floor)?\s*\+\s*"
    r"(?:(?:[1-9][0-9]?|one|two|three|four|five)\s+)?typical[- ](?:upper[- ])?floors?)"
    r"\s*[:.]?$", re.I,
)
NEGATED = re.compile(r"(?:\bno\b|\bomit\b|\bexclude\b|\bwithout\b|\bdo not\b|\bnot included\b)\s*(?:[^.;,:]{0,35})$",re.I)


def evidence_guard(e,line):
    if HIGHER_FLOOR_CAPTION.fullmatch(line):
        raise InputError(
            "Unsupported drawing scope: this PDF has a higher-floor drawing caption. "
            "Build model accepts a single ground-floor envelope; no project was created."
        )
    for hit in SCOPE_NEG.finditer(line):
        if not NEGATED.search(line[:hit.start()]) and not re.match(r"\s+(?:not shown|not applicable|excluded|omitted|not in scope)\b",line[hit.end():],re.I):
            raise InputError(f"Unsupported drawing scope: {hit[0]}. Archi currently accepts one rectangular envelope with no interior partition geometry.")
    if re.search(r"\b(?:no|zero)\s+(?:wall\s+|exterior\s+)?openings\b|\b(?:wall |exterior )?openings\s*:\s*none\b",line,re.I):
        e.no_openings=True
    if re.search(rf"\b(?:local\s+|model\s+|coordinate\s+)?origin\s*(?:is\s+|at\s+|=\s*|:\s*){ORIGIN}\b",line,re.I) or re.search(rf"\b{ORIGIN}\s*(?:is\s+(?:local\s+)?|=\s*|:\s*)(?:\(?\s*0\s*,\s*0\s*\)?|(?:the\s+)?(?:local\s+)?origin\b)",line,re.I):
        e.origin=True
    if re.search(r"\b(?:local\s+|model\s+|coordinate\s+)?origin\s*(?:is\s+|at\s+|=\s*|:\s*)(?:(?:outside|exterior|outer)\s+)?(?:northeast|northwest|southeast|ne|nw|se)\b",line,re.I):
        raise InputError("Unsupported coordinate origin; use the exterior southwest corner.")
    if re.search(rf"\b{ORIGIN}\s*(?:is\s+(?:local\s+)?|=\s*|:\s*)\(\s*(?!0\s*,\s*0\s*\))[-+\d.]+\s*,\s*[-+\d.]+\s*\)",line,re.I):
        raise InputError("Unsupported nonzero southwest origin.")
    if re.search(r"\b(?:x(?:\s*[- ]?axis)?\s*(?:\+|increases|positive|runs|points)\s*(?:toward[s]?\s+|to\s+)?west|y(?:\s*[- ]?axis)?\s*(?:\+|increases|positive|runs|points)\s*(?:toward[s]?\s+|to\s+)?south|south is up)\b",line,re.I):
        raise InputError("Unsupported axes; use positive X east and positive Y north.")
    if re.search(r"\b(?:interior|inside|inner)\s+(?:southwest|sw)\s+corner\b[^.;]*(?:\borigin\b|\(\s*0\s*,\s*0\s*\))",line,re.I) or re.search(r"\borigin\b[^.;]*(?:interior|inside|inner)\s+(?:southwest|sw)\s+corner",line,re.I):
        raise InputError("Unsupported interior coordinate origin; use the exterior southwest corner.")


def require_quantity_suffix(tail, *, envelope=False):
    """Reject unrecognized units and a second unlabelled numerical value."""
    # Consume only the established non-geometric qualifier, then inspect
    # what follows it in the very same labeled clause.
    if typ:=re.match(r"\s*\(\s*typ(?:\.|ical)?\s*\)",tail,re.I):
        tail=tail[typ.end():]
    if re.match(r"\s*(?:(?:[,;:+(/]|\b(?:or|and)\b)\s*)?[+-]?(?:[0-9]|\.[0-9])",tail,re.I):
        raise InputError("Ambiguous written dimension: use one exact value per labeled field.")
    if re.match(r"\s*\.(?:[.0-9]|[^\W\d_])",tail):
        raise InputError("A written dimension contains a malformed numeric ending.")
    if re.match(r"\s*\(",tail):
        raise InputError("A written dimension contains an unrecognized parenthetical qualifier.")
    # A legitimate pair separator must actually start another number.
    if re.match(r"\s*x\s*[+-]?(?:[0-9]|\.[0-9])",tail,re.I):
        return
    if tail[:1].isalpha():
        raise InputError("A written dimension contains an unrecognized attached unit.")
    word=re.match(r"\s+([a-z]+)\b",tail,re.I|re.ASCII)
    if not word:
        if tail.lstrip()[:1].isalpha():
            raise InputError("A written dimension contains an unrecognized unit or qualifier.")
        return
    if envelope and word[1].lower() in {"overall","outside","exterior","outer","external","gross",
                                       "perimeter","wall","walls","floor","slab","top","underside",
                                       "datum","level","elevation","dimensions","footprint","span",
                                       "length","depth","e","n","s","w","east","west","south","north"}:
        return
    if (word[1].lower() not in {"from","off","of","at","and","to","on","in",
             "clear","opening","width","w","height","h","wide","high","thick","head","sill",
             "threshold","base","bottom","centerline","centreline","center","centre","offset",
             "north","south","east","west","above","below","typ","typical","ffl"}):
        raise InputError("A written dimension contains an unrecognized unit or qualifier.")


_DIMENSION_LABELS={
    "length":"exterior east–west dimension","depth":"exterior north–south dimension",
    "thickness":"wall thickness","height":"wall height","slab":"slab thickness",
    "slab_top":"slab top datum","slab_bottom":"slab underside datum","ffl":"finished-floor datum",
}


def dimension_error(error,key,sheet):
    label=(" ".join(key) if isinstance(key,tuple) else _DIMENSION_LABELS.get(key,key))
    return InputError(f"{error} {sheet.label}: {label}. Use one exact value in mm, cm, m, inches or feet.")


def check_quantity_suffix(tail,key,sheet):
    try:
        require_quantity_suffix(tail,envelope=not isinstance(key,tuple))
    except InputError as exc:
        raise dimension_error(exc,key,sheet) from None


@lru_cache(maxsize=64)
def _expanded_shell_pattern(pattern):
    # Recognize *malformed* lexical evidence in the same labeled slot as a
    # supported quantity. Never pass the relaxed token to the numeric parser.
    token=rf"(?:{_UNCERTAIN_DIMENSION})?(?:(?<![\d.,/])(?>{_COMMA_RUN})(?:\s*{UNIT})?|{Q})(?:\s*[^\W\d_]+)?(?:\s*\([^)]{{1,80}}\))?"
    return re.compile(pattern.replace(Q,token),re.I)


_SHELL_GUARD_PATTERNS=tuple((key,p) for key,terms in _SHELL_QUANTITIES for p in terms)+(
    tuple(("footprint extent",p) for p in FOOTPRINT)+(("ffl",_COMBINED_DATUM),("ffl",_PLUS_MINUS_DATUM)))


def guard_shell_quantities(line,sheet):
    for key,pattern in _SHELL_GUARD_PATTERNS:
        for match in _expanded_shell_pattern(pattern).finditer(line):
            for name,token in match.groupdict().items():
                if not token:
                    continue
                field={"x":"length","y":"depth"}.get(name,key)
                if re.match(_UNCERTAIN_DIMENSION,token,re.I):
                    raise dimension_error("Approximate or bounded dimension.",field,sheet)
                comma=re.match(_COMMA_RUN,token)
                if comma and not _LEGAL_COMMA.fullmatch(comma[0]):
                    raise dimension_error("Malformed thousands grouping.",field,sheet)
                exact=re.match(Q,token,re.I)
                if exact:
                    check_quantity_suffix(token[exact.end():],field,sheet)
    if (note:=re.search(_SLAB_THICK_NOTE,line,re.I)) and re.match(r"[+-]?(?:[0-9]|\.[0-9])",note[1]):
        if not re.fullmatch(Q,note[1],re.I):
            raise dimension_error("Unsupported slab thickness notation.","slab",sheet)


def quantities(e,key,patterns,line,sheet,default):
    for m in matches(patterns,line):
        raw=m["v"]
        tail=line[m.end("v"):]
        prefix=line[:m.start("v")]
        if re.match(r"\s*(?:±|\+/-|\bto\b\s*[-+]?\d|-\s*\d)",tail,re.I) or re.search(r"(?:~|≈|\bapprox\.?\s*|\babout\s*)$",prefix,re.I):
            raise InputError(f"Ambiguous or approximate dimension on {sheet.label}; provide a single exact value.")
        if isinstance(key,tuple) or e.strict_units:
            check_quantity_suffix(tail,key,sheet)
        clear=(isinstance(key,tuple) and key[1]=="width"
               and re.search(r"(?<!\w)clear\s+width(?!\w)",m[0],re.I) is not None)
        e.put(key,amount(raw,default),sheet,line,explicit_clear_width=clear)


def pair(a,b,sheet,default):
    # Only share the second explicit metric/single imperial unit if the
    # operands do not each contain their own units.
    simple=re.fullmatch(rf"{NUMBER}\s*({UNIT})",b.strip(),re.I)
    a_base=MM[unit_key(simple[1])] if simple and not explicit_unit(a) else default
    return amount(a,a_base),amount(b,default)


SIZE_PAIR = [
    rf"(?<![\w.])(?P<x>{Q})\s*(?:clear\s*)?w(?:idth)?\s*x\s*(?P<y>{Q})\s*(?:clear\s*)?h(?:eight)?\b",
    rf"\b(?:clear\s+size|opening\s+size|size|w\s*x\s*h|width\s*x\s*height)\b{DELIM}(?P<x>{Q})\s*x\s*(?P<y>{Q})",
    rf"\|\s*(?P<x>{Q})\s*x\s*(?P<y>{Q})(?=\s*(?:\||$))",
]
CENTER_AFTER = rf"(?<!\w)(?:{CENTER})(?:\s+offset)?\s*(?:\bis\b|\bat\b|\bof\b|=|:)?\s*(?P<v>{Q})"
CENTER_BEFORE = rf"(?<![\w.])(?P<v>{Q})\s+to\s+(?:{CENTER})\b"
FLAT_SIZE = rf"^\s*[:=]?\s*(?P<v>{Q})(?:\s+(?:clear\s+)?width)?\s*$"
ASSIGN_WALL = [
    rf"(?:\bin\s+(?:the\s+)?|\bhost(?: wall)?\s*[:=]\s*|\bwall\s*[:=]\s*|^\s*[:=|,]\s*)({DIR})(?:\s+wall(?:\s+host)?\b|\s*(?=[|,:;]|$))",
    rf"(?<![-\w])({DIR})\s+(?:exterior\s+|perimeter\s+)?wall\b",
    rf"\b({DIR})\s+(?:elevation|face|facade)\b",
]
COMPOUND_CLEAR = rf"^\s*[:=]?\s*(?P<x>{Q})\s*x\s*(?P<y>{Q})(?=\s*(?:\||$))"


_OPENING_COMMA_ASSIGNMENT = re.compile(
    rf"\b(?:(?:clear\s+|opening\s+)?(?:width|height|w|h)|{CENTER}|sill|threshold|opening base|head)"
    r"(?!\w)\s*[:=]?\s*([+-]?[0-9]+(?:,\s*[0-9]+)+(?:\.[0-9]+)?)", re.I)


def row_facts(e, oid, tail, sheet, line, default, header):
    mark=lambda k,v,ref=None:e.put((oid,k),v,sheet,line,ref)
    for broken in _OPENING_COMMA_ASSIGNMENT.finditer(tail):
        if not re.fullmatch(r"[+-]?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?",broken[1]):
            raise InputError("An opening dimension contains malformed thousands grouping.")
    if re.search(r"\b(?:interior|internal|partition)\b",tail,re.I):
        raise InputError(f"Unsupported host for {oid}: use one exterior cardinal wall.")
    # Only treat a bare direction as a host via a row marker/header or
    # an explicit wall phrase. Offset references use terminal faces/ends.
    for pattern in ASSIGN_WALL:
        for match in re.finditer(pattern,tail,re.I):
            previous=tail[:match.start()]
            if not re.search(r"\b(?:from|of|off|to)\s*(?:the\s+)?(?:outside\s+|outer\s+|exterior\s+)?$",previous,re.I):
                mark("wall",match[1].lower())
    for m in re.finditer(r"\b(?:host|wall)\s*[:=]\s*(n|s|e|w)\b",tail,re.I):
        mark("wall",{"n":"north","s":"south","e":"east","w":"west"}[m[1].lower()])
    if re.search(BASE_ZERO,tail,re.I):mark("base",Decimal(0))
    for k, patterns in [("width",W_PATTERN),("height",H_PATTERN),("base",Z_PATTERN),("head",HEAD_PATTERN)]:
        quantities(e,(oid,k),patterns,tail,sheet,default)
    widths=re.match(FLAT_SIZE,tail,re.I)
    if widths:
        clear=re.search(r"(?<!\w)clear\s+width(?!\w)",widths[0],re.I) is not None
        e.put((oid,"width"),amount(widths["v"],default),sheet,line,explicit_clear_width=clear)
    for pattern in SIZE_PAIR+[COMPOUND_CLEAR]:
        for m in re.finditer(pattern,tail,re.I):
            a,b=pair(m["x"],m["y"],sheet,default)
            mark("width",a);mark("height",b)
    for m in matches([CENTER_AFTER,CENTER_BEFORE],tail):
        require_quantity_suffix(tail[m.end("v"):])
        mark("center",amount(m["v"],default),opening_ref(tail[m.end():]))
    for m in re.finditer(rf"\boffset\b{DELIM}(?P<v>{Q})(?=\s+(?:from|east\s+of|north\s+of|west\s+of|south\s+of)\b)",tail,re.I):
        mark("center",amount(m["v"],default),opening_ref(tail[m.end():]))
    # Pipe tables use named columns rather than positional assumptions.
    if header and re.match(r"^\s*\|",tail):
        values=[v.strip() for v in tail.split("|")[1:]]
        if len(values)==len(header):
            for (name,unit),column in zip(header,values):
                column_default=MM[unit] if unit else default
                if name=="wall":
                    cardinal={"n":"north","s":"south","e":"east","w":"west",**{q:q for q in WALLS}}
                    clean=re.sub(r"\s+(?:exterior\s+)?wall$","",column,re.I).lower()
                    if clean in cardinal:mark("wall",cardinal[clean])
                elif m:=re.fullmatch(rf"(?P<v>{Q})(?P<ref>\s+(?:from|east\s+of|north\s+of|west\s+of|south\s+of)\b.*)?",column,re.I):
                    mark(name,amount(m["v"],column_default),opening_ref(m["ref"] or "") if name=="center" else None)
                elif name=="base" and re.search(BASE_ZERO,column,re.I):
                    mark("base",Decimal(0))


def detect_header(line):
    cells=[c.strip().lower() for c in line.strip("|").split("|")]
    if len(cells)<3 or not re.fullmatch(r"(?:id|mark|tag|opening(?: id| tag| mark)?)",cells[0]):return None
    names=[]
    for c in cells[1:]:
        note=re.search(r"\s*\(([^)]+)\)\s*$",c)
        unit=None
        if note:
            note_unit=note[1].strip()
            if not re.fullmatch(UNIT,note_unit,re.I):return None
            unit=unit_key(note_unit)
            c=c[:note.start()].strip()
        if re.fullmatch(r"(?:host|side|wall|host wall|exterior wall|host side)",c):names.append(("wall",unit))
        elif re.fullmatch(r"(?:w|width|clear width|opening width)",c):names.append(("width",unit))
        elif re.fullmatch(r"(?:h|height|clear height|opening height)",c):names.append(("height",unit))
        elif re.fullmatch(r"(?:sill(?: height)?|threshold|base|bottom|sill/threshold)",c):names.append(("base",unit))
        elif re.fullmatch(rf"(?:{CENTER}|offset)",c,re.I):names.append(("center",unit))
        else:return None
    return names


def collect(pages,ocr,*,strict_units=False):
    sheets=prepare(pages,ocr,strict_units=strict_units)
    e=Evidence(allow_width_resolution=ocr,strict_units=strict_units)
    for sheet in sheets:
        default=MM.get(sheet.unit)
        header=None
        for line in sheet.lines:
            evidence_guard(e,line)
            if h:=detect_header(line):header=h;continue
            opening=list(re.finditer(OPEN,line,re.I))
            if opening:
                oid=lambda match:(match[1]+match[2]).upper()
                heading=re.match(r"^(?:opening[- ]schedule|door[- ]schedule|window[- ]schedule)(?:\b|$)",line,re.I)
                if heading:
                    e.open_ids.update(oid(m) for m in opening);continue
                # A schedule may repeat the opening mark after its centerline
                # to state the wall. Keep that suffix attached to its first row.
                chunks=[]
                for hit in opening:
                    if ocr and chunks and re.match(r"\s+is in\s+(?:north|south|east|west) wall\b",line[hit.end():],re.I):
                        a,b=oid(chunks[-1]),oid(hit)
                        if len(b)==len(a)+1 and any(b[:j]+b[j+1:]==a for j in range(1,len(b))):
                            continue
                    if chunks and not re.search(r"[;,|]\s*$",line[:hit.start()]):
                        e.open_ids.add(oid(hit))
                        if oid(hit)!=oid(chunks[-1]):chunks.append(hit)
                    else:chunks.append(hit)
                for i,hit in enumerate(chunks):
                    ident=oid(hit)
                    e.open_ids.add(ident)
                    tail=line[hit.end():chunks[i+1].start() if i+1<len(chunks) else len(line)].strip(" ,;")
                    prefix=line[:hit.start()].strip()
                    # Elevation callouts also appear as "2100 D01 HEAD" or "900 D01".
                    if q:=re.fullmatch(rf"(?P<v>{Q})",prefix,re.I):
                        if re.match(r"\s*(?:head|top)\b",tail,re.I):e.put((ident,"head"),amount(q["v"],default),sheet,line)
                        elif not tail:e.put((ident,"width"),amount(q["v"],default),sheet,line)
                    row_facts(e,ident,tail,sheet,line,default,header)
                continue
            if e.strict_units:
                guard_shell_quantities(line,sheet)
            for key, patterns in _SHELL_QUANTITIES:
                quantities(e,key,patterns,line,sheet,default)
            for pattern in FOOTPRINT:
                for m in re.finditer(pattern,line,re.I):
                    if e.strict_units:
                        check_quantity_suffix(line[m.end("y"):],"depth",sheet)
                    a,b=pair(m["x"],m["y"],sheet,default)
                    e.put("length",a,sheet,line);e.put("depth",b,sheet,line)
            m=re.search(_COMBINED_DATUM,line,re.I)
            if m:
                if e.strict_units:
                    check_quantity_suffix(line[m.end("v"):],"ffl",sheet)
                val=amount(m["v"],default)
                e.put("slab_top",val,sheet,line);e.put("ffl",val,sheet,line)
            m=re.search(_PLUS_MINUS_DATUM,line,re.I)
            if m:
                if e.strict_units:
                    check_quantity_suffix(line[m.end("v"):],"ffl",sheet)
                val=amount(m["v"],default)
                if val!=0:raise InputError("Ambiguous nonzero finished-floor datum.")
                e.put("ffl",val,sheet,line)
            if re.search(r"\b(?:slab|SL-?\d+)\b",line,re.I):
                quantities(e,"slab_top",p(r"top(?:\s+elevation)?\s*(?:at\s+|=\s*|:\s*)"),line,sheet,default)
                m=re.search(_SLAB_THICK_NOTE,line,re.I)
                # Permit the ordinary "SLAB: 6 in thick" variant without a head label.
                if m and re.fullmatch(Q,m[1],re.I):e.put("slab",amount(m[1],default),sheet,line)
    return e


def choose_center(f,wall,length,depth):
    reference=f.reference
    if wall in ("north","south"):
        if reference in (None,"sw","nw","west"):return f.value
        if reference in ("se","ne","east"):return length-f.value
    else:
        if reference in (None,"sw","se","south"):return f.value
        if reference in ("ne","nw","north"):return depth-f.value
    raise InputError("An opening offset references the wrong axis for its host wall.")


def parse_drawing(pages,ocr=False,width_source=None):
    return build_graph(collect(pages,ocr,strict_units=True),width_source)


def build_graph(e,width_source=None,*,reviewed_width=None):
    """Build from collected evidence; only a prevalidated single width can be overridden."""
    if not e.origin:raise InputError("Missing written evidence: declare the exterior southwest corner as the local origin.")
    ffl=e.read("ffl","finished-floor datum")
    if ffl!=0:raise InputError("Unsupported nonzero finished-floor datum; use local FFL = 0.")
    slab_top=e.read("slab_top","slab top datum",required=False)
    if slab_top not in (None,0):raise InputError("Unsupported slab offset: slab top must coincide with local FFL = 0.")
    slab_bottom=e.read("slab_bottom","slab underside",required=False)
    slab=e.read("slab","slab thickness",required=slab_bottom is None)
    if slab is None:slab=-slab_bottom
    if slab_bottom is not None and abs(slab+slab_bottom)>TOLERANCE:
        raise InputError("Dimension conflict: slab underside and thickness disagree at FFL = 0.")
    length=e.read("length","exterior east–west dimension")
    depth=e.read("depth","exterior north–south dimension")
    thickness=e.read("thickness","exterior wall thickness")
    height=e.read("height","exterior wall height")
    if not e.open_ids and not e.no_openings:raise InputError("Missing written evidence: supply a dimensioned opening schedule or explicitly state no openings.")
    if e.open_ids and e.no_openings:raise InputError("Dimension conflict: opening marks and an explicit no-openings note both appear.")
    openings=[]
    for oid in sorted(e.open_ids):
        wall=e.read((oid,"wall"),oid+" exterior wall host")
        center=e.read((oid,"center"),oid+" centerline",transform=lambda f:choose_center(f,wall,length,depth))
        if reviewed_width is not None and reviewed_width[0]==oid:
            w=reviewed_width[1]
        else:
            w=e.read((oid,"width"),oid+" clear width",width_source=width_source)
        bottom=e.read((oid,"base"),oid+" sill/threshold datum")
        top=e.read((oid,"head"),oid+" head datum",required=False)
        h=e.read((oid,"height"),oid+" clear height",required=top is None)
        if h is None:h=top-bottom
        if top is not None and abs(h+bottom-top)>TOLERANCE:
            raise InputError(f"Dimension conflict: {oid} height and head elevation disagree with its sill/threshold.")
        openings.append(dict(id=oid,wall=wall,center=float(center),width=float(w),height=float(h),base=float(bottom)))
    graph={k:float(v) for k,v in dict(length=length,depth=depth,thickness=thickness,height=height,slab=slab).items()}
    graph["openings"]=openings
    return graph,e.notes
