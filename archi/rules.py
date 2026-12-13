"""Typed project rules; never interpret stored free-form text as policy."""
from intake import InputError


def policy_for(doc):
    """Legacy revisions had no rule; malformed stored rules are not unlocked."""
    active=doc.get("policy",{"exterior_locked":False})
    if not isinstance(active,dict) or set(active) not in ({"exterior_locked"},{"exterior_locked","layer_locks"}) or type(active["exterior_locked"]) is not bool:
        raise InputError("The saved project rule is invalid.")
    result={"exterior_locked":active["exterior_locked"]}
    if "layer_locks" in active:
        from layer_locks import normalized
        from model import is_courtyard
        if not is_courtyard(doc.get("model")):
            raise InputError("Saved layer locks require the courtyard profile.")
        result["layer_locks"]=normalized(doc["model"],active["layer_locks"])
    return result


def require_exterior_editable(active):
    if active["exterior_locked"]:
        raise InputError("The exterior is locked. Use Unlock exterior in Project rules before editing exterior openings.")


def changed_exterior_rules(active,desired):
    if type(desired) is not bool:
        raise InputError("exterior_locked must be true or false.")
    if desired is active["exterior_locked"]:
        raise InputError("The exterior rule is already set to that value.")
    result={**active,"exterior_locked":desired}
    return result,{"type":"rules_update","exterior_locked":desired}


def exterior_signature(model):
    """Exact typed exterior geometry; unrelated interior data never enters comparison."""
    dims=tuple(model[key] for key in ("length","depth","thickness","height","slab"))
    openings=tuple(sorted(tuple(item[key] for key in ("id","wall","center","width","height","base"))
                          for item in model["openings"]))
    frames=tuple(sorted(tuple(sorted(record.items())) for record in model.get("window_assemblies",[])))
    return dims,openings,frames


def require_restore_allowed(active,current,target):
    if active["exterior_locked"] and exterior_signature(current)!=exterior_signature(target):
        raise InputError("The exterior is locked and that revision would change it. Choose a matching revision or use Unlock exterior in Project rules.")
