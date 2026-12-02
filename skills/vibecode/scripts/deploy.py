"""Deploy the vibecode templates into a project folder.

Usage: python3 -I -X utf8 deploy.py <target> <answers.json> [--no-vault]

- Copies templates/<group>/** into <target> for each group whose flag is on:
  always, team (team or fleet), solo, reviewers (all or risky), e2e (e2e or perf), remote.
- The docs vault (tools/vault/) is on: in a repository whose top is <target> it installs its git hooks
  (tools/vault/hook.py install); else it prints the command for after `git init -b main`. `--no-vault` or `"VAULT": false`
  in the answers leaves tools/vault/ out (the gate and integrate skip it).
- Fills {{KEY}} from the answers (missing keys stay visible as {{KEY}}).
- Keeps <!-- if:flag --> ... <!-- endif --> blocks only when the flag is on; `if:!flag` negates; blocks may nest.
- Never overwrites a file; templates named `gitignore` / `gitattributes` are appended to the dotfiles line by line.
- Prints what it created and skipped, then docs/PROMPTS.md's "Start here" part.
- templates/opencode-global is never copied into a project.

Usage: python3 -I -X utf8 deploy.py --install [--upgrade] [<project folder>]
- Copies this skill (skills/vibecode) and commands/vibecode.md into the OpenCode config folder (as --global finds it).
  A copy there already: prints both versions (VERSION) and changes nothing; --upgrade replaces the skill whole.
- Makes the project folder when it is missing and writes nothing into it; one line per outcome.

Usage: python3 -I -X utf8 deploy.py --global [--force]
- Copies templates/opencode-global's plugins/*, tui-plugins/* and scripts/* into your OpenCode config folder
  ($XDG_CONFIG_HOME/opencode, else ~/.config/opencode) only where missing (--force: overwrite the kit's own files).
- Never edits opencode.jsonc or cli.json: prints the cli.json lines and the config snippet instead.

Usage: deploy.py --lite <folder> <answers.json> | --lite-check <folder> | --lite-detach <folder>
- --lite writes templates/lite/card.md as <folder>/.opencode/skills/this-project/SKILL.md and nothing else
  ("GIT": "machine" adds its line to git's exclude file); a card there already: nothing written.
- --lite-check prints the card's sizes against CAPS, exit 1 over one; --lite-detach removes a lite card.
- A full deploy over a lite card takes its project and idea, sets the `card` flag, and updates its mark.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import datetime, json, os, pathlib, re, shutil, subprocess, sys

base = pathlib.Path(__file__).resolve().parent.parent / "templates"
CARD = pathlib.Path(".opencode", "skills", "this-project", "SKILL.md")  # lite's one file; OpenCode lists it as a skill
CARD_FORMAT = "1"  # the card's format number, in its mark: a copied kit has no version to read
CAPS = {"description": 157, "card": 4096, "folder": 20 * 1024}  # bytes; 157 B + id + list markup = 100 tokens
PARTS = ("WHAT", "RUN", "WHERE", "DECISIONS")  # the card's four parts, filled only on the owner's "save"
GROW_LINE = "- Work of several sessions, or sessions side by side: say once in the session that `/vibecode` sets up the full workflow."
KIT_AGENTS = ": rules for every AI session"  # the end of the kit's AGENTS.md first line
FIRST_VERSION = "2.1.0"  # the first version with a VERSION file: an installed copy without one is older


def card_of(folder: pathlib.Path) -> dict | None:
    """The card's head (the kit's mark, the project), its idea ("What it is") and each size; None: no card there."""
    path = folder / CARD
    if not path.is_file():
        return None
    raw = path.read_bytes()
    text = raw.decode("utf-8", "replace")
    head, meta, body = {}, {}, text
    m = re.match(r"---\r?\n(.*?)\r?\n---\r?\n(.*)", text, re.S)
    if m:  # read by line: flat keys, values quoted; the standard library has no YAML reader
        body = m.group(2)
        for line in m.group(1).splitlines():
            k = re.match(r"(\s*)([\w/.-]+):\s*(.*?)\s*$", line)
            if k:
                v = k.group(3)
                try:
                    v = json.loads(v) if v.startswith('"') else v.strip("'")
                except ValueError:
                    v = v.strip('"')
                (meta if k.group(1) else head)[k.group(2)] = str(v)
    what = re.search(r"^## What it is[ \t]*\r?\n(.*?)(?=^## |\Z)", body, re.S | re.M)
    return {"marked": "vibecode/scale" in meta, "scale": meta.get("vibecode/scale", ""),
            "source": meta.get("vibecode/source", ""), "project": meta.get("vibecode/project", ""),
            "idea": what.group(1).strip() if what else "",
            "sizes": {"description": len(head.get("description", "").encode("utf-8")), "card": len(raw),
                      "folder": sum(p.stat().st_size for p in path.parent.rglob("*") if p.is_file())}}


def git(folder: pathlib.Path, *args) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, encoding="utf-8")


def exclude_of(folder: pathlib.Path) -> tuple:
    """The exclude file git reads for folder, and the card folder's line in it; (None, None) outside a repository."""
    pre = git(folder, "rev-parse", "--show-prefix")
    if pre.returncode:
        return None, None
    path = pathlib.Path(git(folder, "rev-parse", "--git-path", "info/exclude").stdout.strip())
    return (path if path.is_absolute() else folder / path), f"/{pre.stdout.strip()}{CARD.parent.as_posix()}/"


def unexclude(folder: pathlib.Path) -> str:
    """Takes the card folder's line out of the exclude file; returns what it removed, or ''."""
    path, line = exclude_of(folder)
    if not path or not path.is_file():
        return ""
    lines = path.read_bytes().decode("utf-8").splitlines(keepends=True)
    kept = [l for l in lines if l.rstrip("\r\n") != line]
    if kept == lines:
        return ""
    path.write_bytes("".join(kept).encode("utf-8"))
    return f"{line} from {path.as_posix()}"


def lite_check(folder: pathlib.Path) -> int:
    card = card_of(folder)
    if card is None:
        print(f"no card at {(folder / CARD).as_posix()}")
        return 1
    over = [w for w, cap in CAPS.items() if card["sizes"][w] > cap]
    for w, cap in CAPS.items():
        print(f"{w}: {card['sizes'][w]} B (cap {cap})" + (" OVER: cut it by hand" if w in over else ""))
    if not card["marked"]:
        print("not the kit's card: no vibecode/scale under metadata")
    return 1 if over or not card["marked"] else 0


def lite_attach(folder: pathlib.Path, answers: pathlib.Path) -> int:
    """Writes the card and nothing else (no root file, no docs, no .gitignore line, no git init); see SKILL.md "Lite"."""
    a = json.loads(answers.read_text(encoding="utf-8"))
    card, agents = card_of(folder), folder / "AGENTS.md"
    if (folder / "docs/BACKLOG.md").is_file() or (agents.is_file() and agents.read_text(
            encoding="utf-8", errors="replace").partition("\n")[0].rstrip().endswith(KIT_AGENTS)):
        print("a full vibecode deploy is here already (docs/BACKLOG.md or the kit's AGENTS.md): lite writes nothing")
        return 0
    if card and card["marked"]:
        print(f"attached already ({card['scale']}): nothing written")
        return lite_check(folder)
    if (folder / CARD).parent.exists():
        print(f"a this-project skill that is not the kit's is at {(folder / CARD).parent.as_posix()}: left as it is,"
              " nothing written")
        return 1
    project = str(a.get("PROJECT") or folder.name)
    parts = {k: str(a.get(k) or "").strip() for k in PARTS}
    head = {"CARD": CARD_FORMAT, "DATE": a.get("DATE") or datetime.date.today().isoformat(), "PROJECT": project,
            "SOURCE": a.get("SOURCE") or ("inferred" if any(parts.values()) else "empty")}
    text = (base / "lite" / "card.md").read_text(encoding="utf-8")
    for k, v in head.items():
        text = text.replace("{{%s}}" % k, json.dumps(str(v), ensure_ascii=False))
    for k, v in {**parts, "PROJECT_TEXT": " ".join(project.split())}.items():
        text = text.replace("{{%s}}" % k, v)
    (folder / CARD).parent.mkdir(parents=True, exist_ok=True)
    (folder / CARD).write_text(re.sub(r"\n{3,}", "\n\n", text), encoding="utf-8", newline="\n")
    print(f"attached: {CARD.as_posix()}")
    path, line = exclude_of(folder)
    if a.get("GIT") == "machine" and path:
        if git(folder, "check-ignore", "-q", CARD.as_posix()).returncode == 0:
            print("git ignores the card already: no exclude line")
        else:
            have = path.read_bytes().decode("utf-8") if path.is_file() else ""
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((have + ("" if not have or have.endswith("\n") else "\n") + line + "\n").encode("utf-8"))
            print(f"this machine only: {line} added to {path.as_posix()}")
    elif a.get("GIT") == "git" and path:
        print(f'commit it alone: git add -- {CARD.as_posix()} && git commit -m "Attach vibecode lite." -- {CARD.as_posix()}')
    return lite_check(folder)


def grow_card(folder: pathlib.Path, was: str, scale: str) -> list:
    """After a full deploy over a lite card: its mark takes the scale, the line offering /vibecode and the exclude
    line go (a lane's worktree and a second machine need the card in git). Returns what to tell the owner."""
    path, notes = folder / CARD, []
    text = path.read_bytes().decode("utf-8")
    new = re.sub(r'^(\s+vibecode/scale:)[^\r\n]*', lambda m: f'{m.group(1)} "{scale}"', text, count=1, flags=re.M)
    if GROW_LINE in new:
        new = re.sub("^" + re.escape(GROW_LINE) + r"\r?\n", "", new, flags=re.M)
    elif was == "lite":
        notes.append(f"the card's line offering /vibecode was changed by hand: left in {CARD.as_posix()}")
    if new != text:
        path.write_bytes(new.encode("utf-8"))
        notes.append(f"the card ({CARD.as_posix()}) is kept; its mark says {scale}")
    ex = unexclude(folder)
    if ex:
        notes.append(f"removed {ex}: commit the card with the deploy")
    return notes


def lite_detach(folder: pathlib.Path) -> int:
    card = card_of(folder)
    if not card or card["scale"] != "lite":
        print("no lite card of the kit's here (a foreign or a grown card is left as it is): nothing removed")
        return 1
    tracked = git(folder, "ls-files", "--error-unmatch", CARD.as_posix()).returncode == 0
    gone = [(folder / CARD).parent]
    shutil.rmtree(gone[0])
    for d in (gone[0].parent, gone[0].parent.parent):  # skills/, .opencode/: only when the card was all they held
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
            gone.append(d)
    out = [p.relative_to(folder).as_posix() + "/" for p in gone] + [x for x in [unexclude(folder)] if x]
    print("removed: " + ", ".join(out))
    if tracked:
        print("the card was in git: commit its removal")
    return 0


def config_home() -> pathlib.Path:
    return pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config") / "opencode"


def version_of(skill: pathlib.Path) -> str:
    v = skill / "VERSION"
    return v.read_text(encoding="utf-8").strip() if v.is_file() else f"before {FIRST_VERSION}"


def install(args: list) -> int:
    """Copies this skill and its command into the OpenCode config folder; makes the project folder, empty."""
    upgrade = "--upgrade" in args
    rest = [x for x in args if x != "--upgrade"]
    if len(rest) > 1 or any(x.startswith("-") for x in rest):
        print("usage: deploy.py --install [--upgrade] [<project folder>]", file=sys.stderr)
        return 2
    kit, home = base.parent, config_home()
    skill, cmd = home / "skills" / "vibecode", home / "commands" / "vibecode.md"
    new, old = version_of(kit), version_of(skill) if skill.exists() else None
    print(f"OpenCode config folder: {home.as_posix()}")
    if (skill.exists() or cmd.exists()) and not upgrade:
        print(f"a copy is there already: installed {old or 'a command alone'}, this one {new}; nothing changed"
              " (ask the owner, then rerun with --upgrade to replace it)")
    else:
        if skill.exists():
            shutil.rmtree(skill)  # whole: a file the new version dropped would still be deployed
        shutil.copytree(kit, skill, ignore=shutil.ignore_patterns("__pycache__"))
        cmd.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(kit.parents[1] / "commands" / "vibecode.md", cmd)
        print(f"replaced the skill ({old}) with {new} in {skill.as_posix()}" if old
              else f"copied the skill ({new}) to {skill.as_posix()}")
        print(f"copied the command to {cmd.as_posix()}")
    if rest:
        p = pathlib.Path(rest[0]).expanduser().resolve()
        if p.exists():
            held = p.is_dir() and any(p.iterdir())
            print(f"the project folder {p.as_posix()} is there already: left as it is"
                  + ("; it holds files, so /vibecode asks before deploying around them" if held else ""))
        else:
            p.mkdir(parents=True)
            print(f"made the project folder {p.as_posix()}: empty until /vibecode")
    return 0


def install_global(args: list) -> int:
    if any(x != "--force" for x in args) or len(args) > 1:
        print("usage: deploy.py --global [--force]", file=sys.stderr)
        return 2
    force, kit, home = bool(args), base / "opencode-global", config_home()
    done, kept, tui = [], [], []
    for sub in ("plugins", "tui-plugins", "scripts"):
        for src in sorted((kit / sub).iterdir()) if (kit / sub).is_dir() else []:
            dst = home / sub / src.name
            if sub == "tui-plugins":
                tui.append(dst.as_posix())
            if dst.exists() and not force:
                kept.append(f"{sub}/{src.name}")
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, dst, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
            else:
                shutil.copy2(src, dst)
            done.append(f"{sub}/{src.name}")
    print(f"OpenCode config folder: {home}")
    print(f"copied {len(done)}: {', '.join(done) or '-'}")
    if kept:
        print(f"kept (already there; --force overwrites) {len(kept)}: {', '.join(kept)}")
    if tui:
        print("\nTUI plugins: add to \"plugins\" in " + (home / "cli.json").as_posix() + " (deploy never edits it):")
        print("  \"plugins\": [" + ", ".join(json.dumps(t) for t in tui) + "]")
        print("then restart the TUI. ctxpick's CLI (bin/) needs node >= 23.6.")
    print("\nprompt-polish: set POLISH_MODEL and ONLY_PROVIDERS at the top of plugins/prompt-polish/index.js.")
    print("rtk (not vendored): install rtk, then `rtk init -g --opencode`.")
    if (kit / "plugins" / "pacer").is_dir():
        print("pacer: no cli.json line (its TUI files load from beside index.js); restart OpenCode, then the TUI.")
        print("  Everything is off until `/pacer`. Needs python (python3 off Windows; $PACER_PYTHON overrides).")
        print("  How it works: " + (kit / "pacer.md").as_posix())
    if (kit / "plugins" / "news").is_dir():
        print("todo (news): no cli.json line; restart OpenCode, then the TUI. `/todo` opens the list of 📌 lines.")
        print("  How it works: " + (kit / "README.md").as_posix() + " (section: todo)")
    if (kit / "scripts" / "metrics").is_dir():
        print("metrics: a no-model shell automation every 10 min runs scripts/metrics/metrics.py (0 tokens).")
        print("  How it works: " + (kit / "README.md").as_posix() + " (section: metrics)")
    print("\nMerge by hand into " + (home / "opencode.jsonc").as_posix() + " (deploy never edits it):\n")
    print((kit / "opencode.snippet.jsonc").read_text(encoding="utf-8"))
    return 0


LITE = {"--lite": (lite_attach, 2), "--lite-check": (lite_check, 1), "--lite-detach": (lite_detach, 1)}
if sys.argv[1:2] == ["--global"]:
    sys.exit(install_global(sys.argv[2:]))
if sys.argv[1:2] == ["--install"]:
    sys.exit(install(sys.argv[2:]))
if sys.argv[1:2] and sys.argv[1] in LITE:
    fn, n = LITE[sys.argv[1]]
    if len(sys.argv) != n + 2 or not pathlib.Path(sys.argv[2]).is_dir():
        print(f"usage: deploy.py {sys.argv[1]} <folder>" + (" <answers.json>" if n == 2 else ""), file=sys.stderr)
        sys.exit(2)
    sys.exit(fn(*(pathlib.Path(x).resolve() for x in sys.argv[2:])))
args = [x for x in sys.argv[1:] if x != "--no-vault"]
if len(args) != 2 or args[0].startswith("-"):
    print("usage: deploy.py <target> <answers.json> [--no-vault] | deploy.py --install [--upgrade] [<folder>]"
          " | deploy.py --global [--force]"
          " | deploy.py --lite <folder> <answers.json> | --lite-check <folder> | --lite-detach <folder>", file=sys.stderr)
    sys.exit(2)
target = pathlib.Path(args[0]).resolve()
a = json.loads(pathlib.Path(args[1]).read_text(encoding="utf-8"))
vault = "--no-vault" not in sys.argv and a.get("VAULT", True) is not False  # the docs vault: on unless opted out
setup = None
if a.get("SETUP"):  # the row picked from setups.json: its shape fills what the answers leave out
    setup = json.loads((base.parent / "setups.json").read_text(encoding="utf-8"))["setups"].get(a["SETUP"])
    if setup is None:
        print(f"no setup {a['SETUP']!r} in setups.json (scripts/advise.py lists them): nothing deployed", file=sys.stderr)
        sys.exit(2)
    for k in ("scale", "executors", "reviewers", "tests"):
        a.setdefault(k.upper(), setup[k])
card = card_of(target)
card = card if card and card["marked"] else None
if card:  # growing a lite card: its project and idea, never asked twice
    a["PROJECT"] = a.get("PROJECT") or card["project"] or target.name
    if not a.get("IDEA") and card["idea"]:
        a["IDEA"] = card["idea"] if card["source"] == "owner" else "(inferred from the folder) " + card["idea"]

scale, rev, tests = a.get("SCALE", "team"), a.get("REVIEWERS", "all"), a.get("TESTS", "e2e")
flags = {
    "always": True,
    "team": scale in ("team", "fleet"),
    "fleet": scale == "fleet",
    "solo": scale == "solo",
    "reviewers": rev in ("all", "risky"),
    "reviewers_all": rev == "all",
    "reviewers_risky": rev == "risky",
    "e2e": tests in ("e2e", "perf") or bool(a.get("REMOTE")),  # a second machine keeps the if:e2e lines that print the lock command
    "perf": tests == "perf",
    "remote": bool(a.get("REMOTE")),
    "cap": a.get("USAGE") == "cap",
    "local": a.get("USAGE") == "local",
    "vault": vault,
    "card": bool(card),
}
# Older answer files name two roles by their old names (planner -> product lead, CTO -> architect) or lack the newer
# roles: fall back to the old key, then to the reviewer's model (top, high) or the integrator's.
for new, old in (("M_PRODUCT", "M_PLANNER"), ("M_ARCH", "M_CTO")):
    if not a.get(new) and a.get(old):
        a[new] = a[old]
for k, fallback in (("M_PRODUCT", "M_REVIEW"), ("M_ARCH", "M_REVIEW"), ("M_ARCH_QUICK", "M_REVIEW"),
                    ("M_PLANREV", "M_REVIEW"), ("M_PREGROOM", "M_REVIEW"), ("M_DOCS", "M_INTEG")):
    if not a.get(k):
        a[k] = a.get(fallback) or a.get("M_ARCH") or a.get("M_BUILDER", "")
a.setdefault("M_REVIEW_DELTA", a.get("M_INTEG") or a.get("M_REVIEW", ""))  # a delta review of docs or tools only: the mid model
a.setdefault("REVIEW_STEP", {"all": "every batch", "risky": "batches marked `Review: yes` in their spec", "none": "no batch"}[rev])


def on(flag: str) -> bool:
    return not flags.get(flag[1:], False) if flag.startswith("!") else flags.get(flag, False)


BLOCK = re.compile(r"<!-- if:(!?\w+) -->\r?\n?((?:(?!<!-- if:).)*?)<!-- endif -->\r?\n?", re.S)  # innermost first


def fill(text: str) -> str:
    while True:
        new = BLOCK.sub(lambda m: m.group(2) if on(m.group(1)) else "", text)
        if new == text:
            break
        text = new
    return re.sub(r"\{\{([A-Z_0-9]+)\}\}", lambda m: str(a.get(m.group(1), m.group(0))), text)


created, skipped = [], []
for group in ["always", "team", "solo", "reviewers", "e2e", "remote"]:
    root = base / group
    if not flags[group] or not root.exists():  # e2e has no file now: its flag keeps the if:e2e doc lines
        continue
    for src in sorted(p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts):  # a local test run leaves .pyc
        rel = src.relative_to(root)
        if not vault and rel.parts[:2] == ("tools", "vault"):  # the gate and integrate skip a missing tools/vault/
            continue
        text = fill(src.read_text(encoding="utf-8"))
        if rel.name in ("gitignore", "gitattributes"):
            dst = target / rel.parent / ("." + rel.name)
            have = dst.read_text(encoding="utf-8").splitlines() if dst.exists() else []
            new = [l for l in text.splitlines() if l and l not in have]
            if new:
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text("\n".join(have + new) + "\n", encoding="utf-8", newline="\n")
                created.append(str(dst.relative_to(target)) + " (lines added)")
            continue
        if rel.parts[0] == "dot-opencode":  # kept un-dotted here so opencode never loads the templates as config
            rel = pathlib.Path(".opencode", *rel.parts[1:])
        dst = target / rel
        if dst.exists():
            skipped.append(str(rel))
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text, encoding="utf-8", newline="\n")
        created.append(str(rel))

for d in ["docs/specs/done", ".work"]:
    (target / d).mkdir(parents=True, exist_ok=True)
grown = grow_card(target, card["scale"], scale) if card else []

print(f"created {len(created)}:")
for c in created:
    print("  " + c)
if skipped:
    print(f"skipped (already there) {len(skipped)}:")
    for s in skipped:
        print("  " + s)
for g in grown:
    print("lite card: " + g)
if "AGENTS.md" in skipped and not (target / "AGENTS.md").read_text(
        encoding="utf-8", errors="replace").partition("\n")[0].rstrip().endswith(KIT_AGENTS):
    print("⚠️ your own AGENTS.md is kept, so the kit's rules for every session are not loaded: merge the kit's"
          " templates/always/AGENTS.md into it by hand")
elif "AGENTS.md" in created and (target / "CLAUDE.md").is_file():
    print("⚠️ the kit's AGENTS.md is written beside your own CLAUDE.md: OpenCode reads AGENTS.md now and no longer"
          " reads your CLAUDE.md; merge it into AGENTS.md by hand")
left = sorted({m for c in created if not c.endswith(")") for m in re.findall(r"\{\{([A-Z_0-9]+)\}\}", (target / c).read_text(encoding="utf-8"))})
if left:
    print("UNFILLED placeholders:", ", ".join(left))
if a.get("M_PLANREV") and a.get("M_PLANREV") == a.get("M_PRODUCT"):  # allowed when nothing else is at hand
    print(f"WARN: the plan reviewer runs on the product lead's model ({a['M_PLANREV']}): set M_PLANREV to another model"
          " when you have one, so the review sees other blind spots")


def vault_hook() -> str:
    """The vault's git hooks (`tools/vault/hook.py install`): only in a repository whose top is the target."""
    import subprocess
    hook = target / "tools" / "vault" / "hook.py"
    if not vault:
        return "off (--no-vault or \"VAULT\": false): no tools/vault/, no hooks"
    if not hook.is_file():
        return "no tools/vault/hook.py: skipped"
    top = subprocess.run(["git", "-C", str(target), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if top.returncode or os.path.normcase(str(pathlib.Path(top.stdout.strip()).resolve())) != os.path.normcase(str(target)):
        return "not a git repository's top yet: after `git init -b main`, run `python3 -I tools/vault/hook.py install`"
    r = subprocess.run([sys.executable, "-I", str(hook), "install", "--repo", str(target)], capture_output=True, text=True)
    last = (r.stdout.strip().splitlines() or [r.stderr.strip() or f"exit {r.returncode}"])[-1]
    return last + ("" if r.returncode == 0 else " (see `python3 -I tools/vault/hook.py print`)")


def apply_setup() -> str:
    """The picked setup's modes and weekly caps into the registry this deploy wrote, by its one writer `roles.py set`."""
    rel = pathlib.Path("tools", "work", "roles.json")
    if str(rel) not in created:
        return "the project's own tools/work/roles.json is kept: set modes and caps with `roles.py set`"
    reg, done = json.loads((target / rel).read_text(encoding="utf-8"))["roles"], []
    for role in sorted(set(setup["modes"]) | set(setup["budget_week"])):
        mode, week = setup["modes"].get(role, reg[role]["mode"]), setup["budget_week"].get(role, reg[role]["budget"]["week"])
        pairs = ([f"mode={mode}"] if mode != reg[role]["mode"] else []) + (
            [f"budget.week={week}"] if week != reg[role]["budget"]["week"] else [])
        if not pairs:
            continue
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(target / "tools/work/roles.py"), "set", role, *pairs],
                           capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            return f"stopped at {role}: {(r.stderr or r.stdout).strip()[-200:]}"
        done.append(f"{role} {' '.join(pairs)}")
    return "; ".join(done) or "the seeds as they are"


if setup:
    print(f"setup {a['SETUP']}: " + apply_setup())
print("vault hook: " + vault_hook() + ("; how it works: tools/vault/README.md" if vault else ""))
prompts = (target / "docs/PROMPTS.md")
if prompts.exists():
    t = prompts.read_text(encoding="utf-8")
    i, j = t.find("## Start here"), t.find("\n## ", t.find("## Start here") + 5)
    print("\n" + (t[i:j] if i >= 0 else t[:3000]))
