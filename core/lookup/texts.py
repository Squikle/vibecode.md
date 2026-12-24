"""What the commands of this part share: lines cut to size, a file's lines, the nearest name, git's path lists."""
import difflib
import re
import subprocess
from pathlib import Path

import common

CAP = 40  # lines of any answer without --all
WIDTH = 200  # characters of a line before its `…`
ERROR_CHARS = 120  # a red's reason
NEAREST = 5  # paths offered for a missing one
CLOSE = 0.5  # difflib's cutoff for those
GIT_S = 120
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def bad(why, fix):
    """Wrong arguments: one line, exit 2."""
    common.refuse(why, fix, 2)


def clip(text, width=WIDTH):
    return text if len(text) <= width else text[:width - 1] + "…"


def capped(rows, every, cap=CAP):
    if every or len(rows) <= cap:
        return rows
    return rows[:cap - 1] + [f"+{len(rows) - cap + 1} more lines (--all)"]


def split(text):
    """Lines as git and the editors count them (`splitlines` also breaks at a form feed), none for the last break."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return [line.rstrip("\r") for line in lines]


def read_lines(path):
    """The file's lines as UTF-8 (UTF-16 where it starts so, as some shells write a log), a bad byte replaced, colour
    codes gone."""
    raw = Path(path).read_bytes()
    kind = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    return split(ANSI.sub("", raw.decode(kind, errors="replace")))


def nearest(path, candidates):
    """The candidates closest to a missing `path`: those of its very name first, then the closest by difflib."""
    path = str(path).replace("\\", "/")
    name = path.rsplit("/", 1)[-1]
    same = sorted((c for c in candidates if c.rsplit("/", 1)[-1] == name),
                  key=lambda c: -difflib.SequenceMatcher(None, c, path).ratio())
    close = difflib.get_close_matches(path, candidates, NEAREST, CLOSE)
    return list(dict.fromkeys(same + close))[:NEAREST]


def no_path(path, near=None):
    """Refuses a missing path with the nearest that are there: `near`, else entries of its nearest folder."""
    if near is None:
        here = path = Path(path).absolute()
        while not here.exists() and here.parent != here:
            here = here.parent
        try:
            near = [str(here / n) for n in nearest(path.relative_to(here).parts[0], [p.name for p in here.iterdir()])]
        except (ValueError, IndexError, OSError):
            near = []
    bad(f"no such path: {path}" + f"; nearest: {', '.join(near)}" * bool(near), "name one that is there")


def a_file(name):
    path = Path(name)
    if not path.is_file():
        bad(f"{path} is a folder", "name a file in it") if path.is_dir() else no_path(path)
    return path


def git(repo, *args):
    return common.run(["git", "-c", "core.quotepath=off", "-C", repo, *args], GIT_S)


def said(done):
    return ((done.stderr or "").strip() or "no message").splitlines()[0]


def git_paths(repo, verb, *args):
    """A git path list read with `-z`: a path with a space, a dash or a quote comes back whole."""
    done = git(repo, verb, "-z", *args)
    if done.returncode:
        bad(f"git {verb}: {said(done)}", "see git's message")
    return list(dict.fromkeys(p for p in done.stdout.split("\0") if p))


KEPT = 100  # paths in one call: a command line has its limit


def git_grep(repo, flags, paths):
    """`git grep` in every file but those that git ignores, one just written too. `--untracked` puts the ignore rules over
    the files git keeps as well, so those of them that a rule names are asked for by name."""
    done = [git(repo, "grep", "--untracked", *flags, "--", *paths)]
    kept = git_paths(repo, "ls-files", "--cached", "--ignored", "--exclude-standard", "--", *paths)
    done += [git(repo, "--literal-pathspecs", "grep", *flags, "--", *kept[k:k + KEPT]) for k in range(0, len(kept), KEPT)]
    worst = next((one for one in done if one.returncode not in (0, 1)), None)
    out, err = ("".join(getattr(one, name) or "" for one in done) for name in ("stdout", "stderr"))
    return worst or subprocess.CompletedProcess(done[0].args, min(one.returncode for one in done), out, err)


def known_files(repo, *paths):
    """Every file but those that git ignores: one just written counts before its first commit."""
    return git_paths(repo, "ls-files", "--cached", "--others", "--exclude-standard", *["--", *paths] * bool(paths))


def searched(repo):
    """Every file that `git_grep` reads, and the folders they are in."""
    files = known_files(repo)
    return files + sorted({parent.as_posix() for f in files for parent in Path(f).parents} - {"."})


def must_be_searched(repo, rel):
    """`git grep` skips what git ignores and a repository inside this one, so its `no hits` there would be false. Of such a
    repository git lists the folder alone."""
    if all((Path(repo) / f).is_dir() for f in known_files(repo, rel)):
        bad(f"not searched: {rel}: git ignores it, or it is a repository of its own", f"one file: kit tail {rel} --grep <regex>")


def grumble(done):
    """What git said beside its answer, a file it could not read for one: a row, or none."""
    return [f"git: {clip(said(done))}"] if (done.stderr or "").strip() else []


def here_only(here):
    """A row that says where was looked, when `here` is not the whole project."""
    here = Path(here).resolve()
    top = next((folder for folder in (here, *here.parents) if (folder / ".git").exists()), here)
    return [] if here == top else [f"(looked only in {here.relative_to(top).as_posix()}/, the folder it was started in)"]
