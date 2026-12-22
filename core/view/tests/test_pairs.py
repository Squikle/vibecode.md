"""Every pair of records that `branch.state` can lay over each other, on the page and in the notes."""
import re
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]
from shop import Shop, ago  # noqa: E402
from view import now  # noqa: E402


class Pairs(Shop):
    def test_every_pair_of_records_gets_its_rows_and_its_note(self):
        """All that `branch.state` can lay over each other, in one project: a state with a stop, an end, a bad record."""
        old, stops, want = ago(hours=2), {}, {}
        whole = {"queued": {"tree": None}, "building": {}, "red": {"gate": 6}, "changes": {"review": "changes"}, "conflict": {"conflict": 1},
                 "checking": {"ready": ago(seconds=5)}, "gate-lost": {"ready": old}, "asking": {"review": "ready", "asks": ["test_a"]},
                 "mergeable": {"review": "ready"}, "merged": {"merged": 1}}
        rows = {"queued": {"In line"}, "mergeable": {"In line"}, "asking": {"Waits"}, "gate-lost": {"Stuck"}, "merged": {"Merged"}}
        cases = [(state, end) for state in whole for end in ("", "stopped", "dropped", "bad record")]
        cases += [("merged", end) for end in ("merged", "merged, its record bad", "ended, nobody knows how")]
        for n, (state, end) in enumerate(cases):
            bid, title, has, head = f"job{n}", f"Job {n} {state} {end}".strip(), whole[state], f"{n:08x}" + "a" * 32
            self.batch(bid, title, at=old, **{"tree": None} if "tree" in has else {})

            def put(name, **what):
                self.put(f".work/{bid}/{name}.json", {"id": bid, "head": head, "at": old, **what})
            if state not in ("queued", "building", "merged"):
                put("ready", base=head, round=1, needs_yes=has.get("asks", []), at=has.get("ready", old))
            if "review" in has:
                self.put(f".work/ci/{head[:8]}.json", {"sha": head, "at": datetime.now().timestamp() - 3600, "verdict": "GREEN", "mode": "auto"})
                put("review-1", n=1, verdict=has["review"])
            if "gate" in has:
                put("gate", exit=6, line="no part")
            if "conflict" in has:
                put("conflict", files=["a"])
            merged = {"merge": head, "by": "kit", "unreviewed": None, "after_error": None, "at": ago(seconds=9)}
            if "merged" in has:
                put("merged", **merged)
            want[title] = rows.get(state, {"Moving"})
            if end == "stopped":
                stops[bid] = {"mark": "-" if state in ("queued", "building") else head, "state": state, "why": "close failed twice: a folder is in use", "at": old}
                want[title] = {"Stuck"} | (rows[state] & {"Waits", "Merged"} if state in rows else set())
            elif end == "bad record":
                self.put(f".work/{bid}/{'merged' if state in ('queued', 'building', 'merged') else 'ready'}.json", "{")
                want[title] = {"Stuck"}
            elif end == "dropped":
                put("closed", **{"as": "dropped", "why": "not needed", "left": None, "at": ago(seconds=9)})
                want[title] = {"The rest"}
            elif end.startswith("merged"):
                put("closed", **{"as": "merged", "why": None, "left": None, "at": ago(seconds=9)}, merged=merged if end == "merged" else {})
                want[title] = {"Merged"} | ({"Stuck"} if end != "merged" else set())
                if end != "merged":
                    self.put(f".work/{bid}/merged.json", "{")
            elif end:
                self.put(f".work/{bid}/closed.json", "{")
                want[title] = {"Merged", "Stuck"}
        self.commit()
        self.put(".work/kit/state.json", {"mode": {}, "acts": {}, "stopped": stops, "last_ok": ago(), "last_error": None})
        self.world()
        with mock.patch.object(now, "ROWS", 99):
            self.view()
        parts, notes = re.split(r"^## (Waits|Moving|Stuck|In line|Merged|The rest)", self.page(), flags=re.M), self.notes()
        for title, sections in want.items():
            with self.subTest(title):
                found = {name for name, text in zip(parts[1::2], parts[2::2]) if title in text}
                self.assertEqual({"Moving" if x == "Stuck" and sections == {"Moving"} else x for x in found}, sections)
                first = notes[now.clean(title).replace("\\", "")].splitlines()[0]
                self.assertNotIn("Where it stands cannot be read", first)
                if title.endswith("merged stopped"):
                    for text in (first, next(x for x in self.page().splitlines() if title in x and "in use" in x)):
                        self.assertRegex(text, "main version.*a folder is in use")
                        self.assertNotIn("stopped", text.replace(title, ""))
        self.assertNotRegex(self.page(), "a record of|KeyError")


if __name__ == "__main__":
    unittest.main()
