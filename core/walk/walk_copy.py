"""A second copy of the project's app beside the owner's: started by `second` of `.kit/app.json`, on free ports, with an empty folder
for its data. It imports nothing of the kit but what hides a password in a log, and says nothing about what the copy is for.

  conf = settings(<app.json>, <this machine's settings>)
  with up(<checkout>, conf, <log file>) as copy:  # copy.url, .port, .port2, .work; gone after the block, also when this program is killed
  copy = up(..., stays=True)                      # it stays when this program ends, until `copy.end()` or `running(<checkout>)[0].end()`

Each copy has a folder `<folder>/<id>/`: copy.json (what belongs to it), data/, and lock, which its program holds as long as it lives.
A process beside that program (`guard`) waits for its end and clears up when it was killed; when that one is gone too, `tidy` does it."""
import contextlib
import ctypes
import errno
import json
import os
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

WIN = sys.platform == "win32"
FAR = 1 << 20  # Windows locks bytes, and nobody could read them: these are far behind the text
UP_S = 20 * 60  # an `up` may build first
ANSWER_S = 60  # from the end of `up` to the first answer
SETTLE_S = 1  # an app that did not get its port has ended by then
DOWN_S = 5 * 60
ROOM_S = 15  # a stopped copy lets go of its port
PORTS = 20
TAIL = 12
AGAIN = (0, 5, 30)  # when the process beside a killed program tries to end its copy
NEW_S = 60  # a folder this young may be one that gets its record now
NOT_NOW = 75  # what a command of the project ends with when it cannot run at the moment (EX_TEMPFAIL)
VALUE = re.compile(r"[\w ./\\:~()\[\]+@,=-]+")
PLAIN = re.compile(r"[\w./\\:-]+")


class Wrong(Exception):
    def __init__(self, why, fix):
        super().__init__(f"gate: {why}; fix: {fix}")
        self.why, self.fix = why, fix


class Late(Exception):
    """It took longer than it may, so nobody knows whether it is broken."""


class NotNow(Exception):
    """The project's own command says that it cannot run at the moment."""


class _Seat(Wrong):
    """The port of the owner's app got taken while the copy started."""


# ---- what the project says

def said(path, own=None):
    """What the project says about its app, under this machine's own word."""
    out = {}
    for at in (path, own):
        try:
            got = json.loads(at.read_text(encoding="utf-8-sig")) if at else {}
        except FileNotFoundError:
            continue
        except ValueError as e:
            raise Wrong(f"{at} is not valid JSON: {e}", "correct that file") from None
        if not isinstance(got, dict):
            raise Wrong(f"{at} holds no JSON object", "correct that file")
        out.update(got)
    return out


def need(path, ok, key, like):
    if not ok:
        raise Wrong(f'{path}: "{key}" is missing or not right', f'give "{key}" as {like}')


def text(x):
    return isinstance(x, str) and bool(x.strip())


def settings(path, own=None):
    """`said`, once it is sure that a copy can be started by it. Also there: `own_port`, the port of the owner's app, or None."""
    out = said(path, own)
    second = out.get("second")
    need(path, isinstance(second, dict), "second", 'an object with "up" and "port"')
    need(path, text(second.get("up")) and "{port}" in second["up"], "second.up", "a command with {port} in it")
    need(path, "down" not in second or text(second["down"]), "second.down", "a command")
    for key in ("up", "down"):
        if why := _not_its_own(second.get(key), key == "down"):
            raise Wrong(f'{path}: "second.{key}" {why}, so it could reach the owner\'s own app', "name the copy by {port} there, such as docker compose -p shop-{port}")
    need(path, type(second.get("port")) is int and 1024 <= second["port"] <= 65535 - 2 * PORTS, "second.port", "a number like 3100")
    need(path, isinstance(out.get("answers", "/"), str) and out.get("answers", "/").startswith("/"), "answers", 'a path like "/"')
    port = None  # the copy keeps away from it. A project may not say where its app is
    if out.get("url"):
        with contextlib.suppress(ValueError, TypeError, AttributeError, KeyError):
            url = urllib.parse.urlsplit(out["url"])
            port = (url.port or {"http": 80, "https": 443}[url.scheme]) if url.hostname else None
        need(path, port, "url", "an address like http://127.0.0.1:3000")
    return {"answers": "/", **out, "own_port": port}


OWN = re.compile(r"\{(?:port2?|work)\}")
HARMLESS = re.compile(r"\b(?:docker|podman)(?:\.exe)?[\"']?\s+(?:image\s+)?(?:build|buildx|pull|load|info|version|ps|inspect)\b")
VALUED = ("-f", "--file", "--profile", "--env-file", "--project-directory", "--ansi", "--progress", "--parallel")


def _not_its_own(command, down):
    """Why this command might stop or replace something else than the copy, or None. In doubt it is refused: it could cost the owner's data."""
    if not command:
        return None
    if down and not OWN.search(command):
        return "has no {port} or {work}"
    for part in map(str.strip, re.split(r"&&|\|\||[;&|\n]", command)):
        if compose := re.search(r"\b(?:docker|podman)(?:\.exe)?[\"']?\s(?:.*?\s)?compose\s(.*)|\b(?:docker|podman)-compose(?:\.exe)?\s(.*)", part):
            if not re.search(r"\{port2?\}", _project((compose[1] or compose[2]).split())):
                return "runs docker compose without a project name of the copy's own"
        elif re.search(r"\b(?:docker|podman)(?:\.exe)?[\"']?\s", part) and not OWN.search(part) and not HARMLESS.search(part):
            return "runs docker without {port} or {work}"
    return None


def _project(words):
    """The project name given to `compose`, before its own command begins."""
    said = ""
    while words and words[0].startswith("-"):
        word = words.pop(0)
        if word in ("-p", "--project-name"):
            said = words.pop(0) if words else ""
        elif found := re.match(r"(?:--project-name=|-p)(.+)", word):
            said = found[1]
        elif word in VALUED and words:
            words.pop(0)
    return said


def fill(command, words):
    """The command with its `{word}`s filled in. A value that a shell would read as more than a name is refused."""
    def one(found):
        if (name := found[1]) not in words:
            return found[0]
        value = str(words[name])
        if not VALUE.fullmatch(value):
            raise Wrong(f"{{{name}}} is {value}, which a shell would read as more than a name", "use only letters, digits, spaces and . _ - / \\ : ~ ( ) [ ] + @ , =")
        return value if PLAIN.fullmatch(value) else f'"{value}"'
    return re.sub(r"\{(\w+)\}", one, command)


# ---- commands, processes, locks

def _take(held, path):
    """Takes the lock until `held` ends. A miss leaves no file open."""
    lock = grabbed(path)
    if not lock.__enter__():
        return lock.__exit__(None, None, None)
    held.push(lock.__exit__)
    return True


def _grab(file, take=True):
    file.seek(FAR)
    try:
        if WIN:
            import msvcrt
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK if take else msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB if take else fcntl.LOCK_UN)
        return True
    except OSError:
        return False


@contextlib.contextmanager
def grabbed(path):
    """True: this process has it now. It does not wait."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "ab") as file:
        got = _grab(file)
        try:
            yield got
        finally:
            if got:
                _grab(file, False)


def start(command, cwd, log, **env):
    """A command that outlives this program, with no window. A text goes through the system's shell. `log`: a file it adds to."""
    env = {**{k: v for k, v in os.environ.items() if not k.upper().startswith(("GIT_", "KIT_", "VIBECODE_"))}, **env}
    with open(log or os.devnull, "ab") as out:
        for flag in (0x01000000, 0):  # out of the caller's job object, which may end its processes with itself
            with contextlib.suppress(PermissionError):
                return subprocess.Popen(command, shell=isinstance(command, str), cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                                        **({"creationflags": 0x08000200 | flag} if WIN else {"start_new_session": True}))
    raise Wrong(f"cannot start {command}", "see whether this account may start it")


def born(pid):
    """When the process began, so that nobody takes a later one with its number for it. None: it is gone."""
    if not WIN:
        said = subprocess.run(["ps", "-o", "stat=,lstart=", "-p", str(pid)], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"}).stdout.split(None, 1)
        return said[1].strip() if len(said) == 2 and said[0][0] != "Z" else None
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = ctypes.c_void_p
    one = ctypes.c_void_p(kernel.OpenProcess(0x1000, False, int(pid)))
    if not one:
        return None
    code, times = ctypes.c_ulong(), [ctypes.c_ulonglong() for _ in range(4)]
    try:
        kernel.GetExitCodeProcess(one, ctypes.byref(code)), kernel.GetProcessTimes(one, *map(ctypes.byref, times))
        return str(times[0].value) if code.value == 259 else None  # STILL_ACTIVE
    finally:
        kernel.CloseHandle(one)


def stop(pid, when):
    """Ends the process that began at `when`, with all that it started; any other with that number is left alone."""
    if not pid or not when or born(pid) != when:
        return
    if WIN:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, creationflags=0x08000000)
        return
    for sign, seconds in ((signal.SIGTERM, 5), (signal.SIGKILL, 1)):  # a browser runner closes its browsers at the first one
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pid, sign)
        if until(lambda: _gone(pid), seconds):
            return


def _gone(group):
    with contextlib.suppress(ChildProcessError):
        os.waitpid(group, os.WNOHANG)  # else a child of this program stays in the list
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return True
    except PermissionError:  # macOS says so of a group that only waits to be cleared
        return born(group) is None
    return False


def until(ready, seconds):
    end = time.monotonic() + seconds
    while not (got := ready()) and time.monotonic() < end:
        time.sleep(0.2)
    return got


def tail(path, lines=TAIL):
    return _mask().log_end(path, lines)


def hide(text):
    """Without what looks like a password or a key: what a program of the project said goes into a chat."""
    return _mask().mask(text)


def _mask():
    top = str(Path(__file__).resolve().parents[1])
    if top not in sys.path:
        sys.path.append(top)
    from find import mask
    return mask


def last_words(path):
    """The end of a refusal: what the command said last."""
    return "".join(f": {x[:200]}" for x in tail(path, 1))


def write(path, what):
    """A reader sees the old file or the new one, never half of one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temp.write_bytes((json.dumps(what, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
    end = time.monotonic() + 5
    while True:
        try:
            return os.replace(temp, path)
        except PermissionError:  # Windows: somebody reads it now
            if time.monotonic() > end:
                raise
            time.sleep(0.02)


def read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---- the copy's address

class _Near(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if _port(newurl) == _port(req.full_url) and urllib.parse.urlsplit(newurl).hostname in ("127.0.0.1", "::1", "localhost"):
            return super().redirect_request(req, fp, code, msg, headers, newurl)
        raise urllib.error.HTTPError(newurl, code, msg, headers, fp)  # another app's answer says nothing of this one


def _port(url):
    try:
        url = urllib.parse.urlsplit(url)
        return url.port or {"http": 80, "https": 443}.get(url.scheme)
    except ValueError:
        return None


def ask(url):
    """(The code of its answer or None, where it sends whoever asks when that is not this address). No proxy: it is this machine's."""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({}), _Near).open(url, timeout=5) as got:
            return got.status, None
    except urllib.error.HTTPError as e:
        return e.code, e.url if 300 <= e.code < 400 and e.url != url else None
    except Exception:  # noqa: BLE001 - nothing speaks there, or it speaks no HTTP
        return None, None


def _listens(host, port):
    try:
        socket.create_connection((host, port), 0.5).close()
        return True
    except OSError:
        return False


def taken(port):
    """Does anybody have it? An app may listen on every address or only on one, by the old kind of address or by the new one (`::`)."""
    if not WIN and (_listens("127.0.0.1", port) or _listens("::1", port)):  # there a bind may go well beside one that listens
        return True
    looks = [("127.0.0.1", None), ("0.0.0.0", None), ("::1", 1), ("::", 1)] + [("::", 0)] * WIN  # Windows shows an app that has both kinds only to the last one
    for at, only in looks:
        try:
            with socket.socket(socket.AF_INET if only is None else socket.AF_INET6) as s:
                if only is not None:
                    s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, only)
                if not WIN:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # else a port just left counts as taken
                s.bind((at, port))
        except OSError as e:
            if e.errno == errno.EADDRINUSE or WIN and e.errno in (errno.EACCES, 10013, 10048):  # else this machine has no such address
                return True
    return False


def free_port(first, never):
    for port in range(first, first + PORTS):
        if port not in never and not taken(port):
            return port
    raise Wrong(f"no port from {first} to {first + PORTS - 1} is free for the copy", 'give another "port" in "second"')


# ---- one copy

def folder():
    """Where the copies of this account are, one place for the machine: so no two starters take the same port."""
    return Path(tempfile.gettempdir()).resolve() / f"kit-app{getattr(os, 'getuid', str)()}" / "copies"


class Copy:
    """One copy: `url`, `port`, `port2` (None when the project needs one only), `work` (its data), `top`, `log`, `id`. `up` makes it."""

    def __init__(self, home, holds):
        self.home, self.id, self.holds, self.left = home, home.name, holds, ""
        self.port, self.port2, self.proc, self.away = holds["port"], holds["port2"], None, None
        self.work, self.top, self.log = Path(holds["work"]), Path(holds["top"]), Path(holds["log"])
        self.guard, self.held, self.owned = None, contextlib.ExitStack(), False

    @property
    def url(self):
        return f"http://{self.holds['host']}:{self.port}"

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.end()

    def answers(self):
        """Does it answer 200, itself? Not when it sends on to another address (`away`), nor when its `up` failed and somebody else speaks there."""
        if self.proc and self.proc.poll():
            return False
        for host in ("127.0.0.1", "[::1]"):  # Node's `localhost` may be the second one alone
            if _listens(host.strip("[]"), self.port):
                code, self.away = ask(f"http://{host}:{self.port}{self.holds['answers']}")
                if code == 200:
                    self.holds["host"] = host
                    return True
        return False

    def run(self, command, log, seconds, **env):
        """A command beside the copy: its exit code. It ends with the copy, whatever happens."""
        proc = start(command, self.top, log, **env)
        self._note(proc.pid)
        try:
            return proc.wait(seconds)
        except subprocess.TimeoutExpired:
            raise Late(f"no end in {seconds / 60:g} min") from None
        finally:
            stop(*self.holds["pids"].pop())

    def end(self):
        """Takes it down, with its data. "" when it is gone, else what stayed: that is in `left` too."""
        if not self.home.exists():
            return ""
        if not self.owned and not _take(self.held, self.home / "lock"):  # found by `running`: it may be another program's
            raise Wrong(f"the copy at {self.url} belongs to a program that still runs", "let it end, or end it if you started it: its copy goes with it")
        self.holds["ending"] = True
        self._note()
        self.left = clear(self.holds)
        if not self.left:
            (self.home / "copy.json").unlink(missing_ok=True)
        self._let_go()  # what did not go gets one more try, by the process beside this one or by the next `tidy`
        if not self.left:
            remove(self.home)
        return self.left

    def _let_go(self):
        self.held.close()
        self.owned = False
        if self.guard is not None:
            os.close(self.guard)
            self.guard = None

    def _note(self, pid=None):
        """Written before the first command and right after each start, so what a killed program leaves is known: all but what
        began in the moment between."""
        if pid:
            self.holds["pids"].append([pid, born(pid)])
        write(self.home / "copy.json", self.holds)

    def _up(self, command, own):
        """`own`: the port of the owner's app. A copy that does not care for `{port}` may sit down there while his app is off."""
        was, path = own is None or taken(own), self.holds["answers"]
        self.proc = proc = start(command, self.top, self.log, **_named(self.holds))
        end = time.monotonic() + UP_S
        self._note(proc.pid)
        while True:
            code = proc.poll()
            if self.answers():
                if code is None:
                    time.sleep(SETTLE_S)
                if not (code := proc.poll()):
                    return
            self._stays_here(path)
            if code is not None:
                break
            if not was and taken(own) and not taken(self.port):
                raise _Seat(f"the copy took port {own}, which is the owner's own app's", "let `up` take its port from {port}")
            if time.monotonic() > end:
                raise Late(f"the copy did not answer 200 at {path} in {UP_S / 60:g} min{self._silent()}{last_words(self.log)}")
            time.sleep(0.3)
        if code == NOT_NOW:
            raise NotNow(f"the copy cannot start now{last_words(self.log)}")
        if code:
            raise Wrong(f"the copy did not start: `up` ended with {code}{last_words(self.log)}", f"see {self.log}")
        if not until(lambda: self.answers() or self.away, ANSWER_S) or self.away:
            self._stays_here(path)
            raise Wrong(f"`up` ended well, but the copy did not answer 200 at {path} in {ANSWER_S} s{self._silent()}{last_words(self.log)}", f"see {self.log}")

    def _stays_here(self, path):
        if self.away:
            raise Wrong(f"the copy sends whoever asks for {path} on to {self.away[:200]}, which is not the copy", "let the app make its own address from {port}, or give an \"answers\" that answers by itself")

    def _silent(self):
        return "" if taken(self.port) else f"; nothing listens at port {self.port}: does `up` really use {{port}}?"


def _named(holds):
    """A `docker compose` without a project name, in a script that `up` calls, gets one of the copy's own: never the one of the checkout's folder."""
    return {"COMPOSE_PROJECT_NAME": f"kit-{holds['port']}"}


def up(top, conf, log, stays=False, never=(), at=None, tell=None):
    """Starts a copy of the app in the checkout `top` and waits until it answers. `conf`: from `settings`. `log`: a file for all that its
    commands print. `never`: more ports it must not get. `at`: another folder than `folder()`, for a test. `tell`: is called with the
    words for it when an earlier copy, whose program is gone, still cannot be ended.
    It raises `Wrong` (it did not start), `Late` (it took too long) or `NotNow` (the project says so), and then nothing is left."""
    at, second = at or folder(), conf["second"]
    if (left := tidy(at)) and tell:
        tell(left)
    down = second.get("down") or ""
    log.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.ExitStack() as one:  # one at a time chooses its ports: they are its own from its record on
        if not until(lambda: _take(one, at / "ports.lock"), 60):
            raise Wrong("another start of a copy has been choosing its ports for 60 s", f"see who holds {at / 'ports.lock'}")
        others = {p for x in running(at=at) for p in (x.port, x.port2)}
        port = free_port(second["port"], no := {conf["own_port"], *never, *others})
        port2 = free_port(port + 1, no) if "{port2}" in second["up"] + down else None
        # Not `tempfile`: since Python 3.13 its folder is the owner's alone on Windows, and a container cannot open it.
        home = at / os.urandom(4).hex()
        (home / "data").mkdir(parents=True)
        words = {"port": port, "work": home / "data", **({"port2": port2} if port2 else {})}
        copy = Copy(home, {"top": str(top), "work": str(home / "data"), "host": "127.0.0.1", "port": port, "port2": port2, "answers": conf["answers"], "down": None, "log": str(log), "stays": False, "pids": []})
        try:
            copy.owned = _take(copy.held, home / "lock")
            command, copy.holds["down"] = fill(second["up"], words), fill(down, words) or None
            copy._note()
        except BaseException:
            copy._let_go(), remove(home)
            raise
    try:
        copy.guard = _guard(home)
        copy._up(command, conf["own_port"])
        copy._note()
        if stays:  # only now: a start that is killed in the middle leaves nothing
            copy.holds["stays"] = True
            copy._note(), copy._let_go()
        return copy
    except BaseException as e:
        e.left = copy.end()
        if isinstance(e, _Seat) and taken(conf["own_port"]):  # it was not the copy that sat there
            again = NotNow("the owner's own app started at the same moment")
            again.left = e.left
            raise again from None
        raise


def running(top=None, at=None):
    """The copies there are now, of one checkout or of all: also those that other programs hold or start."""
    found = [Copy(p.parent, holds) for p in sorted((at or folder()).glob("*/copy.json")) if (holds := read(p))]
    return [x for x in found if top is None or x.top == Path(top)]


def clear(holds):
    """Takes a copy down, with all that ran beside it and its data. "" when it is gone, else what stayed."""
    left = []
    try:
        up, *beside = holds["pids"] or [[None, None]]
        for one in beside:
            stop(*one)
        if holds["down"]:
            proc = start(holds["down"], holds["top"], holds["log"], **_named(holds))
            when = born(proc.pid)
            try:
                if code := proc.wait(DOWN_S):
                    left.append(f"`down` ended with {code}{last_words(holds['log'])}")
            except subprocess.TimeoutExpired:
                stop(proc.pid, when)
                left.append(f"`down` had no end in {DOWN_S / 60:g} min")
        stop(*up)
    except Exception as e:  # noqa: BLE001 - it is said, and tried again
        left.append(f"{type(e).__name__}: {e}")
    for port in filter(None, (holds["port"], holds["port2"])):
        if not until(lambda: not taken(port), ROOM_S):  # noqa: B023 - it is asked at once
            left.append(f"port {port} is still in use, by the copy or by somebody else" + ': name the command that stops the copy as "down" in "second"' * (not holds["down"]))
    if not left:  # else the next try may need what is in there
        remove(Path(holds["work"]))
    return "; ".join(left)


def remove(folder, tries=5, pause=1.0):
    """Read-only files too, as git writes them. A system that still holds a file for a moment gets some more tries."""
    def writable(act, path, _):
        with contextlib.suppress(OSError):
            os.chmod(path, stat.S_IRWXU)
            act(path)
    for n in range(tries):
        shutil.rmtree(folder, **{"onexc" if sys.version_info >= (3, 12) else "onerror": writable})
        if not folder.exists():
            return
        time.sleep(pause * (n < tries - 1))


def tidy(at=None):
    """Ends the copies whose program is gone, and forgets one that stayed and was ended by another hand. What it could not end stays
    on record for the next try, and is the answer; else ""."""
    left = []  # the copies first: a folder beside them may hold the checkout that a copy's `down` needs
    for home in sorted((p for p in (at or folder()).glob("*") if p.is_dir()), key=lambda p: not (p / "copy.json").exists()):
        with contextlib.suppress(OSError):  # somebody else clears it up at this moment
            holds = read(home / "copy.json")
            if holds is None and (time.time() - home.stat().st_mtime < NEW_S or any(home in x.top.parents for x in running(at=at))):
                continue
            if holds and holds["stays"] and not holds.get("ending") and until(lambda: taken(holds["port"]), 3):  # noqa: B023 - it is asked at once
                continue
            if holds and holds.get("ending"):  # another one tries at this moment: its copy is not passed over
                until(lambda: not home.exists() or _free(home / "lock"), DOWN_S)  # noqa: B023 - it is asked at once
            left.append(_finish(home))
    return "; ".join(filter(None, left))


def _free(lock):
    with grabbed(lock) as free:
        return free


def _finish(home):
    """Ends a copy when nobody holds it."""
    left = ""
    with grabbed(home / "lock") as free:
        if not free:
            return ""
        if holds := read(home / "copy.json"):
            if not holds.get("ending"):
                write(home / "copy.json", {**holds, "ending": True})
            if left := clear(holds):
                return f"an earlier copy at port {holds['port']} did not go: {left}. When it is gone, delete {home}"
            (home / "copy.json").unlink(missing_ok=True)
    remove(home, tries=2)
    return left


def _guard(home):
    """Starts the process that clears up when this one is killed, and answers the handle whose end tells it so. It is started by a
    step in between, which ends at once: whoever kills this program with all its children does not find it."""
    ours, mine = os.pipe()
    between = subprocess.Popen([sys.executable, "-I", "-X", "utf8", str(Path(__file__).resolve()), "guard", str(home)], stdin=ours,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **({"creationflags": 0x08000200} if WIN else {"start_new_session": True}))
    os.close(ours)
    between.wait()
    return mine


def _watch(home):
    sys.stdin.buffer.read()  # until the program is gone, or lets go of its copy
    for pause in AGAIN:  # after that the next `tidy` does it
        time.sleep(pause)
        if not (holds := read(home / "copy.json")) or holds["stays"]:
            return
        with contextlib.suppress(OSError):
            _finish(home)


if __name__ == "__main__":
    if sys.argv[1] == "guard":
        for flags in (0x09000200, 0x08000200) if WIN else (0,):
            with contextlib.suppress(PermissionError):
                subprocess.Popen([sys.executable, "-I", "-X", "utf8", __file__, "watch", *sys.argv[2:]], stdin=sys.stdin, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 cwd=Path(__file__).anchor, **({"creationflags": flags} if WIN else {"start_new_session": True}))
                break
    else:
        _watch(Path(sys.argv[2]))
