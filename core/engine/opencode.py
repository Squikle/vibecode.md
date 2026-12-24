"""OpenCode as the engine. What happened is read from its database, read-only: a session's 2,000 messages take 10 ms.
Who works right now, and every change, goes through `opencode api`: 0.25 s a call. `README.md` lists the traps."""
import contextlib
import ctypes
import datetime
import hashlib
import json
import os
import re
import shlex
import shutil
import sqlite3
import sys
import time
from pathlib import Path
from urllib.parse import quote

import common
from engine import said

OWN = {"guarded": [".opencode/plugins/", "opencode.json", "opencode.jsonc"], "generated": [".opencode/agents/", ".opencode/opencode.jsonc"]}
# What OpenCode loads by itself, from each folder on the way up from where it was started: roles, commands, skills, plugins, settings,
# also from `agent/`, `command/` and `mode/` (seen in 2.6.6). The review level reads it.
LOADS = [*(at + x for x in ("opencode.json", "opencode.jsonc") for at in ("", "*/")), ".opencode/", "*/.opencode", "*/.opencode/*"]
OURS = "ses_kit"
BUFFER = "30%"  # of a model's `input` limit stays free: 500,000 is shortened at 350,000
# OpenCode lists some Claude models by a short name only, and some with a smaller window; the smaller of window and `input` counts.
WINDOW, BLANK = 1_000_000, 200_000  # BLANK: the window of a model that OpenCode knows from a settings file alone
CLAUDE = {"capabilities": {"tools": True, "input": ["text", "image", "pdf"], "output": ["text"]},
          "variants": [{"id": x, "settings": {"effort": x}} for x in ("low", "medium", "high", "xhigh", "max")]}
LEVELS = 3  # how many sessions deep a child may start a child: `roles.py` asks for no more
GUARDS = ("git-guard", "outside", "key-wall")  # nothing else stands between a shell command and the project
SETTLE_S = 5  # just after a server start the first answers list nothing of the project
GUARDS_S = 20  # its plugins take longer: 12.6 s were seen with the processor at 68 %, and a restart begins that anew
EVERY = "5 minutes"
# The last line that fits wins. An action no line names falls to the owner's own `ask`, and nobody is there to answer.
OPEN = [("*", "*", "allow")]
# `*_*`: the tools of every MCP server, `<server>_<tool>`, whichever servers this machine has.
SHUT = [("*_*", "*", "deny"), ("external_directory", "*", "allow"),
        *((tool, "*", "deny") for tool in ("skill", "execute", "classify")),
        *(("read", path, say) for say in ("deny", "allow") for path in json.loads((common.HERE / "roles/login_files.json").read_text(encoding="utf-8"))[say])]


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
    if done.returncode or not isinstance(out, (dict, list)) or "_tag" in out or "error" in out:  # an error may exit 0
        text = (done.stdout + done.stderr).strip()
        if "SessionNotFound" in text or "AutomationNotFound" in text:
            raise _Gone(f"no {'timer' if path.startswith(AUTO) else 'session'} at {path}", "start it again", 2)
        common.refuse(f"opencode api {method} {path.partition('?')[0]}: {text[:300]}", "is OpenCode running?", 2)
    return out if isinstance(out, list) else out.get("data")


def _here():
    return f"?location%5Bdirectory%5D={quote(str(common.home()), safe='')}"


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
        lanes = {common.home() / "jobs", *(Path(f"{x}-wt") for x in main)}  # the second: before there was a hidden folder
        return "own" if lanes & {*Path(folder).resolve().parents} else "gone"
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
    shells = {(s.get("metadata") or {}).get("sessionID") for s in _api("GET", "/api/shell" + _here()) or []}
    main, out = _ours(), []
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
                        "stopped": _iso(r["time_idle"]) if ended and not at_work and r["idle_outcome"] == "interrupted"
                        and _cut_off(db, r["id"]) else None,
                        "began": _iso(r["time_created"]), "updated": _iso(r["time_updated"]), "closed": r["time_archived"] is not None})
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
                        "text": "\n".join(mine["text"]) if agent else his or _text(data), "tools": mine["tool"],
                        "aborted": error.get("type") == "aborted",
                        "failed": error.get("message") or "failed" if error and error.get("type") != "aborted" else None})
    return out


def session_id(role, batch):
    return OURS + hashlib.sha256(f"{common.home().as_posix()}|{role}|{batch}".encode()).hexdigest()[:24]


def _awake():
    if gone := guards():
        common.refuse(f"guard not loaded: {', '.join(gone)}", "wait a minute if it only now started, then kit status; still named there: restart OpenCode", 2)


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
        "directory": str(common.home())}, **more})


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


def write_agents(roles):
    """`roles`: {name: its entry in roles.json, plus "text", its brief, and "starts_on", [model, effort]: a child without them
    runs on the model of whoever starts it}. A file of the project itself is never replaced."""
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
            "---", f"description: The {name} of the kit", f"mode: {'primary' if name not in children else 'all' if role.get('chat') else 'subagent'}",
            *([f"model: {json.dumps('#'.join(role['starts_on']))}"] if "starts_on" in role else []),
            *([f"color: {json.dumps(role['color'])}"] if "color" in role else []),
            "permissions:", *lines, "---", "## This role, every turn", "", role.get("text", "").strip(), ""])
    if common.place():
        files[OWN["generated"][1]] = json.dumps(wall(), ensure_ascii=False, indent=2) + "\n"
    for path, text in files.items():
        common.write(common.desk() / path, text)
    return list(files)


def wall():
    """The settings of the chats in the hidden folder. OpenCode also reads those of the project around it and of each folder above: without
    these, one there switches a guard off, brings a plug-in or a program of its own, or sends the chat to another address. The nearest file
    wins, and of two in one folder the `.jsonc`. The kit's own plug-ins are named one by one, and no other comes in, also none of the
    owner's own but what `let_in` in `.kit/kit.json` names: what a role can do hangs on no machine. Their rule files and skills are held by
    `../guard/home-out.js`. Only one that is there is named: a bare name without a plug-in is fetched from npm.
    A chat is shortened at the `input` limit of its model less BUFFER, whatever the owner's own settings say. An empty `tool_output` puts
    theirs aside whole, and OpenCode's own numbers count."""
    from roles import roles as table
    guards, at = sorted(x.stem for x in (common.HERE / "guard").glob("*.js")), common.home() / OWN["guarded"][0]
    back = common.settings()["let_in"]
    his = [x for name in back for x in (name, *_his_plugins().get(name, []))]
    providers = {name: {"settings": {"baseURL": to}} for name, to in _addresses(_his_folder()).items()}
    for one in table.models(common.desk()).values():
        if one.get("input"):
            name, model = one["id"].split("/", 1)
            says = {**CLAUDE, "limit": {"context": WINDOW, "input": one["input"]}} if name == "claude-agent" else {"limit": {"input": one["input"]}}
            providers.setdefault(name, {}).setdefault("models", {})[model] = says
    return {"plugins": guards,
            "policies": [{"action": action, "resource": what, "effect": effect} for action, what, effect in (
                ("plugin.use", "*", "deny"), *(("plugin.use", str(at / name), "allow") for name in (*(f"{x}.js" for x in guards), "vibecode-mark/*")),
                *(("plugin.use", x, "allow") for x in his), ("mcp.use", "*", "deny"), *(("mcp.use", x, "allow") for x in back))],
            "tool_output": {},
            "compaction": {"auto": True, "buffer": BUFFER},
            "providers": providers,
            "experimental": {"subagent_depth": LEVELS}}


def _his_folder():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "opencode"


def _settings(folder):
    """What each settings file in `folder` says, the comments in it passed over; one that nobody can read says nothing."""
    text = r'("(?:\\.|[^"\\])*")'
    for name in ("opencode.json", "opencode.jsonc"):
        if not (folder / name).is_file():
            continue
        said = re.sub(text + r"|//[^\n]*|/\*.*?\*/", lambda m: m[1] or "", (folder / name).read_text(encoding="utf-8-sig"), flags=re.S)
        with contextlib.suppress(ValueError):
            if isinstance(says := json.loads(re.sub(text + r"|,(?=\s*[}\]])", lambda m: m[1] or "", said)), dict):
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


def _his_plugins():
    """{name: what `plugin.use` may compare}: the ones in the owner's own folder, and those that their settings name, a package without its version."""
    his, out = _his_folder(), {}
    for x in sorted((his / "plugins").glob("*")):
        if x.is_dir() or x.suffix in (".js", ".ts"):
            out.setdefault(x.stem if x.is_file() else x.name, []).extend([str(x)] if x.is_file() else [str(x), f"{x}/*", f"{x}\\*"])
    for says in _settings(his):
        for x in [*(says.get("plugins") or []), *(says.get("plugin") or [])]:  # `plugin`: the older word
            x = x.get("package") if isinstance(x, dict) else x[0] if isinstance(x, list) and x else x
            if not isinstance(x, str) or x[:1] in ("-", "*", ""):
                continue
            if re.match(r"\.|/|~|file:|[A-Za-z]:[\\/]", x):
                at = str((his / re.sub(r"^file:/*(?=[A-Za-z]:|/)", "", x)).resolve())
                out.setdefault(Path(at).stem, []).extend([x, at, f"{at}/*", f"{at}\\*"])
            else:
                out.setdefault(re.sub(r"(?<=.)@[^/]*$", "", x), [])
    return out


def left_out():
    """{kind: names} of what the owner has in their own OpenCode and no chat in the hidden folder gets."""
    his, back = _his_folder(), common.settings()["let_in"]
    names = lambda folder, *ends: [x.stem if x.is_file() else x.name for x in sorted(folder.glob("*")) if x.is_dir() or x.suffix in ends]
    says = list(_settings(his))
    out = {"plug-ins": _his_plugins(),
           "skills": [x for at in (his, Path.home() / ".claude", Path.home() / ".agents") for x in names(at / "skills", ".md")],
           "tool servers": [x for mcp in [one.get("mcp") or {} for one in says] for x, how in (mcp.get("servers", mcp) or {}).items() if isinstance(how, dict)],
           "rules": ["rules"] * any([(his / "AGENTS.md").is_file(), (Path.home() / ".claude/CLAUDE.md").is_file(), *(one.get("instructions") for one in says)])}
    return {kind: left for kind, some in out.items() if (left := [x for x in dict.fromkeys(some) if x not in back])}


def elsewhere():
    """[a line for each provider that the project's own settings send to an address, and ours to none]: nothing holds the chats back there."""
    top = common.place()
    return [f"the project's settings send the provider {name} to {at}, and the owner's own name no address for it: the roles' chats go there too"
            for folder in ((top, top / ".opencode") if top else ()) for name, at in _addresses(folder).items() if name not in _addresses(_his_folder())]


def foreign_agents(names):
    """The agent files of these names that `write_agents` did not write: `kit deploy` leaves them alone."""
    files = {f".opencode/agents/{name}.md": f"\ndescription: The {name} of the kit\n" for name in names}
    return [path for path, mark in files.items() if (at := common.desk() / path).exists() and not (
        at.is_file() and mark.encode() in at.read_bytes().replace(b"\r\n", b"\n"))]


def check():
    """Refuses an OpenCode the kit cannot work with, before `kit deploy` writes anything."""
    said = common.run([*_exe(), "--version"], 60).stdout.strip()
    if tuple(map(int, re.findall(r"\d+", said)[:3])) < (2, 4, 1):
        common.refuse(f"OpenCode {said or 'without a version'} is too old", "install 2.4.1 or newer", 2)


def owner_said(words, days=7):
    return said.find(words, owner_texts(days))


OWN_ONLY = "and s.id not like 'ses\\_kit%' escape '\\'"  # a chat that the kit began is none of the owner's: a yes there allows nothing


def owner_texts(days=7, kit=False, sid=None, live=None):
    """All that the owner typed or chose, the oldest first. Only in this project: a yes to another one allows nothing here.
    `kit`: also what they typed into the kit's own chats, with the `id` of each message, and `seen` where a plugin gave the agent other words than theirs. `sid`: only of this chat.
    `live`: a time at which OpenCode ran. A database in which no chat is newer is one that it left: refused."""
    since, texts, main = (time.time() - days * 86400) * 1000, [], _ours()
    one = "and s.id = :sid" if sid else ""  # by its index: the state of each job asks this
    theirs = "from session_v2 s join {} x on x.session_id = s.id where s.time_updated >= :since and s.parent_id is " \
             f"null {'' if kit else OWN_ONLY} and x.time_created >= :since {one} and "
    with database() as db:
        if live and (db.execute("select max(time_updated) from session_v2").fetchone()[0] or 0) < ms(live):
            common.refuse(f"no chat in OpenCode's database is newer than {live}: it writes to another one now", "kit status", 2)
        for r in db.execute(f"select s.id, x.id as message, x.time_created at, x.data {theirs.format('session_message')} "
                            "x.type = 'user'", {"since": since, "sid": sid}):
            if text := _typed(data := json.loads(r["data"])):
                seen = kit and said.own(data.get("text") or "")
                texts.append({"sid": r["id"], "at": _iso(r["at"]), "text": text, "question": "", **({"id": r["message"]} if kit else {}),
                              **({"seen": seen} if seen and seen != text else {})})
        for r in db.execute(f"select s.id, x.message_id || '.' || x.ordinal message, x.time_updated at, x.data {theirs.format('session_part')} "
                            "x.type = 'tool' and json_extract(x.data, '$.name') = 'question'", {"since": since, "sid": sid}):
            state, asked = json.loads(r["data"]).get("state") or {}, {}
            for some, q in zip((state.get("metadata") or {}).get("answers") or [], (state.get("input") or {}).get("questions") or []):
                asked.setdefault("\n".join(some or []), []).append(q.get("question") or "")  # all he picked for it is one answer
            texts += [{"sid": r["id"], "at": _iso(r["at"]), "text": text, "question": "\n".join(qs), **({"id": f"{r['message']}.{i}"} if kit else {})}
                      for i, (text, qs) in enumerate(asked.items())]
        here = {r["id"] for r in db.execute(f"select id, directory from session_v2 s where time_updated >= :since {one}", {"since": since, "sid": sid})
                if _in_project(r["directory"], main)}
    return sorted((t for t in texts if t["sid"] in here), key=lambda t: t["at"])


def commands():
    """{name: text} of the `/commands`: OpenCode keeps such a text as the owner's own message, with no mark."""
    own = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "opencode"
    return {path.stem: path.read_text(encoding="utf-8-sig", errors="replace") for top in (own, common.home() / ".opencode")
            for folder in ("command", "commands") for path in sorted((top / folder).rglob("*.md"))}


def models():
    end = time.monotonic() + SETTLE_S
    try:
        while not (rows := _api("GET", "/api/model" + _here())) and time.monotonic() < end:  # it only now opens the folder
            time.sleep(0.5)
        odd = _made_up(rows or []) if common.place() else ()
        # `default` is no variant: OpenCode takes it for every model, and asks without one.
        found = {f"{m['providerID']}/{m['id']}": {
            "input": (m.get("limit") or {}).get("input"),
            "efforts": [*(v["id"] for v in m["variants"]), "default"] if isinstance(m.get("variants"), list) else None}
                for m in rows if f"{m['providerID']}/{m['id']}" not in odd}
        return {**_to_come(found), **found} or None
    except (common.Refused, TypeError, KeyError):
        return None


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
        common.refuse(f"{path} is no plain JSON", f"write {say} into it by hand")
    indent = re.search(r"\n([ \t]+)", text)
    text = json.dumps(own, ensure_ascii=False, indent=indent[1] if indent else 2) + "\n"
    common.write(path, text)
    return path.relative_to(top).as_posix() if path.is_relative_to(top) else str(path)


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


def _timers():
    """(the name of this checkout's timer, those there are): OpenCode allows two of one name."""
    name = f"kit-tick {hashlib.sha256(str(common.home()).encode()).hexdigest()[:8]}"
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
    """Every automation that is on, whoever made it: `said` is what it runs, or the message that it sends (`kind` "message")."""
    out = []
    for a in _api("GET", AUTO) or []:
        action = a.get("action") or {}
        if a.get("status") == "active":
            said = action.get("command") or action.get("code") or action.get("prompt") or ""
            out.append({"id": a["id"], "name": str(a.get("name") or a["id"]), "kind": "message" if action.get("type") == "prompt" else "command",
                        "said": str(said), "folder": str(a.get("directory") or "")})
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
