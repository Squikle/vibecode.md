"""`kit restart` on a real OpenCode, a second one with a home and a port of its own: `python restart/tests/by_hand.py`, about 4 minutes.
No model is paid. What it leaves running: nothing."""
import json
import os
import shutil
import signal
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from second import CORE, Second, common, engine, git, kit, until  # noqa: E402
from scratch import room  # noqa: E402

kit.PARTS.setdefault("restart", "restart")
kit.built()
from restart import restart, tool  # noqa: E402

GUARD = 'export default { id: "%s", setup() {} }\n'
WORDS = "restart OpenCode now, please"
AGAIN = "The server restarted while you were working"  # OpenCode's own word to a turn it takes up
red = []


def check(what, got, want=True):
    print(f"{'ok ' if got == want else 'RED'} {what}{'' if got == want else f': {got!r}, not {want!r}'}", flush=True)
    red.extend([what] * (got != want))


def stage():
    return (common.read(restart._file()) or {}).get("stage")


def kit_in(project):
    """This code in a project, as its commands run there."""
    shutil.copytree(CORE, project / "tools/kit", ignore=shutil.ignore_patterns("tests", "__pycache__"))
    text = (CORE / "kit.py").read_text(encoding="utf-8")
    if '"restart": "restart"' not in text:
        common.write(project / "tools/kit/kit.py", text.replace("PARTS = {\n", 'PARTS = {\n    "restart": "restart",\n'))
    for name in engine.GUARDS:
        common.write(project / f"tools/kit/guard/{name}.js", GUARD % name)
        common.write(project / f".opencode/plugins/{name}.js", (CORE / "deploy/stub.js").read_text(encoding="utf-8").replace("GUARD", name))
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "kit")


def after(second, sid):
    """What was said to the session by code: OpenCode's own word, and the kit's."""
    said = [text for text in second.told(sid) if not text.startswith("<background-result")]
    return sum(AGAIN in text for text in said), sum(text.startswith("OpenCode restarted at") for text in said)


def main(home):
    second = Second(home, prepare=kit_in)

    def shell(seconds, **more):
        return "CALL shell " + json.dumps({"command": second.sleep(seconds), **more})
    try:
        check("the guards stand", until(lambda: not engine.guards(), 60))
        second.new("ses_idle", "hello")
        second.new("ses_turn", shell(301, timeout=400000))
        second.new("ses_far", shell(302, timeout=400000), "two")
        second.new("ses_waits", shell(303, background=True), "two")
        second.new("ses_short", shell(20, background=True))  # ends by itself before the cut
        second.new("ses_boss", WORDS, metadata={"kit": {"role": "coordinator"}})
        check("two are at work", until(lambda: {"ses_turn", "ses_far"} == {*(engine._api("GET", "/api/session/active") or {})}))
        until(lambda: len(tool.cut()) == 4)
        listed = tool.cut()
        there = {x["id"]: (x["project"], bool(x["works"]), len(x["jobs"])) for x in listed}
        check("what it would cut, by project", there, {"ses_turn": ("one", True, 0), "ses_far": ("two", True, 0), "ses_waits": ("two", False, 1), "ses_short": ("one", False, 1)})

        was = second.server()
        python = f'{"& " * common.WIN}"{Path(sys.executable).as_posix()}" -I -X utf8 tools/kit/kit.py'
        engine._api("POST", "/api/session/ses_boss/prompt", {"text": "CALL shell " + json.dumps({"command": f'{python} restart --in 1 --words "{WORDS}"'})})
        check("asked in the coordinator's chat", until(lambda: stage() == "asked"))
        if not stage():  # refused, so there is nothing to look at
            print("kit restart answered:", second.answered("ses_boss"), flush=True)
            return True
        check("done", until(lambda: stage() == "done", 240))
        print("log:", restart._file("restart.log").read_text(encoding="utf-8").strip(), flush=True)
        now = second.server()
        check("one other server on the same port", (now["id"] != was["id"], now["pid"] != was["pid"], now["url"]), (True, True, was["url"]))
        check("all came to an end", until(lambda: engine._api("GET", "/api/session/active") == {}, 60))
        check("each once: OpenCode's word, the kit's", {sid: after(second, sid) for sid in ("ses_idle", "ses_turn", "ses_far", "ses_waits", "ses_boss")},
              {"ses_idle": (0, 0), "ses_turn": (1, 1), "ses_far": (1, 1), "ses_waits": (0, 1), "ses_boss": (0, 1)})
        check("which of the commands on the list the restart cut", {x["id"]: len(tool.hit(x["id"], x["calls"], False) or []) for x in listed},
              {"ses_turn": 1, "ses_far": 1, "ses_waits": 1, "ses_short": 0})
        check("which command ended", any(x.startswith("OpenCode restarted at") and "sleeper.py\" 303" in x for x in second.told("ses_waits")))
        print("programs of cut commands that still run:", [n for n in (301, 302, 303) if second.still_runs(n)], flush=True)

        # Killed half-way, and asked again.
        os.environ["OPENCODE_SESSION_ID"] = "ses_boss"
        pids, detach = [], common.detach
        common.kit_cmd = lambda: [sys.executable, "-I", "-X", "utf8", str(home / "one/tools/kit/kit.py")]
        common.detach = lambda *args, **more: pids.append(detach(*args, **more))
        for name, at in (("before the cut", "asked"), ("in the cut", "cutting"), ("while it tells", "telling")):
            engine._api("POST", "/api/session/ses_turn/prompt", {"text": shell(311, timeout=400000)})
            engine._api("POST", "/api/session/ses_waits/prompt", {"text": shell(312, background=True)})
            words = f"once more, {name}"
            second.types("ses_boss", words)
            until(lambda: sorted((x["id"], bool(x["works"])) for x in tool.cut()) == [("ses_turn", True), ("ses_waits", False)])
            before, was = {sid: after(second, sid) for sid in ("ses_turn", "ses_waits", "ses_boss", "ses_idle", "ses_far")}, second.server()["id"]
            restart.ask(0, words)
            if at == "asked":
                time.sleep(0.2)
            else:
                end = time.monotonic() + 60
                while stage() != at and time.monotonic() < end:
                    time.sleep(0.02)
            print(f"killed {name}: stage {stage()}", flush=True)
            os.kill(pids[-1], signal.SIGTERM)
            until(lambda: not common.locked("restart"), 10)
            until(tool.answers, 60)
            seen = second.server()["id"]
            restart.ask(0, words)
            check(f"killed {name}: done", until(lambda: stage() == "done", 200))
            until(lambda: engine._api("GET", "/api/session/active") == {}, 60)
            check(f"killed {name}: restarted once", (second.server()["id"] != was, seen == was or second.server()["id"] == seen), (True, True))
            got = {sid: tuple(b - a for a, b in zip(before[sid], after(second, sid))) for sid in before}
            check(f"killed {name}: each once", got, {"ses_turn": (1, 1), "ses_waits": (0, 1), "ses_boss": (0, 1), "ses_idle": (0, 0), "ses_far": (0, 0)})

        # It does not come up: another program has the port.
        shown, restart.show, restart.UP_S = [], lambda path: shown.append(path.read_text(encoding="utf-8")), 15
        common.detach = lambda *_, **__: None
        engine._api("POST", "/api/session/ses_waits/prompt", {"text": shell(321, background=True)})
        second.types("ses_boss", "and one that fails")
        until(lambda: [(x["id"], x["works"]) for x in tool.cut()] == [("ses_waits", "")])
        restart.ask(0, "and one that fails")
        with socket.socket() as taken:
            taken.bind(("127.0.0.1", 0))
            taken.listen()
            second.oc("service", "set", "port", str(taken.getsockname()[1]))
            begun = time.monotonic()
            check("it says that it failed", (restart.job(), stage(), len(shown)), (1, "failed", 1))
            print(f"after {time.monotonic() - begun:.0f} s on the screen:\n{shown[0] if shown else ''}", flush=True)
            check("no server is left trying", second.oc("service", "status"), "stopped")
        second.oc("service", "set", "port", str(second.port))
        second.oc("service", "start")
        until(tool.answers)
        waits = after(second, "ses_waits")
        check("started by the owner, then finished", (restart.ask(0, "and one that fails"), restart.job(), stage()), (0, 0, "done"))
        check("who waited is told", after(second, "ses_waits"), (waits[0], waits[1] + 1))
    finally:
        second.stop()
        check("nothing is left", second.oc("service", "status"), "stopped")
    print(f"RED {len(red)}: {'; '.join(red)}" if red else "ALL OK")
    return bool(red)


if __name__ == "__main__":
    with room() as home:
        code = main(home)
    sys.exit(code)
