"""A red that the base has too: the merge takes it, and it ends nothing."""
import json
import unittest
from unittest import mock

from reds import Reds
from test_gate import gate_base, gate_ship


class RedOld(Reds):
    def test_an_old_red_passes_its_own_gate_and_ends_nothing(self):
        """Red at the base too: the merge takes that, and each later gate judges it again, at its own base. The commit below
        broke `unit` outside its `paths`, and is not in `origin/main` yet."""
        root, there = self.repo.git("rev-parse", "main"), "refs/remotes/origin/main"
        self.unit["rerun"] = self.unit["cmd"] + " {file}"
        for name, before in (("its first gate", []), ("NEW in an `--only` run before", [("NEW-RED", {"only": ["unit"]})]),
                             ("in an `--only` run after a green", [("GREEN", {}), ("KNOWN-RED", {"only": ["unit"]})])):
            with self.subTest(name):
                self.repo.git("checkout", "-q", "-B", "main", root)
                self.repo.git("update-ref", there, root)
                below = self.repo.commit(f"breaks unit, {name}", {"lib/b.py": "BAD"})
                self.repo.git("checkout", "-q", "-B", "lane")
                sha = self.repo.commit("lane", {"lib/c.py": name})
                for said, how in before:
                    with mock.patch.object(gate_base, "unfit", lambda *a, said=said: "" if said != "NEW-RED" else "dear"):
                        self.assertEqual(self.gate(sha, **how), said)
                if before[1:]:
                    self.assertFalse(self.passes(sha))
                with mock.patch.object(gate_base, "unfit", lambda *a: ""):
                    self.assertEqual(self.gate(sha, parts=None if before else ["unit", "lint"]), "KNOWN-RED")
                self.assertTrue(self.passes(sha))  # from here on by the real `unfit`: each gate is shorter than its base check
                self.assertEqual((self.gate(sha, only=["unit"]), self.passes(sha)), ("KNOWN-RED", True))  # nothing new
                self.repo.git("checkout", "-q", "-B", "main", sha)
                self.assertEqual((self.gate(sha, there), self.passes(sha)), ("NEW-RED", False))
                self.repo.git("update-ref", there, below)  # the red is out: known, and no longer in the way
                self.assertEqual((self.gate(sha, there), self.passes(sha)), ("KNOWN-RED", True))
                result = json.loads((self.out / f"{sha[:8]}.json").read_text(encoding="utf-8"))
                self.assertEqual(gate_ship.not_ready(sha, self.main, result, self.config, None), "")


if __name__ == "__main__":
    unittest.main()
