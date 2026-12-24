"""Lines of a log as notes: what is an event, its properties, and what the notes and their list hold."""
import unittest
from pathlib import Path
from unittest import mock

from vault import logs
from vault.tests.test_notes import front, made

LOG = """# The coordinator's log

Prose about the log is not an event.

- 2026-11-26 18:49 GATE verdict=GREEN sha=00c389b5 seconds=241 parts="unit 4774/0, docs 51/1" #ci
- 2026-11-26 18:50 SPAWN: `alpha` builder model=p/m minutes=12.5 cached=true
  the first line of its body
  and the second
2026-11-26 19:02 a line with no type and a [[docs/HANDOVER]] link
- 2026-11-26 19:03 DONE `alpha` type=wrong date=wrong
```
2026-11-26 19:04 IN-FENCE not an event
```
"""


class Parse(unittest.TestCase):
    def test_an_event_line_and_its_fields(self):
        events, misses = logs.read(LOG)
        self.assertEqual(misses, [])
        self.assertEqual([e["word"].lower() for e in events], ["gate", "spawn", "note", "done"])
        gate, spawn, plain, done = events
        self.assertEqual(gate["props"], {"verdict": "GREEN", "sha": "00c389b5", "seconds": 241, "parts": "unit 4774/0, docs 51/1"})
        self.assertEqual(gate["tags"], ["ci"])
        self.assertEqual((spawn["day"], spawn["date"], spawn["ids"]), ("2026-11-26", "2026-11-26 18:50", ["alpha"]))
        self.assertEqual(spawn["props"], {"model": "p/m", "minutes": 12.5, "cached": True})
        self.assertEqual(spawn["more"], ["the first line of its body", "and the second"])
        self.assertTrue(plain["text"].startswith("a line with no type"))
        self.assertEqual(done["props"], {}, "the build's own keys (type, date) stay text")

    def test_a_dated_line_off_the_shape_is_a_miss(self):
        _, misses = logs.read("- 2026-11-26: colon after the date\n2026-13-01 10:00 X month 13\n"
                                       "2026-11-26 25:00 HOUR no\n2026-11-26\n# 2026-11-26 a heading is not one\n")
        self.assertEqual([n for n, _ in misses], [1, 2, 3, 4])

    def test_the_readme_examples_read_as_it_says(self):
        text = (Path(logs.__file__).parent / "README.md").read_text(encoding="utf-8")
        events, misses = logs.read(text.split("## Logs", 1)[1].split("```", 2)[1])
        self.assertEqual((misses, [e["word"] for e in events]), ([], ["GATE", "SPAWN"]))
        self.assertEqual(events[1]["more"], ["an indented line right under an event is its body"])

    def test_an_all_digit_sha_stays_text_and_a_leading_zero_too(self):
        (e,), _ = logs.read("2026-11-26 GATE sha=12345678 n=007 x=1.5.\n")
        self.assertEqual(e["props"], {"sha": "12345678", "n": "007", "x": 1.5})
        self.assertEqual(e["date"], "2026-11-26")


DOCS = {"AGENTS.md": "# Agents\n",
        "docs/BACKLOG.md": "# Backlog\n\n| # | Batch | Status | What |\n|---|---|---|---|\n| 1 | `alpha` The first | ready | a thing |\n"}


class Notes(unittest.TestCase):
    def build(self, *local, **docs):
        self.b = made({**DOCS, **docs}, local=[(".work/log/chief.md", text) for text in local])
        return [r for r in self.b.out if r.startswith("log/chief/")]

    def text(self, rel):
        return self.b.out[rel].decode("utf-8")

    def test_one_note_per_event_an_index_and_the_views(self):
        notes = self.build(LOG)
        self.assertEqual((len(notes), self.b.log_count, self.b.miss, self.b.log_miss), (4, {"chief": 4}, [], []))
        at = next(r for r in notes if "-spawn-" in r)
        spawn, body = front(self.b.out[at])
        self.assertEqual((spawn["type"], spawn["date"], spawn["day"], spawn["log"]), ("spawn", "2026-11-26 18:50", "2026-11-26", "chief"))
        self.assertEqual((spawn["batches"], spawn["minutes"], spawn["cached"]), (["alpha"], 12.5, True))
        self.assertIn("[[batches/alpha]]", body)
        self.assertIn("4 events", self.text("log/chief.md"))
        self.assertIn("| gate | 1 | 2026-11-26 18:49 |", self.text("log/chief.md"))
        self.assertIn("[[log/chief]] (4 events)", self.text("index.md"))
        self.assertIn("[[Logs.base]]", self.text("index.md"))
        for part in ('file.inFolder("log")', "'note.type == \"red\"'"):
            self.assertIn(part, self.text("views/Logs.base"))

    def test_without_a_log_there_is_no_trace_of_one(self):
        self.build()
        self.assertEqual([r for r in self.b.out if r.startswith("log/") or "Logs" in r], [])

    def test_a_bad_line_of_a_local_log_is_counted_and_one_in_git_is_a_miss(self):
        self.build(LOG + "2026-11-26: off the shape\n")
        self.assertEqual((self.b.miss, len(self.b.log_miss)), ([], 1))
        self.assertIn("## Not events (1)", self.text("log/chief.md"))
        self.build(**{"docs/log/research/sources.md": "- 2026-11-26 SOURCE a paper url=https://x.example\n2026-11-31 bad day\n"})
        self.assertEqual([m.split(": ")[0] for m in self.b.miss], ["docs/log/research/sources.md:2"])
        self.assertIn("log/research-sources.md", self.b.out)

    def test_an_added_line_changes_its_note_the_list_and_the_hub_only(self):
        self.build(LOG)
        before = self.b.out
        self.build(LOG + "- 2026-11-27 09:00 DEPLOY v2 version=2.10\n")
        new = [r for r, data in self.b.out.items() if before.get(r) != data]
        self.assertEqual([r.split("-deploy-")[0] for r in new], ["log/chief/2026-11-27-0900", "log/chief.md", "index.md"])
        self.assertEqual(front(self.b.out[new[0]])[0]["version"], "2.10")

    def test_the_cap_keeps_the_newest(self):
        lines = "".join(f"- 2026-11-01 {i // 60:02d}:{i % 60:02d} TICK n={i}\n" for i in range(30))
        with mock.patch.object(logs, "KEEP", 10):
            notes = self.build(lines)
        self.assertEqual((self.b.log_count, len(notes), front(self.b.out[min(notes)])[0]["n"]), ({"chief": 30}, 10, 20))
