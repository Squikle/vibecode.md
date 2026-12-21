"""Each fix of the kit's newest upgrade steps, by a text it leaves in a deployed file. `deploy.py status` and
`deploy.py upgrade` print a `fix missing` line for each fix the project's files lack, so a coordinator on an older
version learns the issue and its CHANGELOG step, not only which files are behind. A file the upgrade never writes
(the registry, a doc kept as the project's) keeps its line until the project merges the fix by that step.
scripts/tests/test_upgrade.py holds each text to the kit's own files and each step to the CHANGELOG.
"""
import pathlib

FIXES = (  # (CHANGELOG upgrade step, the issue, ((a deployed file, a text it holds once fixed; "": the file itself), ...))
    (33, "each owner word is read at the act it governs", (("tools/work/owner_words.py", ""),)),
    (33, "a session retires by its measured context, and past its retire takes no new work",
     (("tools/work/role_ctx.py", "def retire_of"), (".opencode/plugins/ctx-guard.js", ""),
      ("tools/work/roles.json", '"retire"'))),
    (34, "each role agent opens with its brief, this project's rules over machine-wide ones and its search roots",
     ((".opencode/agents/helper.md", "## This role, every turn"), ("tools/work/roles.py", "ROOT_SEARCH"),
      ("AGENTS.md", "search from `/`"))),
    (34, "the owner-profile fallback loads only when no machine-wide rules file a session loads holds the rules",
     (("tools/work/owner_profile.py", "OPENCODE_CONFIG_CONTENT"),)),
    (34, "machine-wide rules, same-named global agents, compaction and PATH's opencode are checked, with a scoped fix"
         " on the owner's yes", (("tools/work/machine_check.py", ""),)),
    (34, "the tools refuse a PATH opencode of another major line than the session's server",
     (("tools/work/oc_cli.py", ""), ("tools/work/role_data.py", "import oc_cli"))),
    (35, "a worktree removal through OpenCode's tool asks the owner first, a forced one too",
     (("tools/work/roles.py", 'a.get("ask", [])'), ("tools/work/roles.json", '"ask_why"'))),
    (39, "a merge refuses a skip added to an existing test and a branch's edit of the gate's lists, and the gate reads"
         " those lists at the base", (("tools/work/kept_tests.py", ""), ("tools/ci/gate_core.py", "def lists_ref"))),
    (40, "a deploy writes one kit test, the wiring smoke; the kit's unit tests stay in the kit",
     (("tools/work/tests/test_kit_smoke.py", ""),)),
    (41, "the session scans are gone: their background jobs leave the manifest",
     (("tools/jobs/jobs.json", "(watchdog on a solo deploy)"),)),
    (43, "the opt-in packs: the core reads a spec's Try and calls opencode itself, and finds the main tree with no pack",
     (("tools/work/cause.py", "def spec_tries("), ("tools/work/oc_cli.py", "def opencode("),
      ("tools/work/main_work.mjs", ""))),
)


def missing(target: pathlib.Path, kit: dict) -> list[str]:
    """One line per fix whose files in `target` lack it; only the files `kit` (this project's render) holds."""
    out = []
    for step, issue, files in FIXES:
        lacks = []
        for path, text in files:
            p = target / path
            if path not in kit:
                continue
            if not p.is_file():
                lacks.append(f"{path} (missing)")
            elif text not in p.read_text(encoding="utf-8", errors="replace"):
                lacks.append(f"{path} (without it)")
        if lacks:
            out.append(f"fix missing (CHANGELOG upgrade step {step}): {issue}: {', '.join(lacks)}")
    return out
