"""A red ends only when a later run of its commit runs its part, with the files red in it, and that passes. Until then each
gate of the commit runs the part whole, and no green counts."""
import shutil
import sys
import time
import unittest

from reds import Reds
from test_gate import core, gate

gate_cache = sys.modules["gate_cache"]


class Red(Reds):
    def test_no_gate_that_leaves_the_red_part_out_ends_it(self):
        everything = ["unit", "lint"]
        for name, files, runs in (
                ("the part is off in the plan", {"lib/b.py": "2"}, [({}, "GREEN"), ({"only": ["unit"]}, "NEW-RED")]),
                ("--all, then the plain gate", {"lib/b.py": "2"}, [({"parts": everything}, "NEW-RED")]),
                ("its red file is not in the pick", {"src/a.py": "2"},
                 [({}, "GREEN"), ({"only": ["tests/t_b.py"]}, "NEW-RED")]),
                ("a base inside the batch", {"lib/b.py": "2"}, [({"parts": everything}, "NEW-RED")])):
            with self.subTest(name):
                self.red.touch()
                shutil.rmtree(self.out / "cache", ignore_errors=True)
                self.repo.git("checkout", "-q", "-B", "lane", "main")
                below = self.repo.commit(name, files)
                sha = self.repo.commit("docs", {"docs/x.md": name})
                for how, said in runs:
                    self.assertEqual(self.gate(sha, **how), said)
                self.assertFalse(self.passes(sha))
                base = below if name == "a base inside the batch" else "main"
                for _ in "12":  # and the next one
                    self.assertEqual((self.gate(sha, base), self.whole()), ("NEW-RED", True))
                    self.assertFalse(self.passes(sha))
                self.red.unlink()
                self.assertEqual((self.gate(sha, base), self.whole(), self.passes(sha)), ("GREEN", True, True))
                plan = gate.build_plan(self.config, sha, base, None, None)  # it is over: the plan is the diff's again
                self.assertNotIn("open_red", str(plan["parts"]))

    def test_what_ends_a_red_and_what_does_not(self):
        sha = self.repo.commit("lib", {"lib/b.py": "2"})
        self.assertEqual((self.gate(sha), self.passes(sha)), ("GREEN", True))
        self.red.touch()
        self.assertEqual(self.gate(sha, only=["tests/t_b.py"]), "NEW-RED")
        self.red.unlink()
        is_open = lambda: bool(core.opened(self.config, sha))
        for name, how, still in (("another file", {"only": ["tests/t_a.py"]}, True), ("the file", {"only": ["tests/t_b.py"]}, False)):
            with self.subTest(name):
                self.assertEqual((self.gate(sha, **how), is_open(), self.passes(sha)), ("GREEN", still, False))
        self.assertEqual((self.gate(sha), self.passes(sha)), ("GREEN", True))  # the older green began before the red

    def test_a_line_that_cannot_be_read_is_open_and_hides_no_later_one(self):
        """A gate killed while it wrote, or a full disk, left half a line."""
        sha = self.repo.commit("lib", {"lib/b.py": "2"})
        path = self.out / f"{sha[:8]}.red"
        self.assertEqual(self.gate(sha), "GREEN")
        path.write_bytes(b'{"sha": "' + sha.encode())
        self.assertFalse(self.passes(sha))
        self.red.touch()
        self.assertEqual(self.gate(sha, only=["unit"]), "NEW-RED")
        self.assertEqual([(e["part"], e["open"]) for e in core.reds(path)], [(None, True), ("unit", True)])
        self.red.unlink()
        self.assertEqual((self.gate(sha), self.whole(), self.passes(sha)), ("GREEN", True, True))
        self.assertEqual(len(core.reds(path)), 2)

    def test_a_part_that_is_gone_or_left_out_ends_nothing(self):
        sha = self.repo.commit("lib", {"lib/b.py": "2"})
        self.red.touch()
        self.assertEqual(self.gate(sha, parts=["unit"]), "NEW-RED")
        unit, lint = self.config["parts"]
        for name, change, says in (
                ("gone", {"parts": [lint]}, "name the part again"), ("no part at all", {"parts": []}, "name the part again"),
                ("on a machine left out", {"parts": [{**unit, "host": "far"}, lint], "no_remote": True}, "without --no-remote"),
                ("on a machine this one does not know", {"parts": [{**unit, "remote": True}, lint]}, "the owner names its `remote`"),
                ("there", {}, "")):
            with self.subTest(name):
                plan = gate.build_plan({**self.config, **change}, sha, "main", None, None)
                said = plan.get("blocked", "")
                self.assertEqual((bool(said), says in said, "a new commit" in said), (bool(says), True, bool(says)), said)
                self.assertEqual("without --no-remote" in said, "without --no-remote" in says, said)
        self.config["parts"] = [lint]
        self.assertEqual((self.gate(sha), self.passes(sha)), ("GREEN", False))

    def test_a_split_part_and_a_blind_test(self):
        """By hand-made results: the parts ran on other machines. A share's red is its part's; every share must pass."""
        sha = self.repo.commit("lib", {"lib/b.py": "2"})
        shares = [{"name": f"unit-{n}", "of": "unit", "runs": [[f"tests/t_{f}.py"]]} for n, f in (("one", "a"), ("two", "b"))]
        bad = [{"id": "t::b", "file": "tests/t_b.py"}]
        ok = [{"name": p["name"], "of": "unit", "passed": 1, "failed": 0} for p in shares]
        red = {**ok[1], "failed": 1, "reds": bad, "new": bad}
        blind = {"unsure": [], "ids": [{"suite": "s", "id": "t::c", "reasons": {"unit": "", "far": ""}, "listed": False, "red": True}]}
        self.out.mkdir(parents=True)

        def note(parts, planned=shares, found=None):
            result = {"sha": sha, "at": time.time(), "verdict": "", "parts": parts, "blind": found}
            gate_cache.note(self.config, result, planned, core.reds(self.out / f"{sha[:8]}.red"))
            return [e["part"] for e in core.opened(self.config, sha)]
        for name, args, want in (
                ("a red share", ([ok[0], red],), ["unit"]), ("only one share ran", ([ok[0]],), ["unit"]),
                ("one waited", ([ok[0], {**ok[1], "waited": "x"}],), ["unit"]),
                ("the red share first, a green one last: both lines", ([red, ok[0]], shares[::-1]), ["unit", "unit"]),
                ("both passed", (ok,), []),
                ("blind", (ok, shares, blind), ["unit", "far"]),
                ("blind, of a file this base leaves out", (ok, shares, {**blind, "ids": [{**blind["ids"][0], "red": False}]}),
                 ["unit", "far"]),
                ("a suite that cannot tell", (ok, shares, {"unsure": ["s"], "ids": []}), ["unit", "far"]),
                ("it runs somewhere", ([*ok, {"name": "far", "passed": 1, "failed": 0}], [*shares, {"name": "far"}],
                                       {"unsure": [], "ids": []}), [])):
            with self.subTest(name):
                self.assertEqual(note(*args), want)
                if name == "a red share":
                    plan = gate.build_plan(self.config, sha, "main", None, None)
                    self.assertEqual([p["name"] for p in plan["parts"]], ["unit", "lint"])


if __name__ == "__main__":
    unittest.main()
