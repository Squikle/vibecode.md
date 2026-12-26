"""`vibecode light <folder>`: try vibecode in a small project with one hidden file, the card. Each new chat of OpenCode
there lists it, and loads it when it starts to work: what the project is, how to run and test it, where things are, what
was decided. Nothing else in the project changes.

- An agent looks at the project and writes the words; the first part of card.md, shown by `--help`, tells it how. This file
  does what has to be exact: shows the card, saves the very text that was shown, keeps git from showing it, takes it away.
- Only a card with the kit's mark is ours. The mark holds a sum of the text: one that was changed since is never lost.
- What it does not know it does not guess: it stops and says so.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse, datetime, hashlib, importlib.util, os, pathlib, re, shutil, subprocess

HERE = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("where", HERE.parent / "command/home.py")
where = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(where)
start, projects, copies = where.start(), where.load("projects"), where.load("copies")

HOME = pathlib.Path(".opencode", "skills", "this-project")
CARD = HOME / "SKILL.md"
PART = ".vibecode-part"  # behind the name of a file while it is written: OpenCode reads only `SKILL.md`
OTHERS = (".opencode/skills/this-project.md", ".claude/skills/this-project", ".agents/skills/this-project")  # the same name to OpenCode
LITTER = {".DS_Store", "Thumbs.db", "desktop.ini"}
CAPS = {"card": 4096, "folder": 20 * 1024}  # bytes
TITLES = {"WHAT": "What it is", "RUN": "Run and test", "WHERE": "Where things are", "DECISIONS": "Decisions"}
SUM = re.compile(r'(?m)^(\s+vibecode/sum: ")[^"\r\n]*(")')
SECRET = re.compile(r"""(?ix) (key|token|secret|pass(w\w*)?|pwd|credentials?)(_?(id|base))?["']? (=|\s*=\s*(?=["']|\S*\d)|:\s*(?=\S*\d)) ["']? (?![<$%{\[.*`"'\s]|your|value)\S{3}
    | --?(password|token|api-key)[ =](?![<$%{\[.])\S | ://[^/\s:@]*:[^/\s@]+@ | \bBearer\s+[\w.-]{8} | \bBasic\s+(?=\S*\d)[\w+/=]{8} | \bcurl\b.*\s(-u|--user)[\s=]*\S+:\S
    | \b(gh[opsru]_|github_pat_|glpat-|sk-|[sr]k_live_|AKIA|AIza|xox[abp]-|eyJ)[\w-]{8} | \b(hf|npm)_\w{30} | PRIVATE[ ]KEY-----""")
BLANK = re.compile("[\u034f\u115f\u1160\u2800\u3164\ufe00-\ufe0f\uffa0\U000e0100-\U000e01ef]")  # printable to Python, and nobody sees them
BRIEF, AGENT = ".kit/briefs/coordinator.md", ":(glob).*/agents/coordinator.*"  # the full kit's: what a project adds; what is made of it, in each coding tool's folder
TOLD = (f"Before this kit, `vibecode light` kept a card of this project: `{CARD.as_posix()}` in the project's own folder, if it is still there. Read it before the first batch and go by "
        "it. If `git ls-files` does not name it, it stands on the owner's computer only: ask them before any of it comes into git. On their yes start a batch "
        "that brings it into git and points `AGENTS.md` to it; a builder's folder does not have it, so its words go into that brief. "
        "Before that branch is merged copy the card out of the project: git writes over a hidden file without a word.")
HIDDEN = "on this computer only: git does not show it"
SAY = "Run `vibecode light --help` and make the card of this project."
HOW, TEMPLATE = (HERE / "card.md").read_text(encoding="utf-8").split("\n=====\n")


class Stop(Exception):
    """Why nothing is done, in words for the owner."""


def git(folder, *args) -> subprocess.CompletedProcess:
    try:
        return start.git(folder, *args)
    except OSError as e:  # no git on this computer
        return subprocess.CompletedProcess(args, 127, b"", str(e).encode())


def in_git(folder) -> bool:
    done = git(folder, "rev-parse", "--is-inside-work-tree")
    if done.returncode and any(os.path.lexists(at / ".git") for at in (folder, *folder.parents)):
        raise Stop(f"{folder} lies in a git project, but git gives no answer there, and would maybe show the card later: {done.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return done.stdout.strip() == b"true"


def seen(folder) -> str:
    """How git sees the card."""
    if git(folder, "ls-files", "--", CARD.as_posix()).stdout.strip():
        return "in git"
    return "new to git: not committed yet" if git(folder, "check-ignore", "-q", CARD.as_posix()).returncode else HIDDEN


def clean(text: str) -> str:
    """No escapes of a terminal and no other sign that one does not see: what is shown is what is saved."""
    return "".join(c for c in text.replace("\r\n", "\n").replace("\t", "    ") if c == "\n" or c.isprintable() and not BLANK.match(c))


def summed(text: str) -> str:
    """The sum of a card's text, without the sum itself and with either line end."""
    return hashlib.sha256(SUM.sub(r"\1\2", text.replace("\r\n", "\n")).encode("utf-8", "surrogateescape")).hexdigest()[:12]


def leaks(text: str) -> str:
    """Which lines may hold a password or a key, in words; "": none."""
    bad = ", ".join(str(n) for n, x in enumerate(text.splitlines(), 1) if SECRET.search(x))
    return bad and f"line {bad}: it looks like a password or a key, and every chat reads the card. Say where it is kept instead"


def render(folder, source: str) -> str:
    """The card with the four parts of the file `source`."""
    text = clean(pathlib.Path(source).read_text(encoding="utf-8-sig", errors="replace"))
    if bad := leaks(text):
        raise Stop(f"{source}, {bad}")
    before, *found = re.split(r"(?m)^##[ ]+(.*?)[ ]*$", text)
    if "<!--" in text:
        raise Stop(f"{source} has a comment, `<!--`: nobody sees it in an answer. Say it openly or leave it out")
    if before.strip() or found[::2] != list(TITLES.values()):
        raise Stop(f"{source} needs these headings, once each, in this order, and no other text before or `##` between them: "
                   + ", ".join(f"`## {t}`" for t in TITLES.values()))
    fill = {"DATE": datetime.date.today().isoformat(), "SUM": "", "PROJECT": " ".join(clean(folder.name).split()),
            **{k: x.strip() or "Not known yet." for k, x in zip(TITLES, found[1::2])}}
    text = re.sub(r"\{\{([A-Z]+)\}\}", lambda m: fill[m[1]], TEMPLATE)
    return SUM.sub(lambda m: m[1] + summed(text) + m[2], text, count=1)


def state(folder: pathlib.Path) -> tuple:
    """("none", None), ("his", the path in the card's place) or ("ours", what is known of the card)."""
    for at in (folder / HOME.parts[0], folder / HOME.parent, folder / HOME, folder / CARD):
        if copies.his_link(at) or os.path.lexists(at) and at.is_dir() == (at == folder / CARD):
            return "his", at  # behind a link is another place, maybe of other projects too
    path, ours = folder / CARD, LITTER | {CARD.name + PART}
    if path.is_file():
        text = path.read_bytes().decode("utf-8", "surrogateescape")
        head = re.match(r"---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
        meta = dict(re.findall(r'(?m)^\s+vibecode/([\w-]+):\s*"?(.*?)"?\s*$', head[1])) if head else {}
        if "scale" not in meta:
            return "his", path
        return "ours", {"date": meta.get("date", "?"), "text": text, "changed": meta.get("sum") != summed(text),
                        "beside": any(p != path and p.name not in ours and not p.is_dir() for p in path.parent.rglob("*")),
                        "sizes": {"card": path.stat().st_size, "folder": sum(p.stat().st_size for p in path.parent.rglob("*") if p.is_file())}}
    if (folder / HOME).is_dir() and any(p.name not in ours for p in (folder / HOME).iterdir()):
        return "his", folder / HOME
    return next((("his", folder / p) for p in OTHERS if os.path.lexists(folder / p)), ("none", None))


def full(folder: pathlib.Path) -> str:
    """Why the card has no place here: a kit is; "": none is."""
    if core := projects.core_root(folder):
        return f"the full kit is in {core} already: each chat there gets its rules"
    for at in (folder, *folder.parents):
        if (at / "tools/work/kit.json").is_file() or (at / "tools/work/roles.json").is_file():
            return f"the older kit is in {at} already: each chat there gets its rules"
        if (at / ".git").exists():
            break
    return ""


def put(path: pathlib.Path, data: bytes, had: bytes) -> None:
    """The whole file or none: a cut leaves at most the PART beside it. `had`: what stood there at the look, b"": nothing;
    anything else by now is somebody's, and stays. Of a link the file behind it is written."""
    path = pathlib.Path(os.path.realpath(path))
    part = path.with_name(path.name + PART)
    try:
        with open(part, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if (path.read_bytes() if os.path.lexists(path) else b"") != had:
            raise FileExistsError(f"{path} was changed in this moment")
        os.replace(part, path)
    except OSError:
        part.unlink(missing_ok=True)
        raise


def exclude(folder) -> tuple:
    """Git's own exclude file for `folder`, which is no file of the project; what is in it; the card's line."""
    path = folder / git(folder, "rev-parse", "--git-path", "info/exclude").stdout.decode("utf-8", "replace").strip()
    prefix = re.sub(r"([\\*?\[])", r"\\\1", git(folder, "rev-parse", "--show-prefix").stdout.decode("utf-8", "replace").rstrip("\r\n"))
    return path, path.read_bytes() if path.is_file() else b"", f"/{prefix}{HOME.as_posix()}/".encode("utf-8")


def hide(folder) -> bool:
    """Git no longer shows the card, by a line only this computer has. False: a rule of the project's stands against it."""
    if seen(folder) != "in git" and (got := exclude(folder))[2] not in got[1].splitlines():  # also where a rule of the project's hides it: another branch may not have that rule
        path, had, line = got
        path.parent.mkdir(exist_ok=True)
        put(path, had + (line + b"\n" if not had or had.endswith(b"\n") else b"\n" + line), had)
        if seen(folder) != HIDDEN:
            unhide(folder)
    return seen(folder) == HIDDEN


def unhide(folder) -> bool:
    """Takes the line away, and the rest of the file is as it was, to the byte. The file is one for all worktrees: while
    another one has a card, or another agent saved one here meanwhile, the line stays."""
    if not in_git(folder):
        return False
    inner = git(folder, "rev-parse", "--show-prefix").stdout.decode("utf-8", "replace").rstrip("\r\n")
    trees = [x[9:] for x in git(folder, "worktree", "list", "--porcelain").stdout.decode("utf-8", "replace").splitlines() if x.startswith("worktree ")]
    path, had, line = exclude(folder)
    if line not in had.splitlines() or any((at / CARD).is_file() and (not os.path.samefile(at, folder) or state(at)[0] == "ours") for at in (pathlib.Path(x, inner) for x in trees)):
        return False
    left = had[:-len(line) - 1] if had.endswith(b"\n" + line) else b"".join(
        x for x in had.splitlines(keepends=True) if x.rstrip(b"\r\n") != line)
    put(path, left, had) if left or path.is_symlink() else path.unlink()
    return True


def clear(folder) -> bool:
    """What a run left that was cut off, and the folders that held only the card. True: there was something."""
    was = (folder / HOME).is_dir()
    if was and all(p.name in LITTER | {CARD.name + PART} for p in (folder / HOME).iterdir()):
        shutil.rmtree(folder / HOME)
    for at in HOME.parents[:2]:  # a cut may have left them, with nothing in them
        if (folder / at).is_dir() and not any((folder / at).iterdir()):
            (folder / at).rmdir()
            was = True
    return unhide(folder) or was


def fits(got: dict) -> bool:
    for what, size in got.items():
        print(f"  {what}: {size} of {CAPS[what]} bytes" + (" TOO LONG: make it shorter" if size > CAPS[what] else ""))
    return all(size <= CAPS[what] for what, size in got.items())


def line(folder, *more, git=False) -> str:
    """A line to paste; its first word is a plain one, so PowerShell needs no `&` before it."""
    return projects.shown([*(["git", "-C"] if git else ["vibecode", "light"]), folder, *more]).removeprefix("& ")


def ours(folder) -> dict:
    what, card = state(folder)
    if what != "ours":
        raise Stop(f"{card} is yours, not a card of the kit: it is left as it is" if card else f"no card in {folder}")
    return card


def check(folder: pathlib.Path) -> int:
    card = ours(folder)
    print(f"{(folder / CARD).as_posix()}: from {card['date']}, " + ("changed since" if card["changed"] else "as it was saved"))
    if in_git(folder):
        print(f"  {seen(folder)}")
    if bad := leaks(card["text"]):  # a chat adds a line by itself, past render()
        print(f"  {bad}")
    return 0 if fits(card["sizes"]) and not bad else 1


def attach(folder: pathlib.Path, source="", code="") -> int:
    """Without `source`: what the card is, or how the one here is. With it: shows the card; with its `code` too: saves it."""
    what, card = state(folder)
    if why := full(folder) or (f"{card} is yours, and it stands where the card would, or has its name. It is left as it is" if what == "his" else ""):
        raise Stop(why)
    if folder in (home := pathlib.Path.home().resolve(), *home.parents):
        raise Stop(f"{folder} holds all your projects: give the folder of one")
    if not source and what == "ours":
        return check(folder)
    if not source:
        print(f"No card in {folder} yet: one hidden file that tells each new OpenCode chat there what the project is, how to run and test it, and what was decided.\n"
              f"Say to an agent in that folder: \"{SAY}\"")
        return 0
    text, old, repo = render(folder, source), card["text"] if card else "", in_git(folder)
    ways = {"m": f"{HIDDEN}, and another worktree does not have it. A card that comes in by git later (a pull, a merge, another branch) takes its place, and `git worktree remove` and `git clean -x` delete it, all without a word. What packs the whole folder (`npm publish`, `docker build`) may take it along",
            "g": "in git: you commit it, and everyone with the project has it"} if repo else {"s": "save it; the folder has no git, and none is made. One made later shows it, and `git add -A` takes it in"}
    if old and repo:  # it stays where it is
        ways.pop("g" if seen(folder) == HIDDEN else "m")
    best = "m" if repo and git(folder, "remote").stdout.strip() else "g"
    codes = {f"{way}-{summed(text + old)}": way for way in ways}
    if code:
        if code not in codes or len(text.encode("utf-8")) > CAPS["card"]:
            raise Stop("that is not the code of this card: its text, or the card that is there, changed since it was shown, or it is too long. Show it again")
        return save(folder, text, codes[code], card)
    body = lambda t: [f"  {x}".rstrip() for x in clean(t).split("\n---\n", 1)[1].strip().splitlines()]
    print(f"The card for {folder}, not saved yet:\n\n" + "\n".join(body(text)))
    if old:
        for word, a, b in (("GOES from the card that is there", old, text), ("COMES", text, old)):
            print(f"\n{word}:\n" + ("\n".join(x for x in body(a) if x and x not in body(b)) or "  nothing"))
        print("\nSomebody changed that card since it was saved: ask about each line of theirs that goes. The old text is copied aside." * card["changed"])
    print(f"\nOne file: {CARD.as_posix()}")
    if not fits({"card": len(text.encode("utf-8"))}):
        return 1
    print("\nNothing is written. Show the owner this card. Only on their yes, one of:")
    for key, way in codes.items():
        print(f"  {line(folder, '--from', source, '--save', key)}\n    {ways[way]}" + " (recommended)" * (way == best and len(ways) > 1))
    return 0


def save(folder: pathlib.Path, text: str, place: str, old) -> int:
    if place == "m" and not hide(folder):
        raise Stop("git would show the card all the same: it knows that file already, or a line of the project's .gitignore wants it. Take the place in git")
    try:
        if old and old["changed"]:
            print(f"The old text: {aside(folder, shutil.copytree).as_posix()}")
        (folder / HOME).mkdir(parents=True, exist_ok=True)
        put(folder / CARD, text.encode("utf-8"), old["text"].encode("utf-8", "surrogateescape") if old else b"")
        if place == "m":
            hide(folder)  # an `--off` of another chat, between the line and the card, took the line away
    except OSError:
        if not old:
            clear(folder)
        raise
    print(f"saved: {(folder / CARD).as_posix()}\nA new OpenCode chat there lists it, and loads it when it starts to work.")
    if place == "g":
        for words in (["add", "-f"], ["commit", "-m", "Add the project card"]):  # -f: the project may ignore `.opencode`
            print(f"The owner's to run: {line(folder, *words, '--', CARD.as_posix(), git=True)}")
    print(f"Away again: `{line(folder, '--off')}`. The full kit: `{line(folder, '--grow')}`")
    return 0


def aside(folder: pathlib.Path, how=shutil.move) -> pathlib.Path:
    """Puts the card's folder where `vibecode update` puts what it takes out of the way; its new place."""
    to = copies.spot(where.config(), pathlib.Path(folder.name) / "card")
    how(folder / HOME, to)
    return to


def off(folder: pathlib.Path) -> int:
    if state(folder)[0] == "none":
        print("what a run that was cut off had left is gone" if clear(folder) else f"no card in {folder}: nothing to take away")
        return 0
    card = ours(folder)
    known, committed = seen(folder) == "in git", git(folder, "cat-file", "-e", f"HEAD:./{CARD.as_posix()}").returncode == 0
    if card["changed"] or card["beside"]:
        to = aside(folder)
        (folder / HOME).mkdir()  # clear() takes it and what is empty above it
        print(f"{'it was changed since it was saved' if card['changed'] else 'files of yours lie beside it'}, so it is moved, not deleted: {to.as_posix()}")
    elif (folder / CARD).read_bytes() != card["text"].encode("utf-8", "surrogateescape"):
        return off(folder)  # saved since the look: it counts as changed now
    else:
        (folder / CARD).unlink()
    clear(folder)
    print(f"the card is gone from {folder}")
    if known:
        out = ["commit", "-m", "Take the project card out"] if committed else ["rm", "-r", "-q", "--cached"]
        print(f"Git had it; tell git that it is gone:\n  {line(folder, *out, '--', HOME.as_posix(), git=True)}")
    return 0


def grow(folder: pathlib.Path, ask=input) -> int:
    """The full kit's own set-up. The card stays as it is; what needs sense is the new coordinator's, who is told of it."""
    ours(folder)
    core, setup = projects.core_root(folder), where.load("setup_new")
    if core != folder and (why := full(folder)):
        raise Stop(why)
    run = lambda cmd, at=folder, capture=True, **more: subprocess.run([str(x) for x in cmd], cwd=at, capture_output=capture, text=True, encoding="utf-8", errors="replace", **more)
    if core and (rc := setup.opens(run, folder)):  # all that comes now runs what lies there
        return rc
    ref = setup.release(run) if core and setup.unfinished(run, folder) else ""
    if rc := setup.set_up(run, folder, ask) if not core else setup.write(run, folder, ref) if ref else 0:
        return rc
    if why := tell(folder, run):
        raise Stop(f"the full kit is in and the card is as it was, but the kit's coordinator does not know of it: {why}\nThe same line again, or say to the coordinator:\n  {TOLD}")
    print("The full kit is in. The card is as it was, and the kit's coordinator is told to read it. `vibecode` in that folder opens it")
    return 0


def tell(folder: pathlib.Path, run) -> str:
    """Names the card to the full kit's coordinator, in the file where `kit move` leaves its own notes. "": done; else why not."""
    home = projects.core_home(folder)
    if TOLD.encode() in git(home, "show", f"HEAD:{BRIEF}").stdout:
        return ""
    if ours(folder)["changed"] and seen(folder) != "in git":  # the words below lead to a branch with the card, and git writes over a hidden one
        print(f"Somebody changed the card since it was saved; a copy as it is now: {aside(folder, shutil.copytree).as_posix()}")
    if git(home, "symbolic-ref", "-q", "HEAD").stdout.strip() != b"refs/heads/main":
        return "`main` is not checked out there"
    path, note = home / BRIEF, f"{TOLD}\n".encode()
    had = path.read_bytes() if path.is_file() else b""
    if had not in (b"", note):
        return f"{BRIEF} has other words already"
    path.parent.mkdir(parents=True, exist_ok=True)
    put(path, note, had)
    for cmd, more in (([sys.executable, "-I", "-X", "utf8", home / "tools/kit/kit.py", "roles", "gen"], {}), (["git", "add", "-f", "--", BRIEF], {}),
                      (["git", "commit", "-q", "-m", "Tell the coordinator of the project card", "--", BRIEF, AGENT],
                       {"env": {**os.environ, "VIBECODE_MAIN": "1"}})):  # the main guard's hook stands there: this one commit is the kit's own
        done = run(cmd, home, **more)
        if done.returncode:
            return (done.stderr + done.stdout).strip()[:300]
    return ""


def main(argv: list, ask=input) -> int:
    p = argparse.ArgumentParser(prog="vibecode light", formatter_class=argparse.RawDescriptionHelpFormatter, epilog=HOW, description=(
        "Try vibecode in a small project: one hidden file, the card, tells each new OpenCode chat what the project is.\n"
        f"An agent writes it, you see it first, nothing else changes. Say to an agent in the project's folder:\n  {SAY}"))
    p.add_argument("folder", nargs="?", default=".", help="the project's folder; without it the one you stand in")
    p.add_argument("--from", dest="source", metavar="FILE", default="", help="show the card with the four parts in this file")
    one = p.add_mutually_exclusive_group()
    one.add_argument("--save", metavar="CODE", default="", help="with --from: save the card that was shown with this code")
    one.add_argument("--check", action="store_true", help="the card's sizes, whether it was changed, and whether it is in git")
    one.add_argument("--off", action="store_true", help="take the card away; one that was changed is moved aside, not deleted")
    one.add_argument("--grow", action="store_true", help="set up the full kit; the card stays, and the kit's coordinator is told of it")
    a = p.parse_args(argv)
    if a.save and not a.source or a.source and (a.check or a.off or a.grow):
        p.error("--save needs --from, and --from goes with --save only")
    folder = pathlib.Path(a.folder).expanduser().resolve()
    try:
        if not folder.is_dir():
            raise Stop(f"no folder {folder}")
        if a.source and not pathlib.Path(a.source).is_file():
            raise Stop(f"no file {a.source}")
        in_git(folder)  # no answer from it: stop before anything
        return check(folder) if a.check else off(folder) if a.off else grow(folder, ask) if a.grow else attach(folder, a.source, a.save)
    except (Stop, OSError, KeyboardInterrupt, EOFError) as e:
        print(f"stopped: {str(e) or 'no answer'}" + (f". Another chat was at it in this moment, or it is open somewhere. What is there now: `{line(folder)}`. "
              "If that is as before, the same line again puts it right") * isinstance(e, OSError), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
