"""Keep optional native scan decoding away from the threaded request handler.

Only call with the application's fixed local worker argv, never request data.
Inputs and outputs stay in pipes. The worker must set its own POSIX CPU and
address-space limits before importing or calling a PDF parser. This is a
resource bound, not an operating-system security sandbox.
"""
import os
from pathlib import Path
import selectors
import signal
import subprocess
import time

MAX_INPUT = 8 * 1024 * 1024
MAX_OUTPUT = 16 * 1024 * 1024

class PreviewWorkerError(ValueError):
    pass

def run_preview_worker(command, payload, *, cwd, output_limit=MAX_OUTPUT, timeout=8.0):
    if type(payload) is not bytes or not 1 <= len(payload) <= MAX_INPUT:
        raise PreviewWorkerError("A scan must be non-empty and no larger than 8 MiB.")
    if (type(output_limit) is not int or not 1 <= output_limit <= MAX_OUTPUT or
            type(timeout) not in (int, float) or not 0 < timeout <= 30 or
            type(command) not in (list, tuple) or not command or
            not all(type(arg) is str and arg for arg in command) or not Path(command[0]).is_absolute()):
        raise PreviewWorkerError("Invalid scanner configuration.")
    # Don't pass account, API, or proxy environment variables to a parser.
    env = {
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
    }
    try:
        child = subprocess.Popen(
            command, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, bufsize=0, close_fds=True, start_new_session=True,
        )
    except OSError:
        raise PreviewWorkerError("The local scan processor is unavailable.") from None
    remaining = memoryview(payload)
    data = bytearray()
    deadline = time.monotonic() + timeout
    try:
        with selectors.DefaultSelector() as mux:
            for pipe, direction in ((child.stdin, selectors.EVENT_WRITE), (child.stdout, selectors.EVENT_READ)):
                os.set_blocking(pipe.fileno(), False)
                mux.register(pipe, direction)
            while mux.get_map():
                seconds = deadline - time.monotonic()
                if seconds <= 0:
                    raise PreviewWorkerError("The scan did not finish within the time limit.")
                ready = mux.select(seconds)
                if not ready:
                    raise PreviewWorkerError("The scan did not finish within the time limit.")
                for key, direction in ready:
                    pipe = key.fileobj
                    end = False
                    try:
                        if direction == selectors.EVENT_WRITE:
                            sent = os.write(key.fd, remaining[:65536])
                            remaining = remaining[sent:]
                            end = not remaining
                        else:
                            packet = os.read(key.fd, min(65536, output_limit - len(data) + 1))
                            if packet:
                                data.extend(packet)
                                if len(data) > output_limit:
                                    raise PreviewWorkerError("The scan preview exceeds the output limit.")
                            else:
                                end = True
                    except BlockingIOError:
                        continue
                    except BrokenPipeError:
                        end = True
                    if end:
                        mux.unregister(pipe)
                        pipe.close()
        try:
            code = child.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            raise PreviewWorkerError("The scan did not finish within the time limit.") from None
        if code or not data or remaining:
            raise PreviewWorkerError("The scan processor could not complete this input.")
        return bytes(data)
    finally:
        for pipe in (child.stdin, child.stdout):
            if not pipe.closed:
                pipe.close()
        if child.poll() is None:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait()
