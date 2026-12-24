"""What ships is a range: a red noted in a commit below is looked at by each gate above it."""
import json
import time
import unittest
from unittest import mock

from reds import Reds
from test_gate import core, gate, gate_base, gate_ship


class RedBelow(Reds):
    def test_a_red_of_a_commit_below_is_looked_at_again(self):
        """What ships is a range: `unit` is red by `lib/b.py`, which its `paths` do not name, and that was noted one commit
        below. The result here decides; the line below stays as it is."""
        root, there, everything = self.repo.git("rev-parse", "main"), "refs/remotes/origin/main", ["unit", "lint"]
        self.repo.git("update-ref", there, root)
        self.unit["rerun"] = self.unit["cmd"] + " {file}"
        self.repo.git("checkout", "-q", "main")
        self.repo.commit("breaks unit", {"lib/b.py": "BAD"})
        self.repo.git("checkout", "-q", "-B", "lane")
        below = self.repo.commit("lane", {"lib/c.py": "1"})
        with mock.patch.object(gate_base, "unfit", lambda *a: ""):
            self.assertEqual(self.gate(below, parts=everything), "KNOWN-RED")  # an old red: the merge takes it
        path = self.out / f"{below[:8]}.red"
        noted = path.read_bytes()
        self.repo.git("checkout", "-q", "-B", "beside", root)  # a green `unit` on the same inputs, stored after that red
        self.assertEqual(self.gate(self.repo.commit("beside", {"docs/y.md": "1"}), parts=everything), "GREEN")
        self.repo.git("checkout", "-q", "main")
        self.repo.git("merge", "-q", "--no-ff", "-m", "merge", "lane")
        merge = self.repo.git("rev-parse", "HEAD")
        self.repo.git("checkout", "-q", "-B", "top", below)
        top, mended = self.repo.commit("on top", {"docs/x.md": "1"}), self.repo.commit("mended", {"lib/b.py": "2"})
        for name, sha, how, want in (("the merge of its lane", merge, {}, "NEW-RED"), ("a commit on top", top, {}, "NEW-RED"),
                                     ("by --all", top, {"parts": everything}, "NEW-RED"),
                                     ("mended by the next one", mended, {}, "GREEN")):
            with self.subTest(name):
                if sha != merge:  # else `below` is on `main`, and its red an old one there
                    self.repo.git("branch", "-q", "-f", "main", root)
                ran = len(self.ran())
                self.assertEqual((self.gate(sha, there, **how), self.passes(sha)), (want, want == "GREEN"))
                self.assertEqual("tests/t_a.py tests/t_b.py" in self.ran()[ran:], True)
                self.assertEqual(path.read_bytes(), noted)
        self.assertEqual(len(self.ran()) - ran, 1)
        off = {"name": "unit", "off": True, "reason": core.UNTOUCHED}
        for name, change, line, runs, skips in (
                ("the part has another name now, and no commit says its parts: any may be it",
                 {"parts": [{**self.unit, "name": "unit2"}, self.config["parts"][1]]}, noted, ["unit2", "lint"], []),
                ("the part is gone", {"parts": [self.config["parts"][1]]}, noted, ["lint"], []),
                ("a line that cannot be read: every part that this machine can run",
                 {"parts": [*self.config["parts"], {**self.unit, "name": "far", "remote": True},
                            {**self.unit, "name": "box", "host": "box"}]}, noted[:20], ["unit", "lint"],
                 [{**off, "name": "far"}, {**off, "name": "box"}])):
            with self.subTest(name):
                for other in self.out.glob("*.red"):
                    other.unlink()
                path.write_bytes(line)
                plan = gate.build_plan({**self.config, **change}, mended, there, None, None)
                self.assertEqual(([p["name"] for p in plan["parts"]], plan["skipped"], plan["blocked"]), (runs, skips, ""))

    def test_a_red_below_is_held_against_its_part_and_the_new_ones(self):
        """`never`, which cannot pass here, was there before: for a red of `unit` it runs only when nothing else can be told."""
        never, there = {"name": "never", "cmd": "exit 1", "paths": ["native/*"]}, "refs/remotes/origin/main"
        unit, box = self.unit, {**self.unit, "name": "new", "host": "box"}
        unit2, ci = {**unit, "name": "unit2"}, lambda *parts: json.dumps({"parts": parts})
        self.repo.git("update-ref", there, "main")
        for name, then, now, more, runs in (
                ("the same parts", ci(unit, never), [unit, never], [], ["unit"]),
                ("renamed", ci(unit, never), [unit2, never], [], ["unit2"]),
                ("split, or its name taken by a new one", ci(unit, never), [unit, unit2, never], [], ["unit", "unit2"]),
                ("gone", ci(unit, never), [never], [], []),
                ("a new one of a machine that is not named here", ci(unit, never), [unit, box, never], [], ["unit"]),
                ("this machine's own file names one more", ci(unit), [unit], [never], ["unit"]),
                ("renamed in this machine's own file, named in no commit", ci(never), [never], [unit2], ["never", "unit2"]),
                ("its parts cannot be read, its own is there", "{", [unit, unit2, never], [], ["unit"]),
                ("its parts cannot be read, its own is gone", "{", [unit2, never], [], ["unit2", "never"])):
            with self.subTest(name):
                self.repo.git("checkout", "-q", "-B", "lane", "main")
                red = self.repo.commit("red", {".kit/ci.json": then})
                tip = self.repo.commit(name, {".kit/ci.json": ci(*now), "docs/x.md": name})
                self.out.mkdir(parents=True, exist_ok=True)
                path = self.out / f"{red[:8]}.red"
                path.write_text(json.dumps({"sha": red, "at": time.time(), "part": "unit", "files": ["tests/t_b.py"], "old": False}) + "\n",
                                encoding="utf-8")
                plan = gate.build_plan({**self.config, "parts": [*now, *more]}, tip, there, None, None)
                path.unlink()
                self.assertEqual([p["name"] for p in plan["parts"]], runs)

    def test_a_part_that_runs_anyway_looks_at_the_red_below(self):
        """Its `paths` run `unit` at the merge, but a pick, a stored green or a carry would leave out `t_b.py`, noted as red
        in the lane."""
        root, there, everything = self.repo.git("rev-parse", "main"), "refs/remotes/origin/main", ["unit", "lint"]
        self.repo.git("update-ref", there, root)
        whole = {**self.unit, "pick": None, "paths": ["src/*", "tests/*"]}
        for n, (name, unit, change, green) in enumerate((
                ("a pick", self.unit, "src/a.py", ""), ("a green of the same inputs", self.unit, "src/a.py", "beside"),
                ("a carry from below it, gated after it", whole, "tests/t_a.py", "root"))):
            with self.subTest(name):
                self.config["parts"][0] = unit
                self.repo.git("checkout", "-q", "-B", "main", root)
                beside = self.repo.commit(name, {change: f"# {n}"})
                self.repo.git("checkout", "-q", "-B", "lane", root)
                self.assertEqual(self.gate(self.repo.commit(name, {"lib/b.py": f"BAD {n}"}), only=["unit"]), "NEW-RED")
                if green:
                    self.assertEqual(self.gate(beside if green == "beside" else root, there, parts=everything), "GREEN")
                self.repo.git("checkout", "-q", "main")
                self.repo.git("merge", "-q", "--no-ff", "-m", "merge", "lane")
                merge = self.repo.git("rev-parse", "HEAD")
                self.assertEqual((self.gate(merge, there), self.passes(merge)), ("NEW-RED", False))
                result = json.loads((self.out / f"{merge[:8]}.json").read_text(encoding="utf-8"))
                self.assertIn("NEW-RED", gate_ship.not_ready(merge, self.main, result, self.config, None))
                mended, ran = self.repo.commit("mended", {"lib/b.py": f"good {n}"}), len(self.ran())
                self.assertEqual((self.gate(mended, there), self.passes(mended)), ("GREEN", True))
                self.assertEqual([("tests/t_b.py" in line) for line in self.ran()[ran:]], [True])


if __name__ == "__main__":
    unittest.main()
