"""`kit check`: a gate that outlives its caller, whose record always says how it ended, and the ship of `main`."""
import os
import signal
import unittest
from unittest import mock

import common
from branch import check, shared, state
from scratch import DAY, Working


class Batch(Working):
    def ended(self, exit):
        return self.until(lambda: (self.record("a/gate.json") or {}).get("exit") == exit and self.record("a/gate.json"))

    def test_it_returns_at_once_and_the_end_is_on_record(self):
        head = self.built()
        self.put("stub.json", {"gate": [{"kind": "red", "sleep": 2}]})
        self.assertEqual(self.kit("check", "a"), (0, f"CHECKING a head={head[:12]}"))
        rec = self.record("a/gate.json")
        self.assertEqual((rec["head"], rec["base"], rec["exit"]), (head, None, None))
        self.assertTrue(common.locked(f"check-a-{head[:8]}"))
        self.assertEqual(self.kit("check", "a")[0], 0)  # a second one starts nothing
        self.assertIn("GATE", self.ended(1)["line"])
        self.until(lambda: self.calls("tick once"))
        base = common.git("merge-base", "main", head)  # said aloud: the job's own ci.json could name another
        self.assertEqual(self.calls("gate run"), [f"gate run {head} --queue --base {base}"])
        self.put("stub.json", None)
        self.until(lambda: not common.locked(f"check-a-{head[:8]}"))
        self.kit("check", "a")
        self.ended(0)
        self.kit("check", "a")  # passed: nothing to do
        self.assertEqual(len(self.calls("gate run")), 2)

    def test_a_look_by_another_is_no_gate_at_work(self):
        """To look, `common.locked` takes the lock for a moment. Whoever asks just then hears yes."""
        head, asked, real = self.built(), [], common.locked
        with mock.patch.object(common, "locked", lambda name: asked.append(name) or len(asked) == 1 or real(name)):
            self.assertTrue(check.launch("a", head, self.wt / "a"))
        self.assertEqual(set(asked), {f"check-a-{head[:8]}"})
        self.ended(0)
        self.assertEqual(len(self.calls("gate run")), 1)

    def test_a_killed_wrapper_leaves_its_lock_free(self):
        head = self.built()
        self.put("stub.json", {"gate": [{"sleep": 60}]})
        self.kit("ready", "a")
        self.assertEqual(self.state(), "checking")
        pid = self.record("a/gate.json")["pid"]
        if os.name == "nt":
            common.run(["taskkill", "/T", "/F", "/PID", pid], 60)
        else:
            os.killpg(pid, signal.SIGKILL)
        self.until(lambda: not common.locked(f"check-a-{head[:8]}"))
        self.assertEqual(self.state(), "gate-lost")

    def test_a_gate_that_runs_already_is_waited_for(self):
        head = self.built()
        self.put("stub.json", {"gate": [{"exit": 4}, {"kind": "green"}]})
        self.kit("check", "a")
        self.ended(0)
        self.assertEqual(self.calls("gate"), [f"gate run {head} --queue --base {common.git('merge-base', 'main', head)}", f"gate wait {head}"])

    def test_a_gate_from_another_base_is_no_pass(self):
        """One that ended is not taken, and after one that still runs comes ours."""
        head, green = self.built(), {"kind": "green"}
        for name, before, answers, calls in ("ended", {"sha": head, "mode": "auto", "verdict": "GREEN", "at": 1.0, "since": head}, [green], ["run"]), \
                ("still at work", None, [{"exit": 4}, {**green, "since": head}], ["run", "wait", "run"]):
            with self.subTest(name):
                for old in (self.work / "calls").glob("[0-9]*"):
                    old.unlink()
                self.put(f"ci/{head[:8]}.json", before), self.put("stub.json", {"gate": answers}), self.put("a/gate.json", None)
                self.kit("check", "a")
                self.until(lambda: self.calls("tick once"))
                self.until(lambda: not common.locked(f"check-a-{head[:8]}"))
                self.assertEqual([x.split()[1] for x in self.calls("gate")], calls)

    def test_an_older_wrapper_does_not_write_over_a_newer_record(self):
        self.built()
        self.put("stub.json", {"gate": [{"kind": "red", "sleep": 2}]})
        self.kit("check", "a")
        newer = {**self.record("a/gate.json"), "pid": 1, "head": "0" * 40}
        self.put("a/gate.json", newer)
        self.until(lambda: self.calls("tick once") and (self.work / "ci").exists())
        self.assertEqual(self.record("a/gate.json"), newer)

    def test_broken_records_are_written_anew(self):
        head = self.built()
        self.kit("ready", "a")
        self.ended(0)
        self.until(lambda: not common.locked(f"check-a-{head[:8]}"))
        for path in ("a/gate.json", f"ci/{head[:8]}.json"):
            (self.work / path).write_text('{"sha": "', encoding="utf-8")
        self.assertEqual(self.state(), "stopped")
        self.assertEqual(self.kit("check", "a")[0], 0)
        self.ended(0)
        self.assertEqual(self.state(), "checking")  # it waits for its review

    def test_nothing_to_gate(self):
        self.start("a")
        self.batch("q", tree=None)
        for name, word in (("a", "no commit of its own"), ("q", "is queued"), ("nobody", "no batch nobody")):
            with self.subTest(name):
                code, text = self.kit("check", name)
                self.assertEqual(code, 1)
                self.assertIn(word, text)


class Main(Working):
    def remote(self, sha: str | None):
        common.git("update-ref", *(["refs/remotes/origin/main", sha] if sha else ["-d", "refs/remotes/origin/main"]))

    def check_main(self) -> dict:
        self.assertEqual(self.kit("check", "main")[0], 0)
        head = common.git("rev-parse", "main")
        self.until(lambda: not common.locked(f"check-main-{head[:8]}"))
        return self.record("kit/main-gate.json")

    def ship_auto(self):
        self.put("kit/owner.json", {"set": {"ship": {"value": "auto"}}})

    def test_the_base_is_what_no_gate_has_covered(self):
        first = common.git("rev-parse", "main")
        self.built("a")
        self.built("b")
        self.merge("a")
        self.merge("b")
        self.assertEqual(self.check_main()["base"], first)  # no remote, no gate yet: before the oldest merge
        passed = common.git("rev-parse", "main")
        self.commit("c", cwd=self.main)
        self.put("stub.json", {"gate": [{"kind": "red"}]})
        self.assertEqual(self.check_main()["base"], passed)
        self.commit("d", cwd=self.main)
        self.put("stub.json", None)
        rec = self.check_main()  # a red one is no base
        self.assertEqual((rec["base"], [x["verdict"] for x in rec["done"]]), (passed, ["GREEN", "NEW-RED", "GREEN"]))
        self.assertEqual(state.main()["covered"], rec["head"])
        self.assertIn("has passed", self.kit("check", "main")[1])
        self.remote(first)
        self.commit("e", cwd=self.main)
        self.assertEqual(self.check_main()["base"], first)
        self.assertEqual(self.calls("gate run")[-1].split()[-2:], ["--base", first])
        self.assertEqual(self.calls("gate ship"), [])  # "hand"

    def test_a_file_of_the_project_alone_pushes_nothing(self):
        """`.kit/kit.json` comes with anybody's commits. With the owner's word beside it the push goes."""
        self.commit("the settings", {".kit/kit.json": '{"engine": "fake", "links": ["web/modules"], "ship": "auto"}'}, cwd=self.main)
        self.remote(self.shas[4])
        rec = self.check_main()
        self.assertEqual((rec["exit"], rec.get("shipped"), self.calls("gate ship")), (0, None, []))
        self.assertIn("has passed", self.kit("check", "main")[1])  # nothing is left to do by itself
        self.ship_auto()
        self.assertEqual(self.check_main()["shipped"], common.git("rev-parse", "main"))

    def test_what_passed_is_shipped(self):
        self.ship_auto()
        self.remote(self.shas[4])
        head = common.git("rev-parse", "main")
        self.put("stub.json", {"ship": "the remote said no"})
        rec = self.check_main()
        self.assertEqual((rec["exit"], rec["shipped"], rec["ship_error"]), (0, None, "gate: the remote said no"))
        self.put("stub.json", None)
        rec = self.check_main()  # only the ship is left to do
        self.assertEqual((rec["shipped"], rec["ship_error"], len(self.calls("gate run"))), (head, None, 1))
        self.assertEqual(self.calls("gate ship"), [f"gate ship {head}"] * 2)
        self.remote(head)
        self.assertIn("is published", self.kit("check", "main")[1])
        self.commit("bad", cwd=self.main)
        self.put("stub.json", {"gate": [{"kind": "red"}]})
        self.check_main()
        self.assertEqual(len(self.calls("gate ship")), 2)
        self.assertEqual(state.main()["red"], common.git("rev-parse", "main"))

    def test_a_broken_record_is_written_anew(self):
        (self.work / "kit").mkdir(parents=True, exist_ok=True)
        (self.work / "kit/main-gate.json").write_text("{", encoding="utf-8")
        self.assertRegex(self.kit("batch", "main")[1], r"^BATCH main unknown .*main-gate\.json")
        self.assertEqual(self.check_main()["exit"], 0)
        self.assertIn("BATCH main green", self.kit("batch", "main")[1])

    def test_a_gate_with_another_base_is_waited_for_then_ours_runs(self):
        self.put("stub.json", {"gate": [{"exit": 4}, {"kind": "green"}]})
        self.check_main()
        self.assertEqual([" ".join(x.split()[:2]) for x in self.calls("gate")], ["gate run", "gate wait", "gate run"])

    def test_which_ends_are_kept(self):
        """A gate with no verdict of its own never enters; the newest passed one never leaves."""
        head = shared.sha("refs/heads/main")
        for verdict, enters in (("GREEN", 1), ("KNOWN-RED", 1), ("NEW-RED", 1), ("BUSY", 0), ("ERROR", 0), ("STOPPED", 0)):
            with self.subTest(verdict):
                self.put(f"ci/{head[:8]}.json", {"sha": head, "mode": "auto", "verdict": verdict, "at": 4e9})
                mine = {"head": head, "base": None, "at": f"{DAY}21:00:00", "done": []}
                check._enter(mine)
                self.assertEqual(len(mine["done"]), enters)
        self.put(f"ci/{head[:8]}.json", {"sha": head, "mode": "auto", "verdict": "NEW-RED", "at": 4e9})
        old = [{"head": str(n), "base": None, "verdict": v, "at": ""} for n, v in enumerate(["GREEN", "GREEN"] + ["NEW-RED"] * 19)]
        mine["done"] = old
        for _ in range(3):
            check._enter(mine)
        self.assertEqual([x["head"] for x in mine["done"]][:2], ["1", "4"])
        self.assertEqual(len(mine["done"]), 21)


if __name__ == "__main__":
    unittest.main()
