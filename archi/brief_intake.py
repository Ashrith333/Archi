"""Deterministic literal brief intake, not a planner or parser replacement."""
import re

MAX_BRIEF=6000
NUM=r"[0-9]{1,4}(?:\.[0-9]{1,3})?"
UNIT=r"(?:millimet(?:er|re)s?|centimet(?:er|re)s?|met(?:er|re)s?|feet|foot|ft|mm|cm|m|')"
SIZE=re.compile(
    rf"(?P<scope>\b(?:plot|lot|(?:building|house) footprint|exterior footprint|footprint|building envelope)\b)"
    rf"\s*(?:(?:is|measures|of|size(?:\s+is)?)\s+|[:=]\s*)?"
    rf"(?P<approx>about|around|approximately|roughly|approx\.?|~)?\s*"
    rf"(?P<a>{NUM})\s*(?P<ua>{UNIT})?\s*(?:[×xX]|\bby\b)\s*"
    rf"(?P<b>{NUM})\s*(?P<ub>{UNIT})?(?![A-Za-z0-9]|\.[0-9])",
    re.I)
OCC=re.compile(r"(?P<about>\babout\s+|\baround\s+|\bapproximately\s+)?(?<![0-9.])(?P<a>[1-9][0-9]?)"
               r"(?:\s*(?:[-–—]|\bto\b)\s*(?P<b>[1-9][0-9]?))?\s+(?:people|persons)\b",re.I)
STYLE=re.compile(r"\bKerala(?:\s*[-–]\s*|\s+)style\b",re.I)
# Only a labeled literal, not arbitrary prose or a geocoder.
PLACE=re.compile(r"(?:^|(?<=[;.\n]))\s*(?:site\s+)?location\s*:\s*"
                 r"(?P<place>[\w -]{1,58})(?=$|[;.,\r\n])", re.I)
STYLE_LABEL=re.compile(r"(?:^|(?<=[;.\n]))\s*(?:architectural\s+)?style\s*:\s*"
                       r"(?P<name>[\w -]{1,48})(?=$|[;.,\r\n])", re.I)
COURT=re.compile(r"\b(?:spaces|rooms|all\s+spaces)\s+(?:(?:run|arranged|grouped|organized|organised)\s+)?"
                 r"around\s+(?:the\s+|an?\s+)?(?:open\s+)?central\s+courtyard\b",re.I)
CONSTRAINTS={
    "preserve_exterior":re.compile(r"\b(?:keep|preserve)\s+(?:the\s+)?(?:existing\s+)?exterior(?:s| footprint)?\s+(?:fixed|unchanged)\b"
        r"|\b(?:existing\s+)?exterior(?:s| footprint)?\s+(?:cannot|can['’]?t|must not)\s+change\b",re.I),
    "exterior_may_change":re.compile(r"\b(?:existing\s+)?exterior(?:s| footprint)?\s+(?:can|may)\s+(?:change|be changed)\b",re.I),
    "interiors_may_change":re.compile(r"\binterior(?:s| layout)?\s+(?:can|may)\s+(?:change|be changed)\b"
        r"|\b(?:but|and)\s+(?:the\s+)?interiors\s+can\b",re.I),
    "preserve_interiors":re.compile(r"\binterior(?:s| layout)?\s+(?:cannot|can['’]?t|must not)\s+change\b",re.I),
}
# Conservative ambiguity shields. A literal phrase in a negative/conditional
# clause is not a choice; we abstain rather than try to resolve general English.
NEG=re.compile(r"\b(?:no|not|never|without|rather than|instead of|instead|except|avoid|outside|reject|ignore)\b",re.I)
HEDGE=re.compile(r"\b(?:if|maybe|might|either|whether|unknown|undecided|possibly|could|perhaps)\b",re.I)
UNCERTAIN_AFTER=re.compile(r"^\s*(?:or\s+\d|[?]|is (?:unconfirmed|not known|incorrect)\b|"
                           r"(?:is|was|are|were)\s+(?:not|never)\b|"
                           r"(?:is|was)\s+(?:an?\s+)?(?:example|placeholder|guess)\b)",re.I)
ALT_SIZE=re.compile(rf"^\s*(?:(?:or|/|to|[×xX]|by)\s*{NUM}|{NUM}\s*(?:in(?:ch(?:es)?)?|['\"]))",re.I)
COURT_EXCLUDED=re.compile(r"\b(?:no|without|exclude)\s+(?:(?:an?|the)\s+)?(?:open\s+)?central\s+courtyard\b",re.I)


def unit(raw):
    return {"m":"m","cm":"cm","mm":"mm","'":"ft","ft":"ft","foot":"ft","feet":"ft"}.get(
        raw.casefold(),next((v for k,v in (("milli","mm"),("centi","cm"),("met","m")) if raw.casefold().startswith(k)),None))


def evidence(source,m,start_group=None,end_group=None):
    a=m.start(start_group) if start_group else m.start()
    b=m.end(end_group) if end_group else m.end()
    return {"text":source[a:b],"start":a,"end":b}


def ambiguous(text,match,*,allow_after_question=False):
    # Do not greedily cross list items or sentences. Commas/semicolons and
    # conjunctions bound a local assertion; ":" is not treated as a boundary.
    clause=re.split(r"[;,.!?\n]|\bbut\b|\band\b",text[:match.start()],flags=re.I)[-1]
    after=text[match.end():match.end()+70]
    return bool(NEG.search(clause) or HEDGE.search(clause) or (
        not (allow_after_question and after.startswith("?")) and UNCERTAIN_AFTER.search(after)))


def _fact(kind,value,src,m):
    return {"kind":kind,"value":value,"provenance":evidence(src,m)}


def review(text):
    if type(text) is not str or not 1<=len(text.strip()) or len(text)>MAX_BRIEF:
        raise ValueError("Enter one brief of 1–6000 characters.")
    groups={k:[] for k in ("plot","footprint","occupancy","style","location","courtyard",*CONSTRAINTS)}
    issues={}
    def add(kind,value,m):
        groups[kind].append(_fact(kind,value,text,m))
    def issue(kind,m):
        issues.setdefault(kind,[]).append(evidence(text,m))
    for m in SIZE.finditer(text):
        k="plot" if m["scope"].lower() in {"plot","lot"} else "footprint"
        if ambiguous(text,m) or ALT_SIZE.search(text[m.end():]):
            issue(k,m);continue
        ua,ub=(unit(m[n]) if m[n] else None for n in ("ua","ub"))
        if not ua and not ub:
            issue(k,m);continue
        if float(m["a"])<=0 or float(m["b"])<=0:
            issue(k,m);continue
        sizes=[{"number":m["a"],"unit":ua or ub},{"number":m["b"],"unit":ub or ua}]
        add(k,{"dimensions":sizes,"approximate":bool(m["approx"]),"explicit_units":[bool(ua),bool(ub)]},m)
    for m in OCC.finditer(text):
        a,b=int(m["a"]),int(m["b"] or m["a"])
        prefix=text[max(0,m.start()-35):m.start()]
        if a>b or ambiguous(text,m) or re.search(r"(?:\b(?:no more than|at least|at most|up to|under|over)|"
                r"[~<>≤≥]|\d\s*(?:[-–—]|to))\s*$",prefix,re.I):
            issue("occupancy",m);continue
        add("occupancy",{"minimum_people":a,"maximum_people":b,"approximate":bool(m["about"])},m)
    for k,pattern,value in (("style",STYLE,"Kerala-style"),
                            ("courtyard",COURT,"spaces around a central courtyard")):
        for m in pattern.finditer(text):
            if ambiguous(text,m) or re.match(r"^\s+or\b",text[m.end():],re.I):
                issue(k,m);continue
            add(k,value,m)
    for k,pattern,group in (("style",STYLE_LABEL,"name"),("location",PLACE,"place")):
        for m in pattern.finditer(text):
            phrase=" ".join(m[group].split())
            if not phrase or re.search(r"\bor\b",phrase,re.I) or NEG.search(phrase) or HEDGE.search(phrase) or ambiguous(text,m):
                issue(k,m);continue
            add(k,phrase if k=="style" else {"name":phrase,"relation":"stated"},m)
    for m in COURT_EXCLUDED.finditer(text):
        issue("courtyard",m)
    for k,pattern in CONSTRAINTS.items():
        for m in pattern.finditer(text):
            if ambiguous(text,m):
                issue(k,m);continue
            add(k,True,m)
    facts=[]; conflicts=[]
    for k,rows in groups.items():
        if not rows:continue
        if any(r["value"]!=rows[0]["value"] for r in rows[1:]):
            conflicts.append({"kind":k,"options":rows})
        elif k not in issues:
            facts.append({**rows[0],"corroboration":[r["provenance"] for r in rows[1:]]})
    for required,permitted in (("preserve_exterior","exterior_may_change"),("preserve_interiors","interiors_may_change")):
        if groups[required] and groups[permitted]:
            conflicts.append({"kind":required,"options":[*groups[required],*groups[permitted]]})
            facts=[r for r in facts if r["kind"] not in (required,permitted)]
    present={r["kind"]:r["value"] for r in facts}
    questions={
        "plot":"What are the two plot dimensions and their units?",
        "footprint":"What overall house dimensions and units would you like to try for the concept?",
        "occupancy":"How many people should the house accommodate?",
        "style":"Which architectural style should I record?",
        "location":"What site location should I record?",
        "courtyard":"Should the spaces be arranged around a central courtyard?",
        "preserve_exterior":"Does the existing exterior need to stay unchanged?",
        "interiors_may_change":"May the existing interior layout change?",
        "preserve_interiors":"May the existing interior layout change?",
        "exterior_may_change":"Does the existing exterior need to stay unchanged?",
    }
    priority=("footprint","plot","occupancy","courtyard","preserve_exterior","exterior_may_change","interiors_may_change","preserve_interiors","style","location")
    needs=set(issues)|{row["kind"] for row in conflicts}
    next_question=None
    if needs:
        next_question=questions[next(k for k in priority if k in needs)]
    elif "footprint" not in present or present["footprint"]["approximate"]:
        if present.get("preserve_exterior"):
            next_question="What are the measured outside dimensions of the exterior that must stay unchanged?"
        elif "plot" in present:
            next_question="What overall house size would you like to try for the concept? The dimensions you gave describe the plot, not the house."
        else:
            next_question=questions["footprint"]
    elif "courtyard" not in present:
        next_question=questions["courtyard"]
    elif "occupancy" not in present:
        next_question=questions["occupancy"]
    return {"kind":"literal_courtyard_brief_review","committed":False,"facts":facts,"ambiguities":issues,
            "conflicts":conflicts,"next_question":next_question,
            "unverified":["bedrooms","storeys","setbacks","road_frontage","entry","construction_code","ventilation"]}


def review_request(body):
    if type(body) is not dict or set(body)!={"brief"}:
        raise ValueError("Send only the brief text to check its stated details.")
    return review(body["brief"])
