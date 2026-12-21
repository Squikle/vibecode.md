"""`roles.py gate --check`: the spawn gate's two settings in this tree, each refused with its fix when missing.
- The plugin `.opencode/plugins/spawn-gate.js` sends a call's `model` as `--model` (`model-tier` judges nothing
  without it): node loads a copy of it beside a stub `roles.py` that refuses with the argv it got, and fires one
  `subagent` call with a model. With no node on PATH the plugin's text is read instead, and the line says so.
- Each role in CAPPED sets `budget.cap_resume` in `tools/work/roles.json` (`resume-cap` judges nothing without it);
  `false` is a choice and passes, a missing key is refused.
- Each role in ASKS_YES sets `budget.require_yes` (`plan-yes` reads it; an upgrade keeps a registry from before it),
  the same way.
Exit 0 with `gate check ok: ...`, else 1 with one `gate check: <what>; fix: <what>` line per miss.
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

CAPPED = ("architect", "product", "designer")  # the roles whose resumes re-send a large context (RESUME_DOC)
ASKS_YES = ("architect", "product", "pregroomer", "plan-review")  # the kit ships `budget.require_yes: true` on these
PROBE = "p/probe#check"
STUB = 'import json, sys\nprint("gate: " + json.dumps(sys.argv[1:]))\nsys.exit(1)\n'
FIRE = """const plugin = (await import(process.argv[1])).default
let hook
await plugin.setup({ tool: { hook: (_name, f) => { hook = f } } })
try {
  await hook({ tool: "subagent", sessionID: "ses_check", input: { agent: "helper", prompt: "check", model: process.argv[2] } })
  console.log("passed")
} catch (x) {
  console.log(String(x?.message ?? x))
}"""


def plugin_of(root):
    for folder in (".opencode", "dot-opencode"):  # a deployed tree; the kit's own templates
        p = pathlib.Path(root) / folder / "plugins" / "spawn-gate.js"
        if p.is_file():
            return p
    return None


def fired(plugin, node):
    """(the argv the plugin gave `roles.py gate`, or None; what came back instead)."""
    with tempfile.TemporaryDirectory() as d:
        tree = pathlib.Path(d)
        (tree / ".opencode" / "plugins").mkdir(parents=True)
        (tree / "tools" / "work").mkdir(parents=True)
        copy = tree / ".opencode" / "plugins" / "spawn-gate.js"
        shutil.copyfile(plugin, copy)
        (tree / "tools" / "work" / "roles.py").write_text(STUB, encoding="utf-8")
        done = subprocess.run([node, "--input-type=module", "-e", FIRE, copy.as_uri(), PROBE], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=60,
                              env={**os.environ, "SPAWN_GATE_PYTHON": sys.executable})
        last = (done.stdout.strip().splitlines() or [done.stderr.strip() or "no output"])[-1]
        if last.startswith("gate: "):
            return json.loads(last[len("gate: "):]), last
        log = tree / ".work" / "telemetry" / "spawn-gate.log"
        said = log.read_text(encoding="utf-8").strip().splitlines()[-1] if log.is_file() else last
        return None, said[:160]


def model_problem(root, node=None):
    """`(how it was checked, the miss or "")` for the plugin's `--model`."""
    plugin = plugin_of(root)
    if plugin is None:
        return "", ("no .opencode/plugins/spawn-gate.js: no spawn is gated; fix: copy it from the kit "
                    "(templates/always/dot-opencode/plugins/spawn-gate.js)")
    fix = 'fix: add `if (e.input?.model) args.push("--model", String(e.input.model))` after its `--session` line'
    node = node if node is not None else shutil.which("node")
    if not node:
        text = plugin.read_text(encoding="utf-8")
        return "read (no node on PATH)", "" if '"--model"' in text else f"spawn-gate.js never sends --model; {fix}"
    argv, said = fired(plugin, node)
    if argv is None:
        return "run", f"spawn-gate.js never reached roles.py gate ({said}); fix: run node on it and read the error"
    at = argv.index("--model") + 1 if "--model" in argv else len(argv)
    if argv[at:at + 1] != [PROBE]:
        return "run", f"spawn-gate.js called roles.py gate without --model {PROBE}; {fix}"
    return "run through node", ""


def cap_problems(reg):
    return [f"{r} has no budget.cap_resume in tools/work/roles.json, so its resumes are never capped; fix: "
            f"python3 -I -X utf8 tools/work/roles.py set {r} budget.cap_resume=true (false: keep them uncapped)"
            for r in CAPPED if r in reg["roles"] and "cap_resume" not in reg["roles"][r]["budget"]]


def yes_problems(reg):
    return [f"{r} has no budget.require_yes in tools/work/roles.json, so the coordinator starts it fresh with no yes of "
            f"the owner's; fix: python3 -I -X utf8 tools/work/roles.py set {r} budget.require_yes=true (false: no yes "
            "needed)" for r in ASKS_YES if r in reg["roles"] and "require_yes" not in reg["roles"][r]["budget"]]


def main(reg_path, root, node=None):
    reg = json.loads(pathlib.Path(reg_path).read_text(encoding="utf-8"))
    how, miss = model_problem(root, node)
    bad = ([miss] if miss else []) + cap_problems(reg) + yes_problems(reg)
    if bad:
        print("\n".join(f"gate check: {b}" for b in bad))
        return 1
    caps = ", ".join(f"{r} {str(reg['roles'][r]['budget']['cap_resume']).lower()}" for r in CAPPED
                     if r in reg["roles"])
    yes = ", ".join(f"{r} {str(reg['roles'][r]['budget']['require_yes']).lower()}" for r in ASKS_YES
                    if r in reg["roles"])
    print(f"gate check ok: spawn-gate.js sends --model ({how}); cap_resume: {caps or 'no capped role here'}; "
          f"require_yes: {yes or 'no planning role here'}")
    return 0
