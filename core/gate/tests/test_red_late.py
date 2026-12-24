"""A red noted after a gate was planned: that gate did not look at it, so its green says nothing of it."""
import json
import unittest
from unittest import mock

from reds import Reds
from test_gate import gate, gate_base, gate_ship


class RedLate(Reds):
    def test_an_old_red_noted_after_the_plan_is_not_known(self):
        """It is red at the base too, so it does not count as open against the gate: only the reds the plan saw tell."""
        self.repo.git("checkout", "-q", "main")
        self.repo.commit("breaks unit", {"lib/b.py": "BAD"})
        self.repo.git("checkout", "-q", "-B", "lane")
        self.unit["rerun"] = self.unit["cmd"] + " {file}"
        sha = self.repo.commit("lane", {"lib/c.py": "1"})
        path = self.out / f"{sha[:8]}.json"
        with mock.patch.object(gate_base, "unfit", lambda *a: ""):
            plan = gate.build_plan(self.config, sha, "main", None, None)
            self.assertEqual(self.gate(sha, only=["unit"]), "KNOWN-RED")
            self.assertEqual((gate.do_run(self.config, plan, False)["verdict"], self.passes(sha)), ("GREEN", False))
            for mode, words in (("auto", f"kit gate run {sha[:8]}` again"), ("all", f"kit gate run {sha[:8]} --all` again")):
                result = {**json.loads(path.read_text(encoding="utf-8")), "mode": mode}  # the gate that ends it
                self.assertIn(words, gate_ship.over(self.out, sha, result))
            self.assertEqual((self.gate(sha), self.passes(sha)), ("KNOWN-RED", True))

    def test_a_red_noted_below_after_the_gate_was_planned(self):
        """The gate of the tip could not see it. `ship` asks for one more, which does; a red closed since holds nobody up."""
        self.repo.git("update-ref", "refs/remotes/origin/main", "main")
        self.repo.git("checkout", "-q", "main")
        below, tip = self.repo.commit("below", {"lib/b.py": "2"}), self.repo.commit("tip", {"src/a.py": "2"})
        path = self.out / f"{tip[:8]}.json"

        def run(which: str) -> None:
            if which == "the red below is noted":
                self.red.touch()
            sha, how, want = ((tip, {}, "GREEN") if which == "the tip's gate" else
                              (below, {"only": ["unit"]}, "NEW-RED" if self.red.exists() else "GREEN"))
            self.config["cache"] = which == "the tip's gate"  # below, `red.txt` alone changes: no stored green there
            self.assertEqual(self.gate(sha, "origin/main", **how), want)
            self.red.unlink(missing_ok=True)

        late, closed = "the red below is noted", "it passes there"
        for name, steps, want in (
                ("none", ["the tip's gate"], ""), ("a late one", [late], "after"), ("closed again", [closed], ""),
                ("late, then the tip's gate again", [late, "the tip's gate"], ""),
                ("the one it knew closed, another late: as many as before", [closed, late], "after"),
                ("a result of an older `core/gate`", ["the tip's gate", "no `below`"], "does not say"),
                ("the same, and nothing open below", [closed], "")):
            with self.subTest(name):
                for step in steps:
                    if step == "no `below`":
                        path.write_text(json.dumps({k: v for k, v in json.loads(path.read_text(encoding="utf-8")).items()
                                                    if k != "below"}), encoding="utf-8")
                    else:
                        run(step)
                line = gate_ship.not_ready(tip, self.main, json.loads(path.read_text(encoding="utf-8")), self.config, None)
                self.assertEqual([w in line for w in ("NOT-GREEN", want, below[:8], "unit", f"kit gate run {tip[:8]} --base")]
                                 if want else line, [True] * 5 if want else "", line)
                every = {**json.loads(path.read_text(encoding="utf-8")), "mode": "all"}  # the plain one would ask for `--all`
                self.assertEqual(f"kit gate run {tip[:8]} --all --base" in gate_ship.not_ready(
                    tip, self.main, every, self.config, None), bool(want))


if __name__ == "__main__":
    unittest.main()
