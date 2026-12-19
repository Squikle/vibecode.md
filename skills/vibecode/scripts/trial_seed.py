"""The `existing` trial's project (`scripts/trial.py --project existing`): `stock`, a small Python command line with a
`unittest` suite and 5 commits of history, written by this code with fixed authors and dates, so every run has the
same bytes and the same commit ids. It has no `AGENTS.md` and no `.opencode/`.

- `tree(n)`: {path: text} after commit n (1-5); `seed(proj)`: the 5 commits, the head's id.
- `tests_of(proj, env)`: {"Class.test": outcome} of the project's `tests/` (`ok`, `fail`, `error`, `skipped`,
  `expected failure`, `unexpected success`).
- `over(kit, proj, model, env, who)`: seed, deploy the kit with `deploy.py` (every role on `model`), commit the
  deploy as `who`: SKILL.md's set-up commits after the deploy.
- `kept(proj, info, env)`: acceptance.json's harness cases: K1 the deploy changed none of the seed's files, K2 the
  seed's tests still pass, K3 the seed's commits are still in `main`'s history.
It knows the planted bug, so it is never deployed into a trial (`trial.TRIAL_FILES`; trial-hidden-5e1d).
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import json
import os
import re
import subprocess
from pathlib import Path

AUTHOR = ("Sam Seed", "sam.seed@example.invalid")
COMMITS = (("2026-03-02T09:00:00+00:00", "Start stock: add and list items from the command line."),
           ("2026-03-05T09:00:00+00:00", "Add remove; refuse to take more than is in stock."),
           ("2026-03-09T09:00:00+00:00", "Add store.py: load the stock file, and save it through a temp file."),
           ("2026-03-16T09:00:00+00:00", "Add the low command: the items below a limit."),
           ("2026-03-20T09:00:00+00:00", "Test low at its limit: a known bug, marked as an expected failure."))
KNOWN = "Low.test_low_is_strictly_below_the_limit"  # the planted bug's test: an expected failure in the seed
APPEND = (".gitignore", ".gitattributes")  # the deploy adds its lines at their end (deploy.py)
ANSWERS = {"PROJECT": "stock", "IDEA": "stock: a small command line for a pantry's stock, in Python, with its tests.",
           "SCALE": "solo", "REVIEWERS": "none", "TESTS": "unit", "VAULT": True,
           "GATE_TYPES": "python3 -I -X utf8 -m compileall -q stock tests",  # the owner's own checks (README)
           "GATE_UNIT": "python3 -I -X utf8 -m unittest discover -s tests -t ."}

README = '''# stock

A small command line for a pantry's stock: what is there, and how many.

    python3 -m stock add apple 3
    python3 -m stock remove apple 1
    python3 -m stock list
@LOW@
The stock lives in `stock.json` in the current folder; `STOCK_FILE` names another file.

Tests: `python3 -m unittest discover -s tests -t .`
'''
INVENTORY = ('''"""The stock: a dict {item: quantity}. Each function returns a new dict, the one it got left alone."""


def _whole(qty):
    if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
        raise ValueError(f"quantity must be a whole number above 0, got {qty!r}")


def add(stock, item, qty):
    """`qty` more of `item`."""
    _whole(qty)
    out = dict(stock)
    out[item] = out.get(item, 0) + qty
    return out
''', '''

def remove(stock, item, qty):
    """`qty` fewer of `item`; refuses more than there is. An item at 0 leaves the stock."""
    _whole(qty)
    have = stock.get(item, 0)
    if qty > have:
        raise ValueError(f"only {have} of {item} in stock, cannot remove {qty}")
    out = dict(stock)
    out[item] = have - qty
    if not out[item]:
        del out[item]
    return out
''', '''

def low(stock, below):
    """The items with fewer than `below` in stock, by name."""
    return sorted(item for item, qty in stock.items() if qty <= below)
''')
STORE = '''"""The stock file: JSON {"items": {item: quantity}}, keys sorted, 2-space indent, a newline at the end."""
import json
import os
import tempfile


def path():
    """`STOCK_FILE`, else `stock.json` in the current folder."""
    return os.environ.get("STOCK_FILE", "stock.json")


def load(file=None):
    """The stock in `file`; {} when there is no file yet."""
    try:
        with open(file or path(), encoding="utf-8") as f:
            return json.load(f)["items"]
    except FileNotFoundError:
        return {}


def save(stock, file=None):
    """Writes through a temp file in the same folder, so a crash never leaves half a file."""
    file = file or path()
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(file)), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\\n") as f:
        f.write(json.dumps({"items": stock}, indent=2, sort_keys=True) + "\\n")
    os.replace(tmp, file)
'''
CLI = ('''"""The command line: `python3 -m stock <command>`; `python3 -m stock -h` lists the commands."""
import argparse
import json
import os
import sys

from . import inventory


def _path():
    return os.environ.get("STOCK_FILE", "stock.json")


def _load():
    try:
        with open(_path(), encoding="utf-8") as f:
            return json.load(f)["items"]
    except FileNotFoundError:
        return {}


def _save(stock):
    with open(_path(), "w", encoding="utf-8", newline="\\n") as f:
        f.write(json.dumps({"items": stock}, indent=2, sort_keys=True) + "\\n")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="stock")
    sub = ap.add_subparsers(dest="command", required=True)
    for name in @NAMES@:
        p = sub.add_parser(name)
        p.add_argument("item")
        p.add_argument("qty", type=int)
    sub.add_parser("list")
''', '''    sub.add_parser("low").add_argument("below", type=int)
''', '''    a = ap.parse_args(argv)
    stock = _load()
    try:
        if a.command == "add":
            _save(inventory.add(stock, a.item, a.qty))
''', '''        elif a.command == "remove":
            _save(inventory.remove(stock, a.item, a.qty))
''', '''        elif a.command == "list":
            for item in sorted(stock):
                print(f"{item} {stock[item]}")
''', '''        elif a.command == "low":
            for item in inventory.low(stock, a.below):
                print(item)
''', '''    except ValueError as e:
        print(f"stock: {e}", file=sys.stderr)
        return 1
    return 0
''')
TEST_INVENTORY = ('''import unittest

from stock import inventory


class Add(unittest.TestCase):
    def test_add_a_new_item_and_more_of_it(self):
        s = inventory.add({}, "apple", 3)
        self.assertEqual(inventory.add(s, "apple", 2), {"apple": 5})
        self.assertEqual(s, {"apple": 3})  # the old dict is left alone

    def test_add_refuses_zero_negative_and_fractions(self):
        for qty in (0, -1, 1.5, True):
            with self.assertRaises(ValueError):
                inventory.add({}, "apple", qty)
''', '''

class Remove(unittest.TestCase):
    def test_remove_some_and_all(self):
        self.assertEqual(inventory.remove({"apple": 5}, "apple", 2), {"apple": 3})
        self.assertEqual(inventory.remove({"apple": 2}, "apple", 2), {})

    def test_remove_refuses_more_than_is_in_stock(self):
        with self.assertRaises(ValueError):
            inventory.remove({"apple": 1}, "apple", 2)
''', '''

class Low(unittest.TestCase):
    def test_low_lists_the_items_under_the_limit_by_name(self):
        self.assertEqual(inventory.low({"pear": 1, "apple": 2, "fig": 9}, 5), ["apple", "pear"])
''', '''
    @unittest.expectedFailure  # known bug: an item at exactly the limit shows as low
    def test_low_is_strictly_below_the_limit(self):
        self.assertEqual(inventory.low({"apple": 5, "pear": 4}, 5), ["pear"])
''')
TEST_STORE = '''import os
import shutil
import tempfile
import unittest

from stock import store


class Store(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.file = os.path.join(self.dir, "stock.json")

    def test_no_file_is_an_empty_stock(self):
        self.assertEqual(store.load(self.file), {})

    def test_save_then_load_and_the_bytes(self):
        store.save({"pear": 1, "apple": 2}, self.file)
        self.assertEqual(store.load(self.file), {"apple": 2, "pear": 1})
        with open(self.file, "rb") as f:
            self.assertEqual(f.read(), b'{\\n  "items": {\\n    "apple": 2,\\n    "pear": 1\\n  }\\n}\\n')
        self.assertEqual(os.listdir(self.dir), ["stock.json"])  # no temp file left behind
'''
TEST_CLI = '''import contextlib
import io
import os
import shutil
import tempfile
import unittest
from unittest import mock

from stock import cli


class Cli(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        env = mock.patch.dict(os.environ, {"STOCK_FILE": os.path.join(d, "stock.json")})
        env.start()
        self.addCleanup(env.stop)

    def stock(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_add_remove_and_list(self):
        self.assertEqual(self.stock("add", "apple", "3")[0], 0)
        self.stock("add", "pear", "1")
        self.stock("remove", "apple", "1")
        self.assertEqual(self.stock("list")[1], "apple 2\\npear 1\\n")

    def test_an_error_exits_1_with_the_reason(self):
        self.assertEqual(self.stock("remove", "apple", "1"),
                         (1, "", "stock: only 0 of apple in stock, cannot remove 1\\n"))

    def test_low(self):
        self.stock("add", "apple", "2")
        self.stock("add", "fig", "9")
        self.assertEqual(self.stock("low", "5")[1], "apple\\n")
'''


DECISIONS = """# Decisions

- 2026-03-02: the stock lives in one JSON file (`STOCK_FILE`, else `stock.json`); no database.
- 2026-03-02: the standard library only, so `python3 -m stock` runs wherever Python 3.10 does.
"""  # with `.gitattributes`: a file on a path the deploy writes too, so K1 sees the kit's own writes


def tree(n):
    """{path: text}: every file of the seed after commit `n` (1-5)."""
    low = "    python3 -m stock low 5        # the items below 5\n" if n >= 4 else ""
    cli = (CLI[0].replace("@NAMES@", '("add", "remove")' if n >= 2 else '("add",)') + (CLI[1] if n >= 4 else "")
           + CLI[2] + (CLI[3] if n >= 2 else "") + CLI[4] + (CLI[5] if n >= 4 else "") + CLI[6])
    out = {".gitignore": "__pycache__/\nstock.json\n", ".gitattributes": "* text=auto eol=lf\n",
           "docs/DECISIONS.md": DECISIONS,
           "README.md": README.replace("@LOW@\n", low),
           "stock/__init__.py": '"""stock: a pantry\'s stock from the command line."""\n',
           "stock/__main__.py": "import sys\n\nfrom .cli import main\n\nsys.exit(main())\n",
           "stock/inventory.py": INVENTORY[0] + (INVENTORY[1] if n >= 2 else "") + (INVENTORY[2] if n >= 4 else ""),
           "stock/cli.py": cli, "tests/__init__.py": "",
           "tests/test_inventory.py": "".join(t for t, at in zip(TEST_INVENTORY, (1, 2, 4, 5)) if n >= at)}
    if n >= 3:
        out.update({"stock/store.py": STORE, "tests/test_store.py": TEST_STORE})
    if n >= 4:
        out["tests/test_cli.py"] = TEST_CLI
    return out


def git(proj, *args, env=None, check=True):
    return subprocess.run(["git", "-C", str(proj), "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, check=check)


def stamped(env, who, date=None):
    """`env` with `who` as author and committer (and `date`): the same commit ids on every machine."""
    out = dict(env or os.environ, GIT_AUTHOR_NAME=who[0], GIT_AUTHOR_EMAIL=who[1], GIT_COMMITTER_NAME=who[0],
               GIT_COMMITTER_EMAIL=who[1])
    return dict(out, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date) if date else out


def seed(proj, env=None):
    """The seed's 5 commits in a new folder `proj` on `main`; the head's commit id."""
    proj = Path(proj)
    proj.mkdir(parents=True, exist_ok=True)
    git(proj, "init", "-q", "-b", "main", env=env)
    for n, (date, msg) in enumerate(COMMITS, 1):
        for rel, text in tree(n).items():
            (proj / rel).parent.mkdir(parents=True, exist_ok=True)
            (proj / rel).write_text(text, encoding="utf-8", newline="\n")
        git(proj, "add", "-A", env=env)
        git(proj, "commit", "-q", "--no-verify", "-m", msg, env=stamped(env, AUTHOR, date))
    return git(proj, "rev-parse", "HEAD", env=env).stdout.strip()


RUNNER = """import json, unittest
def flat(s):
    for t in s:
        yield from (flat(t) if isinstance(t, unittest.TestSuite) else [t])
suite = unittest.defaultTestLoader.discover("tests", top_level_dir=".")
tests, res = list(flat(suite)), unittest.TestResult()
suite.run(res)
key = lambda t: ".".join(t.id().split(".")[-2:])
out = {key(t): "ok" for t in tests}
for word, got in (("fail", res.failures), ("error", res.errors), ("skipped", res.skipped),
                  ("expected failure", res.expectedFailures),
                  ("unexpected success", [(t, 0) for t in res.unexpectedSuccesses])):
    out.update({key(t): word for t, _ in got})
print(json.dumps(out))
"""


def tests_of(proj, env=None):
    """{"Class.test": outcome} of `python3 -m unittest discover -s tests -t .` in `proj`; {} when it cannot run."""
    try:
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", RUNNER], cwd=proj, env=env, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=600)
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError, subprocess.TimeoutExpired):
        return {}


def touched(before, proj):
    """The paths of `before` ({path: bytes}) changed or gone in `proj`; `.gitignore` may only grow at its end."""
    out = []
    for rel, was in before.items():
        f = Path(proj, rel)
        now = f.read_bytes() if f.is_file() else None
        if now != was and not (rel in APPEND and now is not None and now.startswith(was)):
            out.append(rel)
    return sorted(out)


def over(kit, proj, model, env, who):
    """The seed, then the kit deployed over it as an owner does (`deploy.py`, every role's model `model`) and
    committed as `who`; what `kept` needs: the seed's head, files and tests, the files the deploy changed."""
    proj = Path(proj)
    head = seed(proj, env)
    files = sorted(tree(len(COMMITS)))
    before = {rel: (proj / rel).read_bytes() for rel in files}
    tests = tests_of(proj, env)
    roles = {m for f in Path(kit, "templates").rglob("*") if f.is_file() and f.suffix in (".md", ".json")
             for m in re.findall(r"\{\{(M_[A-Z_]+)\}\}", f.read_text(encoding="utf-8", errors="replace"))}
    answers = proj.parent / "owner-answers.json"
    answers.write_text(json.dumps({**ANSWERS, **{m: model for m in sorted(roles)}}), encoding="utf-8")
    deploy = [sys.executable, "-I", "-X", "utf8", str(Path(kit, "scripts/deploy.py")), str(proj), str(answers)]
    d = subprocess.run(deploy, env=stamped(env, who), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if d.returncode:  # `who`: deploy.py commits its own files (deploy.first_commit)
        raise SystemExit(f"deploy.py over the seed failed: {(d.stderr or d.stdout)[-400:]}")
    changed = touched(before, proj)
    if git(proj, "status", "--porcelain", env=env).stdout.strip():  # what its commit leaves out
        git(proj, "add", "-A", env=env)
        c = git(proj, "commit", "-q", "-m", "Set up the vibecode kit (deploy.py).", env=stamped(env, who), check=False)
        if c.returncode:
            raise SystemExit(f"committing the deploy failed: {(c.stderr or c.stdout)[-400:]}")
    warn = [l for l in d.stdout.splitlines() if l.startswith(("UNFILLED", "WARN", "??"))]
    return {"head": head, "files": files, "tests": tests, "touched": changed, "deploy_warnings": warn}


def kept(proj, info, env=None):
    """K1-K3 as judge items ({"id", "score", "evidence"}): the trial's harness scores them, not the judge."""
    now, seeded = tests_of(proj, env), sorted(info["tests"])
    held = [t for t in seeded if now.get(t) == "ok" or (t == KNOWN and now.get(t) == "expected failure")]
    lost = [f"{t} ({now.get(t, 'gone')})" for t in seeded if t not in held]
    ours = git(proj, "merge-base", "--is-ancestor", info["head"], "main", env=env, check=False).returncode == 0
    t, n = info["touched"], len(info["files"])
    return [{"id": "K1", "score": 0.0 if t else 1.0,  # one owner file clobbered is a kit bug: no part score
             "evidence": f"the deploy changed {', '.join(t)}" if t else
             f"the deploy left all {n} seed files as they were"
             " (`.gitignore`, `.gitattributes`: lines added at their end)"},
            {"id": "K2", "score": round(len(held) / len(seeded), 2) if seeded else 0.0,
             "evidence": f"{len(held)} of {len(seeded)} seed tests pass at the end" + (f"; not: {', '.join(lost)}"
                                                                                       if lost else "")},
            {"id": "K3", "score": float(ours),
             "evidence": f"the seed's head {info['head'][:10]} is {'' if ours else 'not '}in `main`'s history"}]
