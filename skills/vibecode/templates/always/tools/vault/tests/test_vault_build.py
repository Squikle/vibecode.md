"""The vault's notes and views (`tools/vault/vault_build.py`, `vault_views.py`, run by `vaultify.py`): one fixture of
this kit's doc shapes and one of an older shape, every status label, a batch's Try, the hub, the Docs note, a decision's
other columns, both QUESTIONS shapes, a big doc split into parts, a rerun that writes nothing, the date types once.

python3 -I -X utf8 -m unittest discover -s tools/vault/tests      (stdlib only)"""
import io, json, re, shutil, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vaultify  # noqa: E402
import vault_app as app  # noqa: E402
from vault_build import note_bytes, part_name  # noqa: E402
from vault_text import LABELS  # noqa: E402

FILES = {
    "AGENTS.md": "# Agents\n\nRead `docs/HANDOVER.md#3` first.\n",
    "docs/HANDOVER.md": "# Handover\n\n## 3. The plan\n\nSee `alpha` and `docs/reports/r1.md`, never `docs/gone.md`.\n",
    "docs/BACKLOG.md": (
        "# Backlog\n\n| # | Batch | What | Status | Waits on | Same files as | Spec |\n|---|---|---|---|---|---|---|\n"
        "| 1 | `alpha` Alpha does a thing | a tour | ready | nothing | - | `docs/specs/alpha.md` |\n"
        "| 2 | `beta` Beta, later | the later part | needs grooming | `alpha` | - | `docs/specs/beta.md` |\n"
        "| 3 | `conn-1` Connectors: the blocks | blocks | starts with a spike | - | - | - |\n"
        "| 4 | `conn-2` Connectors: sign-in | sign-in | ready | `conn-1` | - | - |\n"
        "| 5 | `held` A held row | later | postponed (your call) | - | - | - |\n"
        "| 6 | `build` A row being built | it | ready | - | - | - |\n"
        "| 7 | `rev` A row in review | it | ready | - | - | - |\n"
        "| 8 | `gone` A merged row | it | merged 2026-11-20 | - | - | - |\n"),
    "docs/ROADMAP.md": (
        "# Roadmap\n\n## 1. Review tour\n\n| | Batch | What you get | Try |\n|---|---|---|---|\n"
        "| \U0001f4cb | `alpha` | a tour with `docs/HANDOVER.md` | press `play` |\n| \U0001f528 | `build` | being built | - |\n"
        "| \U0001f500 | `rev` | in review | look at it |\n"),
    "docs/DECISIONS.md": (
        "# Decisions\n\n| # | Decision | Why | Where |\n|---|---|---|---|\n"
        "| 1 | Everything runs here (reading). | no cost | `src/` |\n"
        "| 2 | **The bold lead is short.** Then the long rest of it. | - | - |\n"
        "| " + "DNEW" + "-alpha | A lane's own | later | - |\n"),
    "docs/QUESTIONS.md": (
        "# Questions\n\n## Open questions (the choice taken until they answer)\n\n"
        "| Question | Choice taken | Where to change it | Asked by |\n|---|---|---|---|\n"
        "| Which port for `alpha`? | 8080 | `src/main.py` | lane alpha |\n\n## Known red and flaky tests, per machine\n\n"
        "| Test | Machine | State | Since | Owner batch |\n|---|---|---|---|---|\n"
        "| `test_a` | laptop | flaky | 2026-11-20 | `alpha` |\n"),
    "docs/MERGES.md": ("# Merges\n\n### 2026-11-23 19:26 · old · 185a7f18\n\n- **What:** one clause\n"
                       "- **Up:** no, docs only\n- **Try:** open it\n"),
    "docs/specs/alpha.md": "# alpha\n\nThe spec of `alpha`. See `docs/specs/beta.md`.\n",
    "docs/specs/beta.md": "# Beta does the later part (`beta`)\n\n**Try:** open beta\n",
    "docs/specs/done/old.md": "# old\n\n**Try:** the spec's\n",
    "docs/reports/r1.md": "# Report one\n\nA report.\n",
}
OLD = {  # an older project's shapes: BACKLOG of 6 columns, DECISIONS `Binds`, QUESTIONS' three sections, a plain view
    "AGENTS.md": "# Agents\n\nRead the docs.\n",
    "docs/BACKLOG.md": ("# Backlog\n\n| # | Batch | Area | Status | Waits for | Spec |\n|---|---|---|---|---|---|\n"
                        "| 1 | `alpha` Alpha does a thing | ui | ready | nothing | - |\n"
                        "| 2 | `beta` Beta, later | ui | ready | `alpha` | - |\n"),
    "docs/ROADMAP.md": ("# Roadmap\n\n## The plain view\n\n| # | Feature | Batches | Left | State | Lands |\n"
                        "|---|---|---|---|---|---|\n| 1 | Alpha and beta: one thing | `alpha`, `beta` | 2 | ready | 11-23 |\n"),
    "docs/DECISIONS.md": ("# Decisions\n\n## Data\n\n| # | Decision | Binds |\n|---|---|---|\n| 4 | Use X | `alpha` |\n"
                          "| 5 | Use Y |\n"),  # no `Binds` cell, as 25 rows of the source project's DECISIONS
    "docs/QUESTIONS.md": ("# Q\n\n## Known red tests\n\n| Test | What happens | Status |\n|---|---|---|\n| `t` | fails | red |\n\n"
                          "## Follow-ups\n\n- **Tidy it** (2026-11-21, `beta`): later.\n  continued here\n\n"
                          "## Small questions and the choices taken\n\n- **Port?** (lane x): 8080\n"),
}


def put(root, files):
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(text.encode("utf-8"))
    return root


def front(vault, rel):
    """A note's properties (one `key: <json>` line each, a key YAML 1.1 reads as a boolean quoted) and its body."""
    head, _, body = (vault / rel).read_text(encoding="utf-8")[4:].partition("\n---\n")
    props = {}
    for line in head.splitlines():
        k, _, v = line.partition(": ")
        props[json.loads(k) if k.startswith('"') else k] = v if k == "rev" else json.loads(v)
    return props, body


class Notes(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.src, self.vault = put(self.tmp / "done" / "src", FILES), self.tmp / "v"  # only docs/specs/done/ is done

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def build(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = vaultify.main(["--src", str(self.src), "--vault", str(self.vault), *extra])
        return code, {**json.loads(out.getvalue().strip().splitlines()[-1]), "stderr": err.getvalue()}

    def batches(self):
        return {p.stem: front(self.vault, f"batches/{p.name}")[0] for p in (self.vault / "batches").glob("*.md")}

    def test_every_shape_of_this_kit_parses_and_every_link_names_a_note(self):
        code, out = self.build()
        self.assertEqual((code, out["misses"], out["dangling"]), (0, 0, 0), out["stderr"])
        a, body = front(self.vault, "batches/alpha.md")
        self.assertEqual((a["status"], a["order"], a["title"], a["status_text"], a["theme"], a["mark"]),
                         ("3 Planned, can start", 1, "Alpha does a thing", "ready", "1. Review tour", "ready"))
        self.assertEqual((a["what"], a["try"], a["source"], a["rev"], len(a["source_hash"])),
                         ("a tour with `docs/HANDOVER.md`", "press `play`", "docs/specs/alpha.md", "src", 12))
        self.assertIn("[[docs/HANDOVER]]", body)
        self.assertIn("[[batches/beta]]", body)
        self.assertEqual(front(self.vault, "batches/beta.md")[0]["name"], "Beta does the later part")
        d1, body = front(self.vault, "decisions/D001.md")
        self.assertEqual((d1["number"], d1["reading"], d1["why"], d1["where"]), (1, True, "no cost", "`src/`"))
        self.assertIn("**Why:** no cost", body)
        self.assertEqual(front(self.vault, "decisions/D002.md")[0]["short"], "The bold lead is short.")
        self.assertEqual(sorted(p.name for p in (self.vault / "decisions").glob("*.md")), ["D001.md", "D002.md"])
        (ch,), (red,) = ((self.vault / "questions" / k).glob("*.md") for k in ("choice", "red"))
        p = front(self.vault, ch.relative_to(self.vault).as_posix())[0]
        self.assertEqual((p["by"], p["for_owner"], p["batch"], p["who"]),
                         ("lane alpha", True, "[[batches/alpha]]", "taken by the building lane; the owner may overrule"))
        p = front(self.vault, red.relative_to(self.vault).as_posix())[0]
        self.assertEqual((p["kind"], p["date"], p["batches"]), ("red", "2026-11-20", ["[[batches/alpha]]"]))
        m, body = front(self.vault, "merges/2026-11-23 1926 old.md")
        self.assertEqual((m["sha"], m["batch"], m["up"], m["date"]), ("185a7f18", "[[batches/old]]", "no, docs only",
                                                                       "2026-11-23T19:26"))
        self.assertIn("**What:** one clause", body)
        self.assertIn("`docs/gone.md`", (self.vault / "docs/HANDOVER.md").read_text(encoding="utf-8"))
        self.assertIn("[[docs/HANDOVER#3. The plan]]", (self.vault / "AGENTS.md").read_text(encoding="utf-8"))

    def test_every_status_label_its_waits_and_a_batchs_try(self):
        self.build()
        st = self.batches()
        want = {"alpha": "3 Planned, can start", "beta": "1 Needs planning", "conn-1": "3 Planned, can start",
                "conn-2": "2 Planned, waits", "held": "Parked", "build": "4 Building", "rev": "5 In review",
                "gone": "Merged", "old": "Merged"}
        self.assertEqual({k: st[k]["status"] for k in want}, want)
        self.assertEqual(set(x["status"] for x in st.values()), set(LABELS))
        self.assertEqual((st["conn-2"]["waits_on"], "waits_on" in st["alpha"]), ("conn-1", False))
        self.assertEqual((st["gone"]["merged"], st["old"]["merged"], st["old"]["sha"]), ("2026-11-20", "2026-11-23T19:26",
                                                                                         "185a7f18"))
        # a merged batch's Try: its MERGES entry's, then its spec's; an open one's: its spec's, then the ROADMAP's
        self.assertEqual((st["old"]["try"], st["beta"]["try"], st["alpha"]["try"]), ("open it", "open beta", "press `play`"))
        self.assertTrue(all("\n" not in str(v) for x in st.values() for v in x.values()))

    def test_the_hub_the_views_and_the_docs_note(self):
        self.build()
        body = (self.vault / "index.md").read_text(encoding="utf-8").split("---\n", 2)[2]
        top = body.splitlines()
        self.assertTrue(top[0] == "# The docs" and top[2].startswith("> [!info] rev src · built "), top[:3])
        every = next(l for l in body.splitlines() if l.startswith("Every view: "))
        for b in ("Batches", "Features", "Decisions", "Questions", "Merges", "Logs"):
            self.assertIn(f"[[{b}.base]]", every)
        self.assertTrue(every.endswith(" · [[Docs]] · [[Graph]]"))
        at = [body.index(x) for x in (every, "![[Now]]", "![[Batches.base#Next up]]", "![[Batches.base#Merged + preview]]")]
        self.assertEqual(at, sorted(at))
        base = (self.vault / "Batches.base").read_text(encoding="utf-8")
        for v in ("Next up", "By status", "Merged + preview", "By feature"):
            self.assertIn(f"name: {v}\n", base)
        self.assertIn('file.hasTag("vault/batch")', base)
        self.assertIn("name: For the owner\n", (self.vault / "Questions.base").read_text(encoding="utf-8"))
        self.assertIn("note.why", (self.vault / "Decisions.base").read_text(encoding="utf-8"))
        props, body = front(self.vault, "Docs.md")
        self.assertEqual(props["tags"], ["vault/docs"])
        self.assertEqual(re.findall(r"^- \[\[(.+?)\]\]$", body, re.M),
                         ["AGENTS", "docs/BACKLOG", "docs/DECISIONS", "docs/HANDOVER", "docs/MERGES", "docs/QUESTIONS",
                          "docs/ROADMAP", "docs/reports/r1"])
        self.assertIn("## Colours", (self.vault / "Graph.md").read_text(encoding="utf-8"))

    def test_an_older_projects_shapes_parse_too(self):
        shutil.rmtree(self.src)
        put(self.src, OLD)
        code, out = self.build()
        self.assertEqual((code, out["misses"], out["dangling"]), (0, 0, 0), out["stderr"])
        f, _ = front(self.vault, "features/F01 Alpha and beta one thing.md")
        self.assertEqual((f["batches"], f["open"]), (["[[batches/alpha]]", "[[batches/beta]]"], True))
        self.assertEqual(front(self.vault, "batches/beta.md")[0]["feature"], "[[F01 Alpha and beta one thing]]")
        self.assertEqual(front(self.vault, "decisions/D004.md")[0]["binds"], ["[[batches/alpha]]"])
        self.assertEqual(front(self.vault, "decisions/D005.md")[0].get("binds", []), [])
        kinds = {p.parent.name: front(self.vault, p.relative_to(self.vault).as_posix())[0]
                 for p in (self.vault / "questions").rglob("*.md")}
        self.assertEqual(sorted(kinds), ["choice", "follow-up", "red"])
        self.assertEqual((kinds["follow-up"]["by"], kinds["choice"]["by"]), ("2026-11-21, beta", "lane x"))

    def test_a_changed_shape_is_a_miss(self):
        for doc, old, new in (("docs/BACKLOG.md", "| 3 | `conn-1`", "| x | `conn-1`"),
                              ("docs/DECISIONS.md", "| 2 |", "| two |"),
                              ("docs/QUESTIONS.md", "## Open questions", "## Questions we have")):
            with self.subTest(doc=doc):
                put(self.src, {doc: FILES[doc].replace(old, new)})
                code, out = self.build()
                self.assertEqual((code, out["misses"] >= 1), (1, True), out["stderr"])
                put(self.src, {doc: FILES[doc]})

    def test_a_second_build_writes_nothing_and_the_date_types_are_set_once(self):
        code, out = self.build()
        self.assertEqual((code, out["written"], out["settings_added"]), (0, out["files"], 3))
        types = json.loads((self.vault / ".obsidian/types.json").read_text(encoding="utf-8"))["types"]
        self.assertEqual(types, {k: "datetime" for k in ("merged", "created", "updated", "date")})
        code, out = self.build()
        self.assertEqual((code, out["written"], out["settings_added"]), (0, 0, 0))

    def test_a_big_doc_is_split_and_a_link_names_its_part(self):
        big = "# Big\n\nThe top.\n\n## 1. One\n\n" + "a line of the first part\n" * 2200 + "\n## 2. Two\n\nThe end.\n"
        report = "# Reports\n\n## `alpha`: the tour\n\n" + "a line of the report\n" * 2800
        put(self.src, {"docs/BIG.md": big, "docs/HANDOVER.md": FILES["docs/HANDOVER.md"] + "\nRead `docs/BIG.md#1`.\n",
                       "docs/reports/big.md": report})
        code, out = self.build()
        self.assertEqual((code, out["misses"], out["dangling"]), (0, 0, 0), out["stderr"])
        one = part_name("docs/BIG.md", "1. One")
        self.assertTrue((self.vault / f"docs/BIG/{one}.md").is_file())
        self.assertIn(f"- [[{one}]]", (self.vault / "docs/BIG.md").read_text(encoding="utf-8"))
        self.assertIn(f"[[{one}]]", (self.vault / "docs/HANDOVER.md").read_text(encoding="utf-8"))
        a, body = front(self.vault, "batches/alpha.md")  # a big report's part that starts with the id is its report
        part = f"[[{part_name('docs/reports/big.md', '`alpha`: the tour')}]]"
        self.assertEqual((a["report"], f"**Report:** {part}" in body), ([part], True))

    def test_a_key_yaml_1_1_reads_as_a_boolean_is_quoted(self):
        text = note_bytes({"no": 1, "On": "x", "rev": "abc", "why": "", "where": "y"}, "Body").decode("utf-8")
        self.assertEqual(text, '---\n"no": 1\n"On": "x"\nrev: abc\nwhere: "y"\n---\nBody\n')

    def test_preview_without_its_module_refuses_with_the_fix(self):
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as e:
            vaultify.main(["--src", str(self.src), "--vault", str(self.vault), "--preview", "x.json"])
        self.assertEqual((e.exception.code, "vault_preview.py" in err.getvalue()), (2, True))


class Settings(unittest.TestCase):
    def test_types_come_through_settings_once_and_a_type_you_set_stays(self):
        v = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, v, True)
        (v / ".obsidian").mkdir()
        (v / ".obsidian/types.json").write_text('{"types": {"date": "date", "merged": "text"}}', encoding="utf-8")
        self.assertEqual(app.settings(v)[0], "types.json")
        got = json.loads((v / ".obsidian/types.json").read_text(encoding="utf-8"))["types"]
        self.assertEqual(got, {"date": "datetime", "merged": "text", "created": "datetime", "updated": "datetime"})
        self.assertEqual(app.settings(v), [])


if __name__ == "__main__":
    unittest.main()
