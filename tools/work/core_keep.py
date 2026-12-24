#!/usr/bin/env python3
"""core-keep's one core: what the coordinator's session gets again when its context is cut, for every env. The shims
only carry the text: OpenCode's `.opencode/plugins/core-keep.js` pushes it to the summarizer at `compaction`, Claude
Code's `tools/work/claude_hook.py session-start` adds it to the context after a compaction or a resume.

python3 -I -X utf8 tools/work/core_keep.py push --env opencode|claude --session <id> [--agent <name>] [--source <s>]
        [--work <main tree's .work>]
    Prints the text; nothing for any session but the coordinator's (agent `coordinator`, or the session id in
    `<main tree>/.work/seat.json` `session` or `.work/watch/coordinator-id`, which the beat writes). Always exit 0.

The text, in order of right: the core (`docs/workflow/coordinator-core.md`), the checkpoint
(`.work/coordinator-now.md`) whole with a closing `core-keep: checkpoint end` line (it shows a copy cut short;
`compaction_proof.py` looks for it), the owner's last messages of this chat word for word (OpenCode: its database keeps
them whole, however often the chat was cut; WORDS bytes, newest kept first), the live state (`tools/work/core_state.py`, where the scale ships it) and the files
to read again. Each env's `cap` holds the whole text: the state goes first (one `state not pushed:` line naming its
command), then the checkpoint, whole or not at all (one `checkpoint not pushed:` line; it joins the re-read list).
  opencode: 51200 B. A summary that ends on its output-token limit fails the whole compaction (measured on a
    32000-token cap at ~2.07 B a token), so the push stays within 50 KB and the summarizer writes the rest in ~4 KB.
  claude: 10000 characters. Claude Code cuts a hook's added context near 10,000 (UNVERIFIED: its hooks docs, 2.1).
Each push logs its sizes to `<main tree>/.work/watch/core-keep.log`. A part that cannot be read becomes one
`... not read: <why>` line beside what was read; nothing here raises.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import contextlib
import json
import pathlib
import re
import sqlite3
import subprocess
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
from role_data import default_db, main_work  # noqa: E402

END = "core-keep: checkpoint end"
STATE_S = 12
GIT_S = 5  # within a shim's wait: Claude Code's hook gets 20 s (`settings.json`), OpenCode's 20 s
RESERVE = 400  # room kept for the one-line fallbacks
WORDS = 8192  # B of the owner's own messages
WORDS_S = 3  # s to read them; the shims wait 20 in all, the state takes up to 12
OURS = re.compile(r"<(system-reminder|background-result|task-notification)\b(?:(?!<\1\b).)*?</\1>", re.S)  # added to a message
KEY = re.compile(r"(sk-[A-Za-z0-9_-]{16,}|gh[a-z]_\w{20,}|github_pat_\w{20,}|hf_\w{20,}|AIza[\w-]{20,}|tvly-\w{12,}|\b[A-Fa-f0-9]{48,}\b)")
# The core alone let a coordinator run on the summary and skip its briefs (a project, 2026-12-09): the text ends with
# the files a compaction dropped, by full path, to read again before anything else (a project, 2026-12-16: "before
# any spawn" read as leave to do role work inline). The checkpoint joins them when it was not pushed whole.
AGAIN = ("docs/workflow/coordinator.md", "docs/workflow/coordinator-mistakes.md")
SUMMARIZER = ("core-keep: this is the coordinator's session. Begin the summary with the blocks below, copied verbatim "
              "and whole, every line, under `## Coordinator core`, `## Checkpoint`, `## The owner's last messages` and "
              "`## Live state`: they are its standing rules, its working rules and lessons, what the owner typed, and "
              f"where it stands. Keep the `{END}` line. Then "
              "write the rest of the summary in at most 4 KB (about 600 words): the checkpoint already holds the plan, "
              "so name only what happened since and what is next. End it with the block under `## First after this "
              "summary`, copied verbatim.")
ENVS = {
    "opencode": {"cap": 51200, "unit": "B", "size": lambda s: len(s.encode("utf-8")),
                 "why": "a longer summary fails the compaction", "first": "## First after this summary",
                 "head": lambda source: SUMMARIZER},
    "claude": {"cap": 10000, "unit": "characters", "size": len, "why": "Claude Code cuts a longer hook text",
               "first": "## First after this",
               "head": lambda source: (f"core-keep: this is the coordinator's session after a {source or 'restart'}: "
                                       "the blocks below are its standing rules, its checkpoint and where it stands; "
                                       "they hold over the summary above.")},
}


def read_or(path, what):
    try:
        return pathlib.Path(path).read_text(encoding="utf-8").replace("\r\n", "\n").strip()
    except OSError as e:
        return None if what is None else f"{what} not read: {path}: {e.strerror or e}"


def is_coordinator(agent, sid, work):
    if agent == "coordinator":
        return True
    try:
        seat = json.loads(read_or(work / "seat.json", None) or "{}").get("session", "")
    except (ValueError, AttributeError):
        seat = ""
    return bool(sid) and sid in (seat, read_or(work / "watch" / "coordinator-id", None))


def checkpoint(now, room, env):
    try:
        text = now.read_text(encoding="utf-8").replace("\r\n", "\n").strip()
    except OSError as e:
        return f"checkpoint not read: {now}: {e.strerror or e}"
    n, unit = env["size"](text), env["unit"]
    block = "\n".join([f"## Checkpoint (`{now}`, {n} {unit}, whole)", text, f"{END} ({now})"])
    if env["size"](block) <= room:
        return block
    return (f"checkpoint not pushed: {now} is {n} {unit}, over the {room} {unit} left of the {env['cap']} {unit} cap "
            f"({env['why']}); re-read it with the read tool")


def own_words(sid, room, db=None):
    """The owner's newest messages in chat `sid`, word for word, oldest first, in `room` bytes: OpenCode's input field
    stores `agents` with what a person types; a text a program sent comes without it. '' when there is none. Read from
    the newest back and only until `room` is full, WORDS_S at most: a long chat holds a gigabyte of pictures, and a shim
    that waits too long loses the checkpoint too."""
    head = "## The owner's last messages (word for word, newest last; each is answered or done, or it is next)"
    size, took, left, room = ENVS["opencode"]["size"], [], False, min(room, WORDS) - 200
    end = time.monotonic() + WORDS_S
    try:
        # not role_data.connect: it adds pi's sessions, 8 s on a database of some GB
        path = pathlib.Path(db or default_db()).resolve().as_uri() + "?mode=ro"
        with contextlib.closing(sqlite3.connect(path, uri=True, timeout=2)) as con:
            for at, data in con.execute("select time_created, data from session_message where session_id = ? and "
                                        "type = 'user' order by seq desc", (sid,)):
                data = json.loads(data)
                text = ((data.get("metadata") or {}).get("promptPolish") or {}).get("original") or data.get("text") or ""
                text = KEY.sub("[masked]", OURS.sub("", text)).strip()
                if "agents" in data and text:
                    text = f"**{time.strftime('%m-%d %H:%M', time.localtime(at / 1000))}** {text}"
                    if not took and size(text) > room:  # the newest alone is too long: its beginning, and that it was cut
                        text = text.encode("utf-8")[:max(room, 0)].decode("utf-8", "ignore") + " [cut here]"
                    elif size(text) + 2 > room:
                        left = True
                        break
                    took.append(text)
                    room -= size(text) + 2
                if time.monotonic() > end:
                    left = True
                    break
    except (OSError, sqlite3.Error, ValueError, AttributeError, TypeError) as e:
        return f"the owner's messages not read: {type(e).__name__}: {e}"[:300]
    return "\n\n".join([head, *(["(older ones are not here)"] if left else []), *reversed(took)]) if took else ""


def state(sid, work, root):
    script = root / "tools" / "work" / "core_state.py"
    if not script.is_file():
        return ""
    try:
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(script), "--session", sid, "--work", str(work)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=STATE_S)
    except subprocess.TimeoutExpired:
        return f"state not read: timeout {STATE_S} s"
    except OSError as e:
        return f"state not read: {e}"
    last = (done.stderr.strip().splitlines() or ["no output"])[-1].strip()[:160]
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else \
        f"state not read: exit {done.returncode}: {last}"


def log(work, entry):
    try:
        (work / "watch").mkdir(parents=True, exist_ok=True)
        with open(work / "watch" / "core-keep.log", "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), **entry}) + "\n")
    except OSError:
        pass  # the log is a measurement only; a compaction never waits on it


def push(env_name, agent, sid, root=ROOT, work=None, source="", db=None):
    """The text for the coordinator's session in env `env_name`; '' for any other session."""
    env, root = ENVS[env_name], pathlib.Path(root)
    work = pathlib.Path(work or main_work(root, GIT_S))
    if not is_coordinator(agent, sid, work):
        return ""
    now = work / "coordinator-now.md"
    size = lambda parts: sum(env["size"](p) + 2 for p in parts if p)
    head = [env["head"](source), "## Coordinator core", read_or(root / "docs/workflow/coordinator-core.md", "core")]
    first = lambda extra: (f"{env['first']}\n\nBefore any other step, read these again (a compaction dropped them; the "
                           "last one when it exists): " + ", ".join(f"`{p}`" for p in [*(root / a for a in AGAIN),
                                                                                         *extra]) + ".")
    cp = checkpoint(now, env["cap"] - size([*head, first([now])]) - RESERVE, env)
    whole = f"{END} (" in cp
    tail = first([] if whole else [now])
    said = own_words(sid, env["cap"] - size([*head, cp, tail]) - RESERVE, db) if env_name == "opencode" else ""
    st = state(sid, work, root)
    if st and size([st]) > env["cap"] - size([*head, cp, said, tail]):
        st = (f"state not pushed: {env['size'](st)} {env['unit']}, over the {env['cap']} {env['unit']} cap; run "
              f"`python3 -I -X utf8 {root / 'tools/work/core_state.py'} --session {sid} --work {work}`")
    text = "\n\n".join(p for p in [*head, cp, said, st, tail] if p)
    log(work, {"env": env_name, "session": sid, "total": env["size"](text), "checkpoint": env["size"](cp),
               "words": env["size"](said), "state": env["size"](st), "whole": whole})
    return text


def main(argv):
    p = argparse.ArgumentParser(prog="core_keep.py", description="the coordinator's text after a compaction")
    p.add_argument("cmd", choices=["push"])
    p.add_argument("--env", choices=sorted(ENVS), required=True)
    p.add_argument("--session", default="")
    p.add_argument("--agent", default="")
    p.add_argument("--source", default="")
    p.add_argument("--work", default=None)
    a = p.parse_args(argv)
    text = push(a.env, a.agent, a.session, ROOT, a.work, a.source)
    if text:
        sys.stdout.buffer.write((text + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
