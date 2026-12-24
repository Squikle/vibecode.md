"""By hand, after each OpenCode update, started like by_hand.py beside it. 3 to 6 minutes, no cost.
`guard/waits.js` in the second OpenCode of by_hand.py: its made-up model answers with each fault, for one chat and for
eight, also in the middle of an answer. A minute is a second here. Exit 1 when one line is red."""
import contextlib
import io
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `-I` leaves it off
import by_hand  # noqa: E402  it puts the core on the path
import common  # noqa: E402
from by_hand import check, engine, ended, one, until  # noqa: E402
from guard import waits  # noqa: E402

LIMIT = {"message": "You've hit your 5-hour limit", "type": "billing"}
PLUGIN = """import { plugin } from "../../tools/kit/guard/waits.js"
export default plugin({ minute: 1000, apart: 1500 })
"""


class Over(Exception):
    pass


class Shut(by_hand.Model):
    """`how(ask)`: None, or (status, error, headers), or (the text said before it, error)."""
    how = staticmethod(lambda ask: None)
    asked = []

    def do_POST(self):
        size = int(self.headers["content-length"])
        raw = self.rfile.read(size)
        ask = json.loads(raw)
        said = Shut.how(ask) if ask.get("tools") else None  # a title has none
        Shut.asked.append((time.monotonic(), ask, bool(said)))
        if not said:
            self.rfile = io.BytesIO(raw)
            return super().do_POST()
        with contextlib.suppress(OSError):
            self.send_response(said[0] if len(said) == 3 else 200)
            for name, value in {"content-type": "application/json" if len(said) == 3 else "text/event-stream",
                                **(said[2] if len(said) == 3 else {})}.items():
                self.send_header(name, value)
            self.end_headers()
            if len(said) == 3:
                self.wfile.write(json.dumps({"error": said[1]}).encode())
                return
            self.wfile.write(b"data: " + json.dumps({"id": "x", "object": "chat.completion.chunk", "model": "a", "choices": [
                {"index": 0, "delta": {"role": "assistant", "content": said[0]}, "finish_reason": None}]}).encode() + b"\n\n")
            self.wfile.flush()
            time.sleep(0.5)
            self.wfile.write(b"data: " + json.dumps({"error": said[1]}).encode() + b"\n\n")


def shut(status, error, seconds=None, model="a"):
    """The provider is closed for `model`: for `seconds`, which it says, else until it is opened. The seconds count from the
    first ask, so a chat that starts late on a full machine still meets the wall."""
    met = {}

    def how(ask):
        if ask["model"] != model:
            return None
        left = met.setdefault("end", time.monotonic() + (seconds or 1e6)) - time.monotonic()
        return None if left < 0 else (status, error, {"retry-after-ms": str(max(1, round(1000 * left)))} if seconds else {})
    Shut.how = staticmethod(how)


def opened():
    Shut.how = staticmethod(lambda ask: None)


def start(name, text="hello", model="fake/a"):
    return engine.start("builder", name, text, text, model, "high")


def kit(*argv):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        waits.main(["waits", *argv])
    return out.getvalue()


def record(sid):
    return common.read(common.work() / f"kit/waits/{sid}.json")


def held(sid):
    return until(lambda: (r := record(sid)) and r["until"] and r["until"] > time.time() * 1000)


def done(sid, seconds=40):
    return bool(until(lambda: (s := one(sid)) and not s["busy"] and "outcome" in ended(sid), seconds)) and json.loads(ended(sid))["outcome"]


def talk(sid):
    return [(m["who"], m["text"]) for m in engine.messages(sid)]


def seen(text):
    return [ask for _, ask, _ in Shut.asked if text in json.dumps(ask["messages"])]


def up():
    return until(lambda: any(p.get("id") == "waits" and p.get("status", "active") == "active" for p in engine._api("GET", "/api/plugin" + engine._here()) or []), 30)


def checks(project):
    check("the plugin stands", bool(up()))
    for name, case, how in (("busy", "busy", (429, {"message": "Too many requests", "type": "rate_limit_error"}, 5)),
                      ("overloaded", "busy", (529, {"message": "Overloaded"}, 5)), ("limit", "limit", (402, LIMIT, 6))):
        shut(*how)
        sid = start(name)
        check(f"{name}: on record", (until(lambda: record(sid)) or {}).get("case"), case)  # until the chat's next turn
        check(f"{name}: goes on by itself, one text and one answer", (done(sid), talk(sid)), ("succeeded", [("code", "hello"), ("agent", "done")]))
    for name, how, step in (("signed out", (401, {"message": "signed out"}), "sign in to fake"), ("no credit", (402, {"message": "Payment required"}), "add credit at fake"),
                            ("model gone", (404, {"message": "The model `a` does not exist"}), "pick another model")):
        shut(*how)
        sid = start(name)
        check(f"{name}: ends, and never waited", (done(sid), record(sid)["until"]), ("failed", None))
        check(f"{name}: `kit waits` says the one step", step in kit())
        opened()
        engine.send(sid, "go on", "k2")
        until(lambda: len(talk(sid)) > 2)
        check(f"{name}: afterwards it reads both texts", (done(sid), all(x in json.dumps(Shut.asked[-1][1]["messages"]) for x in ("hello", "go on"))), ("succeeded", True))
        check(f"{name}: and is off the list", sid in kit(), False)
    shut(400, {"message": "a new kind of fault"})
    sid = start("unknown")
    check("a fault it does not know: as without it", (done(sid), record(sid)), ("failed", None))

    walls = iter((("half an ans", {**LIMIT, "code": "insufficient_quota", "type": "insufficient_quota"}),))
    Shut.how = staticmethod(lambda ask: next(walls, None))
    sid = start("middle")
    check("in the middle of an answer: on record", bool(held(sid)) and record(sid)["case"], "limit")
    kit("go", sid)
    check("let go, it finishes, and the half answer is not sent along", (done(sid), any("half an ans" in json.dumps(a["messages"]) for a in seen("hello"))),
          ("succeeded", False))
    (project / "a.txt").write_text("the file\n")
    walls = iter((None, (402, LIMIT, {"retry-after": "3"})))
    Shut.how = staticmethod(lambda ask: next(walls, None))
    sid = start("tool", 'CALL read {"path": "a.txt"}')
    check("after a tool: goes on, the tool ran once", (done(sid), sum(m["role"] == "tool" for m in Shut.asked[-1][1]["messages"])), ("succeeded", 1))

    shut(402, LIMIT, 90)  # to start eight takes 5 to 15 s, on a full machine over 30
    began, some = time.monotonic(), [start(f"n{i}", f"text {i}.") for i in range(8)]
    check("eight wait", bool(until(lambda: kit().startswith("WAITS 8 for fake"))))
    print("   ", "\n    ".join(kit().splitlines()[:4]))
    check("eight wait, all at work for the tick", [one(s)["busy"] for s in some], [True] * 8)
    check("each ends well", [done(s, 150) for s in some], ["succeeded"] * 8)
    good = sorted(next(t for t, ask, no in Shut.asked if not no and t > began and f"text {i}." in json.dumps(ask["messages"])) for i in range(8))
    gaps = [round(b - a, 1) for a, b in zip(good, good[1:])]
    check(f"one after the other, first after {good[0] - began:.1f} s, then {gaps}", all(t - began >= 90 + 1.5 * i - 0.5 for i, t in enumerate(good)))
    check("one text and one answer each", [talk(s) for s in some], [[("code", f"text {i}."), ("agent", "done")] for i in range(8)])

    shut(402, LIMIT, 1e12)
    sid = start("far")
    check("an end that cannot be is not believed", bool(held(sid)) and record(sid)["until"] < 1000 * time.time() + 9e5, True)
    opened()
    kit("go", sid)
    check("and it goes on", done(sid), "succeeded")

    shut(402, LIMIT, 900)
    sid = start("stop")
    held(sid)
    engine._api("POST", f"/api/session/{sid}/interrupt", {})
    check("Stop ends a wait of 15 minutes", (done(sid), talk(sid)[0]), ("interrupted", ("code", "hello")))
    check("and its record", bool(until(lambda: record(sid) is None)))
    sid = start("other model")
    held(sid)
    before = len(Shut.asked)
    engine._api("POST", f"/api/session/{sid}/model", {"model": {"providerID": "fake", "id": "b"}})
    kit("go", sid)
    check("another model by hand while it waits: the same text goes there", (done(sid), Shut.asked[-1][1]["model"], len(Shut.asked) - before), ("succeeded", "b", 1))

    some = [start("again 1", "first."), start("again 2", "second.")]
    [held(s) for s in some]
    since = [record(s)["since"] for s in some]
    common.write(project / "tools/kit/guard/waits.js", common.read(project / "tools/kit/guard/waits.js") + "// new\n")
    time.sleep(4)
    check("a new waits.js while two wait: they still are at work", ([one(s)["busy"] for s in some], bool(up())), ([True, True], True))
    kit("go", some[0])
    check("and one that is let go then asks again, and waits again", (bool(until(lambda: len(seen("first.")) == 2)), bool(held(some[0]))), (True, True))
    common._kill_tree(servers[-1])
    by_hand.server(project.parent)
    check("a restart: both ask, meet the wall and wait again", bool(until(lambda: kit().startswith("WAITS 2"), 40)))
    check("since when, is kept", [record(s)["since"] for s in some], since)
    opened()
    kit("go")
    check("let go, both end well", [done(s) for s in some], ["succeeded"] * 2)
    check("their texts are there once", [[t for who, t in talk(s) if t in ("first.", "second.")] for s in some], [["first."], ["second."]])
    check("no other provider was asked", {ask["model"] for _, ask, _ in Shut.asked} <= {"a", "b"})
    raise Over


servers, start_server = [], by_hand.server


def server(home):
    """by_hand's, with the plugin in the project before it starts."""
    for name in ("waits.js", "root.mjs"):
        if not (home / "project/tools/kit/guard" / name).is_file():
            common.write(home / "project/tools/kit/guard" / name, common.read(common.HERE / "guard" / name))
    common.write(home / "project/.opencode/plugins/waits.js", PLUGIN)
    common.write(home / "config/opencode/service.json", {"password": "probe"})
    servers.append(start_server(home, "--service"))  # as the owner's runs: only such a one takes chats up again
    return servers[-1]


if __name__ == "__main__":
    by_hand.Model, by_hand.checks, by_hand.server = Shut, checks, server
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        try:
            by_hand.main(Path(folder).resolve())
        except Over:
            pass
        finally:
            for proc in servers:
                common._kill_tree(proc)
    sys.exit(1 if by_hand.red else 0)
