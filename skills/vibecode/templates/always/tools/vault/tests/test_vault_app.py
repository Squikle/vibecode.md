"""`tools/vault/vault_app.py`: the vault's `.obsidian/*` settings the build writes once (`settings`), and the no-save
reload of an Obsidian open on the vault while they change (else the hub's Ctrl+P line).

python3 -I -X utf8 -m unittest discover -s tools/vault/tests      (stdlib only)"""
import io, json, shutil, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vault_app as app  # noqa: E402
import vaultify  # noqa: E402
from test_vault_merge import FILES, put  # noqa: E402


class Cli:
    """A stub CLI: answers `version` as given, lists `app:reload` unless told not to, fails the calls in `fail`; records
    every call. A failed `commands` still prints its listing."""
    def __init__(self, on=True, ids="app:reload\tReload app without saving", fail=()):
        self.on, self.ids, self.fail, self.calls = on, ids, fail, []

    def __call__(self, vault, *args, **kw):
        self.calls.append(args)
        if not self.on:
            return False, "Command line interface is not enabled. Please turn it on in Settings > General > Advanced."
        if args in self.fail:
            return False, self.ids if args[0] == "commands" else "x"
        return True, {("version",): "1.15.1", ("commands", "filter=app:reload"): self.ids}.get(args, "ok")


OPEN = lambda v: True  # noqa: E731


class Tmp(unittest.TestCase):
    def setUp(self):
        self.v = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.v, True)


class Reload(Tmp):
    def test_only_obsidian_files_are_owed_and_the_record_keeps_its_first_time(self):
        app.changed(self.v, ["talks/a.md"])
        self.assertEqual((app.pending(self.v), app.plan(self.v, OPEN, Cli())), ({}, "none"))
        app.changed(self.v, [".obsidian/graph.json"])
        since = app.pending(self.v)["since"]
        app.changed(self.v, [".obsidian/types.json", ".obsidian/graph.json"])
        self.assertEqual(app.pending(self.v), {"since": since, "files": [".obsidian/graph.json", ".obsidian/types.json"]})

    def test_a_closed_app_drops_the_record_and_asks_no_cli(self):
        cli = Cli()
        app.changed(self.v, [".obsidian/graph.json"])
        self.assertEqual(app.settle(self.v, lambda v: False, cli), "closed")
        self.assertEqual((app.pending(self.v), cli.calls), ({}, []))

    def test_an_open_app_with_the_cli_on_saves_the_note_then_reloads_without_saving(self):
        cli = Cli()
        app.changed(self.v, [".obsidian/graph.json"])
        self.assertEqual(app.settle(self.v, OPEN, cli), "reloaded")
        self.assertEqual(cli.calls, [("version",), ("commands", "filter=app:reload"), ("command", "id=editor:save-file"),
                                     ("command", "id=app:reload")])
        self.assertEqual((app.pending(self.v), app.note(self.v)), ({}, ""))

    def test_a_failed_reload_keeps_the_record_so_the_next_build_says_ctrl_p_and_retries(self):
        app.changed(self.v, [".obsidian/graph.json"])
        self.assertEqual(app.settle(self.v, OPEN, Cli(fail={("command", "id=app:reload")})), "manual: x")
        self.assertEqual(app.pending(self.v)["files"], [".obsidian/graph.json"])
        self.assertIn("Reload app without saving", app.note(self.v))
        self.assertEqual((app.settle(self.v, OPEN, Cli()), app.pending(self.v)), ("reloaded", {}))

    def test_an_id_the_cli_does_not_list_is_never_called_and_the_hub_says_ctrl_p(self):
        for ids, fail in (("", ()), ("app:reload-plugins\tx", ()), ("app:open-vault\tOpen another vault", ()),
                          ("app:reload\tReload app without saving", {("commands", "filter=app:reload")})):
            with self.subTest(ids=ids, fail=fail):
                cli = Cli(ids=ids, fail=fail)                       # a failed listing counts as none
                app.changed(self.v, [".obsidian/graph.json"])
                self.assertTrue(app.settle(self.v, OPEN, cli).startswith("manual: no command app:reload listed"))
                self.assertNotIn(("command", "id=app:reload"), cli.calls)
                self.assertIn("UNVERIFIED", app.note(self.v))

    def test_an_open_app_with_the_cli_off_keeps_the_record_and_the_hub_says_ctrl_p(self):
        cli = Cli(on=False)
        app.changed(self.v, [".obsidian/graph.json"])
        self.assertTrue(app.settle(self.v, OPEN, cli).startswith("manual: Command line interface is not enabled"))
        self.assertEqual(cli.calls, [("version",)])
        note = app.note(self.v)
        self.assertTrue(note.startswith("> [!warning] Obsidian settings changed while it was open"))
        for word in ("`graph.json`", "Reload app without saving", "Command line interface"):
            self.assertIn(word, note)

    def test_the_open_check_reads_obsidian_s_own_vault_list(self):
        cfg = self.v / "obsidian.json"
        cfg.write_text(json.dumps({"vaults": {"a": {"path": str(self.v / "v"), "open": True},
                                              "b": {"path": str(self.v / "w")}}}), encoding="utf-8")
        with mock.patch.object(app, "config", lambda: cfg), mock.patch.object(app, "running", lambda: True):
            self.assertEqual((app.open_here(self.v / "v"), app.open_here(self.v / "w")), (True, False))
            cfg.write_text("{not json", encoding="utf-8")
            self.assertTrue(app.open_here(self.v / "w"))        # unreadable: counts as open (a reload or a hub line)
        with mock.patch.object(app, "running", lambda: False):
            self.assertFalse(app.open_here(self.v / "v"))

    def test_no_cli_is_a_manual_answer_not_a_crash(self):
        with mock.patch.object(app, "cli", lambda: None):
            self.assertEqual(app.ask(self.v, "version"), (False, "no Obsidian CLI"))


class Settings(Tmp):
    def test_the_width_snippet_is_written_and_enabled_once_and_never_again(self):
        self.assertEqual(app.settings(self.v), ["types.json", "snippets/wide-notes.css", "appearance.json"])
        on = json.loads((self.v / ".obsidian/appearance.json").read_text(encoding="utf-8"))["enabledCssSnippets"]
        self.assertEqual(on, ["wide-notes"])
        self.assertIn("--file-line-width", (self.v / ".obsidian/snippets/wide-notes.css").read_text(encoding="utf-8"))
        (self.v / ".obsidian/appearance.json").write_text('{"enabledCssSnippets": []}', encoding="utf-8")  # you turned it off
        (self.v / ".obsidian/snippets/wide-notes.css").write_text("/* mine */\n", encoding="utf-8")
        # yours lacks the hub's columns: they come once as a second snippet, enabled; yours is never rewritten
        self.assertEqual(app.settings(self.v), ["snippets/vault-hub.css", "appearance.json"])
        self.assertEqual(app.settings(self.v), [])
        self.assertEqual((self.v / ".obsidian/snippets/wide-notes.css").read_text(encoding="utf-8"), "/* mine */\n")
        self.assertIn('"enabledCssSnippets": [\n    "vault-hub"\n  ]', (self.v / ".obsidian/appearance.json").read_text(encoding="utf-8"))

    def test_an_appearance_file_it_cannot_read_is_left_as_it_is(self):
        (self.v / ".obsidian").mkdir()
        (self.v / ".obsidian/appearance.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(app.settings(self.v), ["types.json", "snippets/wide-notes.css"])
        self.assertEqual((self.v / ".obsidian/appearance.json").read_text(encoding="utf-8"), "{broken")


class Build(Tmp):
    def call(self, cli, is_open):
        out = io.StringIO()
        with mock.patch.object(app, "ask", cli), mock.patch.object(vaultify, "APP_OPEN", is_open), \
                redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = vaultify.main(["--src", str(put(self.v / "src", FILES)), "--vault", str(self.v / "vault")])
        return code, json.loads(out.getvalue().strip().splitlines()[-1])

    def test_a_build_writes_the_settings_once_and_an_open_app_without_the_cli_gets_the_hub_s_line(self):
        code, out = self.call(Cli(on=False), OPEN)
        self.assertEqual((code, out["settings_added"]), (0, 3))
        self.assertTrue(out["reload"].startswith("manual: Command line interface"), out["reload"])
        hub = (self.v / "vault/index.md").read_text(encoding="utf-8")
        self.assertIn("Obsidian settings changed while it was open", hub)
        code, out = self.call(Cli(), OPEN)                          # the CLI is on now: it reloads, the line goes
        self.assertEqual((out["settings_added"], out["reload"]), (0, "reloaded"))
        self.assertNotIn("Obsidian settings changed", (self.v / "vault/index.md").read_text(encoding="utf-8"))

    def test_a_src_build_never_asks_the_app(self):
        cli = Cli()
        code, out = self.call(cli, None)
        self.assertEqual((code, out["reload"], cli.calls), (0, "closed", []))


class Check(Tmp):
    def test_check_from_a_worktree_reads_the_main_tree_s_vault(self):
        """A lane's worktree has no vault of its own: `check` with no `--vault` asks about the main tree's."""
        import os, subprocess
        main, wt = self.v / "main", self.v / "main-wt" / "lane"
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
               "GIT_COMMITTER_EMAIL": "t@t"}
        main.mkdir()
        for cmd in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "start"], ["worktree", "add", "-q", str(wt)]):
            subprocess.run(["git", "-C", str(main), *cmd], check=True, capture_output=True, timeout=60, env=env)
        asked = []
        with mock.patch.object(app, "HERE", wt / "tools" / "vault"), redirect_stdout(io.StringIO()), \
                mock.patch.object(app, "open_here", lambda v: asked.append(v) or False), \
                mock.patch.object(app, "cli", lambda: None):
            self.assertEqual(app.main(["check"]), 0)
        self.assertEqual([Path(v).resolve() for v in asked], [(main / ".work" / "vault").resolve()])


if __name__ == "__main__":
    unittest.main()
