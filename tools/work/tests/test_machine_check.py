"""tools/work/machine_check.py and tools/work/oc_cli.py: what on this machine steers a role session (machine-wide rules,
same-named global agents, compaction, a PATH `opencode` of another major line than the server), and the scoped fix,
which writes only the owner's rules files, after a backup, and only on `--yes`."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

WORK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORK))
import machine_check  # noqa: E402
import oc_cli  # noqa: E402
import roles  # noqa: E402

KEEPS = ("a memory hit is a lead, never a source",
         "Security, credential and policy rules, the work tool's own rules, plugins and skills, and honesty still hold")


def put(path: Path, text: str, newline="\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\n", newline).encode("utf-8"))
    return path


def link(target: Path, at: Path) -> bool:
    """`at` as a link to `target`; where links need a right this user lacks (Windows), a copy: False."""
    try:
        os.symlink(target, at)
        return True
    except OSError:
        shutil.copyfile(target, at)
        return False


def fake_opencode(folder: Path, version: str) -> str:
    """An `opencode` in `folder` whose `--version` prints `version` (blank: a help text with no number)."""
    said = f"opencode v{version}" if version else "Usage: opencode <command>"
    if os.name == "nt":
        return str(put(folder / "opencode.bat", f"@echo {said}\n", "\r\n"))
    p = put(folder / "opencode", f"#!/bin/sh\necho '{said}'\n")
    p.chmod(0o755)
    return str(p)


class Machine(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home, self.proj, self.systmp = self.tmp / "home", self.tmp / "proj", self.tmp / "systmp"
        self.cfg = self.home / ".config/opencode"
        for d in (self.cfg, self.proj / ".opencode/agents", self.systmp):
            d.mkdir(parents=True)

    def env(self, **extra) -> dict:
        env = {k: v for k, v in os.environ.items() if not k.startswith("OPENCODE")}
        env.update(HOME=str(self.home), USERPROFILE=str(self.home), XDG_CONFIG_HOME=str(self.home / ".config"),
                   XDG_CACHE_HOME=str(self.home / ".cache"), TMPDIR=str(self.systmp), TEMP=str(self.systmp),
                   TMP=str(self.systmp), **extra)
        return env

    def inside(self, **extra):
        """This machine's environment and temp folder swapped for the fake ones, in this process."""
        for m in (mock.patch.dict(os.environ, self.env(**extra), clear=True),
                  mock.patch.object(tempfile, "tempdir", str(self.systmp))):
            m.start()
            self.addCleanup(m.stop)

    def test_each_kind_of_steering_line_is_named(self):
        for text, want in (("These rules win over every other global rule file.", ["a precedence claim"]),
                           ("- Don't spawn subagents. Do the work yourself.", ["no subagents"]),
                           ("## Subagents — don't\n", ["no subagents"]),
                           ("Recall the memory bundle first for questions about our pages.", ["memory first"]),
                           ("Symbol questions go to Serena; architecture to Graphify.", ["code-index tools"]),
                           ("Ask with the `question` tool, one call.", ["the question tool"]),
                           ("Pins: \N{PUSHPIN} [tag] news", ["pin lines"]),
                           ("Peer, not pleaser. Terse answers, numbers kept.", [])):
            self.assertEqual(machine_check.kinds(text), want, text)

    def test_each_steering_file_is_named_with_the_owners_choice(self):
        """The global (a link to the owner's file) and an instructions file steer; one is scoped by hand; a work tool
        injects one through the environment; a clean one is not named."""
        linked = link(put(self.home / "owner/CLAUDE.md", "Don't spawn subagents.\n"), self.cfg / "AGENTS.md")
        put(self.home / "rules/scoped.md", "Never use subagents.\n\n## Role sessions of a project\nThere: the brief.\n")
        put(self.home / "rules/clean.md", "Terse answers.\n")
        tool = put(self.home / "tool/rules.md", "Recall the memory first.\n")
        put(self.cfg / "opencode.jsonc", '{ // mine\n "instructions": ["~/rules/scoped.md", "~/rules/clean.md",],\n}\n')
        self.inside(OPENCODE_CONFIG_CONTENT=json.dumps({"instructions": [str(tool)]}))
        got, offer = machine_check.rules_lines(self.proj)
        self.assertEqual((len(got), offer), (3, [(self.cfg / "AGENTS.md").as_posix()]), got)
        self.assertTrue(got[0].startswith(f"WARN machine: rules {(self.cfg / 'AGENTS.md').as_posix()}"), got)
        self.assertEqual((" (a link to " in got[0], "the owner may scope it" in got[0]), (linked, True), got[0])
        self.assertTrue(got[1].startswith("machine: rules") and "scopes them for role sessions" in got[1], got)
        self.assertIn("a work tool's (a config the environment injects names it): leave it", got[2])
        with mock.patch.object(machine_check.oc_cli, "lines", return_value=[]):
            asks = [l for l in machine_check.check(self.proj) if "ask the owner" in l]
        self.assertEqual(len(asks), 1, asks)
        for said in (f"{machine_check.SCOPE} {offer[0]}`", "only on their yes", "without `--yes` it shows"):
            self.assertIn(said, asks[0])
        for args, rc in (([], 0), (["check", "--root", str(self.proj)], 0), (["check", "--root"], 2), (["--root"], 2),
                         (["check", "--bogus"], 2)):
            done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(WORK / "machine_check.py"), *args],
                                  capture_output=True, text=True, encoding="utf-8", env=self.env(), timeout=120)
            self.assertEqual((done.returncode, bool(done.stdout.strip())), (rc, rc == 0), (args, done.stderr))

    def test_a_same_named_global_agent_names_what_merges(self):
        put(self.cfg / "agents/builder.md", '---\ndescription: "mine"\nmodel: a/b\ncolor: "#111111"\npermissions:\n'
            '  - {action: "edit", resource: "x/*", effect: deny}\n  - {action: "webfetch", resource: "*", effect: deny}'
            '\n---\n\nNo subagents ever.\n')
        put(self.cfg / "agents/coordinator.md", '---\ndescription: "Coordinator in any folder: routes"\n---\n\nBody\n')
        put(self.cfg / "agents/elsewhere.md", '---\ndescription: "only here"\n---\n')
        put(self.proj / ".opencode/agents/builder.md", '---\ndescription: "the lane"\ncolor: "#222222"\n---\n\nBody\n')
        put(self.proj / ".opencode/agents/coordinator.md", '---\ndescription: "the project\'s"\n---\n\nBody\n')
        self.inside()
        got = machine_check.agents_lines(self.proj)
        self.assertEqual(len(got), 2, got)
        self.assertIn("shares this project's agent name `builder`", got[0])
        self.assertIn("its model a/b (this project's file sets none); its 2 permission rules first", got[0])
        self.assertNotIn("colour", got[0])
        self.assertTrue(got[1].startswith("machine: agents") and "(the kit's, deploy.py --global)" in got[1], got)

    def test_a_role_model_compacting_late_or_never_is_named_with_its_retire(self):
        put(self.proj / "tools/work/roles.json", json.dumps({"roles": {
            "architect": {"model": "p/m#high", "budget": {"ctx": 100000, "retire": 140000}},
            "helper": {"model": "{" + "{M_HELPER}}"}}}))  # a template's placeholder, split: a deploy fills the whole
        window, limit = {"limit": {"context": 1000000}}, lambda lim: {"p": {"models": {"m": {"limit": lim}}}}
        self.inside()
        for name, cfg, listed, lines, want in (
                ("no compaction block", {}, {}, 2, ["no `compaction.buffer`", "(architect) no `limit` in this"
                                                    " machine's config or OpenCode's models list: it may never compact"]),
                ("auto off", {"compaction": {"auto": False, "buffer": "30%"}}, {}, 2, ["`compaction.auto` is false"]),
                ("a limit.input", {"compaction": {"buffer": "30%"}, "provider": limit({"input": 171500})}, {}, 0, []),
                ("no limit, a 1M window listed", {"compaction": {"buffer": "30%"}}, {"p": {"models": {"m": window}}}, 1,
                 ["p/m (architect) no `limit` in this machine's config: it compacts at ~700k, off the 1000k window",
                  "a `limit.input` of ~200k compacts at its retire (140k)"]),
                ("listed under a gateway's other id", {"compaction": {"buffer": "54%"}},
                 {"other": {"models": {"m": window}}}, 1, ["compacts at ~460k", "of ~304k compacts at its retire"]),
                ("a 200k window listed", {"compaction": {"buffer": "30%"}}, {"p": {"models": {"m": {
                    "limit": {"context": 200000}}}}}, 0, []),
                ("a token buffer", {"compaction": {"buffer": 24000}, "provider": limit({"context": 1000000})}, {}, 1,
                 ["compacts at ~976k, off its 1000k `limit` in this machine's config", "of ~164k compacts"])):
            with self.subTest(name):
                put(self.cfg / "opencode.json", json.dumps(cfg))
                put(self.home / ".cache/opencode/models.json", json.dumps(listed))
                got = machine_check.compaction_lines(self.proj)
                self.assertEqual(len(got), lines, got)
                for w in want:
                    self.assertIn(w, " ".join(got))
        # a ceiling raised past COMPACT_OFF: a model compacting at it is named only once it compacts past it
        put(self.proj / "tools/work/roles.json", json.dumps({"roles": {
            "builder": {"model": "p/m", "budget": {"ctx": 280000, "retire": 400000}}}}))
        for name, at, lines in (("at its raised ceiling", 400000, 0), ("past it", 500000, 1)):
            with self.subTest(name):
                put(self.cfg / "opencode.json", json.dumps({"compaction": {"buffer": "30%"},
                                                            "provider": limit({"input": at})}))
                got = machine_check.compaction_lines(self.proj)
                self.assertEqual(len(got), lines, got)

    def test_a_model_compacting_off_its_size_is_named_with_the_projects_entry(self):
        """SIZES: too early and too late are named with the entry; one merged into the project's file ends it, over
        the machine's own. An own number, a window too small for the size or a model without one is never told so."""
        self.inside()
        for name, model, pair, limit, want in (
                ("the kit's old limit", "p/opus", (125000, 175000), {"context": 1000000, "input": 171500}, 500000),
                ("no input: at 700k", "p/opus", (125000, 175000), {"context": 1000000}, 500000),
                ("another maker's", "p/gpt-6", (125000, 175000), {"context": 1000000, "input": 500000}, 350000),
                ("a 200k window", "p/opus", (125000, 175000), {"context": 200000}, None),
                ("its own numbers", "p/opus", (110000, 115000), {"context": 1000000, "input": 171500}, None),
                ("the integrator's", "p/opus", (150000, 150000), {"context": 1000000, "input": 500000}, None),
                ("Haiku", "p/haiku", (125000, 175000), {"context": 1000000}, 135714),
                ("no size", "p/m", (125000, 175000), {"context": 1000000, "input": 171500}, None)):
            with self.subTest(name):
                put(self.proj / "tools/work/roles.json", json.dumps({"roles": {
                    "builder": {"model": model, "budget": dict(zip(("ctx", "retire"), pair))}}}))
                put(self.proj / ".opencode/opencode.json", "{}")
                put(self.cfg / "opencode.json", json.dumps({"compaction": {"buffer": "30%"}, "provider": {
                    "p": {"models": {model[2:]: {"limit": limit}}}}}))
                got = machine_check.compaction_lines(self.proj)
                if want is None:
                    self.assertEqual(got, [])
                    continue
                self.assertEqual(len(got), 1, got)
                entry = got[0].split("merge `", 1)[1].split("` into", 1)[0]
                self.assertEqual(json.loads(entry), {"provider": {"p": {"models": {model[2:]: {"limit": {"input": want}}}}}})
                put(self.proj / ".opencode/opencode.json", entry)
                self.assertEqual(machine_check.compaction_lines(self.proj), [])
                put(self.proj / ".opencode/opencode.json", "{}")
                for at, lines in ((limit.get("input"), got), (want, [])):  # the user's file says `providers`
                    put(self.cfg / "opencode.json", json.dumps({"compaction": {"buffer": "30%"}, "providers": {
                        "p": {"models": {model[2:]: {"limit": {"context": 1000000, **({"input": at} if at else {})}}}}}}))
                    self.assertEqual(machine_check.compaction_lines(self.proj), lines)

    def test_the_entry_sets_the_share_where_none_is_set_and_an_own_number_gets_none(self):
        """No `compaction.buffer` on the machine: the entry brings the one its input is reckoned with. A limit in the
        project's own file, or roles that all have numbers of their own, get no entry: an update merges each one."""
        self.inside()
        roles_json, mine = self.proj / "tools/work/roles.json", self.proj / ".opencode/opencode.json"
        limit = lambda n: {"provider": {"p": {"models": {"opus": {"limit": {"context": 1000000, "input": n}}}}}}
        for name, pair, user, project, entry in (
                ("no share", (125000, 175000), limit(171500), {}, True),
                ("the project's own limit, low", (125000, 175000), {"compaction": {"buffer": "30%"}}, limit(357143), False),
                ("the project's own limit, high", (125000, 175000), {"compaction": {"buffer": "30%"}}, limit(900000), False),
                ("roles of its own numbers", (280000, 400000), {"compaction": {"buffer": "30%"}, **limit(1000000)}, {}, False)):
            with self.subTest(name):
                put(roles_json, json.dumps({"roles": {"builder": {"model": "p/opus", "budget": dict(zip(("ctx", "retire"),
                                                                                                        pair))}}}))
                put(self.cfg / "opencode.json", json.dumps(user))
                put(mine, json.dumps(project))
                got = " ".join(machine_check.compaction_lines(self.proj))
                self.assertEqual("merge `{" in got, entry, got)
                if entry:
                    merged = json.loads(got.split("merge `", 1)[1].split("` into", 1)[0])
                    self.assertEqual(merged["compaction"], {"buffer": "30%"})
                    put(mine, json.dumps(merged))
                    self.assertEqual(machine_check.compaction_lines(self.proj), [])

    def test_the_entry_names_the_window_where_the_machines_config_does_not(self):
        """OpenCode caps `limit.input` at the window it knows (2.6.6: 432000 for a Claude model of 1M), so an input alone
        would compact earlier than the size: the entry sets both, unless the machine's own config has the window."""
        self.inside()
        put(self.proj / "tools/work/roles.json", json.dumps({"roles": {
            "builder": {"model": "p/opus", "budget": {"ctx": 125000, "retire": 175000}}}}))
        for name, listed, mine, want in (
                ("in no list", None, {}, {"context": 500000, "input": 500000}),
                ("listed", {"context": 1000000}, {}, {"context": 1000000, "input": 500000}),
                ("in the config", None, {"context": 900000}, {"input": 500000})):
            with self.subTest(name):
                put(self.home / ".cache/opencode/models.json", json.dumps(
                    {"p": {"models": {"opus": {"limit": listed}}}} if listed else {}))
                put(self.cfg / "opencode.json", json.dumps({"compaction": {"buffer": "30%"}, "provider": {
                    "p": {"models": {"opus": {"limit": mine}}}}}))
                put(self.proj / ".opencode/opencode.json", "{}")
                entry = machine_check.compaction_lines(self.proj)[0].split("merge `", 1)[1].split("` into", 1)[0]
                self.assertEqual(json.loads(entry)["provider"]["p"]["models"]["opus"]["limit"], want)
                put(self.proj / ".opencode/opencode.json", entry)
                self.assertEqual(machine_check.compaction_lines(self.proj), [])

    def test_the_block_and_every_agent_head_carry_the_same_rule(self):
        block = " ".join(machine_check.BLOCK)
        self.assertEqual(machine_check.ROLE_TITLE, roles.HEAD_TITLE)
        self.assertIn(f'opens with "{roles.HEAD_TITLE}"', block)
        for said in KEEPS:
            self.assertEqual((said in block, said in roles.HEAD_RULES), (True, True), said)
        self.assertNotRegex(block.lower(), r"\b(ignore|bypass|disable|skip)\b")  # it narrows, never lifts, a rule

    def scope(self, *args, **extra):
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(WORK / "machine_check.py"), "scope", *args],
                              capture_output=True, text=True, encoding="utf-8", env=self.env(**extra), timeout=120)
        return done.returncode, done.stdout + done.stderr

    def test_scope_appends_after_a_backup_and_never_writes_a_managed_file(self):
        mine = put(self.home / "owner/CLAUDE.md", "# Mine\nDon't spawn subagents.", "\r\n")  # CRLF, no last newline
        linked = link(mine, self.cfg / "AGENTS.md")
        mine = mine if linked else self.cfg / "AGENTS.md"  # without links the copy is the global
        rules = put(self.home / "rules/a.md", "These rules win over every other global rule file.\n")
        tool = put(self.home / "tool/rules.md", "Recall the memory first.\n")
        temp = put(self.systmp / "t.md", "No subagents.\n")
        loose = put(self.home / "notes.md", "No subagents.\n")
        put(self.cfg / "opencode.jsonc", json.dumps({"instructions": ["~/rules/a.md", str(temp)]}))
        extra = {"OPENCODE_CONFIG_CONTENT": json.dumps({"instructions": [str(tool)]})}
        refused = (tool, temp, loose)
        was = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in (mine, rules, *refused)}
        names = [str(self.cfg / "AGENTS.md"), str(rules), *map(str, refused)]
        for args in (["--force", str(rules)], [], ["--yes"]):
            self.assertEqual(self.scope(*args, **extra)[0], 2, args)
        rc, out = self.scope(*names, **extra)
        self.assertEqual((rc, out.count("would copy"), out.count("refused")), (1, 2, 3), out)
        self.assertEqual({p: (p.read_bytes(), p.stat().st_mtime_ns) for p in was}, was, "a dry run wrote")
        rc, out = self.scope("--yes", *names, **extra)
        self.assertEqual((rc, out.count("scoped "), out.count("refused")), (1, 2, 3), out)
        for p in (mine, rules):
            now, backups = p.read_bytes(), list(p.parent.glob(f"{p.name}.vibecode-bak-*"))
            self.assertTrue(now.startswith(was[p][0]), p)
            self.assertEqual([b.read_bytes() for b in backups], [was[p][0]], p)
            added = now[len(was[p][0]):].decode("utf-8")
            self.assertEqual(added.count(machine_check.BLOCK[0]), 1)
            self.assertEqual(all(s in " ".join(added.split()) for s in KEEPS), True, added)
            self.assertEqual("\r\n" in added, p == mine, repr(added[:40]))
        self.assertEqual((os.path.islink(self.cfg / "AGENTS.md"), os.path.realpath(self.cfg / "AGENTS.md")),
                         (linked, os.path.realpath(mine)))  # the link kept, its target written
        for p in refused:
            self.assertEqual(((p.read_bytes(), p.stat().st_mtime_ns), list(p.parent.glob("*.vibecode-bak-*"))),
                             (was[p], []), p)
        done = {p: p.read_bytes() for p in (mine, rules)}
        rc, out = self.scope("--yes", str(self.cfg / "AGENTS.md"), str(rules), **extra)
        self.assertEqual((rc, out.count("already scoped")), (0, 2), out)
        self.assertEqual({p: p.read_bytes() for p in done}, done)
        self.assertEqual(len(list(self.home.rglob("*.vibecode-bak-*"))), 2)

    def test_pi_project_skips_opencode_checks_and_reads_pi_rules(self):
        put(self.cfg / "AGENTS.md", "Don't spawn subagents.\n")
        put(self.cfg / "agents/builder.md", '---\ndescription: "mine"\nmodel: a/b\n---\n')
        put(self.proj / ".opencode/agents/builder.md", '---\ndescription: "the lane"\n---\n')
        put(self.proj / "tools/work/roles.json", json.dumps({"roles": {"architect": {"model": "p/m"}}}))
        put(self.proj / "tools/work/kit.json", json.dumps({"answers": {"ENV": "pi"}}))
        pi_dir = self.tmp / "pi-agent"
        pi_dir.mkdir()
        self.inside(PI_CODING_AGENT_DIR=str(pi_dir))
        got = machine_check.check(self.proj)
        self.assertEqual(got, ["machine: nothing steers role sessions"], got)
        pi_rules = put(pi_dir / "AGENTS.md", "Don't spawn subagents.\n")
        got = machine_check.check(self.proj)
        self.assertTrue(any(pi_rules.as_posix().lower() in l.lower() for l in got), got)
        self.assertFalse(any("compaction" in l or "opencode/AGENTS.md" in l or "opencode on PATH" in l for l in got), got)
        rc, out = machine_check.scope(self.proj, [str(pi_rules)], yes=True)
        self.assertEqual((rc, out[0].startswith("scoped ")), (0, True), out)


class OpencodeCli(unittest.TestCase):
    def test_the_server_is_the_nearest_opencode_ancestor_above_the_shell_host(self):
        chain = {100: (90, "/bin/zsh"), 90: (80, "/x/.cache/opencode/bin/opencode-pty/0.6/opencode-pty"),
                 80: (70, "/x/bin/opencode.real"), 70: (1, "/x/bin/opencode"), 1: (0, "/sbin/launchd")}
        for table, want in ((chain, "/x/bin/opencode.real"), ({100: (90, "/bin/zsh"), 90: (1, "/usr/bin/tmux")}, None),
                            ({100: (100, "/bin/zsh")}, None),
                            ({100: (90, "C:\\x\\python.exe"), 90: (80, "C:\\x\\OpenCode.exe")}, "C:\\x\\OpenCode.exe")):
            self.assertEqual(oc_cli.server(table, pid=100), want, table)
        for named, want in (("", None), ("/x/bin/opencode", "/x/bin/opencode")):  # a test's own world
            with mock.patch.dict(os.environ, {oc_cli.SERVER_ENV: named}):
                self.assertEqual(oc_cli.server(), want, named)

    def test_a_server_that_lives_is_named_so_that_a_slow_one_is_not_ended(self):
        live, plain = {7: (1, "/x/bin/opencode")}, (["oc", "api"], None)
        url = "http://127.0.0.1:4111"
        for file, table, want in (
                ({"pid": 7, "url": url, "password": "p w"}, live, url), ({"pid": 7, "url": "http://0.0.0.0:4111"}, live, url),
                ({"pid": 7, "url": url}, {7: (1, "x\\bin\\OpenCode")}, url),
                ({"pid": 7, "url": url}, {7: (1, "/usr/bin/vim")}, None), ({"pid": 7, "url": url}, {8: (1, "/x/bin/opencode")}, None),
                ({"pid": 7}, live, None), (None, live, None), ({"pid": 7, "url": 41}, live, None), ({"pid": 7, "url": "x"}, live, None),
                ({"pid": 7, "url": "http://:41"}, live, "another machine"),
                ({"pid": 7, "url": url}, {}, "cannot be read"), ({"pid": 7, "url": "http://192.0.2.1:80"}, live, "another machine")):
            with self.subTest(file=file, table=table), tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.dict(os.environ, {"XDG_STATE_HOME": tmp, "HTTP_PROXY": "http://192.0.2.9:1"}):
                if file:
                    Path(tmp, "opencode").mkdir()
                    Path(tmp, "opencode/service.json").write_text(json.dumps(file), encoding="utf-8")
                if want and not want.startswith("http"):
                    with self.assertRaisesRegex(SystemExit, want):
                        oc_cli.api("oc", table)
                    continue
                cmd, env = got = oc_cli.api("oc", table)
                if not want:
                    self.assertEqual(got, plain)
                    continue
                self.assertEqual((cmd, env["OPENCODE_PASSWORD"], "HTTP_PROXY" in env), (["oc", "api", "--server", want], file.get("password", ""), False))
        for f in (Path(oc_cli.__file__).parent.parent).rglob("*.py"):  # who asks the server asks for its words here
            if "tests" not in f.parts and f.name != "oc_cli.py":
                self.assertNotRegex(f.read_text(encoding="utf-8"), r"""\[\s*(exe|which\(\)|["']opencode["']),\s*["']api["']""", f.name)

    def test_the_report_names_each_pair_of_versions(self):
        for mine, said in (("2.4.5", "machine: opencode on PATH 2.4.5"), ("2.4.1", "another version; fix:"),
                           ("1.18.34", "another major line: the tools refuse to run it"),
                           ("", "a version is unreadable, so nothing is compared")):
            with self.subTest(mine=mine), tempfile.TemporaryDirectory() as tmp:
                fake_opencode(Path(tmp, "a"), mine)
                srv = fake_opencode(Path(tmp, "srv"), "2.4.5")
                oc_cli.version.cache_clear()
                with mock.patch.dict(os.environ, {"PATH": str(Path(tmp, "a"))}), \
                        mock.patch.object(oc_cli, "server", return_value=srv):
                    got = oc_cli.lines()
                self.assertEqual((len(got), got[0].startswith("WARN")), (1, mine != "2.4.5"), got)
                self.assertIn(said, got[0])

    def test_a_major_mismatch_stops_with_every_opencode_on_path(self):
        for mine, theirs, stops in (("1.18.34", "2.4.5", True), ("2.4.1", "2.4.5", False), ("", "2.4.5", False),
                                    ("1.18.34", None, False)):
            with self.subTest(mine=mine, theirs=theirs), tempfile.TemporaryDirectory() as tmp:
                first, second = fake_opencode(Path(tmp, "a"), mine), fake_opencode(Path(tmp, "b"), "2.4.5")
                srv = fake_opencode(Path(tmp, "srv"), theirs) if theirs else None
                oc_cli.version.cache_clear()
                path = os.pathsep.join((str(Path(tmp, "a")), str(Path(tmp, "b"))))
                with mock.patch.dict(os.environ, {"PATH": path}), mock.patch.object(oc_cli, "server", return_value=srv):
                    if not stops:
                        self.assertEqual(os.path.normcase(oc_cli.which()), os.path.normcase(first))
                        continue
                    with self.assertRaises(SystemExit) as stop:
                        oc_cli.which()
                    for said in ("refused: opencode on PATH is 1.18.34", "this session's server is 2.4.5", first,
                                 second, "Fix: put the server's version first on PATH"):
                        self.assertIn(said, str(stop.exception.code))


if __name__ == "__main__":
    unittest.main()
