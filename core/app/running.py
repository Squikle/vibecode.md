"""Which version of the app runs now, or why nobody can say; and whether a restart is due: for `follow.py`."""
import http.client
import re
import socket
import time
import urllib.error
import urllib.request

from commands import born, until
from place import git, idle, stamp, state

ANSWER_S = 5  # one question to the app
THERE_S = 0.4  # somebody who listens is there at once
UNSEEN = "the app does not tell its version, so this is what was started, not what was seen"
ALONE = "another program answers there, or the app itself, which the kit lost hold of: end it if you started it, else tell the owner"


class _Http(http.client.HTTPConnection):
    """Windows goes on for 2 s to reach one that has just gone, and then may reach the next: nobody would have seen the change."""
    def connect(self):
        self.timeout = THERE_S
        super().connect()
        self.sock.settimeout(ANSWER_S)


class _Open(urllib.request.HTTPHandler):
    def http_open(self, ask):
        return self.do_open(_Http, ask)


def _get(conf, path, size=0):
    """(the code of its answer or None, what it said). No proxy: the address is this machine's."""
    if not taken(conf):
        return None, ""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({}), _Open).open(conf["url"] + path, timeout=ANSWER_S) as got:
            said, end = b"", time.monotonic() + ANSWER_S  # one that never ends is not waited for
            while len(said) < size and time.monotonic() < end and (part := got.read1(size)):
                said += part
            return got.status, said.decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception:  # noqa: BLE001 - nobody, or whatever speaks there speaks no HTTP
        return None, ""


def answer(conf):
    return _get(conf, conf["answers"])[0]


def says(place, conf):
    """(the commit that the app itself names or None, why none)."""
    code, said = _get(conf, conf["version"], 65536)
    for word in re.findall(r"(?<![0-9A-Za-z])g?([0-9a-fA-F]{7,64})(?![0-9A-Za-z])", said)[:20]:  # `g`: as `git describe` writes it
        lost, commit = git(place, "rev-parse", "--verify", "-q", word + "^{commit}")
        if not lost:
            return commit, ""
    return None, f"{conf['url']}{conf['version']} " + ("names no commit of this project" if code == 200 else f"answered {code}, not 200" if code else "gave no answer")


def arrived(place, conf, head):
    """Is `head` there, or a later one? ("new"; its commit; ""), or ("away", "old" or "unsure"; the commit it names; why it is not)."""
    if (code := answer(conf)) != 200:
        return "away", None, f"{conf['url']}{conf['answers']} did not answer 200 (it said {code or 'nothing'})"
    if not conf["version"]:
        return "new", head, ""
    commit, why = says(place, conf)
    if not commit:
        return "unsure", None, why
    if git(place, "merge-base", "--is-ancestor", head, commit)[0]:
        return "old", commit, f"{conf['url']}{conf['version']} names {commit[:8]}, not {head[:8]}"
    return "new", commit, ""


def taken(conf):
    """Somebody listens there. Windows takes 2 s to say no for its own address, a yes comes at once."""
    try:
        socket.create_connection((conf["host"], conf["port"]), THERE_S).close()
        return True
    except OSError:
        return False


def look(place, conf, s, seconds):
    """("up", "down" or "unsure"; the commit; why it is not sure, or that nobody saw it). `s`: the state.
    `seconds`: how long a busy machine may miss an answer. What became of `up` since `s` was read goes into `s`."""
    away = conf["url"] and not until(lambda: answer(conf) == 200, seconds)
    lost = lambda: s.get("pid") and born(s["pid"]) != s["born"]
    if lost():  # maybe `up` ended since `s` was read: then it left its word
        s.update(state(place), running=s.get("running"))
    runs, doubt = s.get("runs"), s.get("doubt") or ""
    if away or not conf["url"] and lost():
        return "down", runs, ""
    if conf["version"]:
        commit, why = until(lambda: says(place, conf), seconds, lambda said: said[0])
        if commit and s.get("pid") and commit == s.get("failed"):  # an `up` that stays named the wrong one for too long, and is right now
            s.update(word="ok", why="", failed=None)
        return ("up", commit, "") if commit else ("unsure", runs, why)
    if not conf["url"]:
        if s.get("word") == "fail" and not s.get("pid"):
            return "unsure", runs, 'there is no "url" to ask'
        if not s.get("pid") and (doubt or not runs):
            return "down", runs, ""
        doubt = ""
    elif not runs:
        doubt = f"something answers at {conf['url']}, but the kit has not brought it up"
    elif s.get("running"):
        doubt = "a restart was cut off"
    elif not doubt and lost():
        doubt = f"the app that the kit started is gone, and {ALONE}"
    return ("unsure", runs, doubt) if doubt else ("up", runs, "" if s.get("pid") else UNSEEN)


def due(place, conf, s, head, how, seconds):
    """Is a restart to `head` due? (yes or no; why not; the commit that runs then, None: the last word about it stays as it is).
    The one rule for all who ask; `how`: `follow.mark`."""
    if how == "run":
        return True, "", None
    what, runs, doubt = look(place, conf, s, seconds)
    as_was = s.get("settings") in (None, stamp(place))  # None: a restart of an older kit, which did not write it down
    if s.get("failed") == head and as_was:
        return how == "publish", "it did not start, or not for long, so it is not tried again before main is newer. `kit app run` tries it now", None
    enough, n = same(place, conf, runs, head)
    if what == "unsure" and enough and as_was and s.get("head") == head and not s.get("running"):  # a restart to it gave this doubt: one more would, too
        return False, f"not sure which version runs: {doubt}. `kit app run` restarts it", None
    if what != "up" or not enough or not as_was:
        return True, "", None
    return False, "the app runs this state already" if runs == head else f"{n} files, none of them changes the app", head


def same(place, conf, runs, head):
    """(does an app of `runs` do for `head`, how many files changed)."""
    if not runs or runs == head:
        return bool(runs), 0
    lost, said = git(place, "diff", "--name-only", "--no-renames", "-z", runs, head)  # code that moved into docs/ is gone from the app
    changed = [x for x in said.split("\0") if x]
    return not lost and (not changed or idle(changed, conf["idle"])), len(changed)


def newer(place, conf, runs, main):
    """What `main` has and the app has not, in words; "" when that is nothing."""
    if not main or not runs or same(place, conf, runs, main)[0]:
        return ""
    if git(place, "merge-base", "--is-ancestor", runs, main)[0]:
        return f"main is at {main[:8]}, which does not hold it"
    count = lambda *more: int(git(place, "rev-list", "--count", "--first-parent", *more, f"{runs}..{main}")[1] or 0)
    merges = count("--merges")
    n, what = (merges, "merge") if merges else (count(), "commit")
    return f"main is newer by {n} {what}{'s' * (n != 1)} ({main[:8]}): `kit app run` restarts the app"
