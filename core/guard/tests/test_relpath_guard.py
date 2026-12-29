"""`relpath.mjs` and the plugin `relpath-guard.js`: a shell command that hands
`[IO.File]`/`[IO.Directory]` a non-rooted literal path is refused, since .NET reads it against the process folder (the
main tree), not pwsh's location. A rooted literal, `$PWD`, `Join-Path`, a variable it cannot read or a call that is only
text (a string, a comment) passes."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import common  # noqa: E402, F401  # in a project it refuses a test that is started by itself

WORK = Path(__file__).resolve().parents[1]
MJS = WORK / "relpath.mjs"
PLUGIN = WORK / "relpath-guard.js"
NODE = shutil.which("node")

CASES = [  # (id, the command, the paths refused: none passes)
    ("a relative write", "[IO.File]::WriteAllText('web/src/x.ts', 'a')", ["web/src/x.ts"]),
    ("System.IO, double quotes", '[System.IO.File]::ReadAllText("docs\\a.md")', ["docs\\a.md"]),
    ("a directory", "[IO.Directory]::CreateDirectory('.work\\x')", [".work\\x"]),
    ("Copy's second path", "[IO.File]::Copy('C:\\a\\b.txt', 'b.txt')", ["b.txt"]),
    ("a variable set relative in the command", "$f='web\\src\\a.ts'; [IO.File]::WriteAllText($f, $t)",
     ["web\\src\\a.ts"]),
    ("any case and spaces", "[io.file]::AppendAllText( \".\\log.txt\" ,'x')", [".\\log.txt"]),
    ("a tilde: .NET does not expand it", "[IO.File]::WriteAllText('~\\x.txt','a')", ["~\\x.txt"]),
    ("two calls after a cd", "cd C:\\x; [IO.File]::Exists('a'); [IO.File]::Delete('b')", ["a", "b"]),
    ("a drive letter", "[IO.File]::WriteAllText('C:\\Projects\\x.ts', 'web/src/y')", []),
    ("forward slashes", "[IO.File]::ReadAllText('C:/a/b.txt')", []),
    ("a share", '[IO.File]::ReadAllText("\\\\server\\share\\a")', []),
    ("$PWD in the string", '[IO.File]::WriteAllText("$PWD\\web\\x.ts", $t)', []),
    ("Join-Path", "[IO.File]::WriteAllText((Join-Path $PWD 'web\\x.ts'), $t)", []),
    ("a variable set from $PWD", '$f="$PWD\\web\\x.ts"; [IO.File]::WriteAllText($f,$t)', []),
    ("a variable set elsewhere: let through", "[IO.File]::WriteAllText($f, $t)", []),
    ("Set-Content takes pwsh's location", "Set-Content web\\x.ts 'a'", []),
    ("not File or Directory", "[IO.Path]::Combine('a','b')", []),
    ("GetFullPath with one argument", "[IO.Path]::GetFullPath('web/x.ts')", ["web/x.ts"]),
    ("GetFullPath with a base", "[IO.Path]::GetFullPath('x', 'C:\\b')", []),
    ("a new FileInfo and StreamWriter", "[IO.FileInfo]::new('a.ts'); [System.IO.StreamWriter]::new('b.ts')",
     ["a.ts", "b.ts"]),
    ("New-Object, in brackets or bare", "New-Object IO.StreamWriter('a.ts'); New-Object -TypeName System.IO.FileStream "
     "-ArgumentList 'b.bin', 'Create'; $w = New-Object IO.StreamWriter($p)", ["a.ts", "b.bin"]),
    ("only text: a here-string, then a real call",
     "$t = @'\n[IO.File]::Delete('z')\n'@\n[IO.File]::WriteAllText('w.ts', $t)", ["w.ts"]),
    ("only text: a commit message", "git commit -m \"Refuse [IO.File]::WriteAllText('x.txt') calls\"", []),
    ("only text: comments", "# [IO.File]::Delete('a')\n<# [IO.File]::Delete('b') #> Set-Content a#b.txt x", []),
    ("only text: a child pwsh starts in pwsh's location", "pwsh -Command \"[IO.File]::WriteAllText('x.txt','a')\"", []),
]

HARNESS = """const m = await import(process.argv[2]); let hook
await m.default.setup({tool: {hook: async (_n, f) => { hook = f }}})
for (const [tool, agent, command] of JSON.parse(process.argv[3])) {
  try { await hook({tool, agent, sessionID: "ses_test", input: {command}}); console.log("PASS") }
  catch (e) { console.log("REFUSE " + e.message) } }"""


def node(*args: str, stdin: str = "") -> str:
    done = subprocess.run([NODE, *args], input=stdin, capture_output=True, text=True, encoding="utf-8", timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return done.stdout


@unittest.skipIf(NODE is None, "no node")
class RelpathGuard(unittest.TestCase):
    def test_the_matcher_refuses_only_a_non_rooted_literal(self):
        script = (f"import {{ readFileSync }} from 'node:fs'; import {{ relative }} from {json.dumps(MJS.as_uri())};"
                  "const cmds = JSON.parse(readFileSync(0, 'utf8'));"
                  "console.log(JSON.stringify(cmds.map((c) => relative(c).map((h) => h.path))))")
        refused = json.loads(node("--input-type=module", "-e", script, stdin=json.dumps([c[1] for c in CASES])))
        for (name, command, want), got in zip(CASES, refused):
            with self.subTest(name):
                self.assertEqual(got, want, command)

    def test_the_plugin_refuses_a_lane_and_lets_the_coordinator_and_other_tools_through(self):
        bad = "[IO.File]::WriteAllText('web/src/x.ts', 'a')"
        calls = [("shell", "builder", bad), ("bash", "integrator", bad), ("shell", "coordinator", bad),
                 ("read", "builder", bad), ("shell", "builder", "[IO.File]::WriteAllText('C:\\x.ts', 'a')")]
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "h.mjs").write_text(HARNESS, encoding="utf-8")
        # This guard logs a refusal in the checkout its own file lies in, so a copy in a made-up one is loaded.
        (tmp / ".git").mkdir()
        shutil.copytree(WORK, tmp / "guard", ignore=shutil.ignore_patterns("tests", "__pycache__"))
        said = node(str(tmp / "h.mjs"), (tmp / "guard" / PLUGIN.name).as_uri(), json.dumps(calls)).splitlines()
        self.assertTrue(said[0].startswith("REFUSE relpath-guard: [IO.File]::WriteAllText reads 'web/src/x.ts'"), said)
        self.assertIn("Join-Path $PWD", said[0])
        self.assertTrue(said[1].startswith("REFUSE relpath-guard"), said)
        self.assertEqual(said[2:], ["PASS", "PASS", "PASS"])
        log = tmp / ".work/kit/refused.jsonl"
        self.assertEqual([json.loads(x)["role"] for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else [],
                         ["builder", "integrator"], "each refusal is logged in the made-up checkout, not in the one this test lies in")


if __name__ == "__main__":
    unittest.main()
