"""The build's self-check (`tools/vault/vault_links.py`): every wikilink in a built note resolves to a note, a heading
of it or a Bases view; the ones that do not are `dangling` in vaultify's JSON line and `dangling:` lines on stderr (the
git hook says so in one line). A link inside code is text, not a link; `[[Now]]` is vault_now's, outside the build.

python3 -I -X utf8 -m unittest discover -s tools/vault/tests      (stdlib only; needs git on PATH)"""
import io, json, shutil, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vaultify  # noqa: E402
from vault_links import dangling  # noqa: E402

FILES = {
    "AGENTS.md": "# Agents\n\nRead [[docs/HANDOVER]] first.\n",
    "docs/BACKLOG.md": "# Backlog\n\n| # | Batch | Status | What |\n|---|---|---|---|\n| 1 | `alpha` The first | ready | a thing |\n",
    "docs/MERGES.md": "# Merges\n\n### 2026-01-02 10:00 · alpha · 185a7f18\n\n- **What:** a thing\n",
    "docs/HANDOVER.md": "# Handover\n\n## 3. The loop\n\nSee [[AGENTS]].\n",
    "docs/specs/alpha.md": "# alpha\n\nThe first spec.\n",
}


class Links(unittest.TestCase):
    def test_a_note_a_heading_a_view_and_now_resolve_the_rest_dangle(self):
        out = {"a/One.md": b"# One\n\n## Part two: more\n", "Views.base": b"views:\n  - type: table\n    name: Open\n",
               "b.md": ("[[One]] [[a/One]] [[a/One.md]] [[One#Part two: more]] [[one|shown]] [[Views.base#Open]] "
                        "![[Now]]\n[[Ghost]] [[One#No such part]] [[Views.base#Closed]]\n"
                        "`[[in code]]`\n```\n[[in a fence]]\n```\n").encode("utf-8")}
        self.assertEqual(dangling(out), ["b.md: [[Ghost]]", "b.md: [[One#No such part]]", "b.md: [[Views.base#Closed]]"])


@unittest.skipIf(shutil.which("git") is None, "git is not installed")
class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def build(self, files):
        src = self.tmp / "src"
        for rel, text in files.items():
            (src / rel).parent.mkdir(parents=True, exist_ok=True)
            (src / rel).write_bytes(text.encode("utf-8"))
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = vaultify.main(["--src", str(src), "--vault", str(self.tmp / "vault")])
        return code, json.loads(out.getvalue().strip().splitlines()[-1]), err.getvalue()

    def test_the_built_vault_has_no_dangling_link_of_its_own(self):
        code, res, err = self.build(FILES)
        self.assertEqual((code, res["dangling"]), (0, 0), err)
        self.assertNotIn("dangling:", err)

    def test_a_dangling_link_in_a_doc_is_counted_and_named_and_never_the_exit_code(self):
        code, res, err = self.build({**FILES, "docs/HANDOVER.md": "# Handover\n\nSee [[GHOST]] and `[[code]]`.\n"})
        self.assertEqual((code, res["dangling"]), (0, 1))
        self.assertIn("dangling: docs/HANDOVER.md: [[GHOST]]", err)


if __name__ == "__main__":
    unittest.main()
