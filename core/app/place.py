"""What the project says about its app, and what the last restart left: for `follow.py` and `running.py`."""
import contextlib
import hashlib
import json
import os
import re
import subprocess
import time
import urllib.parse
from collections import namedtuple

from commands import WIN, Wrong, env, hide, tail

IDLE = ("docs/", "*.md", "tests/", "test/", ".kit/", "tools/kit/", ".opencode/")
LIMIT_S = 20 * 60  # a build may take long
KINDS = {"follows": (bool, "true or false"), "up": (str, "a command"), "down": (str, "a command"), "after": (str, "a command"), "answers": (str, 'a path like "/"'),
         "url": (str, "an address like http://127.0.0.1:3000, without a path"), "idle": (list, 'a list like ["docs/", "*.md"]'), "version": (str, 'a path like "/version"'),
         "walk_holds": (bool, "true or false")}


class Place(namedtuple("Place", "top settings out")):
    pending = property(lambda self: self.out / "pending")
    lock = property(lambda self: self.out / "run.lock")
    log = property(lambda self: self.out / "up.log")
    ended = property(lambda self: self.out / "up.end")


def _said(place):
    """The project's words under this machine's own, each of its kind."""
    out = {}
    for at in (place.settings, place.out / "here.json"):
        try:
            said = json.loads(at.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            continue
        except ValueError as e:
            raise Wrong(f"{at} is not valid JSON: {e}", "correct that file") from None
        if not isinstance(said, dict):
            raise Wrong(f"{at} holds no JSON object", "correct that file")
        if at != place.settings:
            said.pop("walk_holds", None)  # a rule for merges, so the project's alone
        out.update(said)
    for key, (kind, like) in KINDS.items():
        if key in out and not (isinstance(out[key], kind) and (kind is not list or all(isinstance(x, str) for x in out[key]))):
            raise Wrong(f'{place.settings}: "{key}" is not right', f'give "{key}" as {like}')
    return out


def walk_holds(place):
    """Does a merge wait until the job's Try steps were walked? Only told here; the merge obeys it."""
    return _said(place).get("walk_holds", False)


def settings(place):
    """All that `kit app` needs; None: nothing here says how the owner's app starts."""
    out = _said(place)
    if not out.get("up"):
        return None
    out["host"] = None
    with contextlib.suppress(ValueError):
        url = urllib.parse.urlsplit(out.get("url", ""))
        out["port"] = url.port or (443 if url.scheme == "https" else 80)
        out["host"] = url.hostname if url.scheme in ("http", "https") and url.path in ("", "/") and not url.query else None
    if out.get("url") and not out["host"]:
        raise Wrong(f'{place.settings}: "url" is not right', f'give "url" as {KINDS["url"][1]}')
    out.setdefault("answers", "/")
    for key in ("answers", *(["version"] if out.get("version") else [])):
        if not out[key].startswith("/"):
            raise Wrong(f'{place.settings}: "{key}" does not begin with "/"', f'give "{key}" as {KINDS[key][1]}')
    if out.get("version") and not out.get("url"):
        raise Wrong(f'{place.settings}: "version" has no "url" to be asked at', f'give "url" as {KINDS["url"][1]}')
    return {"follows": False, "idle": IDLE, "version": "", **out, "url": out.get("url", "").rstrip("/")}


def idle(changed, patterns):
    """Only files that never change the app."""
    return bool(changed) and all(any(path.startswith(p) if p.endswith("/") else re.fullmatch(".*".join(map(re.escape, p.split("*"))), path) for p in patterns) for path in changed)


def stamp(place):
    """The settings file as it is now, in a few signs: its change always counts, and is in no commit of the project."""
    with contextlib.suppress(OSError):
        return hashlib.sha256(place.settings.read_bytes()).hexdigest()[:16]


def git(place, *args):
    done = subprocess.run(["git", *args], cwd=place.top, env=env(), stdin=subprocess.DEVNULL, capture_output=True, creationflags=0x08000000 if WIN else 0)
    return done.returncode, done.stdout.decode("utf-8", "replace").strip("\n")


# ---- what the last restart left

def read(path):
    try:
        said = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return said if isinstance(said, dict) else {}


def state(place):
    """The last restart, and what became of its `up` since: a page may answer before `up` finds that the start failed."""
    s = read(place.out / "state.json")
    s.update({key: [*map(hide, s[key])] if key == "tail" else hide(s[key]) for key in ("why", "tail") if s.get(key)})  # an older kit wrote them as they were
    end = read(place.ended) if s.get("pid") and s.get("up") else {}
    if end.get("id") != s.get("up") or not end:
        return s
    s.update(pid=None, born=None)
    code, soon = end["code"], end["s"] <= LIMIT_S
    if s.get("running") or not code and soon:
        return s  # a restart still works on it, or the app runs on by itself
    why = f"`up` ended with {code} after the app had answered"
    s["doubt"] = f"{why}, so what answers now may be a part of it, or another program"
    if soon:  # later than that, it had started well
        s.update(word="fail", head=s.get("runs"), failed=s.get("runs"), why=why, tail=tail(place.log))
    return s


def write(place, what):
    path = place.out / "state.json"
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temp.write_text(json.dumps(what, indent=1, ensure_ascii=False), encoding="utf-8")
    patient(lambda: os.replace(temp, path))


def patient(act):
    """Windows refuses while somebody reads the file."""
    end = time.monotonic() + 5
    while True:
        try:
            return act()
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(0.02)
