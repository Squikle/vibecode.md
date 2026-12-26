"""copies.py and addons.py on real git: the kit's or the owner's, all of an add-on or nothing, a cut at each step, the
timer. A clone with the add-ons at their older place and then in machine/, a temp folder for OpenCode's config."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("addons", HERE / "addons.py")
addons = importlib.util.module_from_spec(spec)
spec.loader.exec_module(addons)
copies = addons.copies

G = copies.GLOBAL
OLDEST = {f"{G}/plugins/news/index.js": "n0\n", f"{G}/plugins/news/tui.js": "t0\n", f"{G}/plugins/news/gone.js": "g0\n",
          f"{G}/agents/coordinator.md": "c0\n", f"{G}/scripts/metrics/metrics.py": "m0\n", "skills/vibecode/VERSION": "1.0.0\n"}
LAST = {f"{G}/plugins/news/index.js": "n1\n", f"{G}/plugins/news/gone.js": None, "skills/vibecode/VERSION": "2.0.0\n"}
MOVED = {"machine/plugins/news/index.js": "n1\n", "machine/plugins/news/tui.js": "t0\n", "machine/plugins/news/pins.js": "p\n",
         "machine/agents/coordinator.md": "c1\n", "machine/scripts/metrics/metrics.py": "m0\n",
         "machine/tui-plugins/ctxpick/tui.ts": "x\n", "machine/command/VERSION": "3.0.0\n"}


class Base(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        cfg = self.t / "gitconfig"
        cfg.write_text("[user]\n\tname = t\n\temail = t@t\n[init]\n\tdefaultBranch = main\n[core]\n\tautocrlf = false\n", encoding="utf-8")
        env = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(cfg), "GIT_CONFIG_NOSYSTEM": "1", "XDG_DATA_HOME": str(self.t / "data"),
                                           "METRICS_DATA": ""})
        env.start()
        self.addCleanup(env.stop)
        self.clone, self.config = self.t / "kit", self.t / "cfg/opencode"
        self.git("init", "-q", str(self.clone))
        for i, files in enumerate((OLDEST, LAST, MOVED)):
            self.put(self.clone, files)
            self.git("-C", str(self.clone), "add", "-A")
            self.git("-C", str(self.clone), "commit", "-qm", ("Add the add-ons.", "A better list.", "Pins from every CLI.")[i])
        top = mock.patch.object(addons.where, "TOP", self.clone)
        top.start()
        self.addCleanup(top.stop)

    def git(self, *args):
        subprocess.run(["git", *args], check=True, capture_output=True)

    def put(self, at, files):
        for rel, text in files.items():
            if text is None:
                (at / rel).unlink()
                continue
            (at / rel).parent.mkdir(parents=True, exist_ok=True)
            (at / rel).write_bytes(text.encode("utf-8"))

    def files(self, rel=""):
        at = self.config / rel
        return {p.relative_to(at).as_posix(): p.read_bytes().decode() for p in sorted(at.rglob("*")) if p.is_file()}

    def news(self):
        return copies.renew(self.clone, self.config, self.config / "plugins/news", (("machine/plugins/news", ""),), True)

    def call(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return addons.main(list(args), self.config), out.getvalue()


NEWEST = {"index.js": "n1\n", "tui.js": "t0\n", "pins.js": "p\n"}


class WholeOrNothing(Base):
    def test_an_older_one_is_renewed_and_a_changed_one_held(self):
        """The first release's copy is older than the last one's, and known by its older place only."""
        first = {"index.js": "n0\n", "tui.js": "t0\n", "gone.js": "g0\n"}
        for what, there, after, why in (
                ("the newest", NEWEST, NEWEST, ""), ("the first release's", first, NEWEST, ""),
                ("with CRLF", {"index.js": "n0\r\n", "tui.js": "t0\r\n"}, {**NEWEST, "tui.js": "t0\r\n"}, ""),
                ("his own files beside it", {**first, "notes.md": "his\n"}, {**NEWEST, "notes.md": "his\n"}, ""),
                ("one changed", {**first, "tui.js": "his\n"}, None, "you changed tui.js"),
                ("one of his where the kit adds one", {**first, "pins.js": "his\n"}, None, "you changed pins.js"),
                ("a changed one the kit dropped", {**first, "gone.js": "his\n"}, {**NEWEST, "gone.js": "his\n"}, "")):
            with self.subTest(what):
                shutil.rmtree(self.config, ignore_errors=True)
                self.put(self.config / "plugins/news", there)
                rows, said = self.news()
                self.assertEqual((self.files("plugins/news"), said), (there if after is None else after, why))
                self.assertEqual([p.name for p in self.config.iterdir()], ["plugins"])  # nothing half-built is left

    def test_a_link_is_his(self):
        self.put(self.t / "work/news", {"index.js": "n0\n"})
        (self.config / "plugins").mkdir(parents=True)
        try:
            os.symlink(self.t / "work/news", self.config / "plugins/news", target_is_directory=True)
        except OSError:
            subprocess.run(["cmd", "/c", "mklink", "/J", str(self.config / "plugins/news"), str(self.t / "work/news")], check=True, capture_output=True)
        self.assertIn("it is a link to", self.news()[1])
        self.assertEqual((self.t / "work/news/index.js").read_text(), "n0\n")
        self.assertEqual(len(list((self.t / "work/news").iterdir())), 1)

    def test_a_cut_at_any_step_leaves_the_old_one_or_the_new_one(self):
        """The process dies at the n-th step that writes; the next start puts it right, the next update finishes."""
        old = {"index.js": "n0\n", "tui.js": "t0\n", "notes.md": "his\n"}

        class Cut(BaseException):
            pass

        for n in range(1, 40):
            shutil.rmtree(self.config, ignore_errors=True)
            self.put(self.config / "plugins/news", old)
            left = [n]

            def step(real):
                def call(*args, **kw):
                    left[0] -= 1
                    if not left[0]:
                        raise Cut
                    return real(*args, **kw)
                return call

            with mock.patch.object(copies.os, "rename", step(os.rename)), mock.patch.object(copies.shutil, "copy2", step(shutil.copy2)), \
                    mock.patch.object(copies.shutil, "copytree", step(shutil.copytree)), mock.patch.object(copies, "tidy", step(copies.tidy)):
                try:
                    self.news()
                    break
                except Cut:
                    pass
            with self.subTest(step=n):
                copies.put_back(self.config)
                self.assertIn(self.files("plugins/news"), (old, {**NEWEST, "notes.md": "his\n"}))
                self.assertEqual([p.name for p in self.config.iterdir()], ["plugins"])
                self.news()
                self.assertEqual(self.files("plugins/news"), {**NEWEST, "notes.md": "his\n"})
        self.assertGreater(n, 6)

    def test_nothing_of_his_goes_when_the_place_is_taken_or_he_writes_meanwhile(self):
        """Something writes at the add-on's place just after the new copy is built, or just after the old one moved away;
        then the update goes on, or its process dies and the next start puts it right."""
        old = {"index.js": "n0\n", "tui.js": "t0\n", "mine.json": "his\n"}

        class Died(BaseException):
            pass

        for what, when, wrote, back, said in (
                ("a running program's cache", "rename", {"__pycache__/a.pyc": "c\n"}, old, "in use"),
                ("a file of somebody's", "rename", {"other.txt": "o\n"}, {"other.txt": "o\n"}, "yours is in "),
                ("his new file", "copytree", {"late.md": "late\n"}, {**old, "late.md": "late\n"}, "changed just now"),
                ("his change of the kit's file", "copytree", {"index.js": "late\n"}, {**old, "index.js": "late\n"}, "changed just now")):
            for dies in (False, True):
                with self.subTest(what, dies=dies):
                    shutil.rmtree(self.config, ignore_errors=True)
                    self.put(self.config / "plugins/news", old)
                    todo = [wrote]

                    def then(real):
                        def call(*args, **kw):
                            got = real(*args, **kw)
                            if todo:
                                self.put(self.config / "plugins/news", todo.pop())
                                if dies:
                                    raise Died
                            return got
                        return call

                    module = copies.os if when == "rename" else copies.shutil
                    with mock.patch.object(module, when, then(getattr(module, when))):
                        try:
                            self.assertIn(said, self.news()[1])
                        except Died:
                            told = " ".join(copies.put_back(self.config))
                            self.assertIn({"rename": copies.ASIDE if back == wrote else "is back", "copytree": ""}[when], told)
                    self.assertEqual(self.files("plugins/news"), back)
                    kept = [text for name, text in self.files().items() if name.endswith("mine.json")]
                    self.assertEqual((kept, (self.config / copies.SPARE).exists()), (["his\n"], False))


class Addons(Base):
    def test_list_says_what_is_there(self):
        self.put(self.config, {"plugins/news/index.js": "n0\n", "plugins/news/tui.js": "t0\n", "agents/coordinator.md": "his\n",
                               "scripts/metrics/metrics.py": "m0\n", "cli.json": json.dumps({"plugins": ["/dev/ctxpick"]})})
        self.put(self.t / "data/metrics", {"metrics.log": "2026-01-02 03:04:05 host 0.1s ok\n"})
        rc, out = self.call()
        lines = {line.split()[0]: " ".join(line.split()[1:]) for line in out.splitlines() if line.startswith("  ") and line[2] != " "}
        self.assertEqual(rc, 0)
        self.assertTrue(lines["news"].startswith("installed, an older one (1.0.0, "), lines)
        self.assertEqual({k: v for k, v in lines.items() if k != "news"}, {
            "now": "not installed", "pacer": "not installed", "prompt-polish": "not installed", "ctxpick": "OpenCode loads yours, from /dev/ctxpick",
            "coordinator": "installed; you changed coordinator.md", "metrics": "installed, the newest (3.0.0); last ran 2026-01-02 03:04"})

    def test_install_and_remove_lose_nothing_and_never_edit_his_settings(self):
        self.put(self.config, {"cli.json": "{}", "agents/coordinator.md": "his\n"})
        for args, rc, said, there in (
                (("install", "todo"), 0, "news: installed in", ("plugins/news", NEWEST)),
                (("install", "news"), 0, "the newest already", ("plugins/news", NEWEST)),
                (("install", "ctxpick"), 0, "add to \"plugins\" in", ("tui-plugins/ctxpick", {"tui.ts": "x\n"})),
                (("install", "coordinator"), 1, "you changed coordinator.md", ("agents", {"coordinator.md": "his\n"})),
                (("remove", "coordinator"), 0, "coordinator: moved to", ("agents", {})),
                (("remove", "coordinator"), 1, "coordinator is not installed", ("agents", {})),
                (("install", "coordinator"), 0, "installed in", ("agents", {"coordinator.md": "c1\n"})),
                (("install", "nothing"), 2, "usage:", ("agents", {"coordinator.md": "c1\n"})),
                (("remove",), 2, "usage:", ("agents", {"coordinator.md": "c1\n"}))):
            with self.subTest(args):
                got, out = self.call(*args)
                self.assertEqual(got, rc, out)
                self.assertIn(said, out)
                self.assertEqual(self.files(there[0]), there[1])
        self.assertEqual((self.config / "cli.json").read_text(), "{}")
        self.assertEqual(list(self.files(copies.ASIDE).values()), ["his\n"])
        with mock.patch.object(copies.os, "rename", mock.Mock(side_effect=PermissionError(13, "Access is denied"))):
            rc, out = self.call("remove", "news")
        self.assertEqual((rc, "end OpenCode" in out, self.files("plugins/news")), (1, True, NEWEST), out)

    def test_the_one_timer(self):
        """OpenCode is a table here: one timer for the computer, his own one counts, and it goes before the program."""
        table = []

        def fake(method, path, body=None):
            if method == "GET":
                return list(table)
            if method == "POST" and path == addons.AUTO:
                table.append({"id": f"a{len(table)}", **body})
            if method == "PATCH" and path.startswith(addons.AUTO):
                next(a for a in table if path.endswith("/" + a["id"])).update(body)
            if method == "DELETE":
                table[:] = [a for a in table if not path.endswith("/" + a["id"])]
            return {}

        with mock.patch.object(addons, "api", fake):
            for _ in range(2):
                rc, out = self.call("install", "metrics")
                self.assertEqual((rc, [a["name"] for a in table]), (0, [addons.TIMER]), out)
                line, table[0]["action"] = table[0]["action"], {"type": "shell", "command": "& 'python' '/old/metrics.py'"}  # only PowerShell reads that one
            self.call("install", "metrics")
            self.assertEqual((table[0]["action"], line["command"].startswith("&")), (line, False))
            self.assertEqual(self.call("remove", "metrics")[0], 0)
            self.assertEqual((table, self.files("scripts")), ([], {}))
            table.append({"id": "his", "name": "mine", "action": {"command": "python /x/metrics.py"}})
            rc, out = self.call("install", "charts")
            self.assertEqual((rc, len(table), "left as it is" in out), (0, 1, True), out)
            rc, out = self.call("remove", "metrics")
            self.assertEqual((rc, len(table), "still on: mine" in out), (0, 1, True), out)
        with mock.patch.object(addons, "api", mock.Mock(side_effect=addons.Refused("OpenCode does not answer"))):
            rc, out = self.call("install", "metrics")
            self.assertEqual((rc, "its timer is not set" in out, list(self.files("scripts"))), (1, True, ["metrics/metrics.py"]), out)


if __name__ == "__main__":
    unittest.main()
