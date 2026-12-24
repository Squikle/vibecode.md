"""`kit deploy` tries each guard by calling its `setup` with a stand-in for what the coding tool hands it, and refuses one
that throws. So every guard here is set up without a coding tool, in a project, without one, and without its table."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from guard_run import GUARD, NODE, TABLE

GUARDS = ("git-guard", "relpath-guard", "nested-rules", "outside", "key-wall", "alarm", "ctx", "after-cut", "first-agent", "home-out", "model-there", "waits")
# The stand-in of `core/deploy/deploy.py`: it has every name, and each can be called, awaited and read through.
SETUP = """import { pathToFileURL } from "node:url"
console.log = console.error
const hooks = []
const get = (_, key) => (key === "then" ? undefined : key === Symbol.toPrimitive ? () => "" : key === "hook" ? (name) => { hooks.push(name) } : (["agent", "subscribe"].includes(key) && hooks.push(key), any))
const any = new Proxy(function () {}, { get, apply: () => any })
for (const name of process.argv.slice(2)) try {
  hooks.length = 0
  const guard = (await import(pathToFileURL(`${process.argv[1]}/${name}.js`))).default
  await guard.setup(any)
  process.stdout.write(`${guard.id} ${hooks.length ? "hooked" : "no hook"}\\n`)
} catch (e) { process.stdout.write(`${name} threw ${e?.message ?? e}\\n`) }
process.exit()"""


class Setup(unittest.TestCase):
    def test_every_guard_sets_up_without_a_coding_tool(self):
        tested = {f.stem for f in GUARD.glob("*.js")}
        self.assertEqual(set(GUARDS), tested, "a guard is missing in this test")
        for repo, table in ((True, True), (False, True), (True, False), (False, False)):
            with self.subTest(repo=repo, table=table), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                kit = Path(tmp, "tools", "kit")
                (kit / "guard").mkdir(parents=True)
                (kit / "roles").mkdir()
                Path(tmp, "package.json").write_text('{"type": "module"}', encoding="utf-8")
                for f in [f for f in GUARD.iterdir() if f.is_file()] + [TABLE] * table:
                    (kit / f.parent.name / f.name).write_bytes(f.read_bytes())
                if repo:
                    subprocess.run(["git", "init", "-q", "-b", "main", tmp], check=True, capture_output=True)
                done = subprocess.run([NODE, "--input-type=module", "-e", SETUP, str(kit / "guard"), *GUARDS], cwd=tmp, timeout=60,
                                      capture_output=True, text=True, encoding="utf-8",
                                      env={**os.environ, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)})
                self.assertEqual([f"{g} hooked" for g in GUARDS], done.stdout.splitlines(), done.stderr)


if __name__ == "__main__":
    unittest.main()
