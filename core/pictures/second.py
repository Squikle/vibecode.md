"""Which page is looked at: one that is there, never the owner's, or a copy of the app. The copy itself is started and ended by
`walk/walk_copy.py`, the one starter of a second copy; here is what pictures adds: one that stays from `up` to `down`, and a copy
of a commit. The record of it is copy.json in the folder of `kit pictures`."""
import json
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

QUIET = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


class Wrong(Exception):
    def __init__(self, why, fix):
        super().__init__(f"gate: {why}; fix: {fix}")
        self.why, self.fix = why, fix


def starter():
    """`walk_copy`: beside this folder in the kit, or in it where the folder is used alone."""
    here = Path(__file__).resolve().parent
    sys.path += [p for p in (str(here), str(here.parent / "walk")) if p not in sys.path]
    try:
        import walk_copy
    except ImportError:
        raise Wrong("walk_copy.py is not here, which starts a copy of the app", "renew the kit, or name a page with --url") from None
    return walk_copy


# ---- the address

def port_of(url):
    try:
        u = urllib.parse.urlsplit(url if "//" in url else f"http://{url}")
        return u.port or {"https": 443, "http": 80}.get(u.scheme)
    except ValueError:
        return None


def forbidden(place, says):
    """The ports nothing is asked at: the owner's app, by `.kit/app.json` and by this machine's own word, which may name another,
    and those `.kit/looks.json` names under "never"."""
    out = set(says.get("never", []))
    for at in (place.settings, place.out.parent / "app" / "here.json"):
        try:
            own = json.loads(at.read_text(encoding="utf-8-sig")).get("url")
        except FileNotFoundError:
            continue
        except (ValueError, AttributeError):
            raise Wrong(f"{at} is not a JSON object", "correct that file") from None
        if isinstance(own, str) and own.strip():
            if not (port := port_of(own)):
                raise Wrong(f'{at}: "url" names no port to keep away from: {own}', "write it like http://127.0.0.1:3000")
            out.add(port)
    return out


class _Stay(urllib.request.HTTPRedirectHandler):
    """An answer that sends elsewhere is an answer; nobody goes there."""
    def redirect_request(self, *_):
        return None


def answers(url):
    if url.startswith("file:"):
        return Path(urllib.request.url2pathname(urllib.parse.urlsplit(url).path)).is_file()
    url = url if "//" in url else f"http://{url}"
    try:
        here = urllib.parse.urlsplit(url).hostname in ("127.0.0.1", "::1", "localhost")  # no proxy knows this machine's own
        with urllib.request.build_opener(_Stay, *[urllib.request.ProxyHandler({})] * here).open(url, timeout=5) as got:
            return got.status < 400
    except urllib.error.HTTPError as e:
        e.close()
        return e.code < 400
    except (OSError, ValueError):
        return False


# ---- the copy

def _git(top, *args):
    return subprocess.run(["git", "-C", str(top), *args], capture_output=True, text=True, **QUIET)


def _record(place):
    """What `up` left: `(its copy or None, what is written of it or None)`."""
    try:
        note = json.loads((place.out / "copy.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None
    return next((c for c in starter().running() if c.id == note["id"]), None), note


def running(place):
    """The copy that `up` keeps for this checkout, if it still answers. Another one's shows other code."""
    copy, note = _record(place)
    return copy if copy and note.get("for") == str(place.top) and copy.answers() else None


def _left(e):
    """What of the copy could not be ended."""
    return f"; still there: {e.left}" if getattr(e, "left", "") else ""


def start(place, says, top=None, stays=False):
    copies = starter()
    try:
        conf = copies.settings(place.settings, place.out.parent / "app" / "here.json")
        return copies.up(top or place.top, conf, place.out / "copy.log", stays=stays, never=says.get("never", []),
                         tell=lambda left: print(left, file=sys.stderr))
    except copies.Wrong as e:
        raise Wrong(e.why + _left(e), e.fix) from None
    except (copies.Late, copies.NotNow) as e:
        raise Wrong(f"{e}{_left(e)}", f"see {place.out / 'copy.log'}, or try again later") from None


def up(place, says, sha=None, wt=None):
    """A copy that stays until `down`: `(copy, its commit)`. The one that is up is used again when it is of the wanted commit."""
    if sha:
        named = _git(place.top, "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}")
        if named.returncode:
            raise Wrong(f"git knows no commit {sha}", "name a commit of this project")
        sha = named.stdout.strip()
    top = Path(wt).resolve() if wt else place.top
    want = sha or _git(top, "rev-parse", "HEAD").stdout.strip()
    copy, note = _record(place)
    if copy and copy.answers():
        if note.get("for") != str(place.top):
            raise Wrong(f"a copy is up that {note.get('for', 'an earlier version of the kit')} asked for", "kit pictures down ends it at once: first ask who asked for it")
        if note["sha"] == want or not (sha or wt):
            return copy, note["sha"]
    down(place)
    made = place.out / f"src-{sha[:10]}" if sha else None
    if made and not made.exists() and (done := _git(place.top, "worktree", "add", "--detach", str(made), sha)).returncode:
        raise Wrong(f"git makes no checkout of {sha[:10]}: {done.stderr.strip()[-200:]}", "see what git says")
    try:
        copy = start(place, says, made or top, stays=True)
    except BaseException:
        _drop(place, made)
        raise
    (place.out / "copy.json").write_text(json.dumps({"id": copy.id, "for": str(place.top), "sha": want, "made": str(made) if made else None}), encoding="utf-8")
    return copy, want


def _drop(place, made):
    """The checkout of `up --sha` goes, never by force: what somebody wrote into it stays."""
    done = _git(place.top, "worktree", "remove", str(made)) if made else None
    return f"{made} stays: {done.stderr.strip()[-200:]}" if done and done.returncode else ""


def down(place):
    copy, note = _record(place)
    if not note:
        return "no copy is up"
    if left := copy.end() if copy else "":
        raise Wrong(f"not all of the copy went: {left}", "kit pictures down once more")
    kept = _drop(place, note["made"])
    (place.out / "copy.json").unlink(missing_ok=True)
    return f"down{'; ' + kept if kept else ''}"
