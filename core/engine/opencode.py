"""OpenCode as the engine. What happened is read from its database, read-only: a session's 2,000 messages take 10 ms.
Who works right now, and every change, goes through `opencode api`: 0.25 s a call. `README.md` lists the traps."""
import contextlib
import datetime
import hashlib
import json
import os
import re
import shlex
import shutil
import sqlite3
import time
from pathlib import Path
from urllib.parse import quote

import common
from engine import said

OWN = {"guarded": [".opencode/plugins/", "opencode.json", "opencode.jsonc"], "generated": [".opencode/agents/"]}
OURS = "ses_kit"
GUARDS = ("git-guard", "outside")  # nothing else stands between a shell command and the project
SETTLE_S = 5  # just after a server start the first answers list no plugin of the project
EVERY = "5 minutes"
# The last line that fits wins. An action no line names falls to the owner's own `ask`, and nobody is there to answer.
OPEN = [("*", "*", "allow")]
# `*_*`: the tools of every MCP server, `<server>_<tool>`, whichever servers this machine has.
SHUT = [("*_*", "*", "deny"), ("external_directory", "*", "allow"),
        *((tool, "*", "deny") for tool in ("skill", "execute", "classify")),
        *(("read", secret, "deny") for secret in ("*.env", "*.env.*", ".credentials.json",
                                                    "*/.credentials.json", "auth.json", "*/auth.json"))]


class _Gone(common.Refused):
    """The session does not exist."""


def _exe():
    found = shutil.which("opencode") or common.refuse("no `opencode` on the path", "install OpenCode", 2)
    if common.WIN and found.lower().endswith((".cmd", ".bat")):
        # `cmd.exe` would run what stands behind a `&` in a message, so call the program behind npm's launcher.
        launcher, found = found, Path(found).parent / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe"
        if not found.is_file():
            common.refuse(f"{launcher} is a batch file with no {found} behind it: a message could run as a command",
                          "npm install -g @opencode/cli, or put the folder of opencode.exe first on the path", 2)
    return [str(found)]


def _api(method, path, body=None):
    done = common.run([*_exe(), "api", method, path, *([] if body is None else ["-d", json.dumps(body)])], 60)
    try:
        out = json.loads(done.stdout.strip() or "{}")
    except ValueError:
        out = None
    if done.returncode or not isinstance(out, dict) or "_tag" in out or "error" in out:  # an error may exit 0
        text = (done.stdout + done.stderr).strip()
        if "SessionNotFound" in text:
            raise _Gone(f"no session at {path}", "start it again", 2)
        common.refuse(f"opencode api {method} {path.partition('?')[0]}: {text[:300]}", "is OpenCode running?", 2)
    return out.get("data")


def _here():
    return f"?location%5Bdirectory%5D={quote(str(common.main_checkout()), safe='')}"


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


def _in_project(folder, main):
    try:
        return common.main_tree(folder) == main
    except (common.Refused, OSError):  # a folder that is gone, or of no repository
        return False


_db, _ms = database, ms  # the names `core/find/` used before; they go once it uses the others


def _place(folder, main):
    """`own`, `other` (a repository that is not this one), `none` (no repository) or `gone`."""
    if _in_project(folder, main):
        return "own"
    if not Path(folder).is_dir():  # a lane that is removed: still ours
        return "own" if Path(f"{main}-wt") in Path(folder).resolve().parents else "gone"
    with contextlib.suppress(common.Refused, OSError):
        return "other" if common.root(folder) else "none"
    return "none"


def chats(db):
    """(every chat of this project, how many children were left out because their folder is gone and nobody can tell whose
    they are). `db`: from `database()`. Unlike `sessions()` it needs no server and has no limit in time. Its folders are
    the repository, its worktrees and the lanes that are removed. A child that works in no repository belongs to its
    parent; a chat in another repository is never listed."""
    rows = {r["id"]: r for r in db.execute("select id, parent_id, directory, title, agent, metadata from session_v2")}
    main = common.main_tree()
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
    shells = {(s.get("metadata") or {}).get("sessionID") for s in _api("GET", "/api/shell" + _here()) or []}
    main, out = common.main_tree(), []
    with database() as db:
        rows = db.execute("select * from session_v2 where time_updated >= ? or id in (select value from json_each(?))",
                          ((time.time() - since_h * 3600) * 1000, json.dumps(list(busy)))).fetchall()
        here = {folder: _in_project(folder, main) for folder in {r["directory"] for r in rows}}
        for r in (r for r in rows if here[r["directory"]]):
            ours, at_work = r["id"].startswith(OURS), r["id"] in busy
            kit = (json.loads(r["metadata"] or "{}").get("kit") or {}) if ours else {}
            last = _last(db, r["id"]) or r["time_created"]
            # Cut off by a restart: the database shows a turn that began and never ended.
            ended = r["time_idle"] and r["time_idle"] >= (r["time_busy"] or 0)
            out.append({"id": r["id"], "role": kit.get("role") or r["agent"], "batch": kit.get("batch"),
                        "title": r["title"], "parent": r["parent_id"], "ours": ours, "busy": at_work,
                        "waits": r["id"] in shells, "idle_since": None if at_work else _iso(
                            r["time_idle"] if ended else last), "last": _iso(last),
                        "failed": _why(db, r["id"]) if ended and not at_work and r["idle_outcome"] == "failed" else None,
                        "updated": _iso(r["time_updated"]), "closed": r["time_archived"] is not None})
    return out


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


def _timed(data):
    """An automation sent this `user` message, not the owner."""
    return "automation" in (data.get("metadata") or {})


def _typed(data):
    """The owner's own words in a `user` message: a plugin may have rewritten his prompt, and that text is not his."""
    return ((data.get("metadata") or {}).get("promptPolish") or {}).get("original") or data.get("text") or ""


def messages(sid, since=None):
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
            by_hand = r["type"] == "user" and not child["parent_id"] and not _timed(data)
            agent = r["type"] == "assistant"
            out.append({"id": r["id"], "at": _iso(r["time_created"]),
                        "who": "agent" if agent else "owner" if by_hand else "code",
                        "text": "\n".join(mine["text"]) if agent else _typed(data), "tools": mine["tool"],
                        "aborted": error.get("type") == "aborted",
                        "failed": error.get("message") or "failed" if error and error.get("type") != "aborted" else None})
    return out


def session_id(role, batch):
    return OURS + hashlib.sha256(f"{common.main_checkout().as_posix()}|{role}|{batch}".encode()).hexdigest()[:24]


def _awake():
    if gone := guards():
        common.refuse(f"guard not loaded: {', '.join(gone)}", "kit status; then restart OpenCode", 2)


def _say(sid, text, key):
    # The id makes a second send of one key the same message, and OpenCode answers with the first.
    name = "msg_kit" + hashlib.sha256(f"{sid}|{key}".encode()).hexdigest()[:24]
    kept = _api("POST", f"/api/session/{sid}/synthetic", {"id": name, "text": text, "metadata": {"source": "kit"}}) or {}
    if (kept.get("payload") or {}).get("text", text) != text:
        common.refuse(f"key {key!r} was sent with another text", "a new key", 2)


def _archive(sid, yes):
    try:
        _api("PATCH", f"/api/session/{sid}", {"archived": yes})
        return True
    except _Gone:
        return False


def _create(sid, title, **more):
    """The session, new or as it is: creating it again changes nothing."""
    return _api("POST", "/api/session", {"id": sid, "title": title, "location": {
        "directory": str(common.main_checkout())}, **more})


def start(role, batch, text, key, model, effort):
    """`model` is a key of `models()`."""
    _awake()
    sid = session_id(role, batch)
    provider, _, name = model.partition("/")
    want = {"providerID": provider, "id": name, **({"variant": effort} if effort else {})}
    now = _create(sid, f"{role} {batch}", agent=role, model=want, metadata={"kit": {"role": role, "batch": batch}})
    if (now.get("time") or {}).get("archived"):
        _archive(sid, False)
    if now.get("model") != want:
        _api("POST", f"/api/session/{sid}/model", {"model": want})
    _say(sid, text, key)
    return sid


def send(sid, text, key):
    _awake()
    if not _archive(sid, False):  # an archived session would wake and stay out of his list
        return False
    _say(sid, text, key)
    return True


def close(sid):
    return _archive(sid, True)


def _rules(role, spawns):
    """The permission lines of one role, the later ones stronger."""
    out = [*OPEN, *SHUT, ("subagent", "*", "deny"), *(("subagent", name, "allow") for name in spawns)]
    if (edit := role.get("edit")) is None:
        # OpenCode's tool `opencode_worktree_remove` asks for `edit` of the folder it removes: a lane goes by `kit drop`.
        out += [("edit", "*-wt/*", "deny"), ("edit", "*-wt/*/*", "allow")]
    else:
        out.append(("edit", "*", "deny"))
        for path in edit:
            # `.work/` may lie outside the main checkout: it stands in the first worktree.
            out += [("edit", p, "allow") for p in ([path, "*/" + path] if path.startswith(".work/") else [path])]
    return out + [(tool, "*", "deny") for tool in role.get("deny") or [] if isinstance(tool, str)]


def write_agents(roles):
    """`roles`: {name: its entry in roles.json, plus "text", its brief, and "starts_on", [model, effort], if its file names
    them}. A file of the project itself is never replaced."""
    if theirs := foreign_agents(roles):
        common.refuse(f"not the kit's, and in its way: {', '.join(theirs)}", "move or rename them, then run this again")
    children = {name for role in roles.values() for name in role.get("may_spawn") or []}
    if missing := children - set(roles):
        common.refuse(f"may_spawn names no role: {', '.join(sorted(missing))}", "add it to roles.json")
    files = {}
    for name, role in roles.items():
        lines = [f"  - {json.dumps(dict(zip(('action', 'resource', 'effect'), rule)))}"
                 for rule in _rules(role, role.get("may_spawn") or [])]
        files[f".opencode/agents/{name}.md"] = "\n".join([
            "---", f"description: The {name} of the kit", f"mode: {'subagent' if name in children else 'primary'}",
            *([f"model: {json.dumps('#'.join(role['starts_on']))}"] if "starts_on" in role else []),
            "permissions:", *lines, "---", "## This role, every turn", "", role.get("text", "").strip(), ""])
    for path, text in files.items():
        common.write(common.root() / path, text)
    return list(files)


def foreign_agents(names):
    """The agent files of these names that `write_agents` did not write: `kit deploy` leaves them alone."""
    files = {f".opencode/agents/{name}.md": f"\ndescription: The {name} of the kit\n" for name in names}
    return [path for path, mark in files.items() if (at := common.root() / path).exists() and not (
        at.is_file() and mark.encode() in at.read_bytes().replace(b"\r\n", b"\n"))]


def check():
    """Refuses an OpenCode the kit cannot work with, before `kit deploy` writes anything."""
    said = common.run([*_exe(), "--version"], 60).stdout.strip()
    if tuple(map(int, re.findall(r"\d+", said)[:3])) < (2, 4, 1):
        common.refuse(f"OpenCode {said or 'without a version'} is too old", "install 2.4.1 or newer", 2)


def owner_said(words, days=7):
    """Only in this project: a yes to another one allows nothing here."""
    since, texts, main = (time.time() - days * 86400) * 1000, [], common.main_tree()
    theirs = "from session_v2 s join {} x on x.session_id = s.id where s.time_updated >= :since and s.parent_id is " \
             "null and s.id not like 'ses\\_kit%' escape '\\' and x.time_created >= :since and "
    with database() as db:
        for r in db.execute(f"select s.id, x.time_created at, x.data {theirs.format('session_message')} "
                            "x.type = 'user'", {"since": since}):
            data = json.loads(r["data"])
            if not _timed(data):
                texts.append({"sid": r["id"], "at": _iso(r["at"]), "text": _typed(data)})
        for r in db.execute(f"select s.id, x.time_updated at, x.data {theirs.format('session_part')} "
                            "x.type = 'tool' and json_extract(x.data, '$.name') = 'question'", {"since": since}):
            answers = ((json.loads(r["data"]).get("state") or {}).get("metadata") or {}).get("answers") or []
            texts += [{"sid": r["id"], "at": _iso(r["at"]), "text": text} for some in answers for text in some or []]
        here = {r["id"] for r in db.execute("select id, directory from session_v2 where time_updated >= ?", (since,))
                if _in_project(r["directory"], main)}
    return said.find(words, [t for t in texts if t["sid"] in here])


def models():
    end = time.monotonic() + SETTLE_S
    try:
        while not (rows := _api("GET", "/api/model" + _here())) and time.monotonic() < end:  # it only now opens the folder
            time.sleep(0.5)
        # `default` is no variant: OpenCode takes it for every model, and asks without one.
        return {f"{m['providerID']}/{m['id']}": {
            "input": (m.get("limit") or {}).get("input"),
            "efforts": [*(v["id"] for v in m["variants"]), "default"] if isinstance(m.get("variants"), list) else None}
                for m in rows} or None
    except (common.Refused, TypeError, KeyError):
        return None


def guards():
    """One whose `setup` threw stands there as active, for a failed plugin loses its hooks: `stub.js` shows it by a command."""
    end = time.monotonic() + SETTLE_S
    while True:
        there = {p.get("id") for p in _api("GET", "/api/plugin" + _here()) or [] if (p.get("state") or {}).get("status") == "active"}
        gone = [name for name in GUARDS if name not in there]
        if not gone:
            shown = {c.get("name") for c in _api("GET", "/api/command" + _here()) or []}
            return [name for name in GUARDS if f"{name}-refusing" in shown]
        if time.monotonic() > end:
            return gone
        time.sleep(0.5)


AUTO = "/api/experimental/automation"


def _timers():
    """(the name of this checkout's timer, those there are): OpenCode allows two of one name."""
    name = f"kit-tick {hashlib.sha256(str(common.main_checkout()).encode()).hexdigest()[:8]}"
    return name, [a for a in _api("GET", AUTO) or [] if a.get("name") == name]


def timer_off(dry=False):
    """Takes the timer and the session it lives in away. False: there was neither. `dry`: only looks."""
    path = f"/api/session/{session_id('timer', '')}"
    with contextlib.nullcontext() if dry else common.lock("timer"):
        there = bool(found := _timers()[1])
        for one in [] if dry else found:
            _api("DELETE", f"{AUTO}/{one['id']}")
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
    here, found, others = os.path.normcase(common.main_checkout()), [], []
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


def chat_times():
    """When each chat the owner had in this project was last used, in seconds."""
    with database() as db:
        mine = {chat["id"] for chat in chats(db)[0] if not chat["parent"] and not chat["ours"]}
        return [t / 1000 for sid, t in db.execute("select id, time_updated from session_v2") if sid in mine]


def timer():
    call = [*common.kit_cmd(), "tick", "once"]
    line = "& " + " ".join("'" + x.replace("'", "''") + "'" for x in call) if common.WIN else shlex.join(call)
    with common.lock("timer"):  # OpenCode makes a second one of the same name, and both would run
        name, found = _timers()
        if not found:
            sid = session_id("timer", "")  # an automation lives in a session; archived, it stays out of his list
            _create(sid, name, metadata={"kit": {"role": "timer"}}, permissions=[  # his own `ask` would refuse it
                {"action": "shell", "resource": "*", "effect": "allow"}])
            _archive(sid, True)
            found = [_api("POST", AUTO, {
                "name": name, "sessionID": sid, "trigger": {"type": "every", "every": EVERY},
                "action": {"type": "shell", "command": line}})]
        elif (found[0].get("action") or {}).get("command") != line:  # another Python, or the kit moved
            _api("PATCH", f"{AUTO}/{found[0]['id']}", {"action": {"type": "shell", "command": line}})
    return found[0]["id"]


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
