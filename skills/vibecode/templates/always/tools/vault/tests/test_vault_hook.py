"""The vault's git hooks (`tools/vault/hook.py`): built on `main`'s merges and commits (a worktree's, a `pull --ff-only`),
never on another branch; a hook that is not ours is chained and put back, or the install refuses; `core.hooksPath` is
honoured; a miss, a dangling link or an error is one line in git's output and never fails git; the app's redeploy
(`tools/ci/autodeploy.py kick`) follows main only. Scratch repos only.

python3 -I -X utf8 -m unittest discover -s tools/vault/tests      (stdlib only; needs git on PATH)"""
import hashlib, io, json, os, shutil, stat, subprocess, sys, tempfile, types, unittest
from argparse import Namespace
from contextlib import redirect_stderr
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
HOOK = TOOLS / "hook.py"
sys.path.insert(0, str(TOOLS))
import hook  # noqa: E402
import vault_git  # noqa: E402

FILES = {
    "AGENTS.md": "# Agents\n\nRead the docs.\n",
    "docs/BACKLOG.md": "# Backlog\n\n| # | Batch | Status | What |\n|---|---|---|---|\n| 1 | `alpha` The first | ready | a thing |\n"
                       "| 2 | `beta` The second | ready | another |\n",
    "docs/MERGES.md": "# Merges\n\n### 2026-01-02 10:00 · alpha · 185a7f18\n\n- **What:** a thing\n",
    "docs/HANDOVER.md": "# Handover\n\nA lane never pushes.\n\nThe gate runs first.\n",
    "docs/specs/alpha.md": "# alpha\n\nThe first spec.\n",
    "docs/specs/beta.md": "# beta\n\nThe second spec.\n",
}
KICK_STUB = """from pathlib import Path
def kick():
    with (Path(__file__).resolve().parents[2] / "kicked.txt").open("a") as f:
        f.write("kick\\n")
    return "kicked"
"""


def rmtree(p):
    """The vault's git objects are read-only: some file systems refuse to delete them until the bit is cleared."""
    def fix(func, path, _):
        os.chmod(path, stat.S_IWRITE)
        func(path)
    shutil.rmtree(p, **({"onexc": fix} if sys.version_info >= (3, 12) else {"onerror": fix}))


@unittest.skipIf(shutil.which("git") is None, "git is not installed")
class Hook(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(rmtree, self.tmp)
        empty = self.tmp / "gitconfig"                       # no user or system config of this machine: a global
        empty.touch()                                        # core.hooksPath would hide the scratch hooks
        keep = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        self.env = {**keep, "GIT_CONFIG_GLOBAL": str(empty), "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
                    "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}

    def git(self, repo, *args):
        r = subprocess.run(["git", "-C", str(repo), "-c", "commit.gpgsign=false", *args], capture_output=True, text=True,
                           encoding="utf-8", env=self.env)
        self.assertEqual(r.returncode, 0, f"git {' '.join(args)}: {r.stderr}")
        return r

    def hook(self, repo, *args):
        return subprocess.run([sys.executable, "-I", str(HOOK), *args, "--repo", str(repo)], capture_output=True,
                              text=True, encoding="utf-8", env=self.env)

    def repo(self, name="repo"):
        """A repo whose `main` holds the docs fixture, this checkout's tools/vault (the hook runs the tree's own copy) and
        the core's spec reader beside it (`tools/work/cause.py`, which vault_parse.py imports)."""
        repo = self.tmp / name
        for rel, text in FILES.items():
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_bytes(text.encode("utf-8"))
        (repo / "tools/vault").mkdir(parents=True)
        (repo / "tools/work").mkdir(parents=True)
        for p in TOOLS.glob("*.py"):
            shutil.copyfile(p, repo / "tools/vault" / p.name)
        shutil.copyfile(TOOLS.parent / "work" / "cause.py", repo / "tools/work/cause.py")
        self.git(repo, "init", "-q", "-b", "main")
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "-m", "one")
        return repo

    def change(self, tree, rel, text, msg):
        (Path(tree) / rel).write_bytes(text.encode("utf-8"))
        return self.git(tree, "commit", "-q", "-am", msg)

    def short(self, tree):
        return self.git(tree, "rev-parse", "--short=8", "HEAD").stdout.strip()

    @staticmethod
    def built(vault):
        p = vault / ".vaultify/build.json"
        return json.loads(p.read_text(encoding="utf-8"))["rev"] if p.is_file() else None

    @staticmethod
    def said(r):
        return [l for l in (r.stdout + r.stderr).splitlines() if l.startswith("vault")]

    def lane_and_main(self, repo):
        """The real layout: the main tree on a lane branch, `main` in a worktree; installed once, from the main tree."""
        self.git(repo, "checkout", "-q", "-b", "lane")
        wt = self.tmp / "wt-main"
        self.git(repo, "worktree", "add", "-q", str(wt), "main")
        r = self.hook(repo, "install")
        self.assertEqual(r.returncode, 0, r.stderr)
        return wt, r

    def test_main_merges_and_commits_build_other_branches_do_not(self):
        repo = self.repo()
        wt, r = self.lane_and_main(repo)
        vault = repo / ".work" / "vault"                                 # the default: the main tree's .work/vault
        self.assertIn(str(vault.resolve()).replace("\\", "/"), r.stdout.replace("\\", "/"))
        self.change(repo, "docs/specs/alpha.md", "# alpha\n\nOn the lane.\n", "lane work")   # post-commit on a lane
        self.git(repo, "checkout", "-q", "-b", "other")
        self.git(repo, "merge", "-q", "--no-ff", "--no-edit", "lane")                        # post-merge, not on main
        self.assertFalse(vault.exists())
        m = self.git(wt, "merge", "--no-ff", "--no-edit", "lane")                             # the integrator's merge
        self.assertEqual((self.built(vault), self.said(m)), (self.short(wt), []))             # no misses: silent
        self.assertIn("On the lane.", (vault / "batches/alpha.md").read_text(encoding="utf-8"))
        c = self.git(wt, "commit", "-q", "--allow-empty", "-m", "Merge log: lane")            # a commit on main
        self.assertEqual((self.built(vault), self.said(c)), (self.short(wt), []))
        log = (repo / ".work" / "vault-hook.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(log), 2)
        self.assertTrue("post-merge" in log[0] and "post-commit" in log[1] and " ok " in log[0])

    def test_a_merge_or_commit_on_main_starts_the_deploy_a_lane_does_not(self):
        """On main the hook's run calls the tree's own `tools/ci/autodeploy.py` kick, once a move; a lane's commit or
        merge, in any worktree, calls nothing."""
        repo = self.repo()
        (repo / "tools/ci").mkdir()
        (repo / "tools/ci/autodeploy.py").write_text(KICK_STUB, encoding="utf-8")
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "-m", "stub")
        wt, _ = self.lane_and_main(repo)
        kicks = lambda t: (t / "kicked.txt").read_text(encoding="utf-8").count("kick") if (t / "kicked.txt").exists() else 0
        self.change(repo, "docs/specs/alpha.md", "# alpha\n\nOn the lane.\n", "lane work")
        self.assertEqual((kicks(repo), kicks(wt)), (0, 0))
        m = self.git(wt, "merge", "--no-ff", "--no-edit", "lane")
        self.assertEqual((kicks(wt), self.said(m)), (1, []))
        self.git(wt, "commit", "-q", "--allow-empty", "-m", "Merge log: lane")
        self.assertEqual((kicks(wt), kicks(repo)), (2, 0))

    def test_a_pull_ff_only_on_main_builds_the_pulled_commit(self):
        up = self.repo("up")
        down = self.tmp / "down"
        self.git(self.tmp, "clone", "-q", str(up), str(down))
        vault = self.tmp / "v"
        self.assertEqual(self.hook(down, "install", "--vault", str(vault)).returncode, 0)
        self.change(up, "docs/specs/beta.md", "# beta\n\nPushed upstream.\n", "upstream")
        r = self.git(down, "pull", "--ff-only")
        self.assertEqual((self.built(vault), self.short(down), self.said(r)), (self.short(up), self.short(up), []))
        self.assertIn("Pushed upstream.", (vault / "batches/beta.md").read_text(encoding="utf-8"))

    def test_a_foreign_hook_is_chained_and_put_back_or_the_install_refuses(self):
        repo = self.repo()
        hooks = self.tmp / "shared-hooks"                                 # an absolute core.hooksPath is honoured
        hooks.mkdir()
        self.git(repo, "config", "core.hooksPath", str(hooks))
        theirs = "#!/bin/sh\necho \"theirs $1\" >> \"$(git rev-parse --show-toplevel)/theirs.txt\"\nexit 3\n"
        (hooks / "post-merge").write_bytes(theirs.encode())
        (hooks / "post-merge").chmod(0o755)                              # git runs a hook only when it is executable
        (hooks / "post-commit").write_bytes(b"#!/bin/sh\nexit 0\n")
        (hooks / "post-commit.vault-chained").write_bytes(b"#!/bin/sh\nexit 0\n")   # the chain slot is taken: refuse
        before = {p.name: p.read_bytes() for p in hooks.iterdir()}
        r = self.hook(repo, "install", "--vault", str(self.tmp / "v"))
        self.assertTrue(r.returncode == 1 and "refused" in r.stdout and "post-commit" in r.stdout, r.stdout)
        self.assertEqual({p.name: p.read_bytes() for p in hooks.iterdir()}, before)   # a refusal changes nothing
        (hooks / "post-commit.vault-chained").unlink()
        self.assertEqual(self.hook(repo, "install", "--vault", str(self.tmp / "v")).returncode, 0)
        self.assertEqual((hooks / "post-merge.vault-chained").read_bytes(), theirs.encode())
        self.assertIn(b"vaultify-git-hook", (hooks / "post-merge").read_bytes())
        self.assertEqual(self.hook(repo, "install", "--vault", str(self.tmp / "v")).returncode, 0)   # ours: rewritten
        self.assertEqual((hooks / "post-merge.vault-chained").read_bytes(), theirs.encode())
        self.git(repo, "checkout", "-q", "-b", "side")
        self.change(repo, "docs/specs/alpha.md", "# alpha\n\nchained\n", "side")
        self.git(repo, "checkout", "-q", "main")
        self.git(repo, "merge", "-q", "--ff-only", "side")
        self.assertEqual((repo / "theirs.txt").read_text(encoding="utf-8").split(), ["theirs", "0"])   # git's argument
        self.assertEqual(self.built(self.tmp / "v"), self.short(repo))
        r = self.hook(repo, "remove")
        self.assertTrue(r.returncode == 0 and (hooks / "post-merge").read_bytes() == theirs.encode())
        self.assertEqual((hooks / "post-commit").read_bytes(), b"#!/bin/sh\nexit 0\n")
        self.assertEqual(list(hooks.glob("*.vault-chained")), [])
        self.assertIn("not installed", self.hook(repo, "remove").stdout)

    def test_a_miss_or_an_error_is_one_line_and_git_still_succeeds(self):
        repo, vault = self.repo(), self.tmp / "v"
        self.assertEqual(self.hook(repo, "install", "--vault", str(vault)).returncode, 0)
        merges = FILES["docs/MERGES.md"].replace("· alpha · 185a7f18", "alpha 185a7f18")
        lines = self.said(self.change(repo, "docs/MERGES.md", merges, "a header of another shape"))
        self.assertTrue(len(lines) == 1 and "miss" in lines[0] and "vault-hook.log" in lines[0], lines)
        self.assertIn("docs/MERGES.md:3", (self.tmp / "vault-hook.log").read_text(encoding="utf-8"))   # the miss itself
        rmtree(vault)
        vault.write_text("a file where the vault should be\n", encoding="utf-8")
        lines = self.said(self.git(repo, "commit", "-q", "--allow-empty", "-m", "an error"))
        self.assertTrue(len(lines) == 1 and "error" in lines[0], lines)
        self.assertIn("Traceback", (self.tmp / "vault-hook.log").read_text(encoding="utf-8"))

    def test_a_conflict_is_logged_and_one_line_and_git_still_succeeds(self):
        repo, vault = self.repo(), self.tmp / "v"
        self.assertEqual(self.hook(repo, "install", "--vault", str(vault)).returncode, 0)
        self.git(repo, "commit", "-q", "--allow-empty", "-m", "a first build")
        note = vault / "docs/HANDOVER.md"
        note.write_bytes(note.read_bytes().replace(b"never ", b"mine: never "))
        self.change(repo, "docs/HANDOVER.md", FILES["docs/HANDOVER.md"].replace("never ", "the docs: never "), "same line")
        lines = self.said(self.git(repo, "commit", "-q", "--allow-empty", "-m", "rebuild"))
        log = (self.tmp / "vault-hook.log").read_text(encoding="utf-8").splitlines()
        self.assertTrue(len(lines) == 1 and "1 conflict" in lines[0] and "vault-alert.json" in lines[0], lines)
        self.assertTrue([l for l in log if " conflict " in l and "conflicts=1" in l], log)
        self.assertTrue(b"mine: never" in note.read_bytes() and (self.tmp / "vault-alert.json").is_file())

    def test_print_shows_the_plan_and_changes_nothing(self):
        repo = self.repo()
        hooks = repo / ".git" / "hooks"
        before = sorted(p.name for p in hooks.iterdir())
        r = self.hook(repo, "print", "--vault", str(self.tmp / "v"))
        self.assertTrue(r.returncode == 0 and sorted(p.name for p in hooks.iterdir()) == before)
        for word in ("hooks:", "vault:", "python:", "log:", "post-merge: missing, would install", "post-commit: missing"):
            self.assertIn(word, r.stdout)
        self.assertFalse((self.tmp / "v").exists())


class Run(unittest.TestCase):
    """`run` in process, with a stand-in vaultify: what it logs and says, and what follows main."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.follows = []
        old = hook.follow
        hook.follow = lambda module, word: self.follows.append((module, word))
        self.addCleanup(setattr, hook, "follow", old)
        self.addCleanup(sys.modules.pop, "vaultify", None)

    def run_with(self, res):
        fake = types.ModuleType("vaultify")
        fake.main = lambda argv: print(json.dumps(res))
        sys.modules["vaultify"] = fake
        err = io.StringIO()
        with redirect_stderr(err):
            code = hook.run(Namespace(vault=str(self.tmp / "vault"), name="post-merge"))
        return code, err.getvalue(), (self.tmp / "vault-hook.log").read_text(encoding="utf-8")

    def test_a_dangling_link_is_one_line_and_counted_in_the_log(self):
        code, err, log = self.run_with({"rev": "abcd1234", "written": 3, "misses": 0, "dangling": 2, "conflicts": 0})
        self.assertEqual(code, 0)
        self.assertIn("vault: 0 miss, 2 dangling", err)
        self.assertIn(" miss ", log)
        self.assertIn("dangling=2", log)
        self.assertEqual(self.follows, [("autodeploy", "deploy"), ("push_lts", "lts")])

    def test_a_clean_build_says_nothing_and_still_follows(self):
        code, err, log = self.run_with({"rev": "abcd1234", "written": 3, "misses": 0, "conflicts": 0})
        self.assertEqual((code, err, self.follows), (0, "", [("autodeploy", "deploy"), ("push_lts", "lts")]))
        self.assertIn(" ok ", log)


@unittest.skipIf(shutil.which("git") is None, "git is not installed")
class GitEnv(unittest.TestCase):
    """The vault's own commit never lands in the hook's repository. A merge in a linked worktree runs post-merge with
    `GIT_DIR=<repo>/.git/worktrees/<tree>` (and `GIT_CONFIG_PARAMETERS`, `GIT_PREFIX`, `GIT_REFLOG_ACTION`); `git -C
    <vault>` does not override it, so `vault_git` drops every `GIT_*`. The main tree's case adds `GIT_INDEX_FILE`."""

    def plain(self, repo, *args):
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args], env=env,
                              check=True, capture_output=True, text=True, timeout=60).stdout.strip()

    def state(self, main):
        """What a stray `init`/`add`/`commit` changes: every ref, each tree's HEAD and index, and the shared config (a
        re-init under `GIT_DIR` writes `core.bare = true`)."""
        files = [main / ".git" / "config", main / ".git" / "index", main / ".git" / "worktrees" / "wt" / "index"]
        return (self.plain(main, "for-each-ref"), self.plain(main, "rev-parse", "HEAD"),
                self.plain(main.parent / "wt", "rev-parse", "HEAD"), *(hashlib.sha256(f.read_bytes()).hexdigest()
                                                                        for f in files))

    def test_the_vault_commits_into_its_own_repo_under_a_hooks_git_env(self):
        for where in ("worktree", "main-tree"):
            with self.subTest(where):
                tmp = Path(tempfile.mkdtemp())
                self.addCleanup(rmtree, tmp)
                main = tmp / "main"
                main.mkdir()
                self.plain(main, "init", "-q", "-b", "main")
                (main / "real.txt").write_text("real\n", encoding="utf-8")
                self.plain(main, "add", "-A")
                self.plain(main, "commit", "-q", "-m", "real")
                self.plain(main, "branch", "side")
                self.plain(main, "worktree", "add", "-q", str(tmp / "wt"), "side")
                before = self.state(main)
                git_dir = main / ".git" / "worktrees" / "wt" if where == "worktree" else main / ".git"
                leaked = {"GIT_DIR": str(git_dir), "GIT_PREFIX": "", "GIT_REFLOG_ACTION": "merge lane",
                          "GIT_CONFIG_PARAMETERS": "'user.name'='integrator'"}
                if where == "main-tree":
                    leaked["GIT_INDEX_FILE"] = str(git_dir / "index")
                old = {k: os.environ.get(k) for k in leaked}
                os.environ.update(leaked)
                try:
                    vault = tmp / "vault"
                    vault.mkdir()
                    (vault / "note.md").write_text("a note\n", encoding="utf-8")
                    said = vault_git.snap(vault, "build x")
                finally:
                    for k, v in old.items():
                        os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                self.assertFalse(said.startswith(("error", "clean")), said)
                self.assertEqual(self.state(main), before)
                self.assertEqual(Path(self.plain(vault, "rev-parse", "--absolute-git-dir")).resolve(),
                                 (vault / ".git").resolve())
                self.assertGreaterEqual(int(self.plain(vault, "rev-list", "--count", "HEAD")), 1)


class Plan(unittest.TestCase):
    def test_another_tool_plans_its_own_hooks_by_its_own_mark(self):
        hooks = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, hooks, True)
        (hooks / "pre-commit").write_text("#!/bin/sh\n# other-mark\n", encoding="utf-8")
        (hooks / "post-merge").write_text(f"#!/bin/sh\n# {hook.MARK}\n", encoding="utf-8")
        self.assertEqual(hook.plan(hooks, ("pre-commit",), "other-mark"), {"pre-commit": ("ours", "rewrite")})
        self.assertEqual(hook.plan(hooks, ("post-merge",), "other-mark")["post-merge"][1], "chain it to post-merge.vault-chained")
        self.assertEqual(hook.plan(hooks)["post-merge"], ("ours", "rewrite"))

    def test_the_hook_runs_isolated_and_stays_small(self):
        r = subprocess.run([sys.executable, "-I", str(HOOK), "--help"], capture_output=True, text=True, encoding="utf-8")
        self.assertTrue(r.returncode == 0 and all(w in r.stdout for w in ("install", "remove", "print")))
        self.assertLess(len(HOOK.read_text(encoding="utf-8").splitlines()), 400)
        sh = HOOK.read_text(encoding="utf-8").split('SH = """', 1)[1].split('"""', 1)[0]
        lane = sh.split("*) exit", 1)[0].splitlines()               # what a commit on a lane runs: builtins only
        self.assertEqual([l for l in lane if "$(" in l or "dirname" in l], [l for l in lane if l.lstrip().startswith('""|')])


if __name__ == "__main__":
    unittest.main()
