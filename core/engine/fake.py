"""An engine with no coding tool behind it, for tests: `"engine": "fake"` in `.kit/kit.json`. Its whole world is
`.work/kit/fake.json`, which a test may write itself:

{"sessions": [as `sessions()` gives them], "messages": {sid: [as `messages()` gives them, plus "key" or "question"]},
 "models": {id: {"input": n, "efforts": [names]}} | null, "guards": [names that did not load], "away": true: the server is off,
 "spend": {sid: as `spend()`}, "timer": true: there is one, "older_jobs": [names of the older kit's timers],
 "timers": [as `timers()` gives them, "off": true when it rests],
 "depth": how deep children start children, or null, "free_gb": free memory, or null, "unasked": as `unasked()` gives it,
 "waiting": [the chats with a message of the owner that they were not given yet], or null: nobody can say,
 "queued": {sid: as `waiting()` gives them, or null: nobody can say}}. A message that was sent with `later` or `by` has these too."""
import copy
import datetime
import hashlib
import json

import common
from engine import said, turns

OWN = {"guarded": [".fake/plugins/"], "generated": [".fake/agents/", ".fake/wall.json"]}
LOADS = [".fake/", "*/.fake/*"]
EMPTY = {"sessions": [], "messages": {}, "models": None, "lists": [], "guards": [], "away": False, "spend": {}, "timer": False, "older_jobs": [], "timers": [], "depth": 3, "free_gb": 99, "unasked": [], "waiting": [], "queued": {}}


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


def _say(world, session, text, key, wake=True, later=False, by=""):
    """Brings the session back and gives it the text, once per key. `wake` False: it starts no turn."""
    session["closed"] = False
    texts = world["messages"].setdefault(session["id"], [])
    for m in texts:
        if m.get("key") == key:
            return None if m["text"] == text else common.refuse(f"key {key!r} was sent with another text", "a new key", 2)
    at = _now()
    texts.append({"id": f"msg{len(texts) + 1}", "at": at, "who": "code", "text": text, "tools": [], "aborted": False,
                  "failed": None, "key": key, **({"later": True} if later else {}), **({"by": by} if by else {})})
    if wake:
        session.update(busy=True, idle_since=None, last=at, updated=at)


def sessions(since_h=24):
    world = _asked(_load())
    since = (datetime.datetime.now() - datetime.timedelta(hours=since_h)).isoformat(timespec="seconds")
    return [{"began": s.get("last"), **s} for s in world["sessions"] if s["updated"] >= since]


def messages(sid, since=None):
    return [m if m["who"] != "owner" else {**m, "text": text} if (text := said.own(m["text"])) else {**m, "who": "code"}
            for m in _load()["messages"].get(sid, []) if not since or m["at"] >= since]


def waits(sid):
    there = _load()["waiting"]
    return None if there is None else sid in there


def waiting(sid):
    return _load()["queued"].get(sid, [])


def holds(sid):
    return turns.holds(who, sid)


def session_id(role, batch):
    return "ses_kit" + hashlib.sha256(f"{common.home().as_posix()}|{role}|{batch}".encode()).hexdigest()[:24]


def who(sid):
    s = _find(_load(), sid)
    return s and {"agent": s.get("agent") or s["role"], "model": [s["model"], s.get("effort")] if s.get("model") else None,
                  "title": s["title"], "parent": s["parent"], "closed": s["closed"]}


def start(role, batch, text, key, model, effort, agent=None):
    with common.lock("fake"):
        _awake()
        world, sid, at = _load(), session_id(role, batch), _now()
        session = _find(world, sid)
        if not session:
            session = {"id": sid, "role": role, "batch": batch, "title": f"{role} {batch}", "parent": None,
                       "ours": True, "began": at, "busy": False, "waits": False, "idle_since": at, "last": at, "failed": None, "stopped": None,
                       "updated": at, "closed": False}
            world["sessions"].append(session)
        picked = common.window()["picked"]
        if "model" not in session or picked is not None and sid not in picked:
            session.update(model=model, effort=effort)
        session.update(agent=agent or role)
        _say(world, session, text, key)
        common.write(_path(), world)
    return sid


def send(sid, text, key, wake=True, later=False, by=""):
    with common.lock("fake"):
        _awake()
        world = _load()
        session = _find(world, sid)
        if session:
            _say(world, session, text, key, wake, later, by)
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
        files[f".fake/agents/{name}.json"] = json.dumps(says, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if common.place():  # as the real one's settings: they name the guards by their full path
        files[OWN["generated"][1]] = json.dumps({"guards": str(common.home() / OWN["guarded"][0])}, ensure_ascii=False) + "\n"
    for path, text in files.items():
        common.write(common.desk() / path, text)
    return list(files)


def foreign_agents(names):
    files = [f".fake/agents/{name}.json" for name in names]
    return [path for path in files if (common.desk() / path).is_file() and "text" not in common.read(common.desk() / path)]


def version(most=60):
    return _load().get("version", "")


def check():
    pass


def owner_said(words, days=7):
    return said.find(words, owner_texts(days))


def owner_texts(days=7, kit=False, sid=None, live=None):
    world = _load()
    since = (datetime.datetime.now() - datetime.timedelta(days=days)).isoformat(timespec="seconds")
    return sorted(({"sid": s["id"], "at": m["at"], "text": text, "question": m.get("question", ""),
                               **({"id": f"{s['id']}.{i}"} if kit else {}), **({"seen": m["seen"]} if kit and "seen" in m else {}), **({"command": of} if of else {})}
                             for s in world["sessions"] if (kit or not s["ours"]) and not s["parent"] and sid in (None, s["id"])
                             for i, m in enumerate(messages(s["id"])) if m["who"] == "owner" and m["at"] >= since
                             for text, of in [(m["text"], "") if m.get("question") else said.typed(m["text"], world.get("commands", {}))] if text), key=lambda t: t["at"])


def commands():
    return _load().get("commands", {})


def refuse_from_temp():
    """It has no server that the owner works in."""


def models():
    """`lists`: what the first calls get, one each."""
    with common.lock("fake"):
        world = _load()
        if world["lists"]:
            common.write(_path(), {**world, "lists": world["lists"][1:]})
    return None if world["away"] else (world["lists"] or [world["models"]])[0]


def window(model):
    return ((_load()["models"] or {}).get(model) or {}).get("input")


def depth():
    return _load()["depth"]


def free_gb():
    return _load()["free_gb"]


def elsewhere():
    return []


def left_out():
    return _load().get("left_out", {})


def unasked(top=None):
    return _load()["unasked"]


def deepen(levels):
    world = _load()
    if world["depth"] >= levels:
        return None
    common.write(_path(), {**world, "depth": levels})
    common.write(common.home() / ".fake/settings.json", {"depth": levels})
    return ".fake/settings.json"


def runs():
    return not _load()["away"]


def guards(also=()):
    return _asked(_load())["guards"]


def timer(there=False):
    if there:
        return None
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


def timers():
    return [{key: one.get(key, "") for key in ("id", "name", "kind", "said", "folder", "when")} for one in _asked(_load())["timers"] if not one.get("off")]


def timer_turn(one, on):
    with common.lock("fake"):
        world = _asked(_load())
        there = [x for x in world["timers"] if x["id"] == one]
        for x in there:
            x.pop("off", None)
            x.update({} if on else {"off": True})
        common.write(_path(), world)
    return bool(there)


def chat_times():
    return [datetime.datetime.fromisoformat(s["updated"]).timestamp() for s in _load()["sessions"] if not s["ours"] and not s["parent"]]


def spend(sid, until=None):
    return _load()["spend"].get(sid) or {"model": None, "in": 0, "cached": 0, "out": 0, "steps": 0}
