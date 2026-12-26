"""The notes, the tables and the hub, made in memory from the docs of an invented project: this kit's shapes and an older one's."""
import json
import re
import unittest

from vault import bases, views
from vault.notes import Build, note_bytes, part_name

STYLE = {"tag": "vault", "views": "views/", "hub": "index.md"}
STATUS = {"1 Needs planning", "2 Planned, waits", "3 Planned, can start", "4 Building", "5 In review", "Parked", "Merged"}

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
OLD = {                                     # an older project's shapes: BACKLOG of 6 columns, DECISIONS `Binds`, QUESTIONS' three sections, a plain view
    "AGENTS.md": "# Agents\n\nRead the docs.\n",
    "docs/BACKLOG.md": ("# Backlog\n\n| # | Batch | Area | Status | Waits for | Spec |\n|---|---|---|---|---|---|\n"
                        "| 1 | `alpha` Alpha does a thing | ui | ready | nothing | - |\n"
                        "| 2 | `beta` Beta, later | ui | ready | `alpha` | - |\n"),
    "docs/ROADMAP.md": ("# Roadmap\n\n## The plain view\n\n| # | Feature | Batches | Left | State | Lands |\n"
                        "|---|---|---|---|---|---|\n| 1 | Alpha and beta: one thing | `alpha`, `beta` | 2 | ready | 11-23 |\n"),
    "docs/DECISIONS.md": ("# Decisions\n\n## Data\n\n| # | Decision | Binds |\n|---|---|---|\n| 4 | Use X | `alpha` |\n"
                          "| 5 | Use Y |\n"),  # no `Binds` cell
    "docs/QUESTIONS.md": ("# Q\n\n## Known red tests\n\n| Test | What happens | Status |\n|---|---|---|\n| `t` | fails | red |\n\n"
                          "## Follow-ups\n\n- **Tidy it** (2026-11-21, `beta`): later.\n  continued here\n\n"
                          "## Small questions and the choices taken\n\n- **Port?** (lane x): 8080\n"),
}


def front(data):
    """A note's properties (one `key: <json>` line each, a key YAML 1.1 reads as a boolean quoted) and its body."""
    head, _, body = data.decode("utf-8")[4:].partition("\n---\n")
    props = {}
    for line in head.splitlines():
        k, _, v = line.partition(": ")
        props[json.loads(k) if k.startswith('"') else k] = v if k == "rev" else json.loads(v)
    return props, body


def made(files, **more):
    b = Build(files, "1234abcd", built="2026-01-02 10:00", **more)
    b.lost = b.run(lambda b: views.build(b, STYLE))
    return b


class Notes(unittest.TestCase):
    def build(self, files=FILES, **more):
        self.b = made(files, **more)
        return self.b

    def front(self, rel):
        return front(self.b.out[rel])

    def text(self, rel):
        return self.b.out[rel].decode("utf-8")

    def names(self, folder):
        return sorted(r.rsplit("/", 1)[1] for r in self.b.out if r.rsplit("/", 1)[0] == folder)

    def batches(self):
        return {n[:-3]: self.front(f"batches/{n}")[0] for n in self.names("batches")}

    def test_every_shape_of_this_kit_parses_and_every_link_names_a_note(self):
        b = self.build()
        self.assertEqual((b.miss, b.lost), ([], []))
        a, body = self.front("batches/alpha.md")
        self.assertEqual((a["status"], a["order"], a["title"], a["status_text"], a["theme"], a["mark"]),
                         ("3 Planned, can start", 1, "Alpha does a thing", "ready", "1. Review tour", "ready"))
        self.assertEqual((a["what"], a["try"], a["source"], a["rev"], len(a["source_hash"])),
                         ("a tour with `docs/HANDOVER.md`", "press `play`", "docs/specs/alpha.md", "1234abcd", 12))
        self.assertIn("[[docs/HANDOVER]]", body)
        self.assertIn("[[batches/beta]]", body)
        self.assertEqual(self.front("batches/beta.md")[0]["name"], "Beta does the later part")
        d1, body = self.front("decisions/D001.md")
        self.assertEqual((d1["number"], d1["reading"], d1["why"], d1["where"]), (1, True, "no cost", "`src/`"))
        self.assertIn("**Why:** no cost", body)
        self.assertEqual(self.front("decisions/D002.md")[0]["short"], "The bold lead is short.")
        self.assertEqual(self.names("decisions"), ["D001.md", "D002.md"])
        (ch,), (red,) = (self.names(f"questions/{k}") for k in ("choice", "red"))
        p = self.front(f"questions/choice/{ch}")[0]
        self.assertEqual((p["by"], p["for_owner"], p["batch"], p["who"]),
                         ("lane alpha", True, "[[batches/alpha]]", "taken by the building lane; the owner may overrule"))
        p = self.front(f"questions/red/{red}")[0]
        self.assertEqual((p["kind"], p["date"], p["batches"]), ("red", "2026-11-20", ["[[batches/alpha]]"]))
        m, body = self.front("merges/2026-11-23 1926 old.md")
        self.assertEqual((m["sha"], m["batch"], m["up"], m["date"]), ("185a7f18", "[[batches/old]]", "no, docs only",
                                                                       "2026-11-23T19:26"))
        self.assertIn("**What:** one clause", body)
        self.assertIn("`docs/gone.md`", self.text("docs/HANDOVER.md"))
        self.assertIn("[[docs/HANDOVER#3. The plan]]", self.text("AGENTS.md"))

    def test_every_status_label_its_waits_and_a_batchs_try(self):
        self.build()
        st = self.batches()
        want = {"alpha": "3 Planned, can start", "beta": "1 Needs planning", "conn-1": "3 Planned, can start",
                "conn-2": "2 Planned, waits", "held": "Parked", "build": "4 Building", "rev": "5 In review",
                "gone": "Merged", "old": "Merged"}
        self.assertEqual({k: st[k]["status"] for k in want}, want)
        self.assertEqual(set(x["status"] for x in st.values()), STATUS)
        self.assertEqual((st["conn-2"]["waits_on"], "waits_on" in st["alpha"]), ("conn-1", False))
        self.assertEqual((st["gone"]["merged"], st["old"]["merged"], st["old"]["sha"]), ("2026-11-20", "2026-11-23T19:26",
                                                                                         "185a7f18"))
        # a merged batch's Try: its MERGES entry's, then its spec's; an open one's: its spec's, then the ROADMAP's
        self.assertEqual((st["old"]["try"], st["beta"]["try"], st["alpha"]["try"]), ("open it", "open beta", "press `play`"))
        self.assertTrue(all("\n" not in str(v) for x in st.values() for v in x.values()))

    def test_the_hub_the_views_and_the_docs_note(self):
        self.build()
        body = self.text("index.md").split("---\n", 2)[2]
        top = body.splitlines()
        self.assertTrue(top[0] == "# index" and top[2].startswith("> [!info] rev 1234abcd · built "), top[:3])
        every = next(l for l in body.splitlines() if l.startswith("Every view: "))
        for b in ("Batches", "Features", "Decisions", "Questions", "Merges"):
            self.assertIn(f"[[{b}.base]]", every)
        self.assertTrue(every.endswith(" · [[Docs]] · [[Graph]]"))
        at = [body.index(x) for x in (every, "![[Now]]", "![[Batches.base#Next up]]", "![[Batches.base#Merged + preview]]")]
        self.assertEqual(at, sorted(at))
        base = self.text("views/Batches.base")
        views_of = {x["name"]: x for x in bases.load(base)["views"]}
        self.assertEqual(set(views_of), {"Board", "Next up", "By landing day", "By status", "Merged + preview", "By feature"})
        self.assertEqual((views_of["Board"]["type"], views_of["By landing day"]["groupBy"]["property"]), ("kanban", "note.lands"))
        self.assertIn(views_of["Board"]["groupBy"]["property"].removeprefix("formula."), bases.load(base)["formulas"])
        self.assertIn('file.hasTag("vault/batch")', base)
        self.assertIn("name: For the owner\n", self.text("views/Questions.base"))
        self.assertIn("note.why", self.text("views/Decisions.base"))
        props, body = self.front("views/Docs.md")
        self.assertEqual(props["tags"], ["vault/docs"])
        self.assertEqual(re.findall(r"^- \[\[(.+?)\]\]$", body, re.M),
                         ["AGENTS", "docs/BACKLOG", "docs/DECISIONS", "docs/HANDOVER", "docs/MERGES", "docs/QUESTIONS",
                          "docs/ROADMAP", "docs/reports/r1"])
        self.assertIn("## Colours", self.text("views/Graph.md"))

    def test_an_older_projects_shapes_parse_too(self):
        b = self.build(OLD)
        self.assertEqual((b.miss, b.lost), ([], []))
        f, _ = self.front("features/F01 Alpha and beta one thing.md")
        self.assertEqual((f["batches"], f["open"]), (["[[batches/alpha]]", "[[batches/beta]]"], True))
        self.assertEqual(self.front("batches/beta.md")[0]["feature"], "[[F01 Alpha and beta one thing]]")
        self.assertEqual(self.front("decisions/D004.md")[0]["binds"], ["[[batches/alpha]]"])
        self.assertEqual(self.front("decisions/D005.md")[0].get("binds", []), [])
        kinds = {r.split("/")[1]: self.front(r)[0] for r in b.out if r.startswith("questions/")}
        self.assertEqual(sorted(kinds), ["choice", "follow-up", "red"])
        self.assertEqual((kinds["follow-up"]["by"], kinds["choice"]["by"]), ("2026-11-21, beta", "lane x"))

    def test_a_question_is_the_owners_by_the_words_or_the_name_in_it(self):
        for who, names, want in (("Sam", (), False), ("Sam", ["Sam", "Al"], True), ("Sam", "Sam", True), ("a guest", "Sam", False), ("a guest", [""], False), ("sample", ["Sam"], False), ("for the owner", (), True)):
            with self.subTest(who=who, names=names):
                row = OLD["docs/QUESTIONS.md"].replace("(lane x): 8080", f"(lane x; {who}): 8080")
                b = self.build({**OLD, "docs/QUESTIONS.md": row}, names=names)
                (rel,) = (r for r in b.out if r.startswith("questions/choice/"))
                self.assertEqual(self.front(rel)[0]["for_owner"], want)

    def test_a_changed_shape_is_a_miss(self):
        for doc, old, new in (("docs/BACKLOG.md", "| 3 | `conn-1`", "| x | `conn-1`"),
                              ("docs/DECISIONS.md", "| 2 |", "| two |"),
                              ("docs/QUESTIONS.md", "## Open questions", "## Questions we have")):
            with self.subTest(doc=doc):
                b = self.build({**FILES, doc: FILES[doc].replace(old, new)})
                self.assertTrue(b.miss)

    def test_a_big_doc_is_split_and_a_link_names_its_part(self):
        big = "# Big\n\nThe top.\n\n## 1. One\n\n" + "a line of the first part\n" * 2200 + "\n## 2. Two\n\nThe end.\n"
        report = "# Reports\n\n## `alpha`: the tour\n\n" + "a line of the report\n" * 2800
        more = {"docs/BIG.md": big, "docs/HANDOVER.md": FILES["docs/HANDOVER.md"] + "\nRead `docs/BIG.md#1`.\n",
                "docs/reports/big.md": report}
        b = self.build({**FILES, **more})
        self.assertEqual((b.miss, b.lost), ([], []))
        one = part_name("docs/BIG.md", "1. One")
        self.assertIn(f"docs/BIG/{one}.md", b.out)
        self.assertIn(f"- [[{one}]]", self.text("docs/BIG.md"))
        self.assertIn(f"[[{one}]]", self.text("docs/HANDOVER.md"))
        a, body = self.front("batches/alpha.md")  # a big report's part that starts with the id is its report
        part = f"[[{part_name('docs/reports/big.md', '`alpha`: the tour')}]]"
        self.assertEqual((a["report"], f"**Report:** {part}" in body), ([part], True))

    def test_a_key_yaml_1_1_reads_as_a_boolean_is_quoted(self):
        text = note_bytes({"no": 1, "On": "x", "rev": "abc", "why": "", "where": "y"}, "Body").decode("utf-8")
        self.assertEqual(text, '---\n"no": 1\n"On": "x"\nrev: abc\nwhere: "y"\n---\nBody\n')

    def test_docs_in_a_folder_of_another_name_are_linked_and_named_as_they_are(self):
        big = "# Big\n\n## 1. One\n\n" + "a line of the first part\n" * 2200
        files = {k: v.replace("docs/", "notes/") for k, v in {**FILES, "docs/BIG.md": big}.items()}
        files["docs/MERGES.md"] += "- **From:** `notes/HANDOVER.md#3`, `notes/gone.md`\n"
        b = self.build(files, folder="notes/", hist={"merge": {"185a7f18": {"files": ["docs/HANDOVER.md", "notes/HANDOVER.md", "notes/gone.md"], "base": None, "ids": []}}})
        self.assertEqual((b.miss, b.lost), ([], []))
        p, body = self.front("batches/alpha.md")
        self.assertEqual((p["source"], p["spec"]), ("notes/specs/alpha.md", "notes/specs/alpha.md"))
        self.assertIn("[[docs/HANDOVER]]", body)
        self.assertIn("`notes/gone.md`", self.text("docs/HANDOVER.md"))
        self.assertIn("Split from `notes/BIG.md`", self.text("docs/BIG.md"))
        self.assertIn("[[docs/BACKLOG]]", self.front("batches/gone.md")[0]["read_from"])
        old, body = self.front("batches/old.md")
        self.assertEqual((old["from"], old["docs"], old["files"]), (["[[docs/HANDOVER]]", "`notes/gone.md`"], ["[[docs/HANDOVER]]"], ["docs/HANDOVER.md", "notes/HANDOVER.md", "notes/gone.md"]))  # one more folder `docs/` is not that of the notes
        self.assertIn("**From:** [[docs/HANDOVER]], `notes/gone.md`", body)

    def test_what_a_preview_runs_is_marked_and_a_branch_without_a_batch_gets_a_note(self):
        self.build(preview={"alpha": "aaaa1111", "tmp/x": "bbbb2222", "old": "cccc3333"})
        got = {r: self.front(r)[0] for r in ("batches/alpha.md", "batches/old.md", "preview/tmp-x.md")}
        self.assertEqual([(p.get("where"), p.get("preview"), p.get("sha")) for p in got.values()],
                         [("preview", True, "aaaa1111"), ("main", None, "185a7f18"), ("preview", True, "bbbb2222")])

    def test_the_hub_names_on_top_what_needs_somebody(self):
        hub = self.build().out["index.md"]
        self.assertEqual(views.warned(hub, [], []), hub)
        said = views.warned(hub, ["docs/HANDOVER.md"], ["a", "b"]).decode("utf-8")
        self.assertIn("> [!warning] 1 note with words of yours waits for you: [[docs/HANDOVER]]. ", said)
        self.assertIn("> [!warning] 2 rows of the docs cannot be read", said)
        self.assertLess(said.rindex("[!warning]"), said.index("[!info] rev "))
