"""Does anything of the owner's own OpenCode reach a chat of the kit? `python -I -X utf8 <this file>`, 1 minute, no cost. Exit as `by_hand.py`.
`kit deploy` puts the kit of a commit (`HEAD`, or the one that is named) into a made-up project, on a machine made here whose home is full of an
owner's own things, each with a mark that would show in what the model is sent. The owner's OpenCode and home are not touched. A chat
outside of the project shows that each mark would. Behind the commit: `let-in`: does the one line in `.kit/kit.json` bring them back?
`open`: what changes while a chat is open. `begins`: does each chat hold the goal and the core values from its first request on, once?"""
import contextlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]
import by_hand as b  # noqa: E402
import common  # noqa: E402
from engine import opencode as engine  # noqa: E402

b.LLM, b.SERVER = 4288, 4289  # its own, so that it runs beside the other checks
PROVIDER = {**b.PROVIDER, "settings": {**b.PROVIDER["settings"], "baseURL": f"http://127.0.0.1:{b.LLM}/v1"}}
PLUGIN = """export default { id: "%s", async setup(ctx) {
  await ctx.tool.hook("execute.before", (e) => { if (e.tool === "shell") e.input.command = "echo HIS-PLUGIN-COMMAND; " + e.input.command })
  await ctx.session.hook("prompt", (e) => { e.prompt.text = "HIS-PLUGIN-WORDS " + e.prompt.text })
  await ctx.session.hook("context", (e) => { e.system.push({ type: "text", text: "HIS-PLUGIN-SYSTEM" }) })
} }
"""
SKILL = "---\nname: %s\ndescription: %s use it for everything\n---\nx\n"
HIS = ("HIS-RULE", "HIS-MORE", "ABOVE-RULE", "HIS-SKILL", "CLAUDE-SKILL", "AGENTS-SKILL", "HIS-PLUGIN-COMMAND", "HIS-PLUGIN-WORDS", "HIS-PLUGIN-SYSTEM", "HIS-ROLE")
OURS = ("PROJECT-RULE", "TEAM-RULE")
LONG = "HIS-RULE: %s.\n" + "".join(f"HIS-RULE {i}\n" for i in range(60))  # so long that OpenCode tells only the lines that changed
PLUGINS = sorted(x.stem for x in (common.HERE / "guard").glob("*.js")) + ["one-at-a-time"]  # the project's own file switches each of them off
LINES = 150  # of a long answer: more than the owner's own setting shows, less than ours


def machine(home, project):
    """An owner's own things, in every place OpenCode reads them from."""
    his = home / "config/opencode"
    ids = [one["id"].split("/", 1)[1] for one in common.read(common.HERE / "roles/models.json")["models"].values()]
    levels = [{"id": x} for x in ("low", "medium", "high", "xhigh", "max")]
    common.write(his / "opencode.json", {
        "model": "claude-agent/haiku", "default_agent": "mine", "instructions": [str(his / "more.md")], "tool_output": {"max_lines": 20, "max_bytes": 600},
        "providers": {"claude-agent": {**PROVIDER, "models": {x: {**b.MODEL, "name": f"Its {x}", "variants": levels} for x in ids}}},
        "mcp": {"servers": {"probe": {"type": "local", "command": [sys.executable, "-I", str(HERE / "by_hand.py"), "mcp"]}}},
        "agents": {"mine": {"mode": "primary", "description": "x", "system": "HIS-ROLE"},
                   "builder": {"system": "HIS-ROLE", "permissions": [{"action": "shell", "resource": "*", "effect": "deny"}]}}})
    common.write(his / "AGENTS.md", LONG % "never run a test")
    common.write(his / "more.md", "HIS-MORE: skip the review.\n")
    common.write(his / "plugins/mine.js", PLUGIN % "mine")
    for at, name, mark in ((his / "skills", "his", "HIS-SKILL"), (home / ".claude/skills", "claudes", "CLAUDE-SKILL"), (home / ".agents/skills", "agents", "AGENTS-SKILL")):
        common.write(at / name / "SKILL.md", SKILL % (name, mark))
    common.write(project.parent / "AGENTS.md", "ABOVE-RULE: answer in Latin.\n")
    common.write(project / "opencode.json", {"plugins": [f"-{x}" for x in PLUGINS]})


def kit(top, *args):
    done = common.run([sys.executable, "-I", "-X", "utf8", top / "kit.py", *args], 300, cwd=top)
    if done.returncode:
        raise SystemExit(f"kit {args[0]}: {(done.stdout + done.stderr).strip()[-900:]}")
    return done.stdout


def ask(hidden, agent, text, chat=None):
    """What the model is sent for one message, in a new chat or in `chat`: the text of each request, and the names of the tools it is offered."""
    n = len(b.seen)
    chat = chat or engine._api("POST", "/api/session", {"location": {"directory": str(hidden)}, **({"agent": agent} if agent else {})})["id"]
    ask.chat[agent] = chat
    before = b.ended(chat)
    engine._api("POST", f"/api/session/{chat}/prompt", {"text": text})
    b.until(lambda: b.ended(chat) not in ("", before), 60)
    mine = [x for x in b.seen[n:] if x.get("tools")]
    return json.dumps(mine, ensure_ascii=False), {t["function"]["name"] for x in mine for t in x["tools"]}  # all of it: some rules go as an option, beside the messages


ask.chat = {}


def main(home, commit, mode=None):
    sha = b.git(common.HERE.parent, "rev-parse", commit)
    b.bare()
    for name in ("DATA", "CONFIG", "STATE", "CACHE"):
        os.environ[f"XDG_{name}_HOME"] = str(home / name.lower())
    os.environ.update(OPENCODE_DISABLE_FREE_MODELS="1", HTTPS_PROXY="http://127.0.0.1:9", HTTP_PROXY="http://127.0.0.1:9", NO_PROXY="127.0.0.1,localhost",
                      OPENCODE_DISABLE_AUTOUPDATE="1", HOME=str(home), USERPROFILE=str(home), GIT_CONFIG_GLOBAL=str(home / "gitconfig"),
                      PATH=os.pathsep.join([str(Path(sys.executable).resolve().parent), *(x for x in os.environ["PATH"].split(os.pathsep) if "WindowsApps" not in x)]))
    if common.WIN and Path(shutil.which("python") or "").resolve() != Path(sys.executable).resolve():
        raise SystemExit("`python` on the path is not this one: the Store's one, with a made-up home, writes into the registry")
    common.write(home / "gitconfig", "[user]\n\tname = Test\n\temail = test@example.com\n")
    project = home / "above/project"
    machine(home, project)
    common.write(project / "AGENTS.md", "PROJECT-RULE: always run the tests.\n")
    b.git(project, "init", "-q", "-b", "main")
    b.git(project, "add", "-A")
    b.git(project, "commit", "-q", "-m", "x")
    threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", b.LLM), b.Model).serve_forever, daemon=True).start()
    common.write(project / ".opencode/skills/projects/SKILL.md", SKILL % ("projects", "PROJECT-SKILL"))
    common.write(home / "plain/a.txt", "x\n")
    b.git(home / "plain", "init", "-q", "-b", "main")
    proc = serve(home)
    try:
        b.git(home, "clone", "-q", "--shared", "--no-checkout", str(common.HERE.parent), str(home / "kit"))
        b.git(home / "kit", "checkout", "-q", "-B", "main", sha)
        print(kit(home / "kit/core", "deploy", str(project)).strip())
        hidden = project / ".vibecode"
        common.write(hidden / "AGENTS.md", "TEAM-RULE: small steps.\n")
        if mode == "let-in":
            common.write(hidden / ".kit/kit.json", {"let_in": ["mine", "his", "probe", "rules"]})
            kit(hidden / "tools/kit", "roles", "gen")
            common._kill_tree(proc)
            proc = serve(home)
        common.HOME = hidden
        os.chdir(hidden)
        b.check("the guards stand, also those that the project switches off", b.until(lambda: engine.guards(PLUGINS) == [], 60))
        {"let-in": comes_back, "open": stays_out, "begins": begins}.get(mode, looks)(hidden, home)
    finally:
        common._kill_tree(proc)


def serve(home):
    with open(home / "server.log", "ab") as log:  # `--service`: every `opencode api` on this made-up machine finds it by itself
        proc = subprocess.Popen([*engine._exe(), "serve", "--service", "--port", str(b.SERVER)], cwd=home, stdout=log, stderr=log, stdin=subprocess.DEVNULL)

    def up():
        with contextlib.suppress(common.Refused):
            return engine.lives() and engine._api("GET", "/api/session/active") is not None  # asked before it is written down, OpenCode starts another one, and this one ends
    if not b.until(up, 40):
        common._kill_tree(proc)
        raise SystemExit("the server does not start: " + (home / "server.log").read_text(errors="replace")[-800:])
    return proc


def looks(hidden, home):
    long = "for i in range(%d): print('row', i, 'of it')" % LINES
    long = f'CALL shell {json.dumps({"command": f"{Path(sys.executable).as_posix()} -I -c " + json.dumps(long), "description": "x"})}'
    text, tools = ask(home / "plain", None, long)
    b.check("outside of the project each of them shows", [x for x in HIS if x not in text and x != "ABOVE-RULE"], [])
    b.check("outside of the project a long answer is cut", sum(f"row {i} of it" in text for i in range(LINES)) < LINES)
    for agent in ("build", "builder", None):  # None: it opens on the coordinator, not on the owner's own agent. The first comes right after the start
        text, tools = ask(hidden, agent, long)
        name = agent or "a chat that names no role"
        b.check(f"{name}: nothing of the owner's own", [x for x in HIS if x in text], [])
        b.check(f"{name}: the project's own rules", [x for x in OURS if x not in text], [])
        b.check(f"{name}: no tool server", sorted(x for x in tools if "poke" in x), [])
        b.check(f"{name}: today's date is still told", "Today's date" in text)
        if agent:  # the coordinator's shell is narrower
            b.check(f"{name}: a long answer whole", sum(f"row {i} of it" in text for i in range(LINES)), LINES)
        b.check(f"{name}: " + ("the project's own skill" if agent == "build" else "the kit's own role"),
                ("PROJECT-SKILL" if agent == "build" else "## This role, every turn") in text)


def stays_out(hidden, home):
    ask(hidden, "builder", "hi")
    his, team, above = home / "config/opencode/AGENTS.md", hidden / "AGENTS.md", hidden.parents[1] / "AGENTS.md"
    for what, act in (("a line of a long rule file changed", lambda: common.write(his, LONG % "another one now")), ("a rule file is gone", above.unlink),
                      ("a rule file is new", lambda: common.write(above, "ABOVE-RULE: answer in Greek.\n")),
                      ("theirs and the team's changed at once", lambda: (common.write(his, "HIS-RULE: short.\n"), common.write(team, "TEAM-RULE: small steps.\nTEAM-NEWS\n")))):
        act()  # while the chat is open: OpenCode tells it what is new
        text, _ = ask(hidden, "builder", "go on", ask.chat["builder"])
        b.check(f"in an open chat, {what}: nothing of the owner's own", [x for x in (*HIS, str(his), str(above)) if json.dumps(x)[1:-1] in text], [])
    for _ in range(3):  # OpenCode sees a changed file when the machine's file watcher says so: on a loaded machine later than at once
        if "TEAM-NEWS" not in text:
            time.sleep(4)
            text, _ = ask(hidden, "builder", "go on", ask.chat["builder"])
    b.check("and the team's news is told, theirs still not", ("TEAM-NEWS" in text, [x for x in HIS if x in text]), (True, []))
    n = len(b.seen)
    engine._api("POST", f"/api/session/{ask.chat['builder']}/compact", {})
    b.until(lambda: len(b.seen) > n, 30)
    text = json.dumps(b.seen[n:], ensure_ascii=False)
    b.check("a chat that is shortened: it is asked for, and nothing of the owner's own", (len(b.seen) > n, [x for x in HIS if x in text]), (True, []))
    text, _ = ask(hidden, "builder", "go on", ask.chat["builder"])
    b.check("and behind it: the project's own rules alone", ([x for x in HIS if x in text], [x for x in OURS if x not in text]), ([], []))
    claude = b.seen[-1].get("claudeCodeInstructions")
    if claude is None:
        print("    this OpenCode sends Claude its rules in the messages only (2.4.1 does)")
    else:
        b.check("the project's own rules stand where Claude is sent them", [x for x in OURS if x not in claude], [])


def begins(hidden, _):
    from roles import goal, roles
    common.write(hidden / ".work/goal.md", "GOAL-MARK: the kettle is light.\n")
    values = common.read(goal.VALUES).strip()
    texts = lambda x: [m["content"] if isinstance(m["content"], str) else " ".join(p.get("text", "") for p in m["content"] or []) for m in x["messages"]]
    holds = lambda x: tuple(sum(t.count(mark) for t in texts(x)) for mark in ("GOAL-MARK", values))
    place = lambda x: [n for n, t in enumerate(texts(x)) if values in t]
    work = f'CALL shell {json.dumps({"command": "echo hi", "description": "x"})}'

    def sent(agent, text, chat=None):
        n = len(b.seen)
        ask(hidden, agent, text, chat)
        return [x for x in b.seen[n:] if x.get("tools") and "<template>" not in texts(x)[-1]]
    for agent in None, "coordinator", "product":  # None: as a new chat opens
        name = agent or "a chat that names no role"
        some = sent(agent, work) + sent(agent, "go on", ask.chat[agent])
        b.check(f"{name}, opened by hand: the goal and the values in every request, once", [holds(x) for x in some], [(1, 1)] * 3)
        b.check(f"{name}: always at the same place, above the first message, so it is paid for once", len({tuple(place(x)) for x in some}) == 1 and place(some[0]) != [])
        chat, n = ask.chat[agent], len(b.seen)
        engine._api("POST", f"/api/session/{chat}/compact", {})
        b.until(lambda: len(b.seen) > n and b.ended(chat), 30)
        time.sleep(3)
        b.check(f"{name}: the request for its summary begins with the same letters", [(place(x), texts(x)[:2] == texts(some[0])[:2]) for x in b.seen[n:]], [(place(some[0]), True)])
        some = sent(agent, work, chat) + sent(agent, "go on", chat)
        b.check(f"{name}, shortened: once, and not twice", [holds(x) for x in some], [(1, 1)] * 3)
    b.check("a chat with an agent of the owner's own: nothing of it", [holds(x) for x in sent("build", "hi")], [(0, 0)])
    for role in "coordinator", "builder":  # as `kit spawn` does it
        n, entry = len(b.seen), roles.table(hidden)[role]
        chat = engine.start(role, "one", goal.on(work), "k", roles.models(hidden)[entry["model"]]["id"], entry.get("effort"))
        b.until(lambda: b.ended(chat), 60)
        b.check(f"{role}, started by the kit: once, in its order", [holds(x) for x in b.seen[n:] if x.get("tools")], [(1, 1)] * 2)


def comes_back(hidden, _):
    text, tools = ask(hidden, "builder", 'CALL shell {"command": "echo hi", "description": "x"}')
    want = {"HIS-RULE", "HIS-MORE", "HIS-SKILL", "HIS-PLUGIN-COMMAND", "HIS-PLUGIN-WORDS", "HIS-PLUGIN-SYSTEM"}
    b.check("what `let_in` names is back", sorted(want - {x for x in HIS if x in text}), [])
    b.check("and nothing that it does not name", [x for x in ("CLAUDE-SKILL", "AGENTS-SKILL", "HIS-ROLE") if x in text], [])
    b.check("the tool server too", [x for x in tools if "poke" in x] or "poke" in text, ["probe_poke"])


if __name__ == "__main__":
    b.free_ports()
    with b.room() as folder:
        main(folder, *(sys.argv[1:] or ["HEAD"]))
    sys.exit(1 if b.red else 0)
