"""`gate_flow.py`: a day's gates, waits, merges and reds read from the results; a sha counts once, a STOPPED gate
never, and READY to merged runs from a branch's first passing gate to its merge."""
import json
import sys
import unittest

from test_gate import Base, Repo, core

sys.path.insert(0, str(core.HERE))
import gate_flow  # noqa: E402

DAY = 1_800_000_000 - 1_800_000_000 % gate_flow.DAY_S  # a UTC midnight; the tests read days at offset 0


class Flow(Base):
    def result(self, name: str, sha: str, at: float, verdict: str = "GREEN", mode: str = "auto", **more) -> None:
        out = core.out_dir(self.config)
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{name}.json").write_text(json.dumps({"sha": sha, "at": at, "seconds": 600, "verdict": verdict,
                                                      "mode": mode, **more}), encoding="utf-8")

    def test_read(self):
        self.result("aaaaaaaa", "a" * 40, DAY + 100, queued_s=120)
        self.result("aaaaaaaa.only", "a" * 40, DAY + 200, verdict="NEW-RED", mode="only")
        self.result("bbbbbbbb.only", "b" * 40, DAY + 300, mode="only")
        self.result("cccccccc", "c" * 40, DAY + 400, verdict="STOPPED")
        self.result("dddddddd", "d" * 40, DAY + 500, verdict="NEW-RED", parts=[
            {"name": "e2e", "new": [{"id": "x"}, {"id": "y"}], "old": [{"id": "z"}], "capped": {"stopped": 5}},
            {"name": "unit"}])
        (core.out_dir(self.config) / "known-reds.json").write_text("[]", encoding="utf-8")
        got = {g["sha"][0]: g for g in gate_flow.read(core.out_dir(self.config), {"e2e"})}
        for name, sha, want in (
                ("the whole run, not its --only", "a", {"verdict": "GREEN", "wait": 120, "min": 10.0}),
                ("an --only run with no whole run", "b", {"mode": "only", "wait": None}),
                ("a capped part: one gate, its reds counted", "d", {"heavy": True, "new": 2, "old": 1})):
            with self.subTest(name):
                self.assertEqual({k: got[sha][k] for k in want}, want)
        self.assertEqual(sorted(got), ["a", "b", "d"])

    def test_the_table(self):
        repo = Repo(self.main)
        repo.commit("root", {"x.py": "1"})
        repo.git("checkout", "-q", "-b", "lane")
        head = repo.commit("lane", {"x.py": "2"})
        repo.git("checkout", "-q", "main")
        repo.git("merge", "-q", "--no-ff", "-m", "merge", "lane")
        merge_at = int(repo.git("log", "-1", "--format=%ct", "main").strip())
        self.result(head[:8], head, merge_at - 1800, queued_s=60, parts=[{"name": "e2e", "new": [{"id": "x"}]}])
        self.result("eeeeeeee", "e" * 40, merge_at - 600, verdict="NEW-RED", queued_s=180)
        config = {**self.config, "parts": [{"name": "e2e", "heavy": True}]}
        lines = gate_flow.table(config, merge_at + 60, 1, tz=0)
        self.assertEqual(lines[0], gate_flow.HEAD)
        self.assertEqual(sum(int(line.split()[1]) for line in lines[1:-1]), 2, lines)  # midnight may split the day
        everything = lines[-1].split()
        self.assertEqual(everything, ["all", "2", "2.0", "1", "10.0", "10.0", "30.0", "30.0", "0", "0/1", "1", "0"])


if __name__ == "__main__":
    unittest.main()
