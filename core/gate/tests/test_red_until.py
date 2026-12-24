"""How long a red of a commit below makes its part run: its cause is none of the part's inputs, so only a pass since, of the
very same files, stands for a run."""
import unittest

import no_ssh  # noqa: F401  (no test reaches another machine)
from reds import Reds

BOTH = "tests/t_a.py tests/t_b.py"


class RedUntil(Reds):
    def runs_until(self, *rows):
        root, there, both = self.repo.git("rev-parse", "main"), "refs/remotes/origin/main", BOTH
        self.repo.git("update-ref", there, root)
        for n, (name, unit, change, again) in enumerate(rows):
            self.config["parts"][0] = unit
            self.repo.git("checkout", "-q", "-B", "main", root)
            self.repo.git("checkout", "-q", "-B", "lane", root)
            below = self.repo.commit(name, {"lib/b.py": f"BAD {n}", change: f"# {n}"})
            self.assertEqual(self.gate(below, there, only=["unit"]), "NEW-RED")
            mended = self.repo.commit("mended", {"lib/b.py": f"good {n}"})
            other = self.repo.commit("other", {"lib/c.py": name})
            self.repo.git("checkout", "-q", "-B", "back", mended)
            back = self.repo.commit("the mending taken back", {"lib/b.py": f"BAD {n}"})
            self.repo.git("checkout", "-q", "-B", "lane", mended)
            docs = self.repo.commit("docs", {"docs/x.md": name})
            self.repo.git("checkout", "-q", "main")
            self.repo.git("merge", "-q", "--no-ff", "-m", "merge", "lane")
            merge = self.repo.git("rev-parse", "HEAD")
            for what, sha, want, runs in (
                    ("mended", mended, "GREEN", [both]), ("another file on top", other, "GREEN", [again]),
                    ("taken back", back, "NEW-RED", [again]),
                    ("the mended one again: that red dropped its green", mended, "GREEN", [both]),
                    ("and again", mended, "GREEN", []), ("documents on top", docs, "GREEN", [both]),
                    ("the merge", merge, "GREEN", []),
                    ("red below once more, then the merge", merge, "GREEN", [again]),
                    ("the merge again: only a gate that carried nothing is kept", merge, "GREEN", [] if again == both else [again])):
                with self.subTest(name, what=what):
                    if what.startswith("red below"):
                        self.red.touch()
                        self.config["cache"] = False
                        self.assertEqual(self.gate(below, there, only=["unit"]), "NEW-RED")
                        self.red.unlink()
                        self.config["cache"] = True
                    ran = len(self.ran())
                    self.assertEqual((self.gate(sha, there), self.passes(sha), self.ran()[ran:]), (want, want == "GREEN", runs))

    def test_a_part_that_its_paths_run_by_files(self):
        self.runs_until(("its paths run it, by files", {**self.unit, "pick": None}, "src/a.py", "tests/t_b.py"),
                        ("its paths run it, with a pick that misses the red file", self.unit, "src/a.py", "tests/t_b.py"))

    def test_a_part_that_runs_only_whole(self):
        plain = {k: v for k, v in self.unit.items() if k not in ("files_cmd", "pick")}
        self.runs_until(("its paths run it, only whole", plain, "src/a.py", BOTH), ("its paths leave it off", plain, "docs/a.md", BOTH))


if __name__ == "__main__":
    unittest.main()
