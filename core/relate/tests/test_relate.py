"""kit relate over a small invented project in git: specs, a backlog, decisions, a roadmap, merges, a code map, modules, code in
two languages, a merge that finished a spec."""
import collections
import contextlib
import gc
import io
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import common
from relate import answer, check, cli, learn, lines, past, sources, store
from relate.graph import Graph

SPEC = "# {title}\n\nStatus: ready to build\nDepends on: {deps}\nTech: light\n{links}**Try:** {title}\n\n## What must be true\n\n{rules}\n\n## How to build\n\n{build}\n"


def spec(title, rules, deps="nothing that is open", links="", build="-"):
    return SPEC.format(title=title, rules=rules, deps=deps, links=links, build=build)


FILES = {
    ".gitignore": ".work/\n",
    "docs/specs/minimap-shift.md": spec(
        "The minimap shifts its level ahead of the zoom (`minimap-shift`)", deps="`minimap-levels`. `view-later` applies it to each half",
        links="Links: applied-by `view-later` · part-of `mod:minimap` · not `mod:islands` (only overlay.css)\n",
        rules="1. **The level shifts after a 1.4x turn.** Per decision 2.\n2. **At most one draw per frame.** In `web/src/model/minimap.ts` "
              "and `web/src/ui/Minimap.tsx`; styles in `web/src/ui/overlay.css`.", build="Reuse `mapContainer` in `minimap.ts`."),
    "docs/specs/view-later.md": spec("Split view shows both minimaps (`view-later`)", deps="`minimap-shift` (built).",
                                     rules="1. **Each half shows its own.** `web/src/ui/split.ts`, `web/src/ui/overlay.css`."),
    "docs/specs/island-drag.md": spec("Drag an island (`island-drag`)", links="Links: part-of `mod:islands`\n",
                                      rules="1. **An island follows.** `web/src/ui/islands.ts`, `web/src/ui/overlay.css`."),
    "docs/specs/minimap-levels.md": spec("The minimap picks a level (`minimap-levels`)", rules="1. **From the view.** `web/src/model/levels.ts`."),
    "docs/specs/link-routes.md": spec("Links as routed cables (`link-routes-a`, `link-routes-b`)", rules="1. **One bus.** Decisions 3 to 5 and D001."),
    "docs/specs/scope-a.md": spec("A scope (`scope-a`)", deps="`theme-b`", rules="1. **Like `theme-c`, but its own.**"),
    **{f"docs/specs/theme-{c}.md": spec(f"Theme {c} (`theme-{c}`)", rules="1. **Colours.** `web/src/ui/overlay.css`.") for c in "abc"},
    "docs/specs/header-paths.md": "# Header paths (`header-paths`)\n\nStatus: ready\nDepends on: `pair-two`, `main` at `7afad4b9`.\n"
                                  "Tech: light: `web/src/ui/split.ts`, as `scope-a`.\nFit: `web/src/model/levels.ts:1`.\n"
                                  "Fit: `islands.ts`; `web/src/gone.ts` is no file.\n\n## What must be true\n\n1. **Nothing.**\n",
    "docs/specs/done/pair.md": "# Two rows (`pair-one`, `pair-two`)\n\nStatus: built\n\n## What must be true\n\n1. **x.** `web/src/ui/split.ts`\n",
    **{f"docs/specs/done/twin-{c}.md": f"# Twin {c} (`twin-x`, `twin-{c}`)\n\nStatus: built\n" for c in "ab"},
    "docs/BACKLOG.md": "# Backlog\n\n| # | Batch | Area | Status | Waits for | Spec |\n|---|---|---|---|---|---|\n"
                       "| 7 | `minimap-shift` The minimap shifts | Board | ready | nothing | `docs/specs/minimap-shift.md` |\n"
                       "| 3 | `view-later` Split `L` and `R` minimaps | Board | ready | `minimap-shift` | |\n"
                       "| 4 | `export-csv` Export as CSV | Later | needs grooming | nothing | |\n"
                       "| 5 | `link-routes-a` Cut A | Links | ready | nothing | `docs/specs/link-routes.md` |\n",
    "docs/DECISIONS.md": "# Decisions\n\n| # | Decision | Binds |\n|---|---|---|\n"
                         "| 1 | Levels come from one constant table. | `web/src/model/levels.ts` |\n"
                         "| 2 | The minimap shifts after 1.4x. Not before. | `minimap-shift` |\n"
                         "| 3 | Levels may be four; amends 1. | `web/src/model/levels.ts` `web/src/gone.ts` |\n"
                         "| 4 | → 5. A route is one path. | `link-routes-a` |\n| 5 | A route is one path between two ports. | `link-routes-a` |\n",
    "docs/ROADMAP.md": "# Roadmap\n\n| # | Feature | Batches | Left |\n|---|---|---|---|\n| 1 | The minimap | `minimap-shift`, `view-later` | 2 |\n",
    "docs/QUESTIONS.md": "# Questions\n\n- **Halves:** `view-later` keeps\n  `web/src/ui/split.ts` as is.\n- A row that names nothing.\n",
    "docs/ARCHITECTURE.md": "# Code map\n\n## 2. Board (`web/src/`)\n\n| Layer | Folder | What belongs there |\n|---|---|---|\n| 4 | `ui/` | the UI pieces |\n",
    "docs/architecture/model.md": "# Code map: `model/` (the rules)\n\n| File | Holds |\n|---|---|\n| `minimap.ts` | the minimap's level rule |\n| `levels.ts` | the level table |\n",
    "docs/kmap/modules.md": "# Modules\n\n| Module | What | Seeds |\n|---|---|---|\n| `minimap` | the board's minimap | `spec:minimap-*` `web/src/model/minimap*` |\n"
                            "| `islands` | floating islands | `island-drag` `web/src/ui/islands.ts` |\n",
    "docs/kmap/golden.md": "# Golden\n\n- `minimap-shift` has `view-later` `web/src/model/minimap.ts`; not `island-drag`\n"
                           "- `minimap-shift` via `needed-by` `view-later`\n- `minimap-levels` has `web/src/model/levels.ts` (git)\n",
    "web/src/model/minimap.ts": "import { LEVELS } from './levels';\nexport function mapContainer(view: number): number {\n  return LEVELS[0] + view;\n}\n\n"
                                "export function unrelatedPaint(): number {\n" + "  const a = 1;\n" * 60 + "  return a;\n}\n",
    "web/src/model/levels.ts": "export const LEVELS = [1, 2, 3];\n",
    "web/src/scene/levels.ts": "export const DRAWN = 1;\n",
    "web/src/model/minimap.test.ts": "import { mapContainer } from './minimap';\n",
    "web/src/ui/Minimap.tsx": "import { mapContainer } from '../model/minimap';\nexport function Minimap() {\n  return mapContainer(1);\n}\n",
    "web/src/ui/split.ts": "import { Minimap } from './Minimap';\nexport const halves = 2;\n",
    "web/src/ui/islands.ts": "import './overlay.css';\nexport function drag() {}\n",
    "web/src/ui/overlay.css": ".a { color: red; }\n",
    "api/src/app/__init__.py": "", "api/src/app/util.py": "def helper():\n    return 1\n",
    "api/src/app/graph.py": "from .util import helper\nimport app.util\n\n\ndef walk():\n    return helper()\n",
    "api/tests/test_graph.py": "from app.graph import walk\n",
}
SHIFT, LEVELS, MINIMAP, ISLANDS, SPLIT = "spec:minimap-shift", "file:web/src/model/levels.ts", "file:web/src/model/minimap.ts", "file:web/src/ui/islands.ts", "file:web/src/ui/split.ts"


def git(at, *args):
    return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args], cwd=at, check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout


def put(at, files):
    for name, text in files.items():
        (at / name).parent.mkdir(parents=True, exist_ok=True)
        (at / name).write_bytes(text.encode())


def commit(at, title, files=None):
    put(at, files or {})
    git(at, "add", "-A")
    git(at, "commit", "-q", "--allow-empty", "-m", title)


def merge(at, name, files, title=None):
    """A job's branch with one commit, merged into main."""
    git(at, "switch", "-q", "-c", name)
    commit(at, f"{name}: work", files)
    git(at, "switch", "-q", "main")
    git(at, "merge", "-q", "--no-ff", name, "-m", title or f"Merge branch '{name}'")
    return git(at, "rev-parse", "HEAD").strip()


class World(unittest.TestCase):
    """One project for a whole class; a test that changes it takes `Own`."""
    files = FILES

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(temp.cleanup)
        cls.addClassCleanup(os.chdir, os.getcwd())
        cls.top = Path(temp.name).resolve()
        cls.make()

    @classmethod
    def make(cls):
        cls.root = cls.top / "pro ject"
        cls.root.mkdir()
        os.chdir(cls.root)
        git(cls.root, "init", "-q", "-b", "main")
        commit(cls.root, "one", cls.files)

    def setUp(self):
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("OPENCODE_SESSION_ID", None)

    def run_(self, *argv, code=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            got = cli.main(["relate", *argv])
        self.assertEqual(got, code, out.getvalue())
        return out.getvalue()

    def refused(self, *argv):
        with self.assertRaises(common.Refused) as got:
            self.run_(*argv)
        return f"{got.exception.why} {got.exception.fix}"

    def graph(self):
        return store.graph(Path.cwd())


class Own(World):
    @classmethod
    def setUpClass(cls):
        pass

    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.top = Path(temp.name).resolve()
        World.make.__func__(self)


class Reads(World):
    @classmethod
    def make(cls):
        super().make()
        for i in range(3):  # they change together
            commit(cls.root, f"tune {i}", {p: FILES[p] + f"// {i}\n" for p in ("web/src/ui/Minimap.tsx", "web/src/model/minimap.ts")})
        git(cls.root, "switch", "-q", "-c", "levels")
        git(cls.root, "mv", "docs/specs/minimap-levels.md", "docs/specs/done/minimap-levels.md")
        commit(cls.root, "four", {"web/src/model/levels.ts": "export const LEVELS = [1, 2, 3, 4];\n"})
        git(cls.root, "switch", "-q", "main")
        git(cls.root, "merge", "-q", "--no-ff", "levels", "-m", "merge levels")
        sha = merge(cls.root, "routes", {"web/src/ui/islands.ts": FILES["web/src/ui/islands.ts"] + "export const routed = 1;\n"}, "merge routes")
        commit(cls.root, "log", {"docs/MERGES.md": f"# Merges\n\n### 2026-01-27 10:00 · link-routes-a · {sha[:8]}\n- **What:** cut A\n"})

    def test_every_source(self):
        g = self.graph()
        for edge in [(SHIFT, "depends-on", "spec:minimap-levels"), (SHIFT, "applied-by", "spec:view-later"),
                     ("spec:view-later", "depends-on", SHIFT), (SHIFT, "touches-file", MINIMAP), (SHIFT, "cites", "dec:2"),
                     ("spec:link-routes", "cites", "dec:4"), ("spec:link-routes", "cites", "dec:1"), ("dec:1", "binds", LEVELS),
                     ("dec:2", "binds", SHIFT), ("dec:3", "amends", "dec:1"), ("dec:5", "supersedes", "dec:4"), ("area:model", "maps", LEVELS),
                     ("area:web/src/ui", "maps", SPLIT), (MINIMAP, "part-of", "mod:minimap"), ("spec:minimap-levels", "part-of", "mod:minimap"),
                     ("spec:link-routes-a", "specified-in", "spec:link-routes"), (SHIFT, "in-feature", "feat:1"), ("q:3", "asks-about", SPLIT),
                     ("file:web/src/ui/Minimap.tsx", "imports", MINIMAP), (ISLANDS, "imports", "file:web/src/ui/overlay.css"),
                     (MINIMAP, "tested-by", "file:web/src/model/minimap.test.ts"), ("file:api/src/app/graph.py", "imports", "file:api/src/app/util.py"),
                     ("file:api/src/app/graph.py", "tested-by", "file:api/tests/test_graph.py"), (MINIMAP, "co-changes", "file:web/src/ui/Minimap.tsx"),
                     ("spec:minimap-levels", "implemented-in", LEVELS), ("spec:link-routes-a", "implemented-in", ISLANDS),
                     ("spec:header-paths", "touches-file", SPLIT), ("spec:header-paths", "touches-file", LEVELS), ("spec:header-paths", "touches-file", ISLANDS),
                     ("spec:header-paths", "depends-on", "spec:pair")]:
            with self.subTest(edge):
                self.assertIn(edge, g.edges)
        for edge in [(SHIFT, "depends-on", "spec:view-later"),  # words after the full stop
                     ("area:model", "maps", "file:web/src/scene/levels.ts"), ("spec:header-paths", "mentions", "spec:scope-a")]:
            self.assertNotIn(edge, g.edges)
        self.assertEqual([g.nodes[n]["status"] for n in ("spec:minimap-levels", "spec:export-csv", "spec:link-routes-a")], ["done", "needs grooming", "ready"])
        self.assertEqual(g.nodes[MINIMAP]["l0"], "the minimap's level rule")
        self.assertEqual((g.alias["spec:pair-one"], "spec:twin-x" in g.alias, "spec:link-routes-b" in g.nodes), ("spec:pair", False, False))
        self.assertIn(("warn", "binds a missing file: docs/DECISIONS.md:7 `web/src/gone.ts`"), g.issues)
        self.assertEqual([t for level, t in g.issues if level == "red"], [])

    def test_the_answer_ranks_says_where_to_read_and_what_is_left(self):
        said = self.run_("minimap-shift").splitlines()
        self.assertEqual(said[0], "spec minimap-shift · The minimap shifts its level ahead of the zoom · ready")
        self.assertRegex(said[1], r"^  read docs/specs/minimap-shift.md:\d+-\d+, \d+-\d+$")
        self.assertEqual(said[2], "  not mod:islands")
        self.assertTrue(any(x.startswith("spec view-later · Split") for x in said[3:7]), said)
        self.assertTrue(any(x.startswith("web/src/model/minimap.ts:2-4 mapContainer · touches-file") for x in said), said)
        self.assertFalse([x for x in said if "island-drag" in x or "islands.ts" in x])
        self.assertRegex(self.run_("minimap-shift", "-n", "2").splitlines()[-1], r"^\d+ more: -n \d+$")
        score = dict(answer.flow(self.graph(), "spec:scope-a")[0])
        self.assertGreater(score["spec:theme-b"], 2 * score["spec:theme-c"])  # needed, against only named

    def test_topics_and_the_other_commands(self):
        for argv, want in [(["split minimaps"], "spec view-later"), (["dec:3"], "dec 1 "), (["feat:1"], "spec minimap-shift"), (["pair-two"], "spec pair · Two rows"),
                           (["minimap-shift", "--more"], "rule 1: The level shifts after a 1.4x turn."), (["minimap-shift", "--more"], "mapContainer 2-4"),
                           (["minimap-shift", "--why", "--role", "builder"], " · 0."), (["path", "minimap-shift", "view-later"], "spec minimap-shift -"),
                           (["path", "island-drag", "theme-a"], "file web/src/ui/overlay.css -touched-by-> spec theme-a (weak: probably no relation)"), (["impact", "web/src/model/minimap.ts"], "imported-by (1): file web/src/ui/Minimap.tsx"),
                           (["near", "island"], "spec island-drag"), (["stats"], "links: "), (["build"], " links, "), (["model"], "area model"),
                           (["list", "web/src/ui", "--kind", "symbol"], "web/src/ui/Minimap.tsx:2-4 Minimap"), (["list", "minimap", "--group"], "mod:minimap (2)\n  spec minimap-levels"),
                           (["list", "model", "--names"], "  web/src/model/levels.ts\n")]:
            with self.subTest(argv):
                self.assertIn(want, self.run_(*argv))
        got = json.loads(self.run_("minimap-shift", "--json", "--types", "depends-on", "--depth", "1", "-n", "3"))
        self.assertEqual((got["id"], [b["id"] for b in got["belongs"]]), (SHIFT, ["spec:minimap-levels", "spec:view-later"]))
        for argv, want in [(["theme"], "spec:theme-a"), (["zzzz"], "nothing here is called"), (["minimap-shift", "--levle"], "--levle"), (["api/src/app"], "kit relate list api/src/app"),
                           (["list", "minimap-shift"], "is no area"), (["miss", "theme", "a.ts"], "spec:theme-a"), (["learn", "nope"], "no commit"), (["review", "--undo", "abcdef"], "names 0 pairs")]:
            with self.subTest(argv):
                self.assertIn(want, self.refused(*argv))

    def test_check_is_green_and_says_what_to_look_at(self):
        self.assertRegex(self.run_("check"), r"^0 faults, \d+ to look at \(--all\); 3 golden questions\n$")
        said = self.run_("check", "--all")
        for want in ("`twin-x` is in the title of two built specs", "open spec view-later is in no module", "open spec scope-a names no code file"):
            self.assertIn(want, said)

    def test_a_merge_is_held_against_the_map_before_it(self):
        sha = git(self.root, "log", "--merges", "--format=%h", "--grep=merge levels").strip()
        self.assertIn("the map named 1 of the 1 files it changed (0 new)", self.run_("learn", sha, "--batch", "minimap-levels"))
        kept = json.loads((self.root / ".work/kit/relate-recall.jsonl").read_text().splitlines()[-1])
        self.assertEqual((kept["batch"], kept["found"], kept["at5"]), ("minimap-levels", 1, 1.0))

    def test_a_chat_is_not_told_the_same_twice(self):
        os.environ["OPENCODE_SESSION_ID"] = "ses_1"
        first, again, third = (self.run_("minimap-shift") for _ in range(3))
        self.assertIn("spec view-later · Split", first)
        self.assertNotIn("spec view-later · Split", again)
        self.assertIn("asked 3 times", third)

    def test_the_notes_for_the_vault(self):
        vault = self.top / "vault"
        put(vault, {"mesh/spec/ghost.md": "gone\n", "own.md": "mine\n"})
        self.assertIn("1 removed", self.run_("export", str(vault)))
        note = vault / "mesh/spec/minimap-shift.md"
        text = note.read_text(encoding="utf-8")
        self.assertIn("[[mesh/spec/view-later|view-later]]", text)
        self.assertIn("`web/src/model/minimap.ts`", text)
        note.write_text("edited")
        self.assertIn(": 1 written, 0 removed", self.run_("export", str(vault)))
        self.assertEqual((note.read_text(encoding="utf-8"), (vault / "own.md").read_text()), (text, "mine\n"))
        self.run_("export", str(self.top / "old"), "--rev", "HEAD~1")  # before the log named the merge of link-routes-a
        self.assertNotIn("islands.ts", (self.top / "old/mesh/spec/link-routes-a.md").read_text(encoding="utf-8"))
        self.assertIn("islands.ts", (vault / "mesh/spec/link-routes-a.md").read_text(encoding="utf-8"))


class Changes(Own):
    def test_one_map_for_all_worktrees_until_something_changes(self):
        def maps():
            return store.Kept(store.place()).db.execute("select count(*) from kept where kind = 'map'").fetchone()[0]
        self.run_("minimap-shift")
        git(self.root, "worktree", "add", "-q", "-b", "lane", str(self.top / "lane"))
        os.chdir(self.top / "lane")
        self.run_("minimap-shift")
        self.assertEqual(maps(), 1)
        for change, calls in (False, ["status"]), (True, ["status", "cat-file", "rev-list"]):
            put(Path.cwd(), {"docs/specs/view-later.md": "# Later\n"} if change else {})
            with mock.patch.object(store.subprocess, "run", side_effect=subprocess.run) as ran:
                self.graph()
            self.assertEqual([next(w for w in c.args[0][5:] if w[0] != "-") for c in ran.call_args_list], calls)
        put(Path.cwd(), {"docs/specs/view-later.md": FILES["docs/specs/view-later.md"] + "\nMore `web/src/ui/islands.ts`.\n", "web/src/fresh/new é.ts": "import '../ui/split';\n"})
        (Path.cwd() / "web/src/ui/Minimap.tsx").unlink()
        g = self.graph()
        self.assertEqual(maps(), 3)
        self.assertIn(("spec:view-later", "touches-file", ISLANDS), g.edges)
        self.assertIn(("file:web/src/fresh/new é.ts", "imports", SPLIT), g.edges)
        self.assertNotIn("file:web/src/ui/Minimap.tsx", g.nodes)
        self.assertFalse((self.top / "lane/.work").exists())

    def test_red(self):
        put(self.root, {"docs/specs/bad.md": spec("Bad (`bad`)", "1. **x.**", deps="`ghost-spec`, `main` at `7afad4b9` (with `View`)", links="Links: friends `view-later`\n"),
                        "docs/kmap/golden.md": "- `minimap-shift` not `view-later`\n- `minimap-shift` via `mentions` `view-later`\n",
                        "docs/kmap/modules.md": FILES["docs/kmap/modules.md"] + "| `empty` | none | `nothing/*` |\n"})
        said = self.run_("check", code=1)
        for want in ("dangling: docs/specs/bad.md:4 depends-on `ghost-spec` names nothing", "bad link: docs/specs/bad.md:6 `friends `view-later``",
                     "module seed names nothing: docs/kmap/modules.md:7 `nothing/*`", "golden: docs/kmap/golden.md:1 `minimap-shift` reaches `view-later`",
                     "golden: docs/kmap/golden.md:2 `minimap-shift` reaches `view-later` by `needed-by`, not `mentions`", "5 faults"):
            self.assertIn(want, said)

    def test_what_one_merge_missed_is_an_answer_at_the_next(self):
        sha = merge(self.root, "scope-a", {"web/src/ui/islands.ts": "export const two = 2;\n"})
        self.assertIn("scope-a: the map named 0 of the 1 files it changed (0 new); missed web/src/ui/islands.ts", self.run_("learn", sha))
        self.assertIn("web/src/ui/islands.ts · implemented-in", self.run_("scope-a"))
        self.assertIn("1 of 1 jobs measured; of the files they changed the map had named 0.000 in the first 5", self.run_("check", "--last", "3"))

    def test_a_finished_spec_gets_the_files_of_its_merge(self):
        merge(self.root, "shift", {"web/src/ui/split.ts": "export const halves = 3;\n"}, "merge shift")
        git(self.root, "mv", "docs/specs/minimap-shift.md", "docs/specs/done/minimap-shift.md")
        commit(self.root, "minimap-shift is done")
        self.assertIn((SHIFT, "implemented-in", SPLIT), self.graph().edges)

    def test_a_commit_that_moves_the_whole_tree_links_nothing(self):
        for count, linked in ((past.WHOLE - 1, True), (past.WHOLE + 1, False)):
            with self.subTest(count):
                merge(self.root, f"big-{count}", {f"web/src/big/f{i}.ts": f"// {count}\n" for i in range(count)})
                self.assertEqual((f"job:big-{count}", "implemented-in", "file:web/src/big/f1.ts") in self.graph().edges, linked)

    def test_pairs_are_taken_by_count_and_taken_back(self):
        pair = {"web/src/ui/islands.ts": "// {}\n", "api/src/app/util.py": "# {}\n"}
        util = "file:api/src/app/util.py"
        with mock.patch.object(past, "CO_TIMES", 99):
            for n in range(learn.TIMES):
                self.assertNotIn((util, "learned", ISLANDS), self.graph().edges)
                merge(self.root, f"both-{n}", {p: t.format(n) for p, t in pair.items()})
            self.assertIn((util, "learned", ISLANDS), self.graph().edges)
            said = self.run_("review")
            found = re.search(rf"^  (\w{{10}}) {util} and {ISLANDS}: 3 of the 3 merges", said, re.M)
            self.assertTrue(found, said)
            self.assertIn("docs/kmap/reviewed.md", self.run_("review", "--undo", found[1], "--why", "by | chance"))
            for n in range(3, 6):  # for good: more merges do not bring it back
                merge(self.root, f"both-{n}", {p: t.format(n) for p, t in pair.items()})
            self.assertNotIn((util, "learned", ISLANDS), store.graph(self.root, force=True).edges)
            self.assertIn("taken back by the owner", self.run_("review"))

    def test_a_miss_that_an_agent_told_waits_for_one_merge(self):
        self.assertIn("noted", self.run_("miss", "web/src/ui/split.ts", "api/src/app/util.py", "--why", "same seam"))
        link = ("file:api/src/app/util.py", "learned", SPLIT)
        self.assertNotIn(link, self.graph().edges)
        merge(self.root, "both", {"web/src/ui/split.ts": "// 1\n", "api/src/app/util.py": "# 1\n"})
        self.assertIn(link, self.graph().edges)

    def test_an_older_review_counts(self):
        rows = [("Accepted", True, "architect"), ("Rejected", False, "architect")]
        text = "".join(f"## {t}\n\n| a | b |\n|---|---|\n| `{ISLANDS}` | `spec:theme-{who[0]}` | 2026-01-01T10:00 | {who} | why | x y | - |\n\n" for t, _, who in rows)
        self.assertEqual([r[0] for r in learn.reviewed(text)], [True, False])
        commit(self.root, "reviewed", {"docs/kmap/reviewed.md": text})
        self.assertIn((ISLANDS, "accepted", "spec:theme-a"), self.graph().edges)

    def test_a_job_of_the_kit_has_a_topic_in_every_worktree(self):
        put(self.root, {".work/new-dial/brief.md": "# A dial for the zoom\n\nIn `web/src/model/minimap.ts`, with `mapContainer`.\n"})
        git(self.root, "worktree", "add", "-q", "-b", "lane", str(self.top / "lane"))
        os.chdir(self.top / "lane")
        said = self.run_("new-dial")
        self.assertIn("job new-dial · A dial for the zoom\n  read .work/new-dial/brief.md\n", said)
        self.assertIn("web/src/model/minimap.ts:2-4 mapContainer · touches-file", said)
        put(self.root, {f".work/new-dial/review-{n}.md": f"In `web/src/ui/{f}`.\n" for n, f in (("9", "islands.ts"), ("10", "split.ts"), ("10-notes", "islands.ts"))})
        said = self.run_("new-dial")
        self.assertIn("  read .work/new-dial/review-10.md\n", said)
        self.assertIn("web/src/ui/split.ts · touches-file", said)
        self.assertNotIn("web/src/ui/islands.ts · touches-file", said)

    def test_a_git_that_fails_is_said_and_no_map_with_holes_is_kept(self):
        real = subprocess.run
        for word in ("status", "ls-tree", "cat-file", "rev-list", "log"):
            with self.subTest(word):
                commit(self.root, word, {"web/src/ui/split.ts": f"import './Minimap';\nexport const {word.replace('-', '')} = 1;\n"})
                broken = lambda args, *a, **k: subprocess.CompletedProcess(args, 128, b"", b"planted") if word in args else real(args, *a, **k)
                with mock.patch.object(store.subprocess, "run", broken), self.assertRaises(common.Refused):
                    self.graph()
                self.assertIn((SPLIT, "imports", "file:web/src/ui/Minimap.tsx"), self.graph().edges)

    def test_what_cannot_be_read_is_said(self):
        real, reviewed = subprocess.run, "docs/kmap/reviewed.md"
        commit(self.root, "more", {"web/src/ui/split.ts": "import './Minimap';\n// new\n", "api/src/app/broken.py": "import app.util\ndef (\n", reviewed: "# Reviewed\n"})
        lost = lambda args, *a, **k: subprocess.CompletedProcess(args, 0, b"".join(b"%s missing\n" % x for x in k["input"].split()), b"") if "cat-file" in args else real(args, *a, **k)
        with mock.patch.object(store.subprocess, "run", lost), self.assertRaisesRegex(common.Refused, "git has no text of"):
            self.graph()
        self.assertIn((SPLIT, "imports", "file:web/src/ui/Minimap.tsx"), self.graph().edges)
        for topic, told in (("api/src/app/util.py", True), ("api/src/app/broken.py", True), ("island-drag", False)):
            with self.subTest(topic):
                self.assertEqual("not known: what api/src/app/broken.py imports" in self.run_(topic), told)
        for topic, want in (("web/src/ui/split.ts", "no test and no file that imports it found"), ("web/src/ui/Minimap.tsx", "no test found"), ("web/src/model/minimap.ts", "")):
            with self.subTest(topic):
                self.assertEqual(re.findall(r"^(no .*found): one that starts it", self.run_(topic), re.M), [want] if want else [])
        text = Path.read_text
        held = lambda p, *a, **k: text(p, *a, **k) if p.name != "reviewed.md" else (_ for _ in ()).throw(PermissionError(13, "held"))
        with mock.patch.object(Path, "read_text", held), self.assertRaisesRegex(common.Refused, "reviewed.md cannot be read: held"):
            lines.read(self.root, reviewed)
        self.assertEqual(lines.read(self.root, "docs/none.md"), "")
        with self.assertRaisesRegex(common.Refused, "unable to open"):  # a folder is no store
            store.Kept(self.root)

    def test_a_doc_is_read_to_its_end_however_long_it_grows(self):
        path, code = "docs/BACKLOG.md", "web/src/ui/bundle.ts"
        row = "| 9 | `filler-{}` A row that only takes room | Later | ready | nothing | |\n"
        long = FILES[path] + "".join(row.format(i) for i in range(store.BIG // len(row) + 1))
        self.assertGreater(len(long.encode()), store.BIG)
        for how, name in (("as git has it", "okapi-one"), ("changed since", "okapi-two")):
            with self.subTest(how):
                put(self.root, {path: long + f"| 10 | `{name}` The last wish | Later | ready | `minimap-shift` | |\n",
                                code: "import './split';\n" + "// made by a program\n" * (store.BIG // 20)})
                if how == "as git has it":
                    commit(self.root, "a long backlog")
                self.assertIn(f"spec {name} ", self.run_("near", name))
                self.assertIn("spec minimap-shift ", self.run_(name))
                self.assertNotIn((f"file:{code}", "imports", SPLIT), self.graph().edges)  # big code is not read, as before

    def test_a_damaged_store_is_made_anew(self):
        want = self.run_("model")
        for harm in (lambda b: b"no database" * 999, lambda b: b[:len(b) // 2]):
            gc.collect()  # Windows: the store of the last call is still open
            store.place().write_bytes(harm(store.place().read_bytes()))
            self.assertEqual(self.run_("model"), want)

    def test_told_before_but_moved_is_told_again(self):
        os.environ["OPENCODE_SESSION_ID"] = "ses_1"
        self.run_("minimap-shift")
        self.assertIn("told in this chat, unchanged", self.run_("minimap-shift"))
        put(self.root, {"web/src/model/minimap.ts": "// new\n" * 50 + FILES["web/src/model/minimap.ts"]})
        self.assertIn("web/src/model/minimap.ts:52-54 mapContainer", self.run_("minimap-shift"))

    def test_a_job_of_one_word_is_a_job_and_a_moved_tree_measures_nothing(self):
        merge(self.root, "dial", {"web/src/ui/split.ts": "export const halves = 4;\n"}, "Merge dial: a dial")
        self.assertIn(("job:dial", "implemented-in", SPLIT), self.graph().edges)
        sha = merge(self.root, "scope-a", {f"web/src/big/f{i}.ts": "" for i in range(past.WHOLE + 1)})
        self.assertIn("not measured, it changed over 150 files", self.run_("learn", sha))

    def test_a_clone_cut_short_does_not_spoil_the_store(self):
        merge(self.root, "job-one", {"web/src/ui/split.ts": "export const halves = 5;\n"})
        cut = self.top / "cut"
        git(self.top, "clone", "-q", "--depth", "1", self.root.as_uri(), str(cut))
        os.chdir(cut)
        self.graph()
        git(cut, "fetch", "-q", "--unshallow")
        self.assertEqual(store.graph(cut, force=True).linked("job:job-one", "implemented-in"), [SPLIT])

    def test_an_old_name_a_conflict_and_another_chat(self):
        """Each was a planted fault that no test saw."""
        os.environ["OPENCODE_SESSION_ID"] = "ses_1"
        self.run_("minimap-shift")
        os.environ["OPENCODE_SESSION_ID"] = "ses_2"
        said = self.run_("minimap-shift")
        self.assertIn("spec view-later · Split", said)
        self.assertNotIn("told in this chat", said)
        git(self.root, "mv", "web/src/ui/islands.ts", "web/src/ui/isles.ts")
        commit(self.root, "a new name")
        self.assertIn("file web/src/ui/isles.ts", self.run_("web/src/ui/islands.ts"))
        git(self.root, "switch", "-q", "-c", "theirs")
        commit(self.root, "theirs", {"web/src/ui/split.ts": "import './isles';\n"})
        git(self.root, "switch", "-q", "main")
        commit(self.root, "ours", {"web/src/ui/split.ts": "import '../model/levels';\n"})
        with self.assertRaises(subprocess.CalledProcessError):
            git(self.root, "merge", "-q", "theirs")
        self.assertLessEqual({(SPLIT, "imports", "file:web/src/ui/isles.ts"), (SPLIT, "imports", LEVELS)}, self.graph().edges.keys())

    def test_docs_elsewhere_also_where_git_does_not_see_them(self):
        for folder in ("notes", ".work/docs"):
            with self.subTest(folder):
                (self.root / folder).parent.mkdir(exist_ok=True)
                (self.root / ("docs" if folder == "notes" else "notes")).rename(self.root / folder)
                commit(self.root, folder, {".kit/kit.json": json.dumps({"docs_folder": folder})})
                lane = self.top / f"lane-{folder[-4:]}"
                git(self.root, "worktree", "add", "-q", "-b", lane.name, str(lane))
                for at in (self.root, lane):
                    os.chdir(at)
                    self.assertRegex(self.run_("minimap-shift"), rf"read {folder}/specs/minimap-shift.md:\d+")
                    self.assertIn("faults", self.run_("check"))
                os.chdir(self.root)


class Little(Own):
    files = {"a.py": "import b\n", "b.py": ""}

    def test_a_project_without_docs(self):
        self.assertIn("b.py · imports", self.run_("a.py"))
        self.assertEqual(self.run_("check"), "0 faults, 0 to look at; 0 golden questions\n")

    def test_a_project_without_a_commit(self):
        at = self.top / "empty"
        at.mkdir()
        git(at, "init", "-q", "-b", "main")
        put(at, self.files)
        os.chdir(at)
        self.assertIn("b.py · imports", self.run_("a.py"))


class Counted(unittest.TestCase):
    """Without git: a history as it is read, or links."""

    def test_which_pairs_are_taken(self):
        def day(n):
            return f"2026-01-{n:02}T00:00:00+00:00"

        def merges(count, *files, more=0):
            return [{"sha": f"{n:08}", "at": learn.seconds(day(n)), "merge": True, "files": [["M", f, ""] for f in (*files, *(f"x{i}" for i in range(more)))]}
                    for n in range(1, count + 1)]
        both, no = merges(3, "a.py", "b.py"), lambda date: [(False, "a.py", "b.py", date, "architect", "")]
        for name, history, rows, taken in [
                ("three merges", both, [], True), ("two", both[:2], [], False), ("three that moved a tree", merges(3, "a.py", "b.py", more=past.WHOLE), [], False),
                ("three of twelve", both + merges(9, "a.py") + merges(9, "b.py"), [], True), ("three of thirteen", both + merges(10, "a.py") + merges(10, "b.py"), [], False),
                ("a no, and two merges since", both, no(day(1)), True), ("a no, and one since", both, no(day(2)), False), ("a no without a date", both, no("?"), False)]:
            with self.subTest(name):
                g = Graph(about={"docs": "docs/"})
                for f in ("a.py", "b.py"):
                    g.node(f"file:{f}", "file", path=f)
                    g.add_file(f)
                often = collections.Counter(f"file:{f}" for c in history for _, f, _ in c["files"])
                learn.link(g, history, often, rows, [])
                self.assertEqual(("file:a.py", "learned", "file:b.py") in g.edges, taken)

    def test_a_third_of_the_lines_about_a_file_is_for_what_a_builder_needs(self):
        for plans, tests, users, rules, most, want in [(40, 9, 9, 9, 15, (2, 2, 1)), (40, 1, 0, 1, 15, (1, 0, 1)), (40, 9, 0, 0, 15, (5, 0, 0)),
                                                       (40, 0, 0, 0, 15, (0, 0, 0)), (5000, 1, 1, 0, 15, (1, 1, 0)), (3, 2, 2, 2, 15, (2, 2, 2))]:
            with self.subTest(plans=plans, tests=tests, users=users, rules=rules):
                g = Graph()
                g.node("file:a.py", "file", path="a.py")
                for kind, link, count in (("spec:", "touches-file", plans), ("file:test", "tested-by", tests), ("file:user", "imports", users), ("dec:", "binds", rules)):
                    for nid in (f"{kind}{i}" for i in range(count)):
                        g.node(nid, kind.partition(":")[0])
                        g.edge(*(("file:a.py", link, nid) if link == "tested-by" else (nid, link, "file:a.py")), weight=3.0 if kind == "spec:" else None)
                top, count, via = answer.best(g, "file:a.py", mock.Mock(depth=2, role="", types=[], n=most))
                self.assertEqual(len(top), min(most, count))
                self.assertEqual(tuple(sum(via[n][1] == reads for n, _ in top) for reads in answer.KEPT), want)


class Lines(unittest.TestCase):
    def test_functions_and_their_lines(self):
        for path, text, want in [
                ("a.ts", "/** Doc. */\nexport function f(a: string) {\n  const s = `x ${a} }`;\n  // }\n  return '{';\n}\nexport const LIST = [\n  1,\n];\nexport type T =\n  | 'a'\n  | 'b';\n"
                         "export class Box {\n  private n = 0;\n  async grow(by: number): Promise<void> {\n    if (by) {\n      this.n += by;\n    }\n  }\n  get size() { return this.n; }\n}\nconst tail = 1\n",
                 [("f", 1, 6), ("LIST", 7, 9), ("T", 10, 12), ("Box", 13, 21), ("Box.grow", 15, 19), ("Box.size", 20, 20), ("tail", 22, 22)]),
                ("a.py", "import os\n\n\n@cache(\n    1,\n)\ndef f():\n    return 1\n\n\nclass K:\n    def m(self):\n        pass\n\n    @property\n    def n(self):\n        return 1\n",
                 [("f", 4, 8), ("K", 11, 17), ("K.m", 12, 13), ("K.n", 15, 17)]), ("a.css", ".a {}", [])]:
            self.assertEqual(lines.symbols(path, text), want)

    def test_a_section_goes_on_over_its_own_headings(self):
        self.assertEqual(lines.sections("# T\n## A\n### a\nx\n### b\n## B\ny"), [("A", 2, 5), ("a", 3, 4), ("b", 5, 5), ("B", 6, 7)])

    def test_links_of_a_spec(self):
        good, bad = sources.links("depends-on `a` `b` · not `mod:x` (only a hub) ; shares-ui `mod:y` · related `z` · none")
        self.assertEqual((good, bad), ([("depends-on", "a"), ("depends-on", "b"), ("not", "mod:x"), ("shares-ui", "mod:y")], ["related `z`"]))


if __name__ == "__main__":
    unittest.main()
