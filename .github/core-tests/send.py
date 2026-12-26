"""Hands one commit to GitHub's machines, waits, and prints the result of `core`'s tests as our own runs do.

    send.py <commit> [--macos]     sends, waits, prints; ends 0 green, 1 red, 2 refused
    send.py <commit> --look        only makes, reads and tries what would go out; sends nothing, needs no yes

What goes out is ONE new commit without a history: the commit's own files, and `.github/` as committed beside this script. Before that it is
read for private mail addresses, keys and the words of the settings, and the runner's own tests run in it. At the end the branch goes again, and the
run too, green or red, once its whole log is saved here. Who knows the commit's number can still open it: only the repository's end ends that.
How to use it: `README.md` beside this file.

Settings: `.work/core-tests.json` in the main checkout, never committed:
    {"yes-given": "<the owner's words, and when>", "repository": "<owner>/<name>", "never": ["<a word that must not go out>"]}
The repository needs a first commit of its own (`gh repo create ... --public --add-readme`): else the first branch sent becomes its main one."""
import argparse
import contextlib
import getpass
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import parts  # noqa: E402

sys.path.append(str(parts.ROOT / "core/find"))
import mask  # noqa: E402

MAIL = re.compile(r"[\w.+-]+(?:@|%40)((?:[\w-]+\.)+[a-z]{2,})\b", re.I)
FINE = re.compile(r"(^|\.)(noreply\.[\w.-]+|example|invalid|test|example\.(com|org|net))$", re.I)  # nobody's
CODE = re.compile(r"^(pytest|unittest)\.", re.I)  # `x@pytest.mark` is code
KEY = re.compile(r"gh[opsru]_[A-Za-z0-9]{36}|github_pat_\w{50}|glpat-[\w-]{20}|\bsk-[\w-]{32}|AKIA[0-9A-Z]{16}|AIza[\w-]{35}|xox[abposr]-[\w-]{10}"
                 r"|\bhf_[A-Za-z0-9]{30}|\bnpm_[A-Za-z0-9]{36}|eyJ[\w-]{10,}\.eyJ[\w-]{10}|-----BEGIN [A-Z ]*PRIVATE KEY"
                 r"|(?<!\d)\d{8,10}:[\w-]{35}|\b[sr]k_(?:live|test)_\w{10}|\bAQ\.[\w-]{30}|ASIA[0-9A-Z]{16}|AGE-SECRET-KEY-\d|GOCSPX-[\w-]{16}|\bya29\.[\w-]{10}"
                 r"|\bgsk_\w{20}|\bxai-\w{20}|\btvly-[\w-]{16}")
NAMED = next(rule for hints, rule, _ in mask.RULES if "secret" in hints)  # `SOME_TOKEN=...`, whatever the value looks like
LOGIN = re.compile(r"://(?:[^\s/@\"'<>\\(]*:[^\s/@\"'<>\\(]{9,}|[^\s/@\"'<>\\(]{16,})@")  # in a web address, at any host
LARGE = 1_000_000  # bytes; the largest file of ours has 185 KB
EMPTY = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # git's empty tree
MADE_UP = re.compile(r"://(\w*:)?\w{1,8}@")  # who asks in a web address; a longer word may be a real password
WAIT_S = 3 * 3600
LAST = "Cleaning up orphan processes"  # with this ends the log of each job that GitHub wrote to its end


class Refused(Exception):
    pass


def out(*words, cwd=None):
    """The one door to the outside: `git push` and `gh`."""
    return subprocess.run(words, cwd=cwd, check=True, capture_output=True, encoding="utf-8").stdout


def settings(root):
    main = Path(parts.git("worktree", "list", "--porcelain", cwd=root).splitlines()[0].removeprefix("worktree "))
    at = main / ".work/core-tests.json"
    return json.loads(at.read_text("utf-8-sig")) if at.is_file() else {}, at


def made(root, commit):
    """The commit to send: no parent, the author and the files of `commit`, and our `.github/`."""
    with tempfile.TemporaryDirectory() as box:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(box) / "index")}
        parts.git("read-tree", commit, cwd=root, env=env)
        parts.git("rm", "-r", "-f", "-q", "--cached", "--ignore-unmatch", ".github", cwd=root, env=env)
        parts.git("read-tree", "--prefix=.github/", parts.git("rev-parse", "HEAD:.github", cwd=root), cwd=root, env=env)
        tree = parts.git("write-tree", cwd=root, env=env)
    name, mail = parts.git("log", "-1", "--format=%an%n%ae", commit, cwd=root).split("\n")
    who = {f"GIT_{x}_{y}": v for x in ("AUTHOR", "COMMITTER") for y, v in (("NAME", name), ("EMAIL", mail))}
    return parts.git("commit-tree", tree, "-m", f"vibecode.md: test snapshot {commit[:12]}", cwd=root, env={**os.environ, **who})


def base_of(root):
    """What is public already: lines that `origin` has."""
    return parts.git("for-each-ref", "--format=%(refname)", "refs/remotes/origin/main", cwd=root) or EMPTY


def new_lines(root, commit):
    """(file, number, text) of each line that is not public yet."""
    diff = subprocess.run(["git", "-c", "core.quotepath=off", "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "--text", "-U0", base_of(root), commit],
                          cwd=root, check=True, capture_output=True)
    file, n, left = None, 0, 0  # `left`: lines still to come of this piece; a line of a file may look like a header
    for x in diff.stdout.decode("utf-8", "replace").split("\n"):
        if left and x.startswith("+"):
            yield file, n, x[1:]
            n, left = n + 1, left - 1
        elif x.startswith("+++ "):
            file = x[6:]
        elif at := re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@", x):
            n, left = int(at[1]), int(at[2] or 1)


def private(root, commit, never=()):
    """What must not go out: where, and what kind. Never the thing itself, for this is printed. Lines that `origin` has are public already."""
    secrets = {k: v for k, v in os.environ.items() if re.search(r"KEY|TOKEN|SECRET|PASSW", k, re.I) and len(v) >= 8 and not os.path.exists(v)}
    words = re.compile("|".join([rf"(?:Users|home)(?:[\W_]|%5C|%2F){{1,4}}{re.escape(getpass.getuser())}(?![^\W_])", *(  # a short word may stand in another
        re.escape(w) if len(w) > 4 else rf"(?<![^\W_]){re.escape(w)}(?![^\W_])" for w in (*never, socket.gethostname()) if w)]), re.I)

    def kinds(text):
        if any(not FINE.search(m[1]) and not CODE.search(m[1]) and m[0].lower() != "git@github.com" for m in MAIL.finditer(MADE_UP.sub("://", text))):
            yield "a mail address"
        if LOGIN.search(text):
            yield "a login in a web address"
        if KEY.search(text) or NAMED.search(text):
            yield "a key"
        yield from (f"the value of {k}" for k, v in secrets.items() if v in text)
        if words.search(text):
            yield "a word of this machine or of `never`"
        if "\0" in text or "\ufffd" in text:
            yield "not text, so it cannot be read"

    def tree(of):
        """{name: bytes}"""
        rows = (x.split("\t", 1) for x in parts.git("ls-tree", "-r", "-l", "-z", of, cwd=root).split("\0") if x)
        return {name: int(size) if (size := about.split()[3]).isdigit() else 0 for about, name in rows}

    files = tree(commit)
    found = [f"its {part}: {kind}" for part, text in (("head", parts.git("log", "-1", "--format=%an <%ae>%n%cn <%ce>", commit, cwd=root)),
             ("message", parts.git("log", "-1", "--format=%B", commit, cwd=root)), ("names of files", "\n".join(files)))
             for kind in kinds(text)]
    found += [f"{name}: too large to be looked through" for name, size in files.items() if size > LARGE]
    ignored = subprocess.run(["git", "check-ignore", "--no-index", "-z", "--stdin"], cwd=root, input="\0".join({*files} - {*tree(base_of(root))}).encode(), capture_output=True)
    if ignored.returncode not in (0, 1):  # 1: none
        ignored.check_returncode()
    found += [f"{name}: a file that git ignores" for name in ignored.stdout.decode("utf-8").split("\0") if name]
    return found + [f"{file}:{n}: {kind}" for file, n, text in new_lines(root, commit) for kind in kinds(text)]


def to_read(root, commit):
    """What a person looks at before a send, for no rule knows every private thing: each address, login and folder in the lines that are new."""
    kinds = {"mail": MAIL, "web address": re.compile(r"https?://[^\s/\"'`<>)\\]+"), "login": re.compile(r"://[^\s/@\"'<>]+@[\w.-]+"),
             "folder": re.compile(r"\b[A-Za-z]:[\\/]+[\w.-]+(?:[\\/]+[\w.-]+)?|(?:Users|home)[\\/]+[\w.-]+"), "machine": re.compile(r"\b\d+\.\d+\.\d+\.\d+\b")}
    seen = {(kind, m[0]): file for file, _, text in new_lines(root, commit) for kind, rule in kinds.items() for m in rule.finditer(text)}
    return [f"{kind}: {what}  ({file})" for (kind, what), file in sorted(seen.items())]


def tried(root, commit):
    """The runner's own tests in the very files that go out: it calls `core/selftest.py`, and a change of that would stop every part over there."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as box:
        at = Path(box).resolve() / "kit"
        parts.git("clone", "-q", "--shared", "--no-checkout", str(root), str(at), cwd=root)
        parts.git("checkout", "-q", "--detach", commit, cwd=at)
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", ".github/core-tests/test_parts.py", "Parts"], cwd=at, capture_output=True, encoding="utf-8", errors="replace")
    if done.returncode:
        raise Refused(f"the runner's own tests are red in the files to be sent:\n{done.stderr[-1500:]}")


def taken_away(repository, run, log):
    """The run's whole log into `log`, and only when each job stands in it to its end the run off GitHub. False: it is still there."""
    number, at = str(run["databaseId"]), ("-R", repository)
    try:
        jobs = gh(repository, "run", "view", number, "--json", "jobs")["jobs"]
        text = out("gh", "run", "view", number, "--log", *at)
        lost = [j["name"] for j in jobs if j["conclusion"] != "skipped" and not re.search(rf"(?m)^{re.escape(j['name'])}\t.*{LAST}$", text)] if jobs else "it names no job"
        if not lost:
            log.write_text(text, encoding="utf-8", newline="\n")
            out("gh", "run", "delete", number, *at)
            return True
    except (subprocess.CalledProcessError, ValueError, TypeError, OSError) as bad:  # `OSError`: a full disk
        lost = str(getattr(bad, "stderr", "") or bad).strip()[-200:]
    print(f"STILL PUBLIC: {run['url']}, its log could not be saved whole ({lost}). Save it, then: gh run delete {number} {' '.join(at)}", file=sys.stderr, flush=True)
    return False


def gh(repository, *words):
    return json.loads(out("gh", *words, "-R", repository) or "null")


def finished(repository, sent):
    """The run of exactly this commit, once it is over. A look that fails is tried again: the network, not the tests."""
    until, run = time.monotonic() + WAIT_S, None
    while time.monotonic() < until:
        with contextlib.suppress(subprocess.CalledProcessError, ValueError):
            runs = gh(repository, "run", "list", "--commit", sent, "--json", "databaseId,headSha,status,conclusion,url")
            run = next((r for r in runs or [] if r["headSha"] == sent), run)
            if run and run["status"] == "completed":
                return run
        time.sleep(30)
    raise Refused(f"no result after {WAIT_S // 3600} h: {run['url'] if run else 'GitHub never started a run'}")


def main(argv, root=parts.ROOT):
    ask = argparse.ArgumentParser(prog="send.py")
    ask.add_argument("commit")
    ask.add_argument("--macos", action="store_true")
    ask.add_argument("--look", action="store_true")
    ask = ask.parse_args(argv)
    try:
        conf, at = settings(root)
        if not ask.look and not (str(conf.get("yes-given") or "").strip() and conf.get("repository") and conf.get("never")):
            raise Refused(f"the owner has not said yes: {at} needs \"yes-given\", their words and when, \"repository\", and \"never\", the names of their private projects")
        commit = parts.git("rev-parse", "--verify", f"{ask.commit}^{{commit}}", cwd=root)
        sent = made(root, commit)
        if found := private(root, sent, conf.get("never", ())):
            raise Refused("this must not go out:\n  " + "\n  ".join(found[:40]) + (f"\n  and {len(found) - 40} more" if len(found) > 40 else ""))
        tree, names = parts.git("rev-parse", f"{sent}^{{tree}}", cwd=root), parts.files(sent, root)
        print(f"commit {commit}\nsent as {sent}, tree {tree}, {len(names)} test files, nothing private found", flush=True)
        if ask.look:
            print("read these yourself, they are in lines that are not public yet:", *to_read(root, sent), sep="\n  ")
        tried(root, sent)
        if ask.look:
            print("the runner's own tests are green in it; nothing was sent")
            return 0
        branch = f"core-tests/{'macos-' if ask.macos else ''}{commit[:12]}-{time.strftime('%H%M%S')}"
        url = f"git@github.com:{conf['repository']}.git"  # by ssh: a token may push no workflow without a right of its own
        out("git", "push", "-q", url, f"{sent}:refs/heads/{branch}", cwd=root)
        try:
            run = finished(conf["repository"], sent)
            with tempfile.TemporaryDirectory() as box:
                with contextlib.suppress(subprocess.CalledProcessError):  # none there: every part is missing below
                    out("gh", "run", "download", str(run["databaseId"]), "-R", conf["repository"], "-D", box)
                done = Path(box) / "all"
                done.mkdir()
                for file in [*Path(box).glob("*/*.json")]:
                    file.replace(done / file.name)
                said = io.StringIO()
                with contextlib.redirect_stdout(said):
                    red = parts.end(done, tree, names, ["windows", *(["macos"] if ask.macos else [])])
        finally:
            try:
                out("git", "push", "-q", url, f":refs/heads/{branch}", cwd=root)
                stays = False
            except subprocess.CalledProcessError:
                stays = True
                print(f"STILL PUBLIC: refs/heads/{branch} could not be taken away; do it: git push {url} :refs/heads/{branch}", file=sys.stderr, flush=True)
        red = red or run["conclusion"] != "success"
        text = f"{said.getvalue()}{run['url']} ended {run['conclusion']}\ncore of {commit}: {'RED' if red else 'green'}\n"
        log = at.parent / "core-tests" / f"{commit[:12]}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(text, encoding="utf-8", newline="\n")
        print(text + f"log: {log}")
        gone = taken_away(conf["repository"], run, log.with_name(f"{commit[:12]}-{run['databaseId']}.github.log"))
        return 1 if red or stays or not gone else 0
    except Refused as why:
        print(f"REFUSED: {why}", file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as bad:
        said = bad.stderr if isinstance(bad.stderr, str) else (bad.stderr or b"").decode("utf-8", "replace")
        print(f"REFUSED: `{' '.join(map(str, bad.cmd[:3]))}` failed: {said.strip()[-600:]}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
