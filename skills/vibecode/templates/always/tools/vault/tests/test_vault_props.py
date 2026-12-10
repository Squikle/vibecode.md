"""A batch note's cheap properties (`tools/vault/vault_props.py`), from the docs and git alone: its cause (`from`, the
MERGES entry's **From:**), the code areas, docs and files its land on main touched, the land's base, and the batches
its commits or MERGES text name (`related`). Every link names a note of the vault (no `dangling`).

python3 -I -X utf8 -m unittest discover -s tools/vault/tests      (stdlib only; needs git on PATH)"""
import io, json, os, shutil, subprocess, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vaultify  # noqa: E402
import vault_props as vq  # noqa: E402
from vault_props import area_map, areas_of, cause_refs  # noqa: E402

ARCH = ("# Architecture\n\n## Layout\n\n| Path | What lives there |\n|---|---|\n| `src/ui/` | the screens |\n"
        "| `tools/` | the scripts |\n| `src/ui/board.ts` | the board |\n")
FILES = {
    "AGENTS.md": "# Agents\n\nRead the docs.\n",
    "docs/ARCHITECTURE.md": ARCH,
    "docs/architecture/api.md": "# Api\n\n| Part | Where | Runs |\n|---|---|---|\n| Routes | `api/routes.py` | it |\n",
    "docs/BACKLOG.md": ("# Backlog\n\n| # | Batch | Status | What |\n|---|---|---|---|\n| 1 | `alpha` The first | ready | a "
                        "thing |\n| 2 | `beta` The second | ready | another |\n"),
    "docs/HANDOVER.md": "# Handover\n\nThe loop.\n",
    "docs/QUESTIONS.md": ("# Questions\n\n## Open questions\n\n| Question | Choice taken | Where to change it | Asked by |\n"
                          "|---|---|---|---|\n\n## Known red and flaky tests\n\n| Test | Machine | State | Since | Owner batch |\n"
                          "|---|---|---|---|---|\n"),
    "docs/MERGES.md": ("# Merges\n\n### 2026-01-02 10:00 · alpha · 185a7f18\n\n- **What:** a thing\n- **From:** `beta`, "
                       "`docs/QUESTIONS.md`, Owner 2026-11-21: \"make it so\"\n"),
}


def put(root, files):
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(text.encode("utf-8"))
    return root


def call(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = vaultify.main(list(args))
    return code, json.loads(out.getvalue().strip().splitlines()[-1]), err.getvalue()


def front(vault, rel):
    """A note's properties (its `key: <json>` lines) and its body."""
    text = (vault / rel).read_text(encoding="utf-8")
    head, _, body = text[4:].partition("\n---\n")
    props = {}
    for line in head.splitlines():
        k, _, v = line.partition(": ")
        props[k] = v if k == "rev" else json.loads(v)
    return props, body


class Unit(unittest.TestCase):
    def test_a_cause_names_its_refs_in_order_and_unknown_stays_unknown(self):
        self.assertEqual(cause_refs('`alpha`, `docs/QUESTIONS.md#4`, Owner 2026-11-21: "make it so"; `alpha`'),
                         ["`alpha`", "`docs/QUESTIONS.md#4`", "Owner 2026-11-21"])
        self.assertEqual(cause_refs("Sam, 2026-11-24 19:4x: .. a word"), ["Sam 2026-11-24"])   # any name, a clock
        self.assertEqual(cause_refs("unknown (searched: commits, `docs/QUESTIONS.md`)"), ["unknown"])
        self.assertEqual(cause_refs(None), [])

    def test_a_changed_file_is_in_the_area_whose_code_map_row_matches_it_longest(self):
        amap = area_map({"docs/ARCHITECTURE.md": ARCH, "docs/architecture/api.md": FILES["docs/architecture/api.md"],
                         "docs/HANDOVER.md": "| Path | x |\n|---|---|\n| `nope/` | no |\n"})
        files = ["src/ui/board.ts", "src/ui/menu.ts", "tools/a.py", "api/routes.py", "README.md"]
        self.assertEqual(areas_of(files, amap), ["[[docs/architecture/api]]", "src/ui/", "src/ui/board.ts", "tools/"])


@unittest.skipIf(shutil.which("git") is None, "git is not installed")
class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}

    def git(self, repo, *args):
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "-c",
                               "commit.gpgsign=false", *args], check=True, capture_output=True, text=True,
                              env=self.env, timeout=60).stdout.strip()

    def test_a_merge_entry_names_its_cause_as_links_and_the_docs_alone_give_no_land(self):
        """Its report part too (integrate.py's `docs/reports/built.md`): a heading starting with the id, its link to
        the doc alone when the heading holds a character a link cannot; `alphabet` is not `alpha`, the archive is out."""
        vault = self.tmp / "v"
        reports = {"docs/reports/built.md": "# Reports\n\n## alphabet soup\n\n## alpha the first\n\nx\n\n## `beta`: done\n",
                   "docs/reports/archive/old.md": "# Old\n\n## gamma\n"}
        code, out, err = call("--src", str(put(self.tmp / "src", {**FILES, **reports})), "--vault", str(vault))
        self.assertEqual([front(vault, f"batches/{b}.md")[0].get("report") for b in ("alpha", "beta")],
                         [["[[docs/reports/built#alpha the first]]"], ["[[docs/reports/built]]"]])
        self.assertIsNone(vq.report_head("gamma", {"docs/reports/archive/old.md": reports["docs/reports/archive/old.md"]}))
        self.assertIn("**Report:** [[docs/reports/built#alpha the first]]", front(vault, "batches/alpha.md")[1])
        self.assertEqual((code, out["misses"], out["dangling"]), (0, 0, 0), err)
        p, body = front(vault, "batches/alpha.md")
        self.assertEqual(p["from"], ["[[batches/beta]]", "[[docs/QUESTIONS]]", "Owner 2026-11-21"])
        self.assertIn('**From:** [[batches/beta]], [[docs/QUESTIONS]], Owner 2026-11-21: "make it so"', body)
        self.assertEqual([k for k in ("files", "areas", "base", "related") if k in p], [])
        self.assertNotIn("from", front(vault, "batches/beta.md")[0])

    def test_a_merged_batch_carries_what_its_land_on_main_touched(self):
        """`main`; a lane `fixer` touching a screen, a tool, a doc and a test, its body naming `beta` and `alpha`; its
        merge, as integrate.py makes it; then the merge log's commit."""
        repo = put(self.tmp / "repo", {**FILES, "src/ui/menu.ts": "x\n", "tools/x.py": "x\n", "tests/t.py": "x\n"})
        self.git(repo, "init", "-q", "-b", "main")
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "-m", "one")
        base = self.git(repo, "rev-parse", "--short=8", "HEAD")
        self.git(repo, "checkout", "-q", "-b", "fixer")
        for rel in ("src/ui/menu.ts", "tools/x.py", "tests/t.py", "docs/HANDOVER.md"):
            (repo / rel).write_text((repo / rel).read_text(encoding="utf-8") + "more\n", encoding="utf-8")
        self.git(repo, "commit", "-q", "-am", "fixer: the fix\n\nIt also needs `beta` and `alpha`, and `nobody`.")
        self.git(repo, "checkout", "-q", "main")
        self.git(repo, "merge", "-q", "--no-ff", "-m", "Merge fixer: fixer.", "fixer")
        sha = self.git(repo, "rev-parse", "--short=8", "HEAD")
        m = repo / "docs/MERGES.md"
        m.write_text(m.read_text(encoding="utf-8").replace("# Merges\n", f"# Merges\n\n### 2026-01-03 10:00 · fixer · "
                                                           f"{sha}\n\n- **What:** a fix\n- **From:** `alpha`\n"),
                     encoding="utf-8")
        self.git(repo, "commit", "-q", "-am", "Merge log: fixer")
        vault = self.tmp / "v"
        code, out, err = call("--repo", str(repo), "--vault", str(vault), "--mesh", "off")
        self.assertEqual((code, out["misses"], out["dangling"]), (0, 0, 0), err)
        p, body = front(vault, "batches/fixer.md")
        self.assertEqual(p["from"], ["[[batches/alpha]]"])
        self.assertEqual(p["files"], ["docs/HANDOVER.md", "src/ui/menu.ts", "tests/t.py", "tools/x.py"])
        self.assertEqual((p["files_n"], p["base"]), (4, base))
        self.assertEqual(p["docs"], ["[[docs/HANDOVER]]"])                 # the merge's own diff: not the log's commit
        self.assertEqual(p["areas"], ["src/ui/", "tools/"])                  # the test has no area
        self.assertEqual(p["related"], ["[[batches/beta]]"])                 # `alpha` is its cause, `nobody` no batch
        self.assertIn("**Areas:** src/ui/, tools/", body)


if __name__ == "__main__":
    unittest.main()
