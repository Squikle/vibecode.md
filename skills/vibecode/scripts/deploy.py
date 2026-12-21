"""Deploy the vibecode templates into a project folder.

Usage: python3 -I -X utf8 deploy.py <target> <answers.json> [--with <pack>[,<pack>]] [--no-vault] [--env opencode|claude|pi]

- --env (else the answers' "ENV", else opencode): the work tool it is set up for. opencode: as always. claude: the same
  files, plus templates/claude (CLAUDE.md pointing at AGENTS.md, .claude/settings.json's hooks) and `roles.py gen`'s
  `.claude/agents/` and `.claude/commands/`; the record keeps "ENV". pi: the group `pi`, then `.pi/` from roles.py gen (env_pi.py).

- Copies templates/<group>/** into <target> for each group whose flag is on:
  always, team (team or fleet), solo, reviewers (all or risky), e2e (e2e or perf), remote.
- A <target> in no repository gets `git init -b main` and its first commit (first_commit); one inside a repository is
  kept and gets one commit of the kit files only (never staging dirty owner files, nor a kit file that held the owner's
  uncommitted edits); a subfolder of a repository gets none (that history is the owner's).
- The core is always written; each opt-in pack of setups.json `packs` (vault, kmap, ci-farm, ops-watch, win-compat)
  only when `--with` names it or its answer (`"KMAP": true`) is true; win-compat is on by itself on Windows. The record
  keeps each pack's answer. `--no-vault` (or `"VAULT": false`) keeps the vault off whatever else says.
- The vault on: in a repository whose top is <target> it installs its git hooks (tools/vault/hook.py install); else it
  prints the command for after `git init -b main`.
- Fills {{KEY}} from the answers (missing keys stay visible as {{KEY}}).
- Keeps <!-- if:flag --> ... <!-- endif --> blocks only when the flag is on; `if:!flag` negates; blocks may nest.
- Never overwrites a file; templates named `gitignore` / `gitattributes` are appended to the dotfiles line by line.
- Writes the record tools/work/kit.json: the kit's version, the answers used, each written file's sha256.
- Runs tools/work/owner_profile.py sync (the owner's reply rules where this machine's global lacks them), then
  tools/work/machine_check.py check: what on this machine steers the project's role sessions.
- Prints what it created and skipped, then docs/PROMPTS.md's "Start here" part.
- templates/opencode-global is never copied into a project.

Usage: python3 -I -X utf8 deploy.py upgrade <folder> [<answers.json>] [--take-kit] [--keep-mine] [--apply]
       python3 -I -X utf8 deploy.py status <folder>
- Brings a deployed project to this kit by the record, or says how far behind it is: scripts/kit_upgrade.py.

Usage: python3 -I -X utf8 deploy.py --install [--upgrade] [<project folder>]
- Copies this skill (skills/vibecode) and commands/vibecode.md into the OpenCode config folder (as --global finds it).
  A copy there already: prints both versions (VERSION) and changes nothing; --upgrade replaces the skill whole.
- Makes the project folder when it is missing and writes nothing into it; one line per outcome.

Usage: python3 -I -X utf8 deploy.py --global [--force] [--real-home]
- Refuses the account's own config folder (under its profile's .config, read from the OS) without --real-home.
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


def owner_dirty(folder: pathlib.Path) -> set:
    """Files under folder holding the owner's uncommitted edits (changed, staged or untracked), as posix paths relative
    to it; read before the deploy writes, so the kit commit leaves out a file the kit added lines to (review3 N2)."""
    if not folder.is_dir():
        return set()
    out = set()
    for args in (("ls-files", "-z", "-m", "-o", "--exclude-standard"), ("diff", "--cached", "--name-only", "--relative", "-z")):
        r = git(folder, *args)
        out.update(p for p in (r.stdout or "").split("\0") if p and not r.returncode)
    return out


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


LITE = {"--lite": (lite_attach, 2), "--lite-check": (lite_check, 1), "--lite-detach": (lite_detach, 1)}
ENVS = ("opencode", "claude", "pi")  # --env: the work tool the project is set up for; opencode's files always come


def env_of(argv: list) -> tuple:
    """(env, argv without `--env <env>`); exits 2 on an env outside ENVS."""
    if "--env" not in argv:
        return "opencode", argv
    i = argv.index("--env")
    env = argv[i + 1] if i + 1 < len(argv) else ""
    if env not in ENVS:
        print(f"deploy.py --env takes {' | '.join(ENVS)}, not {env!r}", file=sys.stderr)
        sys.exit(2)
    return env, argv[:i] + argv[i + 2:]


def claude_gen(target: pathlib.Path) -> tuple:
    """`roles.py gen` in the target once `.claude/settings.json` is there: ({path: text} it wrote, its one line)."""
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(target / "tools/work/roles.py"), "gen"], cwd=target,
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        return {}, f"roles.py gen failed ({(r.stderr or r.stdout).strip()[-200:]}): run it in {target}"
    wrote = [p for p in re.findall(r"^wrote (\S+)$", r.stdout, re.M) if p.startswith(".claude/")]
    return ({p: (target / p).read_text(encoding="utf-8") for p in wrote},
            f"{len(wrote)} files under .claude/ (roles.py gen: an agent per role, a command per OpenCode command)")


def claude_hooks(target: pathlib.Path) -> tuple:
    """(Claude Code loads the kit's hooks, a ⚠️ line or ""): a project's own `.claude/settings.json` (never
    overwritten) without them gets the kit's hook groups added per event, its other keys and hooks kept; one that is
    not a JSON object stays as it is, and then nothing is written under `.claude/`."""
    mine, kit = target / ".claude/settings.json", base / "claude/dot-claude/settings.json"
    text = mine.read_text(encoding="utf-8", errors="replace") if mine.is_file() else "{}"
    if "tools/work/claude_hook" in text:  # role_envs.CLAUDE_HOOK: the kit's own, or one already merged
        return True, ""
    ours = json.loads(kit.read_text(encoding="utf-8"))["hooks"]
    try:
        s = json.loads(text)
        hooks = s.setdefault("hooks", {})
        for event, groups in ours.items():
            hooks.setdefault(event, []).extend(groups)
    except (ValueError, AttributeError, TypeError) as e:
        return False, (f"⚠️ your own .claude/settings.json is kept and is not a JSON object with a `hooks` object ({e}):"
                       f" nothing was written under .claude/. Add the hooks in {kit} to it, then run"
                       f" `python3 -I -X utf8 tools/work/roles.py gen`")
    mine.write_text(json.dumps(s, indent=2) + "\n", encoding="utf-8")
    return True, (f"⚠️ your own .claude/settings.json is kept, with the kit's hooks added ({', '.join(ours)}: the spawn"
                  f" gate and the coordinator's state after a compaction): check them in its diff")


sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))  # -I leaves this folder off the path
import env_pi
import kit_upgrade
if sys.argv[1:2] in (["--global"], ["--install"]):
    import kit_install
    sys.exit((kit_install.install_global if sys.argv[1] == "--global" else kit_install.install)(sys.argv[2:]))
if sys.argv[1:2] in (["upgrade"], ["status"]):
    sys.exit(kit_upgrade.main(sys.argv[1:]))
if sys.argv[1:2] and sys.argv[1] in LITE:
    fn, n = LITE[sys.argv[1]]
    if len(sys.argv) != n + 2 or not pathlib.Path(sys.argv[2]).is_dir():
        print(f"usage: deploy.py {sys.argv[1]} <folder>" + (" <answers.json>" if n == 2 else ""), file=sys.stderr)
        sys.exit(2)
    sys.exit(fn(*(pathlib.Path(x).resolve() for x in sys.argv[2:])))
def with_of(argv: list) -> tuple:
    """(the packs `--with` names, argv without each `--with <pack>[,<pack>]`); exits 2 on a pack setups.json lacks."""
    names, rest, known = [], [], kit_upgrade.packs()
    it = iter(argv)
    for x in it:
        if x == "--with":
            names += [n for n in next(it, "").split(",") if n]
        else:
            rest.append(x)
    unknown = sorted(set(names) - set(known))
    if unknown or "--with" in argv and not names:
        print(f"deploy.py --with takes {','.join(known)}" + (f", not {', '.join(unknown)}" if unknown else ": name one"),
              file=sys.stderr)
        sys.exit(2)
    return set(names), rest


env, argv = env_of(sys.argv[1:])
picked, argv = with_of(argv)
args = [x for x in argv if x != "--no-vault"]
if len(args) != 2 or args[0].startswith("-"):
    print("usage: deploy.py <target> <answers.json> [--with <pack>[,<pack>]] [--no-vault] [--env opencode|claude|pi]"
          " | deploy.py --install [--upgrade] [<folder>]"
          " | deploy.py --global [--force] [--real-home]"
          " | deploy.py upgrade <folder> [<answers.json>] [--take-kit] [--keep-mine] [--apply]"
          " | deploy.py status <folder>"
          " | deploy.py --lite <folder> <answers.json> | --lite-check <folder> | --lite-detach <folder>", file=sys.stderr)
    sys.exit(2)
target = pathlib.Path(args[0]).resolve()
dirty = owner_dirty(target)  # before any write
a = json.loads(pathlib.Path(args[1]).read_text(encoding="utf-8"))
env = env if "--env" in sys.argv else env_of(["--env", str(a.get("ENV") or "opencode")])[0]  # or the answers' ENV
if env != "opencode":  # the record keeps it, so an upgrade renders the env's files too; opencode's record is as before
    a["ENV"] = env
a.update(kit_upgrade.pack_answers(a, picked))
if "--no-vault" in sys.argv:
    a["VAULT"] = False
vault = a["VAULT"]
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

# An existing project (the set-up's `EXISTING`; no answer: kit_upgrade.looks_existing, before the deploy) gets no
# `bootstrap` row; its gate commands are `GATE_TYPES` and `GATE_UNIT` (kit_upgrade.answers_of), kept in the record.
a.setdefault("EXISTING", kit_upgrade.looks_existing(target))
# No answer left `{{DATE}}`, `{{IDEA}}` and `{{OWNER}}` in ROADMAP, VISION and AGENTS (kit-trial-fixes-2 4.2); the
# record keeps these.
a.setdefault("DATE", datetime.date.today().isoformat())
a.setdefault("OWNER", "The owner")
a.setdefault("IDEA", "(none given at the set-up)")
scale = a.get("SCALE", "team")
a = kit_upgrade.answers_of(a)
created, skipped, written = [], [], {}
NOTE = pathlib.Path(".work", "first-run.md")  # the first-run tour's note (tools/work/tour.py): a fresh deploy only
worked = (target / "docs/BACKLOG.md").is_file() or (target / ".work/coordinator-log.md").is_file()
rendered = kit_upgrade.render(a, bool(card))
# A registry or a coordinator core with a `{{KEY}}` left runs no builder (the owner's pi try 2026-12-18: a hand-made
# answers file left `{{M_EXEC}}` and `{{EXECUTORS}}`, the watch fired `idle-builder-cap`): refused before any write,
# on pi (this batch's seat; OpenCode and Claude Code keep the UNFILLED warning below, their fixtures deploy partial answers).
MUST_FILL = ("tools/work/roles.json", "docs/workflow/coordinator-core.md")
unfilled = {p: sorted(set(re.findall(r"\{\{([A-Z_0-9]+)\}\}", rendered[p]))) for p in MUST_FILL
            if env == "pi" and p in rendered and not (target / p).exists()}
if unfilled := {p: k for p, k in unfilled.items() if k}:
    print("UNFILLED, nothing deployed: " + "; ".join(f"{p} needs {', '.join(k)}" for p, k in unfilled.items())
          + ". Write each key into the answers (SKILL.md sections 4 to 6: `SETUP`, the `M_*` models), then run it again.",
          file=sys.stderr)
    sys.exit(2)
for path, text in rendered.items():  # a pack off: none of its files (kit_upgrade.render)
    rel = pathlib.Path(path)
    if rel.name in kit_upgrade.LINES:
        dst = target / rel
        have = dst.read_text(encoding="utf-8").splitlines() if dst.exists() else []
        new = [l for l in dict.fromkeys(text.splitlines()) if l and l not in have]
        if new:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text("\n".join(have + new) + "\n", encoding="utf-8", newline="\n")
            created.append(str(rel) + " (lines added)")
        continue
    if rel == NOTE and worked:  # a backlog or a coordinator's log was here before: no tour
        continue
    dst = target / rel
    if dst.exists():
        skipped.append(str(rel))
        continue
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(text, encoding="utf-8", newline="\n")
    created.append(str(rel))
    written[path] = text

for d in ["docs/specs/done", ".work"]:
    (target / d).mkdir(parents=True, exist_ok=True)
# The order log, the head `order.py word` writes; out of the record (its WORD lines grow): with none, no plan review ran
# the order check (kit-trial-fixes-2 4.1). Kept when there.
ORDER_LOG = target / "docs/log/order.md"
if not ORDER_LOG.exists():
    import ast
    src = (base / "always/tools/work/order.py").read_text(encoding="utf-8")
    head = next(n.value for n in ast.parse(src).body if isinstance(n, ast.Assign) and n.targets[0].id == "LOG_HEAD")
    ORDER_LOG.parent.mkdir(parents=True, exist_ok=True)
    ORDER_LOG.write_text(ast.literal_eval(head), encoding="utf-8", newline="\n")
    created.append("docs/log/order.md")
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
print(f"record: {kit_upgrade.RECORD} (`deploy.py status <folder>` compares it with the kit)")
print(kit_upgrade.packs_line(a) + " (`--with <pack>` adds one; setups.json `packs` says what each holds)")
print("first-run note: " + ("none: the folder had docs/BACKLOG.md or .work/coordinator-log.md" if worked else
                            f"{NOTE.as_posix()}, the tour's steps (tools/work/tour.py)" if str(NOTE) in created else "none"))
if "AGENTS.md" in skipped and not (target / "AGENTS.md").read_text(
        encoding="utf-8", errors="replace").partition("\n")[0].rstrip().endswith(KIT_AGENTS):
    print("⚠️ your own AGENTS.md is kept, so the kit's rules for every session are not loaded: merge the kit's"
          " templates/always/AGENTS.md into it by hand")
elif "AGENTS.md" in created and (target / "CLAUDE.md").is_file() and "CLAUDE.md" not in created:  # not the kit's own
    print("⚠️ the kit's AGENTS.md is written beside your own CLAUDE.md: OpenCode reads AGENTS.md now and no longer"
          " reads your CLAUDE.md; merge it into AGENTS.md by hand")
for rules, text in kit_upgrade.nested_rules(rendered).items():  # a folder's own rules file: the root file's two warnings
    dst, mine = target / rules, target / rules.parent / "CLAUDE.md"
    if str(rules) in skipped and dst.read_text(encoding="utf-8", errors="replace").partition("\n")[0] != text.partition("\n")[0]:
        print(f"⚠️ your own {rules.as_posix()} is kept, so the kit's rules for {rules.parent.as_posix()}/ are not loaded:"
              f" merge the kit's into it by hand")
    elif str(rules) in created and mine.is_file() and str(mine.relative_to(target)) not in created:  # not the twin
        print(f"⚠️ the kit's {rules.as_posix()} is written beside your own {mine.relative_to(target).as_posix()}: OpenCode"
              " no longer reads that CLAUDE.md; merge it into the AGENTS.md by hand")
for twin in (kit_upgrade.claude_twins(rendered) | {"CLAUDE.md": ""}) if env == "claude" else ():
    if str(pathlib.Path(twin)) in skipped and "@AGENTS.md" not in (target / twin).read_text(encoding="utf-8", errors="replace"):
        print(f"⚠️ your own {twin} is kept, so Claude Code does not load the kit's rules beside it: add a line"
              " `@AGENTS.md` to it")
left = sorted({m for c in created if not c.endswith(")") for m in re.findall(r"\{\{([A-Z_0-9]+)\}\}", (target / c).read_text(encoding="utf-8"))})
dropped = sorted(c for c in created if c.startswith(".opencode") and c.endswith(".md") and "{{" in (target / c).read_text(encoding="utf-8").split("\n---", 1)[0])
if left:  # a warning, not a refusal (the files are written); dropped: OpenCode 2.4.1's `debug agents` lists no agent
    # whose head holds `{{M_COORD}}` and says nothing (measured)
    print("UNFILLED placeholders: " + ", ".join(left) + (
        "; OpenCode skips these files without a word, a `{{...}}` is left in their head: " + ", ".join(dropped)
        + "; set each role's model with `python3 -I -X utf8 tools/work/roles.py set <role> model=<provider/model>`"
        if dropped else ""))
if a.get("M_PLANREV") and a.get("M_PLANREV") == a.get("M_PRODUCT"):  # allowed when nothing else is at hand
    print(f"WARN: the plan reviewer runs on the product lead's model ({a['M_PLANREV']}): set M_PLANREV to another model"
          " when you have one, so the review sees other blind spots")


def git_init() -> str:
    """A folder in no repository gets one on `main` here, not by a model's step (kit-coord-fix r2 review, finding 2):
    the tools want `main`, and a git with no `init.defaultBranch` makes `master`. A folder inside a repository is kept."""
    top = subprocess.run(["git", "-C", str(target), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if top.returncode == 0:
        return "kept: the folder is in the repository " + top.stdout.strip()
    r = subprocess.run(["git", "init", "-q", "-b", "main", str(target)], capture_output=True, text=True)
    if r.returncode:  # a git older than 2.28 has no `-b`
        r = subprocess.run(["git", "init", "-q", str(target)], capture_output=True, text=True)
        r = r if r.returncode else subprocess.run(["git", "-C", str(target), "symbolic-ref", "HEAD", "refs/heads/main"],
                                                  capture_output=True, text=True)
    if r.returncode:
        return f"`git init -b main` failed ({(r.stderr or r.stdout).strip()[-200:]}): run it by hand"
    return "`git init -b main` done"


FIRST_COMMIT = "Set up the vibecode workflow."


def kit_files() -> list:
    """Relative posix paths of files this deploy created or updated under `target` (for an existing repo's kit commit)."""
    paths = {pathlib.Path(p).as_posix() for p in written}
    paths.update(pathlib.Path(c.removesuffix(" (lines added)")).as_posix() for c in created)
    paths.add(kit_upgrade.RECORD)
    if claude_on and said:
        paths.add(".claude/settings.json")
    if card:
        paths.add(CARD.as_posix())
    return sorted(p for p in paths if (target / p).is_file())


def first_commit(made_repo: bool = True, paths: list = (), held: set = frozenset()) -> str:
    """Commit the kit setup (`FIRST_COMMIT`): in a repository git_init made, everything goes into the initial commit;
    in an existing repository (with or without commits), only the kit's own non-ignored files are staged and committed
    so dirty, untracked, or pre-staged owner files are never touched; a kit file in `held` (it had the owner's
    uncommitted edits before the deploy, owner_dirty) stays out too and is named (review3 N2)."""
    out = sorted(set(paths) & set(held)) if not made_repo else []
    note = f"; left out, they held your uncommitted edits: {', '.join(out)}" if out else ""
    return _first_commit(made_repo, [p for p in paths if p not in out]) + note


def _first_commit(made_repo: bool, paths: list) -> str:
    if made_repo:
        if subprocess.run(["git", "-C", str(target), "rev-parse", "-q", "--verify", "HEAD"], capture_output=True).returncode == 0:
            return "kept: the repository has commits"
        cmds = (["add", "-A"], ["commit", "-q", "-m", FIRST_COMMIT])
    else:
        cand = list(paths)
        if not cand:
            return "kept: no kit files to commit"
        ign = subprocess.run(["git", "-C", str(target), "check-ignore", "-z", "--stdin"],
                             input=("\0".join(cand) + "\0").encode("utf-8"), capture_output=True)
        ignored = {p for p in ign.stdout.decode("utf-8", "replace").split("\0") if p} if ign.returncode == 0 else set()
        keep = [p for p in cand if p not in ignored]
        if not keep:
            return "kept: no kit files to commit"
        r = subprocess.run(["git", "-C", str(target), "add", "--", *keep], capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            return (f"`git add` failed ({(r.stderr or r.stdout).strip()[-200:]}): commit the kit files by hand"
                    f" with the message `{FIRST_COMMIT}`")
        has_head = subprocess.run(["git", "-C", str(target), "rev-parse", "-q", "--verify", "HEAD"], capture_output=True).returncode == 0
        if has_head and subprocess.run(["git", "-C", str(target), "diff", "--cached", "--quiet", "--", *keep],
                                       capture_output=True).returncode == 0:
            return "kept: no kit changes to commit"
        cmds = (["commit", "-q", "-m", FIRST_COMMIT, "--", *keep],)
    for c in cmds:
        r = subprocess.run(["git", "-C", str(target), *c], capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            return (f"`git {' '.join(c[:2])}` failed ({(r.stderr or r.stdout).strip()[-200:]}): commit everything by hand"
                    f" with the message `{FIRST_COMMIT}`")
    sha = subprocess.run(["git", "-C", str(target), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    return f"committed {sha.stdout.strip()} `{FIRST_COMMIT}`"


def vault_hook() -> str:
    """The vault's git hooks (`tools/vault/hook.py install`): only in a repository whose top is the target."""
    import subprocess
    hook = target / "tools" / "vault" / "hook.py"
    if not vault:
        return "none: the vault pack is off (`--with vault`, or `\"VAULT\": true` and `deploy.py upgrade`, adds it)"
    if not hook.is_file():
        return "no tools/vault/hook.py: skipped"
    top = subprocess.run(["git", "-C", str(target), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if top.returncode or os.path.normcase(str(pathlib.Path(top.stdout.strip()).resolve())) != os.path.normcase(str(target)):
        return "not a git repository's top yet: after `git init -b main`, run `python3 -I tools/vault/hook.py install`"
    r = subprocess.run([sys.executable, "-I", str(hook), "install", "--repo", str(target)], capture_output=True, text=True)
    last = (r.stdout.strip().splitlines() or [r.stderr.strip() or f"exit {r.returncode}"])[-1]
    return last + ("" if r.returncode == 0 else " (see `python3 -I tools/vault/hook.py print`)")


JOBS_SYNC = "python3 -I -X utf8 tools/jobs/jobs.py sync --apply"  # alive.py's JOBS["restart"]


def jobs_note() -> str:
    """The team tools' background jobs are opencode automations: a deploy can't make them (`jobs.py sync --apply`
    needs `opencode api`'s service and makes live automations on this machine), so it names the step; until it ran,
    `alive.py` and the alive alarm say `no beat yet` for each job (kit-port-watch r2 review, finding 1)."""
    if not ((target / "tools/work/alive.py").is_file() and (target / "tools/jobs/jobs.py").is_file()):
        return ""
    if (target / ".pi/extensions/jobs.ts").is_file():  # the owner's pi try 2026-12-18: automations outlived the project
        return ("background jobs: they run in the coordinator's pi chat (`.pi/extensions/jobs.ts`) while it is open,"
                " as no OpenCode automation; never run `jobs.py sync --apply` for them")
    return (f"background jobs: after the first commit, run `{JOBS_SYNC}` in {target} once, with OpenCode installed"
            " (it makes the jobs' automations and runs each once); until then each new session's prompt gets"
            " `ALERT critical off: <job>, no beat yet`")


def start_note(tool: str = "opencode") -> str:
    """OpenCode loads `.opencode/` (agents, commands, plugins) and `AGENTS.md` from the folder it starts in and above,
    never below (`scripts/tests/test_opencode_load.py`): a target under its repository's top says where to start."""
    top = subprocess.run(["git", "-C", str(target), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if top.returncode or os.path.normcase(str(pathlib.Path(top.stdout.strip()).resolve())) == os.path.normcase(str(target)):
        return str(target)
    return (f"{target}, not the repository's top {top.stdout.strip()}: a session started at the top loads none of"
            f" this folder's agents, commands, plugins or AGENTS.md (`cd {target}`, then `{tool}`)")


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
claude_on, said = claude_hooks(target) if env == "claude" else (False, "")
if said:
    print(said)
if claude_on:
    made, said = claude_gen(target)
    written.update(made)
    print("claude: " + said)
if env == "pi":
    made, said = env_pi.deploy_pi(target)
    written.update(made)
    print("pi: " + said)
old = json.loads((target / kit_upgrade.RECORD).read_text(encoding="utf-8")) if (target / kit_upgrade.RECORD).is_file() else {}
kit_upgrade.write_record(target, kit_upgrade.record_of(  # as on disk: `roles.py set` rewrote some (`deploy.py status` reads it)
    a, {p: (target / p).read_text(encoding="utf-8") for p in written}, old.get("files")))
print(kit_upgrade.sync_profile(target) or "owner profile: no tools/work/owner_profile.py", kit_upgrade.machine(target),
      sep="\n")
made_repo = (git_said := git_init()).startswith("`git init -b main` done")
print("git: " + git_said)
if env == "pi" and (said := env_pi.exclude_setup(target)):
    print("pi setup: " + said)
top = git_said.removeprefix("kept: the folder is in the repository ")
if not made_repo and top != git_said and not pathlib.Path(top).samefile(target):  # review3 N2: the parent's history
    print(f"first commit: none: the folder is inside the repository {top}, whose history is yours: commit the kit"
          f" files there by hand if you want them, with the message `{FIRST_COMMIT}`")
elif made_repo or git_said.startswith("kept:"):
    print("first commit: " + first_commit(made_repo, kit_files(), dirty))
print("vault hook: " + vault_hook() + ("; how it works: tools/vault/README.md" if vault else ""))
print({"claude": "start Claude Code here: ", "pi": "start pi here: "}.get(env, "start OpenCode here: ") + start_note(env))
if note := jobs_note():
    print(note)
prompts = (target / "docs/PROMPTS.md")
if prompts.exists():
    t = prompts.read_text(encoding="utf-8")
    i, j = t.find("## Start here"), t.find("\n## ", t.find("## Start here") + 5)
    print("\n" + (t[i:j] if i >= 0 else t[:3000]))
# Last, so the setup session ends on it: a live run's setup offered "Build it directly now" and the work never
# reached the product lead (kit-trial-final split-1-b, 2026-12-16; SKILL.md section 7).
hop = "/coordinator" if (target / "docs/workflow/lane-brief.md").is_file() or env == "pi" else "/product"  # cli.hop
how = f" with `claude --agent {hop[1:]}`" if claude_on else ""  # the role's agent keeps its body over compactions
# The pi setup chat's folder (pi-setup/index.ts sets it; the shell may have `cd`-ed): another one than the target gets
# the target in its `.pi/vibecode-target`, and the setup moves the chat there, forked (review3 N6: the owner's try
# 2026-12-18 ran `vibecode` in his home folder, deployed elsewhere, and the chat stayed home with no `hop`).
setup_dir = pathlib.Path(os.environ.get("VIBECODE_SETUP") or target).resolve()
moved = env == "pi" and setup_dir != target and env_pi.setup_on(setup_dir) and not env_pi.setup_on(target)
if moved:
    (setup_dir / ".pi" / "vibecode-target").write_text(f"{target}\n", encoding="utf-8")
if moved:
    print(f"\nHAND-OFF (end your answer with it, then stop: this setup session builds nothing and offers no build): "
          f"Setup done: this chat moves to `{target}` and goes on there as `{hop}` by itself once this turn ends.")
elif env == "pi" and env_pi.setup_on(target):  # the `vibecode` CLI's pi setup chat hands itself off (pi-setup/index.ts)
    print(f"\nHAND-OFF (end your answer with it, then stop: this setup session builds nothing and offers no build): "
          f"Setup done: this chat goes on as `{hop}` by itself once this turn ends.")
else:
    print(f"\nHAND-OFF (end your answer with it, then stop: this setup session builds nothing and offers no build): "
          f"Open a new session in `{target}`{how} and type `{hop}`.")
