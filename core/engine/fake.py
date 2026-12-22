"""An engine with no coding tool behind it, for tests: `"engine": "fake"` in `.kit/kit.json`. Its whole world is
`.work/kit/fake.json`, which a test may write itself:

{"sessions": [as `sessions()` gives them], "messages": {sid: [as `messages()` gives them, plus "key"]},
 "models": {id: {"input": n, "efforts": [names]}} | null, "guards": [names that did not load], "away": true: the server is off,
 "spend": {sid: as `spend()`}, "timer": true: there is one, "older_jobs": [names of the older kit's timers]}"""
import copy
import datetime
import hashlib
import json

import common
from engine import said

OWN = {"guarded": [".fake/plugins/"], "generated": [".fake/agents/"]}
EMPTY = {"sessions": [], "messages": {}, "models": None, "guards": [], "away": False, "spend": {}, "timer": False, "older_jobs": []}


def _path():
    return common.work() / "kit" / "fake.json"


def _load():
    return {**copy.deepcopy(EMPTY), **(common.read(_path()) or {})}


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _find(world, sid):
    return next((s for s in world["sessions"] if s["id"] == sid), None)


def _awake():
    if gone := guards():
        common.refuse(f"guard not loaded: {', '.join(gone)}", "kit status", 2)


def _asked(world):
    """What the real engine asks its server for fails while that is off; what it reads from the database does not."""
    if world["away"]:
        common.refuse("the server is away", "start it", 2)
    return world


def _say(world, session, text, key):
    """Brings the session back and gives it the text, once per key."""
    session["closed"] = False
    texts = world["messages"].setdefault(session["id"], [])
    for m in texts:
        if m.get("key") == key:
            return None if m["text"] == text else common.refuse(f"key {key!r} was sent with another text", "a new key", 2)
    at = _now()
    texts.append({"id": f"msg{len(texts) + 1}", "at": at, "who": "code", "text": text, "tools": [], "aborted": False,
                  "failed": None, "key": key})
    session.update(busy=True, idle_since=None, last=at, updated=at)


def sessions(since_h=24):
    world = _asked(_load())
    since = (datetime.datetime.now() - datetime.timedelta(hours=since_h)).isoformat(timespec="seconds")
    return [s for s in world["sessions"] if s["updated"] >= since]


def messages(sid, since=None):
    return [m for m in _load()["messages"].get(sid, []) if not since or m["at"] >= since]


def session_id(role, batch):
    return "ses_kit" + hashlib.sha256(f"{common.main_checkout().as_posix()}|{role}|{batch}".encode()).hexdigest()[:24]


def start(role, batch, text, key, model, effort):
    with common.lock("fake"):
        _awake()
        world, sid, at = _load(), session_id(role, batch), _now()
        session = _find(world, sid)
        if not session:
            session = {"id": sid, "role": role, "batch": batch, "title": f"{role} {batch}", "parent": None,
                       "ours": True, "busy": False, "waits": False, "idle_since": at, "last": at, "failed": None,
                       "updated": at, "closed": False}
            world["sessions"].append(session)
        session.update(model=model, effort=effort)
        _say(world, session, text, key)
        common.write(_path(), world)
    return sid


def send(sid, text, key):
    with common.lock("fake"):
        _awake()
        world = _load()
        session = _find(world, sid)
        if session:
            _say(world, session, text, key)
            common.write(_path(), world)
    return bool(session)


def close(sid):
    with common.lock("fake"):
        world = _asked(_load())
        session = _find(world, sid)
        if session:
            session["closed"] = True
            common.write(_path(), world)
    return bool(session)


def write_agents(roles):
    if theirs := foreign_agents(roles):
        common.refuse(f"not the kit's, and in its way: {', '.join(theirs)}", "move or rename them, then run this again")
    files = {}
    for name, role in roles.items():
        says = {key: value for key, value in role.items() if key not in ("model", "effort", "starts_on")}
        says |= {"model": "#".join(role["starts_on"])} if "starts_on" in role else {}
        files[f".fake/agents/{name}.json"] = json.dumps(says, indent=1, sort_keys=True) + "\n"
    for path, text in files.items():
        common.write(common.root() / path, text)
    return list(files)


def foreign_agents(names):
    files = [f".fake/agents/{name}.json" for name in names]
    return [path for path in files if (common.root() / path).is_file() and "text" not in common.read(common.root() / path)]


def check():
    pass


def owner_said(words, days=7):
    world = _load()
    since = (datetime.datetime.now() - datetime.timedelta(days=days)).isoformat(timespec="seconds")
    return said.find(words, [{"sid": s["id"], "at": m["at"], "text": m["text"]}
                             for s in world["sessions"] if not s["ours"] and not s["parent"]
                             for m in world["messages"].get(s["id"], []) if m["who"] == "owner" and m["at"] >= since])


def models():
    world = _load()
    return None if world["away"] else world["models"]


def guards():
    return _asked(_load())["guards"]


def timer():
    with common.lock("fake"):
        world = _asked(_load())
        common.write(_path(), {**world, "timer": True})
    return "fake-timer"


def timer_off(dry=False):
    world = _asked(_load())
    if world["timer"] and not dry:
        with common.lock("fake"):
            common.write(_path(), {**_load(), "timer": False})
    return world["timer"]


def older_jobs(prefix, off=False):
    world = _asked(_load())
    found = [name for name in world["older_jobs"] if prefix and name.startswith(prefix)]
    if found and off:
        with common.lock("fake"):
            common.write(_path(), {**world, "older_jobs": [name for name in world["older_jobs"] if name not in found]})
    return found, []


def chat_times():
    return [datetime.datetime.fromisoformat(s["updated"]).timestamp() for s in _load()["sessions"] if not s["ours"] and not s["parent"]]


def spend(sid, until=None):
    return _load()["spend"].get(sid) or {"model": None, "in": 0, "cached": 0, "out": 0, "steps": 0}
