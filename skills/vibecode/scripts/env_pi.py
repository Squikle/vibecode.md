"""`deploy.py --env pi`: a project set up for the Pi coding agent (`pi`) as well as OpenCode.

Every OpenCode file comes as before; the answers' "ENV": "pi" (kept in the record, so an upgrade renders them too)
turns on the template group `pi` (`.pi/AGENTS.md`, `.pi/extensions/`, `docs/workflow/pi.md`), and `deploy_pi` then
runs `roles.py gen` in the target, which writes `.pi/prompts/` and `.pi/settings.json` from the registry
(tools/work/roles_pi.py). Where each OpenCode file is in pi, and what pi cannot do: docs/workflow/pi.md.
"""
import pathlib
import re
import subprocess
import sys

ENVS = ("opencode", "pi")


def env_of(argv: list) -> tuple:
    """(env, argv without `--env <env>`); no `--env`: (None, argv). Exits 2 on an env outside ENVS."""
    if "--env" not in argv:
        return None, argv
    i = argv.index("--env")
    env = argv[i + 1] if i + 1 < len(argv) else ""
    if env not in ENVS:
        print(f"deploy.py --env takes {' | '.join(ENVS)}, not {env!r}", file=sys.stderr)
        sys.exit(2)
    return env, argv[:i] + argv[i + 2:]


def deploy_pi(target: pathlib.Path) -> tuple:
    """`roles.py gen` in the target once the group `pi` is there: ({path: text} it wrote under `.pi/`, its one line)."""
    r = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(target / "tools/work/roles.py"), "gen"],
                       cwd=target, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        return {}, f"roles.py gen failed ({(r.stderr or r.stdout).strip()[-200:]}): run it in {target}"
    wrote = sorted({p for p in re.findall(r"^wrote (\S+)$", r.stdout, re.M) if p.startswith(".pi/")})
    hop = "/coordinator" if (target / "docs/workflow/lane-brief.md").is_file() else "/product"  # as the HAND-OFF line
    return ({p: (target / p).read_text(encoding="utf-8") for p in wrote},
            f"{len(wrote)} files under .pi/ (roles.py gen: a prompt per OpenCode command, the model); start pi here:"
            f" `pi \"{hop}\"` (trust the folder once, or `--approve`); what pi lacks: docs/workflow/pi.md")
