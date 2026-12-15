"""Fixed local resource-bounded reader; no project store is passed to it."""
from pathlib import Path
import json
import resource
import sys


def main():
    for resource_id,limit in ((resource.RLIMIT_CPU,5),(resource.RLIMIT_AS,768*1024*1024),
                              (resource.RLIMIT_NOFILE,64),(resource.RLIMIT_FSIZE,0),(resource.RLIMIT_CORE,0)):
        bound=min(v for v in (*resource.getrlimit(resource_id),limit) if v!=resource.RLIM_INFINITY)
        resource.setrlimit(resource_id,(bound,bound))
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from redline_pdf import MAX_PDF,RedlineError,compare_notes
    packet=sys.stdin.buffer.read(2*MAX_PDF+5)
    n=int.from_bytes(packet[:4],"big")
    if not 1<=n<=MAX_PDF or not 5+n<=len(packet)<=4+n+MAX_PDF:
        raise SystemExit(2)
    try:
        report={"notes":compare_notes(packet[4:4+n],packet[4+n:])}
    except RedlineError as exc:
        report={"error":str(exc)}
    data=json.dumps(report,ensure_ascii=True,separators=(",",":"),allow_nan=False).encode("ascii")
    if not 1<=len(data)<=40*1024:raise SystemExit(2)
    sys.stdout.buffer.write(data)


if __name__=="__main__":
    main()
