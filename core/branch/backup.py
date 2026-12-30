"""`kit backup`: a private copy of the notes: the docs of the hidden folder, `.work/`, `mail/` and the settings. They stand in no
other git, and a pull or a `git clean` can take the hidden folder away. The copy goes by itself to a bare repository in the owner's
home, `~/.vibecode-notes/`: it outlives the project's folder, not the disk. A private repository that the owner names comes on top.
Texts alone go, each with its keys blanked; no code, no commit of the project or of the hidden folder, no log, no picture. The tick
starts it."""
import contextlib
import fnmatch
import hashlib
import os
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

import common
from branch import send, shared
from find import mask

GITHUB = re.compile(r"(?:https://github\.com/|git@github\.com:)([\w.-]+/[\w.-]+?)(?:\.git)?")
NOTES = ".md", ".json", ".tsv"
SKIP = "node_modules", "__pycache__", ".git"
OURS = "kit", "ci"  # of `.work/`: `kit/` holds this copy, and what the owner said here
LOGINS = "*cookie*.json", "*storage*state*.json"  # what a browser under test was signed in with: a value there has no name that the mask knows
BIG, DOC_BIG = 2 * 2**20, 100 * 2**20  # bytes: a longer note is a log; a doc goes up to what GitHub takes of one file, for one past that would stop every later push
EVERY_S, MISSES = 30 * 60, 4  # so many tries in a row without a copy are told: 2 hours, and a night asleep is none


def fits(value: str) -> bool:
    """`yes`: only the copy in the owner's home. `no`: none. Else on top of it a repository on GitHub, or a bare one in a folder of another disk."""
    return value in ("yes", "no") or bool(GITHUB.fullmatch(value)) or Path(value).is_absolute() and (Path(value) / "HEAD").is_file()


def _copy() -> Path:
    return common.work() / "kit/backup"


def backup() -> int:
    said = (common.word("backup") or {}).get("value") or "yes"
    if said == "no":
        common.refuse("the owner wants no copy of the notes", "their word turns it on again: kit owner set backup yes --words \"<their words>\"")
    with common.lock("backup", wait=0):
        began, env, copy = time.time(), {**os.environ, **send.ENV}, _copy()
        if not (copy / ".git/HEAD").is_file():
            copy.mkdir(parents=True, exist_ok=True)
            _git(copy, env, "init", "-q")
        here = _place(copy, env)
        stays = _fill(common.home(), copy)
        _git(copy, env, "add", "-A", "-f", "--", ".")
        if _git(copy, env, "status", "--porcelain") or not _sha(copy / ".git", "HEAD"):
            _git(copy, env, "commit", "-q", "--no-verify", "--allow-empty", "-m", "Notes")
        _push(copy, str(here), "own", env)
        print("\n".join([f"BACKUP to {here}", *(f"stays home: {x}" for x in stays)]), flush=True)
        if said != "yes":  # last: a place that is gone, as a disk that was taken out, must not hold up the copy here, and never reads as "off"
            if not fits(said):
                common.refuse(f"the place of the private copy is not there: {said}", "put the disk back, or ask the owner for another: "
                              "kit owner set backup <place, or yes for the copy on this computer alone> --words \"<their words>\"")
            _private(said, env)
            _push(copy, said, "named-" + hashlib.sha256(said.encode()).hexdigest()[:8], env)
            print(f"BACKUP to {said}")
        common.write(_file(), {"at": began, "tried": began, "missed": 0, "to": said, "stays": stays})
    return 0


def due() -> str | None:
    """For the tick: starts a copy that is owed, and gives a line when several in a row came to nothing. It never stops a tick."""
    try:
        said = common.word("backup") or {}
        if said.get("value") == "no":
            return None
        done, now = common.read(_file()) or {}, time.time()
        tried, missed = done.get("tried", 0), done.get("missed", 0)
        if now - tried >= EVERY_S or said and datetime.fromisoformat(said["at"]).timestamp() > tried:  # a place named just now does not wait
            common.write(_file(), {**done, "tried": now, "missed": missed + 1})
            common.detach([*common.kit_cmd(), "backup"], cwd=common.home(), log=common.work() / "kit/backup.log")
        return f"the copy of the notes came to nothing {missed} times in a row; what it says: .work/kit/backup.log" if missed >= MISSES else None
    except (common.Refused, OSError, ValueError, KeyError, RuntimeError) as e:  # RuntimeError: this user has no home folder
        return str(e)


def begin() -> None:
    """At a set-up. An earlier copy of this very folder is there: its state gets a name of its own before the first new one comes, and
    one line says how it comes back, beside the project and over nothing."""
    to = common.notes()
    if (_copy() / ".git/HEAD").is_file() or not (to / "HEAD").is_file() or not (far := _sha(to, _ref())):
        return
    at = f"--git-dir={to}"
    rows = dict(x.split()[::-1] for x in shared.told(at, "for-each-ref", "--format=%(objectname) %(refname)", f"{_ref()}-before-*").splitlines())
    if not (name := next((x for x, sha in rows.items() if sha == far), None)):
        name = _before()
        shared.told(at, "update-ref", name, far, "0" * 40)
    when, top = shared.told(at, "log", "-1", "--format=%cd", "--date=format:%Y-%m-%d %H:%M", far).strip(), common.project()
    print(f"EARLIER NOTES of this project are here, as they were at {when}. This brings them into a folder beside it, then the coordinator takes back what is "
          f'wanted: git clone -q -b {name.removeprefix("refs/heads/")} "{to.as_posix()}" "{top.with_name(top.name + "-notes").as_posix()}"')


def _ref() -> str:
    return f"refs/heads/notes-{common.notes().stem}"


def _before() -> str:
    return f"{_ref()}-before-{datetime.now():%Y%m%d-%H%M%S}"


def _file() -> Path:
    return common.work() / "kit/backup.json"


def _git(copy: Path, env, *args) -> str:
    """The copy is a repository of its own, so no commit and no hook of another one has a part in it. Its folder is named: without that git
    takes the next one above, the project's, when this one is taken away in the middle of a run."""
    done = shared.git(*([] if args[0] == "init" else [f"--git-dir={copy / '.git'}", f"--work-tree={copy}"]), "-c", "user.name=vibecode", "-c", "user.email=kit@localhost", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *args,
                      cwd=copy, env=env, wait=send.PUSH_S)  # the first copy of a big project takes its time
    return done.stdout if not done.returncode else common.refuse(f"git {args[0]} of the private copy: {shared.said(done)}", "see git's message")


def _sha(at: Path, ref: str) -> str | None:
    done = shared.git(f"--git-dir={at}", "rev-parse", "-q", "--verify", f"{ref}^{{commit}}")
    return done.stdout.strip() if not done.returncode else None


def _place(copy: Path, env) -> Path:
    """The bare repository in the owner's home, made when it is not there. One that belonged to this project's folder before that was
    moved or renamed moves along; where that folder is still there, this one is a second project, and gets its own."""
    to, noted, top = common.notes(), copy / ".git/kit-own", common.project()
    was = to.with_name(noted.read_text("utf-8").strip()) if noted.is_file() else to
    if was != to and (was / "HEAD").is_file() and not to.exists() and not Path((was / "description").read_text("utf-8").strip()).exists():
        was.rename(to)
    to.parent.mkdir(mode=0o700, exist_ok=True)  # the owner's alone
    if not (to / "HEAD").is_file():
        _git(copy, env, "init", "-q", "--bare", str(to))
    common.write(to / "description", f"{top}\n")
    common.write(noted, f"{to.name}\n")
    return to


def _private(to: str, env) -> None:
    """Asked each time: a repository can be opened to all later, or to a whole company (`internal`, which `.private` calls private too).
    A folder needs no such question. Neither may be the project's own: others get what lies there."""
    hub, remotes = GITHUB.fullmatch(to), shared.told("remote", "-v", cwd=common.project())
    if hub[1].casefold() in remotes.casefold() if hub else _theirs(Path(to), remotes):
        common.refuse(f"{to} is the project's own repository", "the owner names one that holds nothing else")
    if not hub:
        return
    gh = send._tool("gh")
    done = gh and common.run([gh, "api", "--hostname", "github.com", f"repos/{hub[1]}", "--jq", ".visibility"], send.TOOL_S, env=env)
    if not done or done.returncode or done.stdout.strip() != "private":
        common.refuse(f"GitHub does not say that {hub[1]} is private{': ' + shared.said(done)[:200] if done else ', for gh is not here'}",
                      "the owner makes it private, or signs in with gh auth login")


def _read(url: str) -> str:
    """The folder that git reads in a file address: `%20` is a space, and a computer's name before it is a share on Windows; elsewhere git passes it over."""
    if not url.startswith("file://"):
        return url
    at = unquote(url)[7:]
    host, slash, path = (at.replace("\\", "/") if common.WIN else at).partition("/")
    if not common.WIN:
        return slash + path
    if re.match("[A-Za-z]:", path):
        return path
    return f"//{host}/{path}" if host and not host.endswith(":") else f"{host}/{path}"


def _theirs(to: Path, remotes: str) -> bool:
    """Is this folder the repository of the project or of the hidden folder, or one that the project pushes to?"""
    top = common.project()
    urls = [x.split("\t")[-1].rsplit(" (", 1)[0] for x in remotes.splitlines()]
    ours = [shared.told("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=x).strip() for x in (top, common.home())]
    for at in map(top.joinpath, ours + [_read(x) for x in urls]):
        for one in at, at / ".git", Path(f"{at}.git"):  # git finds each of them under the shorter name
            with contextlib.suppress(OSError):  # not there, or an address
                if one.samefile(to):
                    return True
    return False


def _fill(home: Path, copy: Path) -> list[str]:
    """Makes `copy` what the notes are now, and gives what stays home, with the reason. A file with the time and the size of the last
    look is not read again, until the kit masks by other rules or the docs are in another folder. The docs come first, also in what stays home."""
    stays, kept, seen, file_, docs = [], set(), {}, copy / ".git/kit-seen.json", common.docs(top=home)
    rules = hashlib.sha256(b"".join([*(Path(x).read_bytes() for x in (mask.__file__, __file__)), common.docs_folder().encode()])).hexdigest()
    with contextlib.suppress(common.Refused):  # damaged: all is read again
        old = common.read(file_) or {}
        seen = old["files"] if old.get("rules") == rules else {}
    now = {}
    files = {x for top in (docs, home / ".work", home / "mail", home / ".kit") for x in _notes(top)} | {home / "AGENTS.md"}
    for other, file in sorted((not x.is_relative_to(docs), x) for x in files):
        name, why, most = file.relative_to(home), "", BIG if other else DOC_BIG
        to, key = copy / name, name.as_posix()
        try:
            stat = file.stat()
            looks = [stat.st_mtime_ns, stat.st_size]
            if (was := seen.get(key)) and was[:2] == looks and (was[2] or to.is_file()):
                why = was[2]
            elif ".auth" in name.parts or any(fnmatch.fnmatchcase(file.name.lower(), x) for x in (*common.SECRETS, *send.KEYS, *LOGINS)):
                why = "a login, by its name"
            elif stat.st_size > most:
                why = _over(most)
            else:
                raw = file.read_bytes()
                try:
                    text = raw.decode("utf-8")
                    why, blanked = "not a text" if "\0" in text else "", mask.mask(text).encode()
                    if not why and len(blanked) > DOC_BIG:  # a mask can be longer than what it hides
                        why = _over(DOC_BIG)
                except ValueError:
                    why = "not a text"
                if not why and not (to.is_file() and to.read_bytes() == blanked):
                    to.parent.mkdir(parents=True, exist_ok=True)
                    half = to.with_name(f"{to.name}.half")  # a disk that fills up leaves the earlier copy whole
                    half.write_bytes(blanked)
                    os.replace(half, to)
            now[key] = [*looks, why]
        except OSError as e:  # held, or it was a folder until now: one file does not hold up the rest, and is tried again
            if not file.exists():  # gone since, or never there
                continue
            why = "its path is too long for the copy" if isinstance(e, FileNotFoundError) else e.strerror or type(e).__name__
            kept.add(to)  # what the copy has of it stays
        if why:
            stays.append(f"{key}: {why}")
        else:
            kept.add(to)
    for path in [x for x in copy.rglob("*") if x.is_file() and x not in kept and x.relative_to(copy).parts[0] != ".git"]:
        path.unlink()
    common.write(file_, {"rules": rules, "files": now})
    return stays


def _over(most: int) -> str:
    return f"over {most // 2**20} MB"


def _notes(top: Path):
    for at, folders, files in os.walk(top):
        at = Path(at)
        folders[:] = [x for x in folders if x not in SKIP and not (at == common.work() and x in OURS) and not shared.is_link(at / x) and not (at / x / ".git").exists()]
        yield from (at / x for x in files if x.lower().endswith(NOTES) and not shared.is_link(at / x))


def _push(copy: Path, to: str, mark: str, env) -> None:
    """The newest state to one place. `refs/kit/<mark>` is what this very copy brought there last. Is there none and the place holds a state,
    that one is from before the hidden folder was lost and made anew: it keeps a name of its own there first, for what lies here now may be nothing."""
    ref = _ref()
    rows = dict(x.split()[::-1] for x in _git(copy, env, "ls-remote", to, ref, f"{ref}-before-*").splitlines())
    if (far := rows.pop(ref, None)) and (not _sha(copy / ".git", far) or shared.git(f"--git-dir={copy / '.git'}", "merge-base", "--is-ancestor", far, "HEAD").returncode):
        _git(copy, env, "fetch", "-q", "--no-tags", to, ref)
        if not _sha(copy / ".git", f"refs/kit/{mark}") and far not in rows.values():
            name = _before()
            _git(copy, env, "push", "-q", "--no-verify", f"--force-with-lease={name}:", to, f"{far}:{name}")  # only where that name is free
            print(f"the notes from before stay as {name.removeprefix('refs/heads/')} in {to}")
        _git(copy, env, "update-ref", "HEAD", _git(copy, env, "commit-tree", "-m", "Notes", "-p", far, "-p", "HEAD", "HEAD^{tree}").strip())
    _git(copy, env, "push", "-q", "--no-verify", to, f"HEAD:{ref}")
    _git(copy, env, "update-ref", f"refs/kit/{mark}", "HEAD")
