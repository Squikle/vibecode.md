"""What bin/vibecode and bin/vibecode.cmd run: the `vibecode` command from its home, machine/command/, when that is there
and whole, else from the older kit's folder. So a pull that was cut off between two files leaves one of the two at work.

- whole() is the one place that says "whole", by COMMAND, the one list.
- `vibecode update` after a pull that was cut off: finish() ends it first. It knows git's own half work by its content:
  a file that differs from the checkout's version and is one the newer commits hold came with that pull. Anything else
  is the owner's: then nothing is touched, and the file is named.
- This file also marks the kit's own folder (machine/command/home.py), in the clone and in the installed skill.
- git writes the files of a pull in the order of their names: this one before bin/vibecode, machine/ before skills/.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import hashlib, os, pathlib, re, runpy, shutil, subprocess

os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"  # as vibecode.cmd, for who starts this file itself; all that it starts has it too

TOP = pathlib.Path(__file__).resolve().parents[1]
NEW, OLD = "machine/command", "skills/vibecode/scripts"
MAIN = "vibecode_cli.py"
COMMAND = ("VERSION", "addons.py", "copies.py", "home.py", "kit_install.py", "kit_update.py", "oc_cli.py", "projects.py", "row_ledger.py",
           "setup_new.py", "start_art.py", "start_art_cells.py", "start_art_scene.py", "vibecode.md", MAIN)
REPO_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")  # set inside a git hook: another repo's


def on_path(look):
    """`shutil.which` for Windows before Python 3.12, which looks into the current folder first and knows no switch against it: a project's own
    `opencode.cmd` would run. It is told to look there last, and what it finds there is none. `core/common.py` has it too: this file must run alone."""
    def which(cmd, mode=os.F_OK | os.X_OK, path=None):
        path = os.environ.get("PATH", os.defpath) if path is None else os.fsdecode(path)
        found = look(cmd, mode, os.pathsep.join([*(x for x in path.split(os.pathsep) if x not in ("", os.curdir)), os.curdir]))
        return None if found and not os.path.dirname(cmd) and os.path.dirname(found) == os.curdir else found
    return which


if os.name == "nt" and sys.version_info < (3, 12):
    shutil.which = on_path(shutil.which)


def filled(path: pathlib.Path) -> bool:
    """There, and with text in it: a killed git leaves an empty file, a computer that went out one of zeros."""
    try:
        return bool(path.read_bytes().strip(b"\0"))
    except OSError:
        return False


def whole(top: pathlib.Path = TOP) -> bool:
    return all(filled(top / NEW / name) for name in COMMAND)


def older(top: pathlib.Path = TOP) -> bool:
    """The older place can do it alone: it is there, and no longer than that it only points here."""
    path = top / OLD / MAIN
    return filled(path) and NEW.encode() not in path.read_bytes()[:2000]


def git(top, *args, env=(), data=None) -> subprocess.CompletedProcess:
    base = {k: v for k, v in os.environ.items() if k not in REPO_VARS}
    return subprocess.run(["git", "-C", str(top), "-c", "core.quotepath=off", *args], capture_output=True, input=data,
                          env={**base, **dict(env)})


def said(top, *args) -> str:
    done = git(top, *args)
    return done.stdout.decode("utf-8", "replace").strip() if done.returncode == 0 else ""


def blobs(data: bytes) -> set:
    """The git blob ids `data` may stand for: as it is, and with CRLF read as LF (a copy checked out with CRLF line ends)."""
    return {hashlib.sha1(b"blob %d\0" % len(d) + d).hexdigest() for d in {data, data.replace(b"\r\n", b"\n")}}


def raw(top, *args, env=()) -> list:
    """[(path, blob before, blob after)] of a git command that prints `--raw`; "" where there is none."""
    out = git(top, *args, "--raw", "--no-abbrev", "--no-renames", "-z", env=env).stdout.decode("utf-8", "replace")
    return [(path, *("" if not b.strip("0") else b for b in meta.split()[2:4]))
            for meta, path in re.findall(r":(\d+ \d+ \w+ \w+ \w)\0([^\0]+)\0", out)]


def held(path: pathlib.Path) -> bool:
    """A running program has `path` open; in doubt it has."""
    if os.name == "nt":
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.restype = ctypes.c_void_p
        at = kernel.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)  # read, shared with nobody, only if it exists
        if at == ctypes.c_void_p(-1).value:
            return ctypes.get_last_error() != 2  # 2: gone meanwhile
        kernel.CloseHandle(ctypes.c_void_p(at))
        return False
    if os.path.isdir("/proc/self/fd"):
        for link in pathlib.Path("/proc").glob("[0-9]*/fd/*"):
            try:
                if os.path.samefile(link, path):
                    return True
            except OSError:
                pass
        return False
    lsof = shutil.which("lsof") or "/usr/sbin/lsof"
    try:
        return bool(subprocess.run([lsof, "-t", "--", str(path)], capture_output=True, timeout=60).stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return True


def fetched(gitdir: pathlib.Path) -> str:
    """The commit of `main` the last fetch brought."""
    try:
        text = (gitdir / "FETCH_HEAD").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    found = re.search(r"(?m)^([0-9a-f]{40,64})\t[^\t]*\tbranch 'main'", text)
    return found[1] if found else ""


def finish(top: pathlib.Path = TOP):
    """Ends a pull that was cut off. None: there is none; "": it is finished; else why it cannot be, in one line."""
    gitdir = pathlib.Path(said(top, "rev-parse", "--absolute-git-dir") or top / ".git")
    head, to, lock = said(top, "rev-parse", "HEAD"), fetched(gitdir), gitdir / "index.lock"
    if (not to or not head or head == to or said(top, "symbolic-ref", "HEAD") != "refs/heads/main"
            or git(top, "merge-base", "--is-ancestor", head, to).returncode):
        return None
    later = {}
    for path, _, blob in raw(top, "log", "-m", "--format=", f"{head}..{to}"):
        later.setdefault(path, set()).add(blob)
    changes, cut = raw(top, "diff", head, to), lock.exists() and not filled(lock)  # with an index in it: a pull's end, or a commit
    staged = [path for at in (gitdir / "index", lock) if filled(at)
              for path, _, blob in raw(top, "diff", "--cached", head, env={"GIT_INDEX_FILE": str(at)}) if blob not in later.get(path, ())]
    if staged and not cut:
        return None  # a commit of the owner's, at work or not yet made
    came, his = cut, staged
    for path, before, after in changes:
        at = top / path
        if at.is_symlink() or at.is_dir():
            his.append(path)
        elif not at.exists():
            came = came or not after
        elif (has := blobs(at.read_bytes())) & {before}:
            pass
        elif has & later.get(path, set()):
            came = True
        elif filled(at):
            his.append(path)
    if not came:
        return None
    if his:
        return f"a pull was cut off, and {his[0]} holds changes of yours: put it aside, then `vibecode update` again"
    refs = [gitdir / "HEAD.lock", gitdir / "refs/heads/main.lock"]  # left when git died while it wrote the new commit down
    if any(at.exists() and held(at) for at in (lock, *refs)):
        return "git is at work in the clone right now: `vibecode update` again when it has ended"
    lock.touch()  # it stays until the end, so a second cut is seen as well
    index = gitdir / "vibecode-index"
    use = {"GIT_INDEX_FILE": str(index)}
    write = [path for path, _, after in changes if after]
    for path, _, after in changes:
        if not after:
            (top / path).unlink(missing_ok=True)
    for step in (("read-tree", to), ("checkout-index", "-f", "-z", "--stdin"), ("update-index", "-q", "--refresh")):
        done = git(top, *step, env=use, data="\0".join(write).encode() if "--stdin" in step else None)
        if done.returncode and step[0] != "update-index":  # its exit code says that other files are changed
            return "the pull that was cut off cannot be finished: " + done.stderr.decode("utf-8", "replace").strip()[:300]
    os.replace(index, gitdir / "index")
    for at in refs:
        at.unlink(missing_ok=True)
    if git(top, "update-ref", "-m", "vibecode update: finished a pull that was cut off", "HEAD", to, head).returncode:
        return "the files of the pull that was cut off are there, but git did not take the new commit: `vibecode update` again"
    lock.unlink()
    return ""


def main(argv: list) -> None:
    if not whole() and (argv[:1] == ["update"] and "--check" not in argv or not older()):  # else kit_update.py asks
        why = finish()
        if why is not None:
            print(why or "kit: finished an update that was cut off", file=sys.stderr if why else sys.stdout, flush=True)
    run = TOP / (NEW if whole() else OLD) / MAIN
    if not whole() and not older():
        sys.exit(f"vibecode: {TOP / NEW} is not whole, and there is no older place: `git -C \"{TOP}\" status` says what is missing")
    sys.argv = [str(run), *argv]
    runpy.run_path(str(run), run_name="__main__")


if __name__ == "__main__":
    main(sys.argv[1:])
