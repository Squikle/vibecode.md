"""Runs an app's `up` and stays beside it: its log keeps a limit, and its end is written down, also long after the restart.

  keeper.py <id> <log> <end file> <command>

`up` ends: the end file gets {"id", "code", "s"} (s: seconds since its start). What `up` left running may go on printing: that is
still read, so it never waits for a reader, and still goes to the log until the next restart has a keeper of its own."""
import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

LIMIT = 256 * 1024


def add(out, said):
    """Into the open file `out`, which keeps the newest part, LIMIT at most."""
    if out.tell() + len(said) > LIMIT:
        out.seek(max(0, out.tell() - LIMIT // 2))
        keep = out.read()
        out.seek(0), out.truncate(), out.write(keep[keep.find(b"\n") + 1:])
    out.write(said)


def main(name, log, end, command):
    end, over, t0 = Path(end), threading.Event(), time.monotonic()
    app = subprocess.Popen(command, shell=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    def wait():
        code = app.wait()
        over.wait(1)  # its last words first: they are the reason
        temp = end.with_name(f"{end.name}.{os.getpid()}.tmp")
        temp.write_text(json.dumps({"id": name, "code": code, "s": round(time.monotonic() - t0)}), encoding="utf-8")
        for _ in range(100):
            try:
                return os.replace(temp, end)
            except PermissionError:  # Windows: somebody reads it now
                time.sleep(0.05)

    def mine():
        """`up` still works, or no later one has begun: that takes the end file away."""
        if app.poll() is None or not told.is_set():
            return True
        try:
            return json.loads(end.read_text(encoding="utf-8")).get("id") == name
        except (OSError, ValueError):
            return False

    told = threading.Event()
    waits = threading.Thread(target=lambda: (wait(), told.set()))
    waits.start()
    out = None
    with contextlib.suppress(OSError):
        out = open(log, "w+b", buffering=0)
    while said := os.read(app.stdout.fileno(), 65536):  # goes on when the log cannot be written: an app that nobody reads stands still
        with contextlib.suppress(OSError):
            if out and mine():
                add(out, said)
    over.set(), waits.join()


if __name__ == "__main__":
    main(*sys.argv[1:])
