"""A stdio DAP adapter that delegates execution and control to debugpy."""

import json
import os
import subprocess
import sys
import threading
from contextlib import suppress

from ocotillo.debugger.launch import configure_launch
from ocotillo.debugger.presentation import Presentation


def read_message(stream):
    headers = {}
    while True:
        line = stream.readline()
        if not line:
            if headers:
                raise EOFError("incomplete DAP headers")
            return None
        if not line.strip():
            break
        name, value = line.decode("ascii").split(":", 1)
        headers[name.lower()] = value.strip()
    length = int(headers["content-length"])
    if length < 0:
        raise ValueError("negative DAP message length")
    payload = bytearray()
    while len(payload) < length:
        chunk = stream.read(length - len(payload))
        if not chunk:
            raise EOFError("incomplete DAP body")
        payload.extend(chunk)
    return json.loads(payload)


def write_message(stream, message):
    payload = json.dumps(message, ensure_ascii=True, separators=(",", ":")).encode("utf8")
    stream.write(f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii"))
    stream.write(payload)
    stream.flush()


def serve():
    """Forward DAP, applying Scheme launch and presentation policies."""
    state = Presentation()
    lock = threading.Lock()
    process = subprocess.Popen(
        [sys.executable, "-m", "debugpy.adapter"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    )

    def forward_requests():
        # An unbuffered duplicate avoids a daemon thread holding the
        # interpreter's buffered stdin lock if the adapter exits first.
        try:
            with os.fdopen(os.dup(sys.stdin.fileno()), "rb", buffering=0) as stream:
                while (message := read_message(stream)) is not None:
                    with lock:
                        configure_launch(message)
                        state.request(message)
                    write_message(process.stdin, message)
        except (BrokenPipeError, OSError):
            pass
        except (EOFError, ValueError, KeyError) as error:
            print(f"ocotillo dap: {error}", file=sys.stderr)
        finally:
            with suppress(OSError):
                process.stdin.close()

    reader = threading.Thread(target=forward_requests, daemon=True)
    reader.start()
    try:
        while (message := read_message(process.stdout)) is not None:
            with lock:
                state.response(message)
            write_message(sys.stdout.buffer, message)
    except BrokenPipeError:
        pass
    finally:
        process.stdout.close()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
    return process.returncode
