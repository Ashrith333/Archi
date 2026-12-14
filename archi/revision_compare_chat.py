"""Strict, read-only questions about two saved revisions of the same project."""
import re

from design_context import context_for
from intake import InputError
from layer_locks import target
from rules import policy_for

_REV = r"([1-9][0-9]{0,10})"
_SINCE = re.compile(rf"what[ \t]+changed[ \t]+since[ \t]+revision[ \t]+{_REV}[?.]?",re.I|re.ASCII)
_COMPARE = re.compile(rf"compare[ \t]+revision[ \t]+{_REV}[ \t]+to[ \t]+revision[ \t]+{_REV}[?.]?",re.I|re.ASCII)
_STEM = re.compile(r"(?:what[ \t]+changed\b|compare[ \t]+revisions?\b)",re.I|re.ASCII)


def request(instruction,latest):
    text=instruction.strip(" \t")
    if match:=_SINCE.fullmatch(text):
        endpoints=int(match[1]),latest
    elif match:=_COMPARE.fullmatch(text):
        endpoints=int(match[1]),int(match[2])
    elif _STEM.match(text):
        raise InputError('Use “What changed since revision 1?” or “Compare revision 1 to revision 2”.')
    else:
        return None
    if not 1<=endpoints[0]<endpoints[1]<=latest:
        raise InputError("Compare two distinct saved revisions in increasing order, no later than the latest revision.")
    return endpoints


def recorded_changes(first,second):
    before,after=map(policy_for,(first,second))
    ext=before["exterior_locked"],after["exterior_locked"]
    old,new=(set(map(target,doc.get("layer_locks",[]))) for doc in (before,after))
    def rows(locks):
        return [{"kind":kind,"id":ident} for kind,ident in sorted(locks)]
    first_brief,second_brief=map(context_for,(first,second))
    return {"exterior_locked":None if ext[0]==ext[1] else {"from":ext[0],"to":ext[1]},
            "added_locks":rows(new-old),"removed_locks":rows(old-new),
            "brief_fields":sorted(key for key in first_brief.keys() | second_brief.keys()
                                   if first_brief.get(key)!=second_brief.get(key))}


def answer(pid,latest,first,second,native):
    return {"kind":"revision_compare_answer","id":pid,"revision":latest,"committed":False,
            "from_revision":native["from_revision"],"to_revision":native["to_revision"],
            "totals":native["totals"],"affected_layers":sum(row["status"]!="unchanged" for row in native["layers"]),
            "recorded_changes":recorded_changes(first,second)}
