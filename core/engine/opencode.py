"""OpenCode as the engine. What happened is read from its database, read-only: a session's 2,000 messages take 10 ms.
Who works right now, and every change, is asked of its server. `README.md` lists the traps."""
import base64
import contextlib
import ctypes
import datetime
import hashlib
import http.client
import json
import os
import re
import shlex
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

import common
from engine import said, turns

OWN = {"guarded": [".opencode/plugins/", "opencode.json", "opencode.jsonc"], "generated": [".opencode/agents/", ".opencode/opencode.jsonc"]}
# What OpenCode loads by itself, from each folder on the way up from where it was started: roles, commands, skills, plugins, settings,
# also from `agent/`, `command/` and `mode/` (seen in 2.6.6). The review level reads it.
LOADS = [*(at + x for x in ("opencode.json", "opencode.jsonc") for at in ("", "*/")), ".opencode/", "*/.opencode", "*/.opencode/*"]
NAMES, FILE, UNREAD = ("opencode.json", "opencode.jsonc"), "{file:", "what cannot be read"
ENV = re.compile(r"\{env:[^}]+\}")
# What a project may set without a question (`unasked`): these keys whole, and those that the older kit wrote, at its own value.
PLAIN = ("$schema", "compaction", "tool_output", "permission", "permissions", "model")
OLDER = {"instructions": [".opencode/owner-profile.md"], "agent": {"general": {"permission": {"skill": {"*": "deny"}}}}, "experimental": {"subagent_depth": 2}}
OURS = "ses_kit"
BUFFER = "30%"  # of a model's `input` limit stays free: 500,000 is shortened at 350,000
# OpenCode lists some Claude models by a short name only, and some with a smaller window; the smaller of window and `input` counts.
WINDOW, BLANK = 1_000_000, 200_000  # BLANK: the window of a model that OpenCode knows from a settings file alone
CLAUDE = {"capabilities": {"tools": True, "input": ["text", "image", "pdf"], "output": ["text"]},
          "variants": [{"id": x, "settings": {"effort": x}} for x in ("low", "medium", "high", "xhigh", "max")]}
LEVELS = 3  # how many sessions deep a child may start a child: `roles.py` asks for no more
GUARDS = ("git-guard", "outside", "key-wall")  # nothing else stands between a shell command and the project
ANSWER_S = 60  # for one question to the server
SETTLE_S = 5  # just after a server start the first answers list nothing of the project
GUARDS_S = 20  # its plugins take longer: 12.6 s were seen with the processor at 68 %, and a restart begins that anew
EVERY = "5 minutes"
# The last line that fits wins. An action no line names falls to the owner's own `ask`, and nobody is there to answer.
OPEN = [("*", "*", "allow")]
# `*_*`: the tools of every MCP server, `<server>_<tool>`, whichever servers this machine has.
SHUT = [("*_*", "*", "deny"), ("external_directory", "*", "allow"),
        # `question`: its pop-up holds the turn until somebody clicks, and at night nobody does. A question is a reply, or `kit ask`.
        *((tool, "*", "deny") for tool in ("skill", "execute", "classify", "question")),
        *(("read", path, say) for say in ("deny", "allow") for path in json.loads((common.HERE / "roles/login_files.json").read_text(encoding="utf-8"))[say])]


class _Gone(common.Refused):
    """The session does not exist."""


class _SaidNo(common.Refused):
    """OpenCode answered, and did not do it."""


def _exe():
    found = shutil.which("opencode") or common.refuse("no `opencode` on the path", "ask the owner to install OpenCode", 2)
    if common.WIN and found.lower().endswith((".cmd", ".bat")):
        # `cmd.exe` would run what stands behind a `&` in a message, so call the program behind npm's launcher.
        launcher, found = found, Path(found).parent / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe"
        if not found.is_file():
            common.refuse(f"{launcher} is a batch file with no {found} behind it: a message could run as a command",
                          "ask the owner first, as all their projects use this OpenCode: npm install -g @opencode/cli, or put the folder of opencode.exe first on the path", 2)
    return [str(found)]


def _service_file():
    state = Path(os.environ.get("XDG_STATE_HOME") or "")
    return (state if state.is_absolute() else Path.home() / ".local/state") / "opencode/service.json"


def registered():
    """(where OpenCode writes down its background server, what stands there: `id`, `url`, `pid`, `password`). The file may outlive the server."""
    return (file := _service_file()), common.read(file) or {}


def _temp_folders():
    """Those that a variable names, and the system's own beside them: a child may have been given another one, as by `kit prove`."""
    windows = [Path(at) / below for at, below in ((os.environ.get("LOCALAPPDATA"), "Temp"), (Path.home(), "AppData/Local/Temp"), (os.environ.get("SYSTEMROOT"), "Temp")) if at]
    named = [Path(at) for name in ("TMPDIR", "TEMP", "TMP") if (at := os.environ.get(name))]
    return [at for at in (*named, *(windows if common.WIN else map(Path, ("/tmp", "/var/tmp", "/var/folders")))) if at.is_absolute() and at != Path(at.anchor)]  # the last: macOS


def _on_disk(folders):
    """The folders as the disk knows them: in another case, by a short name, over a link and as `/private/tmp` for `/tmp` one is the same."""
    out = set()
    for folder in folders:
        with contextlib.suppress(OSError):  # it is not there
            one = os.stat(folder)
            out.add((one.st_dev, one.st_ino) if one.st_ino else os.path.normcase(os.path.realpath(folder)))  # some disks of a network number nothing
    return out


def _above(path):
    """`path` and each folder above it, for `_on_disk`."""
    return _on_disk(((at := Path(path).resolve()), *at.parents))


def _projects():
    """The folders this call is made for. A kit without a hidden folder may stand in a worktree, whose main checkout lies elsewhere: both count."""
    if common.HOME or common.FOR:
        return [common.FOR or common.HOME]
    with contextlib.suppress(common.Refused):
        return [common.home(), Path.cwd()]
    return [Path.cwd()]


def refuse_from_temp():
    """A test or a throwaway copy lies in the temp folder, and the server that its home names is the one the owner works in: it is neither asked nor started
    from there. One whose own home lies in the same temp folder is made up too."""
    temps = _on_disk(_temp_folders()) - _above(_service_file())
    for at in _projects():
        if temps & _above(at):
            common.refuse(f"{at} lies in the temp folder, and from there nothing reaches the OpenCode that the owner works in",
                          'a copy to try things in: "engine": "fake" in its .kit/kit.json; tests: kit selftest <part>; a real project: move it out of the temp folder', 2)


def lives():
    """What stands there while that server's process lives, else None. A slow one lives too."""
    from app.commands import born
    with contextlib.suppress(common.Refused, OSError, KeyError, TypeError, ValueError):  # a file that nobody can read names none
        file, server = registered()
        if began := born(server["pid"]):
            at = int(began) / 1e7 - 11644473600 if common.WIN else time.mktime(time.strptime(began, "%a %b %d %H:%M:%S %Y"))
            return server if at <= file.stat().st_mtime else None  # a later one has its number now


def _ask(server, method, path, said):
    """The answer, in the form of a command's. Its password goes to that server alone: to an address of this machine, past any proxy, after no redirect."""
    try:
        at = urlsplit(server["url"])
        host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(at.hostname, at.hostname)
        with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET) as s:
            s.bind((host, 0))  # fails for an address of another machine
        login = base64.b64encode(f"opencode:{server.get('password') or ''}".encode()).decode()
        with contextlib.closing(http.client.HTTPConnection(host, at.port, timeout=ANSWER_S)) as line:
            line.request(method, path, said, {"Authorization": f"Basic {login}", "Content-Type": "application/json"})
            got = line.getresponse()
            text = got.read().decode("utf-8", "replace")
    except (OSError, http.client.HTTPException, KeyError, ValueError, TypeError, AttributeError) as e:  # the last four: a file with no address, or an odd one
        common.refuse(f"OpenCode runs and gave no answer to {method} {path.partition('?')[0]}: {e}", "it is slow or hangs, and was left alone: try again" if method == "GET" else
                      "what was asked may be done all the same: look before you ask it again", 2)
    return subprocess.CompletedProcess(path, 0 if got.status < 300 else got.status, text, "" if got.status < 300 else f"\nHTTP {got.status} {got.reason}")


def _api(method, path, body=None):
    """`opencode api` only starts a closed OpenCode: one that does not answer it for 6 s it ends, with all that runs there, and starts another."""
    refuse_from_temp()
    said, end = None if body is None else json.dumps(body), time.monotonic() + ANSWER_S
    while True:
        done = _ask(server, method, path, said) if (server := lives()) else common.run([*_exe(), "api", method, path, *([] if said is None else ["-d", said])], ANSWER_S)
        if '"service_st' not in done.stdout or not done.returncode or time.monotonic() > end:  # `service_starting`, `service_stopping`: it did nothing yet
            break
        time.sleep(0.5)
    try:
        out = json.loads(done.stdout.strip() or "{}")
    except ValueError:
        out = None
    if done.returncode or not isinstance(out, (dict, list)) or "_tag" in out or "error" in out:  # an error may exit 0
        text = (done.stdout + done.stderr).strip()
        if "SessionNotFound" in text or "AutomationNotFound" in text:
            raise _Gone(f"no {'timer' if path.startswith(AUTO) else 'session'} at {path}", "start it again", 2)
        raise _SaidNo(f"opencode api {method} {path.partition('?')[0]}: {text[:300]}", "is OpenCode running?", 2)
    return out if isinstance(out, list) else out.get("data")


def _here():
    return f"?location%5Bdirectory%5D={quote(_folder(), safe='')}"


def _folder():
    """Where the chats open. OpenCode loads the settings around a folder as soon as a call names it, so each such call asks here. Until our
    own settings lie in the hidden folder nothing denies the project's plug-ins and MCP servers: a call names an empty folder."""
    if (at := common.place(True)) and not (at / OWN["generated"][1]).is_file():
        return _nowhere()
    for file, rows in unasked():
        common.refuse(f"{common.seen(file)} sets {common.seen(', '.join(key for key, *_ in rows))}: that can run programs or send the chats elsewhere, and the owner did not say yes to it",
                      f"the owner types `vibecode` in {common.place()}, in a terminal, and answers there")
    return str(common.home())


def _nowhere():
    """An empty folder outside every project, one for all."""
    (at := Path.home() / ".vibecode-empty").mkdir(exist_ok=True)
    return str(at)


@contextlib.contextmanager
def database():
    """OpenCode's database, read-only: any write fails."""
    data = Path(os.environ.get("XDG_DATA_HOME") or "")  # a relative one is invalid by its own standard
    path = (data if data.is_absolute() else Path.home() / ".local" / "share") / "opencode" / "opencode.db"
    if not path.is_file():
        common.refuse(f"no OpenCode database at {path}", "start OpenCode once", 2)
    with contextlib.closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        db.row_factory = sqlite3.Row
        yield db


def _iso(ms):
    return datetime.datetime.fromtimestamp(ms / 1000).isoformat(timespec="seconds")


def ms(iso):
    """A time of this module as the database holds it."""
    return datetime.datetime.fromisoformat(iso).timestamp() * 1000


def _ours():
    """The first worktrees a chat of this project may work in: the project's own, and the hidden folder, where each chat is opened."""
    return {common.main_tree(common.place()), common.home()}


def lanes():
    """The folders that hold this project's lanes, the removed ones too: in the hidden folder, and beside a repository, where they lay before there was one."""
    return {common.home() / "jobs", *(Path(f"{x}-wt") for x in _ours())}


def _in_project(folder, main):
    try:
        return common.main_tree(folder) in main
    except (common.Refused, OSError):  # a folder that is gone, or of no repository
        return False


_db, _ms = database, ms  # the names `core/find/` used before; they go once it uses the others


def _place(folder, main):
    """`own`, `other` (a repository that is not this one), `none` (no repository) or `gone`."""
    if _in_project(folder, main):
        return "own"
    if not Path(folder).is_dir():  # a lane that is removed: still ours
        return "own" if lanes() & {*Path(folder).resolve().parents} else "gone"
    with contextlib.suppress(common.Refused, OSError):
        return "other" if common.root(folder) else "none"
    return "none"


def chats(db):
    """(every chat of this project, how many children were left out because their folder is gone and nobody can tell whose
    they are). `db`: from `database()`. Unlike `sessions()` it needs no server and has no limit in time. Its folders are
    the repository, its worktrees and the lanes that are removed. A child that works in no repository belongs to its
    parent; a chat in another repository is never listed."""
    rows = {r["id"]: r for r in db.execute("select id, parent_id, directory, title, agent, metadata from session_v2")}
    main = _ours()
    place, known = {folder: _place(folder, main) for folder in {r["directory"] for r in rows.values()}}, {}

    def of(sid, depth=0):
        if sid not in rows or depth > 50:
            return "none"
        if sid not in known:
            known[sid] = here = place[rows[sid]["directory"]]
            if here in ("none", "gone"):
                above = of(rows[sid]["parent_id"], depth + 1)
                known[sid] = above if here == "none" else "lost" if above in ("own", "lost") else "gone"
        return known[sid]
    out = [{"id": sid, "parent": r["parent_id"], "folder": r["directory"], "title": r["title"], "ours": sid.startswith(OURS),
            "role": (json.loads(r["metadata"] or "{}").get("kit") or {}).get("role") or r["agent"]}
           for sid, r in rows.items() if of(sid) == "own"]
    return out, sum(where == "lost" for where in known.values())


def sessions(since_h=24):
    busy = _api("GET", "/api/session/active") or {}  # before the database: a turn that starts in between is just young
    shells = {}  # of each chat with a command that runs: when the newest output came of one it stands and waits for
    for s in _api("GET", "/api/shell" + _here()) or []:
        about = s.get("metadata") or {}
        shells[about.get("sessionID")] = max(shells.get(about.get("sessionID"), 0), 0 if about.get("background") else _grew(s.get("file")))
    main, out = _ours(), []
    with database() as db:
        rows = db.execute("select * from session_v2 where time_updated >= ? or id in (select value from json_each(?))",
                          ((time.time() - since_h * 3600) * 1000, json.dumps(list(busy)))).fetchall()
        here = {folder: _in_project(folder, main) for folder in {r["directory"] for r in rows}}
        for r in (r for r in rows if here[r["directory"]]):
            ours, at_work = r["id"].startswith(OURS), r["id"] in busy
            kit = (json.loads(r["metadata"] or "{}").get("kit") or {}) if ours else {}
            last = max(_last(db, r["id"]) or r["time_created"], shells.get(r["id"], 0) if at_work else 0)
            # Cut off by a restart: the database shows a turn that began and never ended.
            ended = r["time_idle"] and r["time_idle"] >= (r["time_busy"] or 0)
            out.append({"id": r["id"], "role": kit.get("role") or r["agent"], "batch": kit.get("batch"),
                        "title": r["title"], "parent": r["parent_id"], "ours": ours, "busy": at_work,
                        "waits": r["id"] in shells, "idle_since": None if at_work else _iso(
                            r["time_idle"] if ended else last), "last": _iso(last),
                        "failed": _why(db, r["id"]) if ended and not at_work and r["idle_outcome"] == "failed" else None,
                        "stopped": _iso(r["time_idle"]) if ended and not at_work and r["idle_outcome"] == "interrupted"
                        and _cut_off(db, r["id"]) else None,
                        "began": _iso(r["time_created"]), "updated": _iso(r["time_updated"]), "closed": r["time_archived"] is not None})
    return out


def _grew(file):
    try:
        return os.stat(file).st_mtime * 1000 if file else 0
    except OSError:
        return 0


def _last(db, sid):
    row = db.execute(
        "select max(m.time_updated, coalesce((select max(p.time_updated) from session_part p where p.session_id = "
        "m.session_id and p.message_id = m.id), 0)) from session_message m where m.session_id = ? "
        "order by m.seq desc limit 1", (sid,)).fetchone()
    return row and row[0]


def _why(db, sid):
    row = db.execute("select data from session_message where session_id = ? and type = 'idle' order by seq desc limit 1",
                     (sid,)).fetchone()
    return ((json.loads(row[0]).get("error") or {}).get("message") if row else None) or "failed"


def _cut_off(db, sid):
    """Somebody pressed stop: the turn ended in the middle of an answer or a compaction. A plugin that holds a turn back ends
    it as `interrupted` too, before an answer begins; a restart cuts an answer off and ends no turn."""
    row = db.execute("select json_extract(data, '$.error.type') from session_message where session_id = ? and seq < (select "
                     "max(seq) from session_message where session_id = ? and type = 'idle') order by seq desc limit 1",
                     (sid, sid)).fetchone()
    return bool(row) and row[0] in ("aborted", "compaction.interrupted")


def _timed(data):
    """An automation sent this `user` message, not the owner."""
    return "automation" in (data.get("metadata") or {})


def _text(data):
    """A plugin may have rewritten his prompt: what stood there before."""
    return ((data.get("metadata") or {}).get("promptPolish") or {}).get("original") or data.get("text") or ""


def _typed(data):
    """The owner's own words in a `user` message, else "". What comes through the input box has `files` and `agents`, also without
    any. `opencode run` sends no `agents`, a post through the API neither: a program's. So is any form that lacks one of them."""
    return "" if _timed(data) or not {"files", "agents"} <= set(data) else said.own(_text(data))


def messages(sid, since=None):
    """`unsure`: it counts as code's, for a yes must be surely the owner's, and yet it may be theirs, for a no: what they type in
    `opencode mini` or in an editor has the form of a program's post, and a picture without words has none."""
    since, out = ms(since) if since else 0, []
    with database() as db:
        child = db.execute("select parent_id from session_v2 where id = ?", (sid,)).fetchone()
        parts = {}
        for r in db.execute("select message_id, type, json_extract(data, case type when 'text' then '$.text' else "
                            "'$.name' end) what from session_part where session_id = ? and type in ('text', 'tool') "
                            "and time_created >= ? order by message_id, ordinal", (sid, since)):
            parts.setdefault(r["message_id"], {"text": [], "tool": []})[r["type"]].append(r["what"] or "")
        for r in db.execute("select id, type, time_created, data from session_message where session_id = ? and "
                            "time_created >= ? and type in ('user', 'synthetic', 'assistant') order by seq",
                            (sid, since)):
            data, mine = json.loads(r["data"]), parts.get(r["id"]) or {"text": [], "tool": []}
            error = data.get("error") or {}
            his = _typed(data) if r["type"] == "user" and not child["parent_id"] else ""
            agent = r["type"] == "assistant"
            out.append({"id": r["id"], "at": _iso(r["time_created"]),
                        "who": "agent" if agent else "owner" if his else "code",
                        "text": "\n".join(mine["text"]) if agent else his or _text(data), "tools": mine["tool"], **({"agent": data["agent"]} if agent and data.get("agent") else {}),
                        "unsure": r["type"] == "user" and not (his or child["parent_id"] or _timed(data)),
                        "aborted": error.get("type") == "aborted",
                        "failed": error.get("message") or "failed" if error and error.get("type") != "aborted" else None})
    return out


def waits(sid):
    """Was something sent into this chat that it was not given yet, and that may be the owner's (`unsure` in `messages`)? While a step runs OpenCode keeps that in a table of its own, also a
    picture alone and a `/command`. It leaves there in the one moment in which it is a message, so a caller looks here first. None: this OpenCode does not say."""
    try:
        with database() as db:
            return any(not _timed(json.loads(r[0])) for r in db.execute("select payload from session_inbox where session_id = ? and type = 'user'", (sid,)))
    except (sqlite3.Error, ValueError, TypeError, AttributeError):  # no such table, or a form that nobody knows yet
        return None


def waiting(sid):
    """[{"by", "at"}], the oldest first: what of agents and programs lies in this chat until its turn has ended. A result does so before `one-at-a-time/` has
    moved it, too. None: this OpenCode does not say."""
    try:
        with database() as db:
            rows = [(json.loads(r["payload"]).get("metadata") or {}, r["delivery"], r["time_created"]) for r in db.execute(
                "select payload, delivery, time_created from session_inbox where session_id = ? and type = 'synthetic' order by time_created, enqueued_seq", (sid,))]
        return [{"by": about.get("by") or about.get("agent") or "a program", "at": _iso(at)} for about, delivery, at in rows if delivery == "queue" or about.get("source") == "subagent"]
    except (sqlite3.Error, ValueError, TypeError, AttributeError):  # as in `waits`
        return None


def holds(sid):
    """Does news for this chat wait until its turn has ended? Who sends some asks this for `later`."""
    return turns.holds(who, sid)


def session_id(role, batch):
    return OURS + hashlib.sha256(f"{common.home().as_posix()}|{role}|{batch}".encode()).hexdigest()[:24]


def _awake():
    if gone := guards():
        common.refuse(f"guard not loaded: {', '.join(gone)}", "wait a minute if it only now started, then kit status; still named there: tell the owner, a restart cuts every agent", 2)


def _say(sid, text, key, wake=True, later=False, by=""):
    # The id makes a second send of one key the same message, and OpenCode answers with the first.
    name = "msg_kit" + hashlib.sha256(f"{sid}|{key}".encode()).hexdigest()[:24]
    path, said = f"/api/session/{sid}/synthetic", {"id": name, "text": text, "metadata": {"source": "kit", **({"by": by} if by else {})}, **({} if wake else {"resume": False})}
    try:
        kept = _api("POST", path, {**said, "delivery": "queue"} if later else said) or {}
    except _SaidNo as no:
        if not later:
            raise
        print(f"kit: a message could not be sent as one that waits, so it goes in at once: {no.why}", file=sys.stderr)
        kept = _api("POST", path, said) or {}
    if (kept.get("payload") or {}).get("text", text) != text:
        common.refuse(f"key {key!r} was sent with another text", "a new key", 2)


def _archive(sid, yes):
    try:
        _api("PATCH", f"/api/session/{sid}", {"archived": yes})
        return True
    except _Gone:
        return False


def _create(sid, title, folder=None, **more):
    """The session, new or as it is: creating it again changes nothing."""
    return _api("POST", "/api/session", {"id": sid, "title": title, "location": {"directory": folder or _folder()}, **more})


def who(sid):
    """{"agent", "model": [id, effort], "title", "parent", "closed"} of one session, however old, or None. From the database: it needs no server."""
    with database() as db:
        r = db.execute("select agent, model, title, parent_id, time_archived from session_v2 where id = ?", (sid,)).fetchone()
    if not r:
        return None
    model = json.loads(r["model"] or "{}")
    return {"agent": r["agent"], "model": [f"{model.get('providerID')}/{model.get('id')}", model.get("variant")] if model else None,
            "title": r["title"], "parent": r["parent_id"], "closed": r["time_archived"] is not None}


def start(role, batch, text, key, model, effort, agent=None):
    """`model` is a key of `models()`. `agent`: the agent it runs as, when that is a kind of the role."""
    _awake()
    agent = agent or role
    sid = session_id(role, batch)
    provider, _, name = model.partition("/")
    want = {"providerID": provider, "id": name, **({"variant": effort} if effort else {})}
    now = _create(sid, f"{role} {batch}", agent=agent, model=want, metadata={"kit": {"role": role, "batch": batch}})
    if (now.get("time") or {}).get("archived"):
        _archive(sid, False)
    if now.get("model") != want:
        picked = common.window()["picked"]
        if picked is None:
            print(f"kit: .work/kit/window.json cannot be read, so {role} {batch} keeps the model it has: the owner may have chosen it", file=sys.stderr)
        elif sid not in picked:                             # else the owner's own choice for this chat would go
            _api("POST", f"/api/session/{sid}/model", {"model": want})
    if now.get("agent", agent) != agent:  # the kind it began as is no more
        _api("POST", f"/api/session/{sid}/agent", {"agent": agent})
    _say(sid, text, key)
    return sid


def send(sid, text, key, wake=True, later=False, by=""):
    """`wake` False: a chat at rest is left so and reads it with its next turn, one at work before its next step. `later`: it waits until the turn has ended, and
    has one of its own; a chat at rest is woken at once. `by`: who it is from, for `waiting`."""
    _awake()
    if not _archive(sid, False):  # an archived session would wake and stay out of his list
        return False
    _say(sid, text, key, wake, later, by)
    return True


def close(sid):
    return _archive(sid, True)


def _rules(role, spawns):
    """The permission lines of one role, the later ones stronger."""
    back = [rule for name in common.settings()["let_in"] for rule in (("skill", name, "allow"), (re.sub(r"[^\w-]", "_", name, flags=re.A) + "_*", "*", "allow"))]
    out = [*OPEN, *SHUT, *back, ("subagent", "*", "deny"), *(("subagent", name, "allow") for name in spawns)]
    if (edit := role.get("edit")) is None:
        # OpenCode's tool `opencode_worktree_remove` asks for `edit` of the folder it removes: a lane goes by `kit drop`.
        out += [("edit", f"{at}jobs/{end}", say) for end, say in (("*", "deny"), ("*/*", "allow")) for at in ("", "*/")]
    else:
        out.append(("edit", "*", "deny"))
        for path in edit:
            # `.work/` may lie outside the main checkout: it stands in the first worktree.
            out += [("edit", p, "allow") for p in ([path, "*/" + path] if path.startswith(".work/") else [path])]
    return out + [(tool, "*", "deny") for tool in role.get("deny") or [] if isinstance(tool, str)]


def described(name, role):
    """The agent's line in the list that whoever may start it reads. It begins as the kit marks its files: see `foreign_agents`."""
    return f"The {name} of the kit" + (f": {role['when']}" if role.get("when") else "")


def write_agents(roles):
    """`roles`: {name: its entry in roles.json, plus "text", its brief, and "starts_on", [model, effort]: a child without them
    runs on the model of whoever starts it}. A file of the project itself is never replaced."""
    if theirs := foreign_agents(roles):
        common.refuse(f"not the kit's, and in its way: {', '.join(theirs)}", "ask the owner before you move or rename them, then run this again")
    children = {name for role in roles.values() for name in role.get("may_spawn") or []}
    if missing := children - set(roles):
        common.refuse(f"may_spawn names no role: {', '.join(sorted(missing))}", "add it to roles.json")
    files = {}
    for name, role in roles.items():
        lines = [f"  - {json.dumps(dict(zip(('action', 'resource', 'effect'), rule)))}"
                 for rule in _rules(role, role.get("may_spawn") or [])]
        says = json.dumps(described(name, role), ensure_ascii=False) if role.get("when") else described(name, role)
        files[f".opencode/agents/{name}.md"] = "\n".join([
            "---", f"description: {says}", f"mode: {'primary' if name not in children else 'all' if role.get('chat') else 'subagent'}",
            *([f"model: {json.dumps('#'.join(role['starts_on']))}"] if "starts_on" in role else []),
            *([f"color: {json.dumps(role['color'])}"] if "color" in role else []),
            "permissions:", *lines, "---", "## This role, every turn", "", role.get("text", "").strip(), ""])
    if common.place():
        head, _, audit = common.read(common.HERE / "roles/audit.md")[4:].partition("\n---\n")
        # not a file in `commands/`: an update is copied by the project's older code, which commits only the files that it knows
        commands = {"audit": {"description": json.loads(head.partition("description: ")[2]), "template": audit}}
        files[OWN["generated"][1]] = json.dumps({**wall(), "commands": commands}, ensure_ascii=False, indent=2) + "\n"
    for path, text in files.items():
        common.write(common.desk() / path, text)
    return list(files)


def wall():
    """The settings of the chats in the hidden folder. OpenCode also reads those of the project around it and of each folder above: without
    these, one there switches a guard off, brings a plug-in or a program of its own, or sends the chat to another address. The nearest file
    wins, and of two in one folder the `.jsonc`. The kit's own plug-ins are allowed one by one, and no other comes in, also none of the
    owner's own but what `let_in` in `.kit/kit.json` names: what a role can do hangs on no machine. The kit's own ADDONS come in by their
    place, there or not: one that is installed next month works too, and they give no agent a tool. `rtk` is off here for that
    reason, not as a bad tool: it shortens what `git diff` and a test print, and the agent does not see that something is missing.
    `QUEUE` is no guard and has no file in `.opencode/plugins`: it is named by its folder, which OpenCode takes only whole.
    Their rule files and skills are held by `../guard/home-out.js`. `plugins` names no guard and no package: a guard comes from its file in the
    project or not at all. The `*` stands for all that is loaded: it switches on again what a file around this one switched off. Behind it stands
    what the owner's own settings say of the parts of OpenCode, for it looks up no name that begins with `opencode.`.
    A chat is shortened at the `input` limit of its model less BUFFER, whatever the owner's own settings say. An empty `tool_output` puts
    theirs aside whole, and OpenCode's own numbers count."""
    from roles import roles as table
    guards, at = sorted(x.stem for x in (common.HERE / "guard").glob("*.js")), common.home() / OWN["guarded"][0]
    queue = str(common.home() / QUEUE)  # not from `common.HERE`: `kit deploy` lets the copy in a lane write this, and the lane goes
    back = common.settings()["let_in"]
    his = [x for name in back for x in (name, *_his_plugins().get(name, []))] + [x for name in ADDONS for x in _in(_his_folder() / "plugins" / name)]
    parts, off = _switches(_his_folder())
    providers = {name: {"settings": {"baseURL": to}} for name, to in _addresses(_his_folder()).items()}
    for one in table.models(common.desk()).values():
        if one.get("input"):
            name, model = one["id"].split("/", 1)
            says = {**CLAUDE, "limit": {"context": WINDOW, "input": one["input"]}} if name == "claude-agent" else {"limit": {"input": one["input"]}}
            providers.setdefault(name, {}).setdefault("models", {})[model] = says
    return {"plugins": ["*", *parts, *NEEDED, *dict.fromkeys([*off, *_kept_out()]), queue],
            "policies": [{"action": action, "resource": what, "effect": effect} for action, what, effect in (
                ("plugin.use", "*", "deny"), *(("plugin.use", str(at / name), "allow") for name in (*(f"{x}.js" for x in guards), "vibecode-mark/*")),
                ("plugin.use", queue, "allow"), *(("plugin.use", x, "allow") for x in his), ("mcp.use", "*", "deny"), *(("mcp.use", x, "allow") for x in back))],
            "tool_output": {},
            "compaction": {"auto": True, "buffer": BUFFER},
            "providers": providers,
            "experimental": {"subagent_depth": LEVELS}}


QUEUE = "tools/kit/engine/one-at-a-time"  # results of agents wait until the coordinator's turn ends
ADDONS = "news", "now", "pacer", "prompt-polish"  # `/todo`, the look at what waits, `/pacer`, `/polish`: what `vibecode addons` puts among the owner's own plug-ins
NEEDED = "opencode.config.agent", "opencode.tool.input.repair"  # OpenCode's own that our walls stand on: what a role may not do, and the form of a call that the guards judge
PART = re.compile(r"-?opencode\.[\w.-]*\*?")  # plain names alone: OpenCode fills in `{env:X}`, and the entry means another one


def _in(folder):
    """A plug-in's folder and all in it, as `plugin.use` may compare them."""
    return [str(folder), f"{folder}/*", f"{folder}\\*"]


def _his_folder():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "opencode"


def _info(text, pairs=dict):
    """A settings file as its object; its comments, and a comma before a closing bracket, are passed over."""
    word = r'("(?:\\.|[^"\\])*")'
    text = re.sub(word + r"|//[^\r\n]*|/\*.*?\*/", lambda m: m[1] or "", text, flags=re.S)
    return json.loads(re.sub(word + r"|,(?=\s*[}\]])", lambda m: m[1] or "", text), object_pairs_hook=pairs)


def _settings(folder):
    """What each settings file in `folder` says; one that nobody can read says nothing."""
    for name in NAMES:
        if (folder / name).is_file():
            with contextlib.suppress(ValueError):
                if isinstance(says := _info((folder / name).read_text(encoding="utf-8-sig")), dict):
                    yield says


def _addresses(folder):
    """{provider: the address that the settings in `folder` give it}."""
    out = {}
    for all_ in _settings(folder):
        with contextlib.suppress(AttributeError):
            for one, says in (all_.get("providers") or {}).items():
                for holds in ((says or {}).get("settings"), (says or {}).get("options")):
                    if isinstance(holds, dict) and isinstance(holds.get("baseURL"), str):
                        out[one] = holds["baseURL"]
    return out


def _entries(folder):
    """What the settings in `folder` say of plug-ins, in OpenCode's order: a name, or `-<name>`."""
    for says in _settings(folder):
        for x in [x for word in ("plugin", "plugins") if isinstance(some := says.get(word), list) for x in some]:  # `plugin`: the older word, read first
            name = x.get("package") if isinstance(x, dict) else x[0] if isinstance(x, list) and x else x
            if isinstance(name, str) and (x is name or name[:1] != "-"):  # one with options switches nothing off
                yield name


def _his_plugins():
    """{name: what `plugin.use` may compare}: the ones in the owner's own folder, and those that their settings name, a package without its version."""
    his, out = _his_folder(), {}
    for x in sorted((his / "plugins").glob("*")):
        if x.is_dir() or x.suffix in (".js", ".ts"):
            out.setdefault(x.stem if x.is_file() else x.name, []).extend([str(x)] if x.is_file() else _in(x))
    for x in _entries(his):
        if x[:1] in ("-", "*", ""):
            continue
        if re.match(r"\.|/|~|file:|[A-Za-z]:[\\/]", x):
            at = str((his / re.sub(r"^file:/*(?=[A-Za-z]:|/)", "", x)).resolve())
            out.setdefault(Path(at).stem, []).extend([x, at, f"{at}/*", f"{at}\\*"])
        else:
            out.setdefault(x if "://" in x else re.sub(r"(?<=.)@[^/]*$", "", x), [])  # of an address `@` ends no name: what stands before it may be a key
    return out


def _switches(folder):
    """What the settings in `folder` switch: (each entry on the parts that OpenCode brings, in its order, [`-<name>` of each of ADDONS that is off]).
    What else stands there, such as a guard's name, is not taken over."""
    parts, off = [], []
    for x in _entries(folder):
        if x == "*":
            parts, off = [], []
        elif x == "-*":  # as it stands it would take the guards too
            parts, off = ["-opencode.*"], [f"-{name}" for name in ADDONS]
        elif PART.fullmatch(x):
            parts.append(x)
        elif (name := x.removeprefix("-")) in ADDONS:
            off = [*(y for y in off if y != f"-{name}"), *([x] if x != name else [])]
    return parts, off


def _kept_out():
    """What this project keeps off: `keep_out` in `.kit/kit.json`. It takes ADDONS alone, and any other name is refused."""
    from find.mask import host, mask
    names = common.settings()["keep_out"]
    fix = f'in .kit/kit.json write "keep_out": ["<name>"], with one or more of {", ".join(ADDONS)}, then kit roles gen'
    if not isinstance(names, list):
        common.refuse("`keep_out` is no list", fix)
    for x in names:
        if x not in ADDONS:
            shown = f"a web address at {at}" if (at := host(str(x))) else mask(repr(x))
            common.refuse(f"{shown} in `keep_out` is no add-on of vibecode, and it takes nothing else", fix)
    return [f"-{x}" for x in names]


def left_out():
    """{kind: names} of what the owner has in their own OpenCode and no chat in the hidden folder gets. A plug-in's name may be an address with a key in it: of that the host alone."""
    from find.mask import host, mask
    his, back = _his_folder(), common.settings()["let_in"]
    names = lambda folder, *ends: [x.stem if x.is_file() else x.name for x in sorted(folder.glob("*")) if x.is_dir() or x.suffix in ends]
    says = list(_settings(his))
    out = {"plug-ins": [x for x in _his_plugins() if x not in ADDONS or not (his / "plugins" / x).is_dir()],
           "skills": [x for at in (his, Path.home() / ".claude", Path.home() / ".agents") for x in names(at / "skills", ".md")],
           "tool servers": [x for mcp in [one.get("mcp") or {} for one in says] for x, how in (mcp.get("servers", mcp) or {}).items() if isinstance(how, dict)],
           "rules": ["rules"] * any([(his / "AGENTS.md").is_file(), (Path.home() / ".claude/CLAUDE.md").is_file(), *(one.get("instructions") for one in says)])}
    shown = lambda x: f"{at} (named by its web address in the owner's own settings; `let_in` takes no address)" if (at := host(x)) else mask(x)
    return {kind: left for kind, some in out.items() if (left := [shown(x) for x in dict.fromkeys(some) if x not in back])}


def _around(top):
    """The folders whose settings OpenCode reads for a chat in the hidden folder of `top`, but for that one and the owner's own."""
    return [at for folder in (top, *top.parents) for at in (folder, folder / ".opencode") if at.resolve() != _his_folder().resolve()]


def unasked(top=None):
    """[(file, [(key, its value, its mark)])]: what the settings around the hidden folder hold that OpenCode would lay over ours and that
    the owner did not say yes to. It is a list of what may be, so a key that OpenCode learns tomorrow asks. A yes is for one value of
    one key in one file. No mark: no yes helps. `top`: a project that has no hidden folder yet. The early form never gets one: no `wall` that this could complete."""
    out, top = [], top or common.place()
    if not top:
        return out
    let_in = [str(x).strip("*").lower() for x in common.settings().get("let_in") or []]
    for file in (at / name for at in _around(top) for name in NAMES):
        raw = b""
        with contextlib.suppress(OSError):
            raw = file.read_bytes() if file.is_file() else b""  # a link to `/dev/zero` has no end
        if not raw and not os.path.lexists(file):
            continue
        try:
            info, read = _as_read(raw.decode("utf-8-sig"))
            asks = [(key, says, _lifts(as_)) for (key, says), as_ in zip(info.items(), read.items()) if key != as_[0] or not _plain(*as_, let_in)]
        except (ValueError, AttributeError, RecursionError):
            text = raw.decode("utf-8", "backslashreplace")
            bare = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), ENV.sub("", text))
            asks = [(UNREAD, text, "policies" in bare or FILE in bare)]
        rows = []
        for key, says, lifts in asks:
            mark = hashlib.sha256(json.dumps([str(file), key, says, _brought(file, says, top)], sort_keys=True).encode()).hexdigest()
            if lifts:
                rows.append((key, says, None))
            elif not common.yes("settings", mark):
                rows.append((key, says, mark))
        if rows:
            out.append((file, rows))
    return out


def _as_read(text):
    """(the file as it is written, the same as OpenCode reads it). OpenCode puts a value in for each `{env:X}`, mostly none, and then the
    text of a file for each `{file:X}`, before it knows words from comments (`config/variable.ts`, 2.6.6). So a `*{env:X}/` ends a comment
    there, and `{{env:X}file:y}` is a `{file:y}`. Each of the two has to end in the word or the `//` line in which it began: else it may
    move the end of that, and what we read is not what OpenCode reads."""
    bare = ENV.sub("", text)
    for one in (x[0] for some in (text, bare) for x in re.finditer(r'"(?:\\.|[^"\\])*"|//[^\r\n]*|/\*.*?\*/', some, re.S)):
        if re.search(r"\{(env|file):" if one.startswith("/*") else r"\{(env|file):[^}]*$", one):
            raise ValueError("what OpenCode puts in moves the end of a comment or a word")
    return _info(text, _once), _info(bare, _once)


def _lifts(said):
    """Does this key hold `policies`, at any depth, or a name that comes out of a file? That could lift our deny."""
    return bool(re.search(r'"policies":|\{file:(\\.|[^"\\])*":', json.dumps(dict([said]))))


def _once(pairs):
    if len(out := dict(pairs)) < len(pairs):
        raise ValueError("a key stands twice, and which one counts is OpenCode's to say")
    return out


def _plain(key, says, let_in):
    """Does it start nothing and send nothing elsewhere? `mcp` and `plugins` do not, for `wall` denies all but what `let_in` names. A role's
    `model` of a provider that the kit does not name is refused by the guard `model-there`."""
    text = json.dumps(says, ensure_ascii=False).lower()
    if key in ("mcp", "plugin", "plugins"):
        return FILE not in text and not any(x in text for x in let_in)
    return FILE not in text and (key in PLAIN or says == OLDER.get(key, ...))


def _brought(file, says, top):
    """The marks of the project's files that `{file:<path>}` in this value brings in: another text of one is another value."""
    out = []
    for path in re.findall(r"\{file:([^}]*)\}", json.dumps(says, ensure_ascii=False)):
        path = path.strip()
        at = Path(os.path.normpath(Path.home() / path[2:] if path.startswith("~/") else file.parent / path))  # `~/` as OpenCode reads it
        if at.is_relative_to(top):  # no other one is touched: a path may name another machine
            with contextlib.suppress(OSError):
                out.append(hashlib.sha256(at.read_bytes()).hexdigest())
    return out


def elsewhere():
    """[a line for each thing in the settings around the hidden folder that its chats take otherwise than one would think]: a provider sent to an
    address where ours name none, for nothing holds the chats back there; and a switch-off that does not count, for our `*` comes after it."""
    if not (top := common.place()):
        return []
    parts, off = _switches(_his_folder())
    held, lines = {*parts, *off, *_kept_out()}, []
    known = _addresses(_his_folder())
    for folder in _around(top):
        sends, parts, off = {}, [], []
        with contextlib.suppress(OSError, RecursionError):  # `unasked` asks about a file that nobody can read
            sends, (parts, off) = _addresses(folder) if folder in (top, top / ".opencode") else {}, _switches(folder)
        lines += [f"the project's settings send the provider {name} to {at}, and the owner's own name no address for it: the roles' chats go there too"
                  for name, at in sends.items() if name not in known]
        gone = [x[1:] for n, x in enumerate(parts) if x[0] == "-" and x[1:] not in parts[n:] and x not in held] + [x[1:] for x in off if x not in held]
        if gone:
            lines.append(f"the settings in {common.seen(folder)} switch off {', '.join(dict.fromkeys(gone))}, and that does not count in the roles' chats; "
                         f"fix: {', '.join(ADDONS)} by \"keep_out\": [\"<name>\"] in .kit/kit.json, then kit roles gen; a part of OpenCode in your own OpenCode settings, for all projects")
    return lines


def foreign_agents(names):
    """The agent files of these names that `write_agents` did not write: `kit deploy` leaves them alone."""
    files = {f".opencode/agents/{name}.md": (f"\ndescription: The {name} of the kit\n", f'\ndescription: "The {name} of the kit: ') for name in names}
    return [path for path, marks in files.items() if (at := common.desk() / path).exists() and not (
        at.is_file() and any(mark.encode() in at.read_bytes().replace(b"\r\n", b"\n") for mark in marks))]


def version(most=60):
    """The version of the installed OpenCode, "" when it does not say one."""
    return (re.search(r"\d+\.\d+\.\d+[\w.-]*", common.run([*_exe(), "--version"], most).stdout) or [""])[0]


def check():
    """Refuses an OpenCode the kit cannot work with, before `kit deploy` writes anything."""
    said = version()
    if tuple(map(int, re.findall(r"\d+", said)[:3])) < (2, 4, 1):
        common.refuse(f"OpenCode {said or 'without a version'} is too old", "ask the owner to install 2.4.1 or newer", 2)


def owner_said(words, days=7):
    return said.find(words, owner_texts(days))


OWN_ONLY = "and s.id not like 'ses\\_kit%' escape '\\'"  # a chat that the kit began is none of the owner's: a yes there allows nothing


def owner_texts(days=7, kit=False, sid=None, live=None):
    """All that the owner typed or chose, the oldest first. Only in this project: a yes to another one allows nothing here. What they typed
    behind a `/command` has its name as `command`; the text of that is no word of theirs and never comes.
    `kit`: also what they typed into the kit's own chats, with the `id` of each message, and `seen` where a plugin gave the agent other words than theirs. `sid`: only of this chat.
    `live`: a time at which OpenCode ran. A database in which no chat is newer is one that it left: refused."""
    since, texts, main, all_ = (time.time() - days * 86400) * 1000, [], _ours(), commands()
    one = "and s.id = :sid" if sid else ""  # by its index: the state of each job asks this
    theirs = "from session_v2 s join {} x on x.session_id = s.id where s.time_updated >= :since and s.parent_id is " \
             f"null {'' if kit else OWN_ONLY} and x.time_created >= :since {one} and "
    with database() as db:
        if live and (db.execute("select max(time_updated) from session_v2").fetchone()[0] or 0) < ms(live):
            common.refuse(f"no chat in OpenCode's database is newer than {live}: it writes to another one now", "kit status", 2)
        for r in db.execute(f"select s.id, x.id as message, x.time_created at, x.data {theirs.format('session_message')} "
                            "x.type = 'user'", {"since": since, "sid": sid}):
            text, of = said.typed(_typed(data := json.loads(r["data"])), all_)
            if text:
                seen = kit and said.typed(said.own(data.get("text") or ""), all_)[0]
                texts.append({"sid": r["id"], "at": _iso(r["at"]), "text": text, "question": "", **({"id": r["message"]} if kit else {}),
                              **({"seen": seen} if seen and seen != text else {}), **({"command": of} if of else {})})
        for r in db.execute(f"select s.id, x.message_id || '.' || x.ordinal message, x.time_updated at, x.data {theirs.format('session_part')} "
                            "x.type = 'tool' and json_extract(x.data, '$.name') = 'question'", {"since": since, "sid": sid}):
            state, asked = json.loads(r["data"]).get("state") or {}, {}
            for some, q in zip((state.get("metadata") or {}).get("answers") or [], (state.get("input") or {}).get("questions") or []):
                asked.setdefault("\n".join(some or []), []).append(q.get("question") or "?")  # all he picked for it is one answer; "" would say that he typed it
            texts += [{"sid": r["id"], "at": _iso(r["at"]), "text": text, "question": "\n".join(qs), **({"id": f"{r['message']}.{i}"} if kit else {})}
                      for i, (text, qs) in enumerate(asked.items())]
        here = {r["id"] for r in db.execute(f"select id, directory from session_v2 s where time_updated >= :since {one}", {"since": since, "sid": sid})
                if _in_project(r["directory"], main)}
    return sorted((t for t in texts if t["sid"] in here), key=lambda t: t["at"])


def commands():
    """{name: text} of the `/commands`: OpenCode keeps such a text as the owner's own message, with no mark. It reads those of the project
    around the hidden folder and of each folder above as well, from files and from the settings; the nearest one has the name, and one
    that it hides stays under its path."""
    here, out, of = common.home(), {}, {}
    for top in (_his_folder(), *(x for one in reversed((here, *here.parents)) for x in (one, one / ".opencode"))):
        found = [(name, _filled(says["template"], top), top / f"opencode.json/{name}") for all_ in _settings(top) for part in ("command", "commands") if isinstance(all_.get(part), dict)
                 for name, says in all_[part].items() if isinstance(says, dict) and isinstance(says.get("template"), str)]
        if top.name in ("opencode", ".opencode"):
            found += [(path.stem, path.read_text(encoding="utf-8-sig", errors="replace"), path) for folder in ("command", "commands") for path in sorted(_below(top / folder)) if path.is_file()]
        for name, text, path in found:
            if name in out:
                out[of[name].as_posix()] = out[name]
            out[name], of[name] = text, path
    return out


def _below(folder):
    """Each `*.md` below it, in a linked folder too: OpenCode follows those, and a project can bring one."""
    seen = set()
    for at, below, names in os.walk(folder, followlinks=True):
        if (one := os.path.realpath(at)) in seen:
            below.clear()
        else:
            seen.add(one)
            yield from (Path(at) / x for x in names if x.endswith(".md"))


def _filled(text, folder):
    """A text of the settings as OpenCode fills it in: `{file:x}` with what stands in that file. For `{env:x}` a program's place: what
    the server had there does not show here. So for a file on another computer too: a project may name one, and a look would ask that computer."""
    def file(m):
        path = m[1].strip()
        at = Path(os.path.normpath(Path.home() / path[2:] if path.startswith("~/") else folder / path))  # `~/` as OpenCode reads it
        if at.drive == folder.drive or not at.drive.startswith("\\\\"):
            with contextlib.suppress(OSError, ValueError):
                if at.is_file():  # a link to `/dev/zero` has no end
                    return at.read_text(encoding="utf-8-sig", errors="replace").strip()
        return "!`x`"
    return re.sub(r"\{file:([^}]+)\}", file, re.sub(r"\{env:[^}]+\}", "!`x`", text))


def models():
    end = time.monotonic() + SETTLE_S
    try:
        while not (rows := _api("GET", "/api/model" + _here())) and time.monotonic() < end:  # it only now opens the folder
            time.sleep(0.5)
        odd = _made_up(rows or []) if common.place() else ()
        # `default` is no variant: OpenCode takes it for every model, and asks without one.
        found = {f"{m['providerID']}/{m['id']}": {
            "input": (m.get("limit") or {}).get("input"), "real": m.get("modelID"), "price": m.get("cost"),
            "on": m.get("status", "active") == "active" and m.get("enabled", True),
            "efforts": [*(v["id"] for v in m["variants"]), "default"] if isinstance(m.get("variants"), list) else None}
                for m in rows if f"{m['providerID']}/{m['id']}" not in odd}
        return {**_to_come(found), **found} or None
    except (common.Refused, TypeError, KeyError):
        return None


def window(model):
    """How many tokens this model takes, the smaller of its two limits, or None: nobody knows."""
    limit = next((m.get("limit") or {} for m in _api("GET", "/api/model" + _here()) or [] if f"{m['providerID']}/{m['id']}" == model), {})
    return min((n for n in (limit.get("context"), limit.get("input")) if n), default=None)


class _Memory(ctypes.Structure):  # Windows' MEMORYSTATUSEX; `free`: what it may still promise to programs, not the free RAM
    _fields_ = [("size", ctypes.c_uint32), ("load", ctypes.c_uint32), *((x, ctypes.c_uint64) for x in (
        "ram", "ram_free", "all", "free", "virtual", "virtual_free", "extended"))]


def free_gb():
    """The commit memory that is left, in GB: a program that asks for more dies. None: no Windows, or it did not say."""
    now = _Memory(size=ctypes.sizeof(_Memory))
    return now.free / 2**30 if common.WIN and ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(now)) else None


def _to_come(found):
    """Before the kit is in the project: its Claude models, which `wall` will name there. An OpenCode without settings of the owner's own
    lists some of them only then. The owner is signed in when it lists another one, as in `_made_up`."""
    if common.HERE.is_relative_to(common.home()) or not any(x.startswith("claude-agent/") for x in found):
        return {}
    from roles import roles as table
    efforts = [*(x["id"] for x in CLAUDE["variants"]), "default"]
    return {one["id"]: {"input": one["input"], "efforts": efforts} for one in table._kit("models").values() if one["id"].startswith("claude-agent/")}


def _made_up(rows):
    """The models that are in the list only because `wall` sets their limit: OpenCode lists each one a settings file names, also one that
    no provider has. A Claude model counts as there when OpenCode lists another one by itself: it does so once the owner is signed in."""
    ours, others = set(), set()
    for x in _api("GET", "/api/config" + _here()) or []:
        if x.get("path"):
            mine = Path(x["path"]).resolve() == (common.home() / OWN["generated"][1]).resolve()
            for name, says in ((x.get("info") or {}).get("providers") or {}).items():
                (ours if mine else others).update(f"{name}/{model}" for model in says.get("models") or {})
    bare = {f"{m['providerID']}/{m['id']}": (m.get("limit") or {}).get("context") for m in rows if m.get("name") in (None, m["id"])}
    alone = {x for x in ours - others if x in bare}
    signed = any(m["providerID"] == "claude-agent" and f"claude-agent/{m['id']}" not in alone for m in rows)
    return {x for x in alone if (not signed if x.startswith("claude-agent/") else bare[x] == BLANK)}


def depth():
    """How many sessions deep a child may start another one, or None: not known."""
    try:
        return _levels()[0]
    except (common.Refused, OSError):
        return None


def _levels():
    """(the levels, OpenCode's last settings file with an `experimental`, or None, what stands there). That file's holds as a whole."""
    rows = [(Path(x["path"]), x["info"]["experimental"]) for x in _api("GET", "/api/config" + _here()) or []
            if isinstance((x.get("info") or {}).get("experimental"), dict) and x.get("path")]
    path, holds = rows[-1] if rows else (None, {})
    return holds.get("subagent_depth", 2), path, holds


def deepen(levels):
    """Lets children start children `levels` deep, in the project's own settings; gives the file, or None: they may already."""
    now, path, holds = _levels()
    if now >= levels:
        return None
    top, odd = common.home(), {key: x for key, x in holds.items() if key != "subagent_depth"}
    mine = path and path.resolve().is_relative_to(top)
    there = [x for name in ("opencode.json", "opencode.jsonc") if (x := top / ".opencode" / name).is_file()]
    path = path if mine else (there or [top / ".opencode/opencode.json"])[-1]
    say = f'"experimental": {{"subagent_depth": {levels}}}'
    if odd and not mine:
        common.refuse(f"the owner's own settings hold {', '.join(sorted(odd))} under \"experimental\", and a project's one would hide them",
                      f'the owner writes {say[16:-1]} beside them, for all projects')
    text = path.read_bytes().decode("utf-8") if path.is_file() else "{}"
    try:
        own = json.loads(text)
        own.setdefault("experimental", {})["subagent_depth"] = levels
    except (ValueError, AttributeError, TypeError):  # with comments: they would be lost
        common.refuse(f"{path} is no plain JSON", f"the owner writes {say} into it by hand")
    indent = re.search(r"\n([ \t]+)", text)
    text = json.dumps(own, ensure_ascii=False, indent=indent[1] if indent else 2) + "\n"
    common.write(path, text)
    return path.relative_to(top).as_posix() if path.is_relative_to(top) else str(path)


def runs():
    """Is its server up, slow or not? Every other question starts a closed one; this one starts nothing."""
    refuse_from_temp()
    if lives():
        return True
    done = common.run([*_exe(), "service", "status"], 30)
    return not done.returncode and done.stdout.strip().startswith("http")


def guards(also=()):
    """Which guards do not stand, and which of `also`. One whose `setup` threw stands there as active, for a failed plugin loses its hooks: `stub.js` shows it by a command."""
    end, names = time.monotonic() + GUARDS_S, (*GUARDS, *also)
    while True:
        there = {p.get("id") for p in _api("GET", "/api/plugin" + _here()) or [] if (p.get("state") or {}).get("status") == "active"}
        gone = [name for name in names if name not in there]
        if not gone:
            shown = {c.get("name") for c in _api("GET", "/api/command" + _here()) or []}
            return [name for name in names if f"{name}-refusing" in shown]
        if time.monotonic() > end:
            return gone
        time.sleep(0.5)


AUTO = "/api/experimental/automation"


CLOCKS = ("clock", "timer")  # the session of our timer, and the one that v3.0.0 made for it, in the project


def _timers():
    """(the name of this checkout's timer, those there are): OpenCode allows two of one name."""
    name = f"kit-tick {hashlib.sha256(str(common.home()).encode()).hexdigest()[:8]}"
    return name, [a for a in _api("GET", AUTO) or [] if a.get("name") == name]


def timer_off(dry=False):
    """Takes the timer and the session it lives in away. False: there was neither. `dry`: only looks."""
    with contextlib.nullcontext() if dry else common.lock("timer"):
        there = bool(found := _timers()[1])
        for one in [] if dry else found:
            _api("DELETE", f"{AUTO}/{one['id']}")
        for path in (f"/api/session/{session_id(name, '')}" for name in CLOCKS):
            with contextlib.suppress(_Gone):
                _api("GET", path)
                there = True
                if not dry:
                    _api("DELETE", path)
    return there


def older_jobs(prefix, off=False):
    """(the automations that the kit before this one made for this checkout, the others that call its `jobs.py` here), by name;
    `off` deletes the first ones. Each is known by three things at once: that kit's whole command, this very folder in it, and
    the name it gives, `prefix` and the job. Its alarms that still wait have only the name and the folder."""
    here, found, others = os.path.normcase(common.home()), [], []
    for a in _api("GET", AUTO) or []:
        name, action = str(a.get("name") or ""), a.get("action") or {}
        command = str(action.get("command") or "").replace("\\", "/")
        m = re.fullmatch(r'(?:& )?(?:"[^"]+"|\'[^\']+\'|[^\s"\';&|]+) -I -X utf8 (["\']?)([^"\']+)/tools/jobs/jobs\.py\1 run ([\w.-]+)', command)
        job = m and action.get("type") == "shell" and os.path.normcase(m[2]) == here and name == prefix + m[3]
        alarm = name.startswith(prefix.rstrip(":") + "-alert:") and os.path.normcase(str(a.get("directory") or "")) == here
        if prefix and (job or alarm):
            found.append((name, a["id"]))
        elif os.path.normcase(f"{here}/tools/jobs/jobs.py") in os.path.normcase(command):
            others.append(name)
    for _, one in found if off else []:
        _api("DELETE", f"{AUTO}/{one}")
    return [name for name, _ in found], others


def timers():
    """Every automation that is on, whoever made it: `said` is what it runs, or the message that it sends (`kind` "message"), `when` its times in words."""
    out = []
    for a in _api("GET", AUTO) or []:
        action = a.get("action") or {}
        if a.get("status") == "active":
            said = action.get("command") or action.get("code") or action.get("prompt") or ""
            out.append({"id": a["id"], "name": str(a.get("name") or a["id"]), "kind": "message" if action.get("type") == "prompt" else "command",
                        "said": str(said), "folder": str(a.get("directory") or ""), "when": " ".join(str(x) for x in (a.get("trigger") or {}).values())})
    return out


def timer_turn(one, on):
    """Lets an automation rest or go on; its command, its hour and its id stay. False: it is not there any more."""
    path = f"{AUTO}/{one}"
    try:
        now = (_api("GET", path) or {}).get("status")
        if now in ("active", "paused") and now != ("active" if on else "paused"):
            _api("POST", f"{path}/{'resume' if on else 'pause'}")
    except _Gone:
        return False
    return True


def chat_times():
    """When each chat the owner had in this project was last used, in seconds."""
    with database() as db:
        mine = {chat["id"] for chat in chats(db)[0] if not chat["parent"] and not chat["ours"]}
        return [t / 1000 for sid, t in db.execute("select id, time_updated from session_v2") if sid in mine]


# A pull can write into the hidden folder, and the timer runs with nobody there. So its command, which lies in OpenCode and in no project, starts
# the kit only where the hidden folder's own git finds each file as it was committed; no commit reaches into that `.git`. It is named, never searched
# for: where it is gone git would climb to the project's; a file in its place is a submodule of theirs. The attribute files: one of theirs could have
# git read a changed file as ours. The two in `.kit`: the kit runs what stands in them. The place: git sees no file of theirs beside ours behind a link, nor in `Tools`, which macOS takes for `tools`.
# Compiled files go: git is not to name ours, and what `kit.py` starts by its own path (`app/follow.py`) would run theirs. No `"` in it, which
# PowerShell 5 loses.
LOOK = ("import os, runpy, shutil, subprocess, sys; top = sys.argv[1]; tools = os.path.join(top, 'tools'); at = os.path.join(tools, 'kit'); kit = os.path.join(at, 'kit.py'); "
        "env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}; "
        "there = os.path.isdir(top + '/.git') and os.path.realpath(at) == os.path.join(os.path.realpath(top), 'tools', 'kit') and 'tools' in os.listdir(top) and 'kit' in os.listdir(tools); "
        "[shutil.rmtree(x, True) for x, _, _ in os.walk(at) if there and x.endswith('__pycache__')]; "
        "r = subprocess.run(['git', '--icase-pathspecs', '--git-dir=' + top + '/.git', '--work-tree=' + top, 'ls-files', '-m', '-o', '-x', '.DS_Store', '--', "
        "'tools/kit', '.gita*', 'tools/.gita*', '.kit/ci.json', '.kit/profile.py'], capture_output=True, env=env); "
        "(not there or r.returncode or r.stdout) and sys.exit('gate: not started, the kit there is not as it was committed: ' + ascii((r.stdout + r.stderr)[:500])); "
        "sys.argv = [kit, 'tick', 'once']; runpy.run_path(kit, run_name='__main__')")


def _line(call):
    """`call` as a line for the shell that OpenCode's settings name. Where that is not sh's: PowerShell and Git's bash both read a program without quotes, and
    double ones behind it. A program whose path needs quotes is started by PowerShell; a sign that one of them reads inside quotes only it can take.
    No form reaches cmd: OpenCode puts a backslash before each double quote there, so no word with a space in it arrives whole."""
    if not common.WIN:
        return shlex.join(call)
    call = [x.replace("\\", "/") for x in call]
    line = "& " + " ".join("'" + x.replace("'", "''") + "'" for x in call)
    if re.search('[$`"\u201c-\u201f]', line):
        return line
    if re.fullmatch(r"[\w./:-]+", call[0], re.A):
        return " ".join([call[0], *(f'"{x}"' for x in call[1:])])
    return f'powershell -NoProfile -NonInteractive -Command "{line}"'


def _tick_line():
    """What the timer runs. An early kit, in the project itself, has no git of its own to ask."""
    *python, kit = common.kit_cmd()
    top = common._hidden()
    call = [*python, "-c", LOOK, str(top)] if top else [*python, kit, "tick", "once"]
    return _line(call)


def timer(there=False):
    """OpenCode itself starts the command, in the shell that the settings around the timer's folder name, before a line of ours looks: so it
    lives in an empty folder. One of v3.0.0 lies in the project and keeps that folder when its session is moved: it is made anew, and goes last,
    for the tick that asks may be its own. `there`: only such a one is of interest."""
    line = _tick_line()
    with common.lock("timer"):  # OpenCode makes a second one of the same name, and both would run
        name, found = _timers()
        old = [a for a in found if a.get("directory") and Path(a["directory"]) != Path(_nowhere())]
        found = [a for a in found if a not in old]
        if not found and (old or not there):
            sid = session_id(CLOCKS[0], "")  # an automation lives in a session; archived, it stays out of his list
            _create(sid, name, _nowhere(), metadata={"kit": {"role": "timer"}}, permissions=[  # his own `ask` would refuse it
                {"action": "shell", "resource": "*", "effect": "allow"}])
            _archive(sid, True)
            found = [_api("POST", AUTO, {
                "name": name, "sessionID": sid, "trigger": {"type": "every", "every": EVERY},
                "action": {"type": "shell", "command": line}})]
        elif found and (found[0].get("action") or {}).get("command") != line:  # another Python, the kit moved, or a line of v3.0.0, which PowerShell alone reads
            _api("PATCH", f"{AUTO}/{found[0]['id']}", {"action": {"type": "shell", "command": line}})
        for one in old:
            _api("DELETE", f"{AUTO}/{one['id']}")
        if old:
            with contextlib.suppress(_Gone):
                _api("DELETE", f"/api/session/{session_id(CLOCKS[1], '')}")
    return found[0]["id"] if found else None


def spend(sid, until=None):
    """`in`: tokens read at full price or written into the cache; `cached`: read from it. A compaction costs tokens and is
    no step of the session's own."""
    out = {"model": None, "in": 0, "cached": 0, "out": 0, "steps": 0}
    with database() as db:
        for r in db.execute("select type, json_extract(data, '$.model') model, json_extract(data, '$.tokens') tokens from "
                            "session_message where session_id = ? and type in ('assistant', 'compaction') and "
                            "time_created <= ? order by seq", (sid, ms(until) if until else 2 ** 62)):
            tokens = json.loads(r["tokens"] or "{}")
            cache = tokens.get("cache") or {}
            out["in"] += (tokens.get("input") or 0) + (cache.get("write") or 0)
            out["cached"] += cache.get("read") or 0
            out["out"] += (tokens.get("output") or 0) + (tokens.get("reasoning") or 0)
            if r["type"] == "assistant":
                model = json.loads(r["model"] or "{}")
                out["steps"] += 1
                out["model"] = f"{model['providerID']}/{model['id']}" if model else out["model"]
    return out
