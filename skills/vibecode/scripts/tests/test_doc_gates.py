"""The briefs' numbers are the gates' numbers, and no brief caps what the owner may want whole.

A rule a brief states and no gate holds was broken the day it was written; a number a doc and a gate both state drifts
(the checkpoint's "~25 KB" beside the gate's 20 KB); a kit cap on a prompt's length ("at most ~250 words") overrode an
owner who wanted full context. `python3 -X utf8 -m unittest discover -s scripts/tests -p test_doc_gates.py`."""
import json
import re
import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2]
T = SKILL / "templates"
sys.path.insert(0, str(T / "always" / "tools" / "work"))
import audit_prompts  # noqa: E402
import lessons  # noqa: E402
import machine_check  # noqa: E402
import role_ctx  # noqa: E402
import role_gate  # noqa: E402

REG = json.loads((T / "always" / "tools" / "work" / "roles.json").read_text(encoding="utf-8"))
CAP = re.compile(r"(?i)\b(?:spawn prompt|prompt|brief)s?\b[^.\n]{0,25}?\b(?:at most|under|max(?:imum)?|no more than|"
                 r"≤)\s*~?\s*\d+\s*(?:words|lines)\b|~\d+ words")


def text(rel):
    return (T / rel).read_text(encoding="utf-8")


def retire(role):
    return REG["roles"][role]["budget"]["retire"]


class DocGates(unittest.TestCase):
    def test_no_brief_caps_a_spawn_prompt_by_its_length(self):
        """An answer's shape stays a brief's call; a prompt's length is the owner's (the audit counts it, never trips)."""
        docs = [p for p in T.rglob("*.md") if "tests" not in p.parts and "agents" not in p.parts]
        self.assertEqual([f"{p.relative_to(T)}: {m.group(0)}" for p in docs for m in CAP.finditer(
            p.read_text(encoding="utf-8"))], [])
        long = audit_prompts.check_prompts([{"id": "s", "tag": "L1", "text": "word " * 5000}])[0]
        self.assertEqual((long["value"], long["trip"]), (1.0, False))

    def test_each_doc_number_is_its_gate_s(self):
        for rel, said in (("team/docs/workflow/coordinator-more.md", f"under {role_gate.NOW_CAP // 1024} KB (the gate's "
                                                                     f"`NOW_CAP`)"),
                          ("always/docs/workflow/architect.md", "**retire at your `budget.retire`**"),
                          ("always/docs/workflow/product.md", "**You retire at your `budget.retire`**"),
                          ("team/docs/workflow/coordinator.md", "**retires at `budget.retire`**, its queue"),
                          ("team/docs/workflow/coordinator.md", f"retires at {retire('integrator') // 1000}k, its "
                                                                "`budget.retire`"),
                          ("team/docs/workflow/integrator-brief.md", f"{retire('integrator') // 1000}k context** (your "
                                                                     "`budget.retire`")):
            with self.subTest(rel=rel, said=said):
                self.assertIn(said, " ".join(text(rel).split()))
        self.assertEqual(role_gate.NOW_CAP % 1024, 0)

    def test_the_snippets_limits_compact_where_the_table_says(self):
        """`role_ctx.SIZES` is the one place of a model's size: the entries the owner merges, the numbers named beside
        them for other makers and SKILL.md's say the same."""
        snippet, skill = text("opencode-global/opencode.snippet.jsonc"), (SKILL / "SKILL.md").read_text(encoding="utf-8")
        limit = {row[0]: machine_check.input_for(row[1], "30%") for row in role_ctx.SIZES}
        claude = limit.pop(role_ctx.SIZES[0][0])
        self.assertEqual({int(n) for n in re.findall(r'"input": (\d+)', snippet + skill)}, {claude})
        for name, at in limit.items():
            with self.subTest(name):
                self.assertRegex(snippet.lower(), rf"{name.replace('-', '[- ]')}[^;]*?\b{at} \(")

    def test_each_tag_of_a_kit_mistakes_file_names_an_act(self):
        """A tag's typo drops its lesson from the act that should read it: `lessons.py check` names it in a project,
        this names it in the kit."""
        files = sorted(T.glob("*/docs/workflow/*-mistakes.md"))
        self.assertTrue(files)
        got = [(f.name, x["id"], x["bad"]) for f in files
               for x in lessons.bullets(f, "Known mistakes", f.stem.removesuffix("-mistakes"), f.name) if x["bad"]]
        self.assertEqual(got, [])
        tagged = lessons.bullets(T / "team/docs/workflow/coordinator-mistakes.md", "Known mistakes", "coordinator", "")
        self.assertEqual({a for x in tagged for a, _r in x["tags"]}, set(lessons.ACTS))  # each act has a kit lesson


if __name__ == "__main__":
    unittest.main()
