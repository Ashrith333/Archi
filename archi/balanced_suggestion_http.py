"""Read-only bound wrapper for the two independently measured draft prefills."""
from balanced_composite_suggestion import FIELDS, suggest
from intake import InputError
from north_split_adapter import Refused
from north_split_save import locked_head

def preview(root,pid,request,lock):
    if type(request) is not dict or request.keys()!=FIELDS-{"source_sha256"}:
        raise InputError("Provide the current revision, four exact room names and measured sizes.")
    with lock:
        head,sealed=locked_head(root,pid)
        try:
            result=suggest(head,sealed_source_sha256=sealed,request={**request,"source_sha256":sealed})
        except Refused as exc:
            raise InputError(str(exc)) from None
        again,digest=locked_head(root,pid)
        if digest!=sealed or again["revision"]!=head["revision"]:
            raise InputError("The project changed while suggesting these measurements.")
    # This is a convenience response, not a Save token or write permission.
    result.pop("source_sha256",None)
    return result
