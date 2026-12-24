"""Where the browser of a walk really goes: to the copy, and nowhere else on this machine. What is meant for the copy passes through here
and its time is noted, so that a walk can tell which test was there. What is meant for the owner's app or any other server of this
machine lands in a trap and gets a page that says so. That holds whoever names the address: a step, a helper, the runner's settings, or
the copy when it sends the browser on. It imports nothing of the kit.

It works for Chromium that a Node program starts (Playwright, Puppeteer) by itself. Another runner starts its Chromium with
`--host-resolver-rules=` and the text in WALK_RULES. A browser without these rules is one that nobody saw at the copy."""
import contextlib
import os
import re
import socket
import socketserver
import threading
import time
from pathlib import Path

PAGE = "This is not the app. A step of the walk went to another server on this machine than the copy, and was stopped here."
# This machine, as an address may spell it; walk_door.cjs gets the same list. A name of the `hosts` file is not in it.
LOCAL = ("localhost", "*.localhost", "localhost.", "*.localhost.", "127.*", "0.0.0.0", "::", "::1", "::ffff:*", "host.docker.internal")


class Door:
    """`with Door(<the owner's port>, <the host in his address>) as door`: `door.env(<file>, copy.url, copy.port2)` for a runner. Then
    `door.came` has the times at which its browser asked the copy for something, `door.went` what it wanted elsewhere: [request, port]."""

    def __init__(self, own, name=None):
        self.own, self.came, self.went = own, [], []
        self.here = list(dict.fromkeys(x.lower() for x in (*LOCAL, *_names(), name) if x))
        self.trap, self.copy, self.second = _Server(_Stop, self.went), _Server(_Pass, self.came), _Server(_Pass, [])

    def __enter__(self):
        return self

    def __exit__(self, *_):
        for one in (self.trap, self.copy, self.second):
            one.shutdown(), one.server_close()

    def env(self, loose, url, port2=None):
        """`loose`: a file that is there afterwards when a browser was started that knows no such rules."""
        host, port = re.fullmatch(r"http://\[?(.+?)\]?:(\d+)", url).groups()
        rules, ports, six = [], {self.trap.port}, lambda x: f"[{x}]" if ":" in x else x
        for relay, to in ((self.copy, int(port)), (self.second, port2)):  # Chromium takes the first rule that fits
            if to:
                relay.to, ports = (host, to), ports | {to, relay.port}
                rules += [f"MAP {six(x)}:{to} 127.0.0.1:{relay.port}" for x in self.here]
        if self.own not in (80, 443):  # these ports are the whole internet's
            rules.append(f"MAP *:{self.own} 127.0.0.1:{self.trap.port}")
        rules += [f"MAP {x} 127.0.0.1:{self.trap.port}" for y in self.here for x in ((y, f"[{y}]:*") if ":" in y else (y,))]
        node = f'--require "{(Path(__file__).resolve().parent / "walk_door.cjs").as_posix()}"'
        return {"WALK_RULES": ",".join(rules), "WALK_LOOSE": str(loose), "WALK_OWN": str(self.own), "WALK_TRAP": str(self.trap.port), "WALK_PORTS": ",".join(map(str, sorted(ports))),
                "WALK_HERE": ",".join(self.here), "NODE_OPTIONS": f"{os.environ.get('NODE_OPTIONS', '')} {node}".strip()}


def _names():
    """This machine's own name and its address in the network. Nothing is sent, and no name server is asked."""
    found = [socket.gethostname(), socket.gethostname() + "."]
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))
        found.append(s.getsockname()[0])
    return [x for x in found if re.fullmatch(r"[\w.-]+", x)]


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads, request_queue_size = True, 128

    def __init__(self, handler, notes):
        super().__init__(("127.0.0.1", 0), handler)
        self.port, self.notes, self.to = self.server_address[1], notes, None
        threading.Thread(target=self.serve_forever, args=(0.1,), daemon=True).start()

    def handle_error(self, *_):
        """A browser that hangs up is no news."""


class _Stop(socketserver.StreamRequestHandler):
    timeout = 5

    def handle(self):
        came = ["it was no web request", None]  # counted at once: a file of steps may end before the first line is read
        self.server.notes.append(came)
        asked = self.rfile.readline(4096).decode("latin-1").split()
        if len(asked) == 3 and asked[2].startswith("HTTP/"):
            came[0] = f"{asked[0]} {asked[1]}"
            while line := self.rfile.readline(4096).decode("latin-1").strip():
                if found := re.fullmatch(r"(?i)host:\s*(?:\[.*\]|[^:]*)(?::(\d+))?", line):
                    came[:] = f"{came[0]} at {line[5:].strip()}", int(found[1] or 80)
            self.wfile.write(f"HTTP/1.1 421 Misdirected Request\r\nContent-Type: text/plain\r\nContent-Length: {len(PAGE)}\r\nConnection: close\r\n\r\n{PAGE}".encode())


class _Pass(socketserver.BaseRequestHandler):
    def handle(self):
        host, port = self.server.to
        there = None
        for at in dict.fromkeys((host, "127.0.0.1", "::1")):  # a second server may listen at the other kind of address
            with contextlib.suppress(OSError):
                there = socket.create_connection((at, port), 5)
                break
        if there is None:
            return
        with there:
            for one in (there, self.request):
                one.settimeout(None)
                one.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            back = threading.Thread(target=_pour, args=(there, self.request), daemon=True)
            back.start()
            _pour(self.request, there, self.server.notes)
            back.join()


def _pour(source, to, notes=None):
    with contextlib.suppress(OSError):
        while data := source.recv(65536):
            if notes is not None:
                notes.append(time.time())
            to.sendall(data)
    with contextlib.suppress(OSError):
        to.shutdown(socket.SHUT_WR)
