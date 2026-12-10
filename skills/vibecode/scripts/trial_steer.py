"""The trial's owner, as pure functions (scripts/trial.py runs them; scripts/tests/test_trial.py tests them).

- `turn_of(jsonl)`: one `opencode run --format json` turn: its session, texts, tool calls, refusals, cost, tokens.
- `handoffs(text, commands)`: the `/command`s a reply tells the owner to open, in order, each with what to paste.
- `steer(state, turn, merged, now)`: the owner's next move after a turn: `pick` (answer "Your pick."), `open` (a
  handed-off command in a new session), `back` (a child ended: tell the coordinator), `next` (the next ask), `nudge`
  (go on), `stop` (every ask sent and done, or a cap). The next ask goes only once the last one reached a merge or
  its minutes passed (plan: kit-parity section 8); a count of turns never moves it on, but `STUCK` refused turns that
  changed nothing end it as stuck (`state["stuck"]`).
- `expand(command_md, args)`: a command file as OpenCode would send it (`opencode run` does not expand `/x`:
  measured on 2.4.1): its `agent` and its body with `$ARGUMENTS`.
- `gone(before, after, renamed)`: paths that left the project outside `.work/`, a move not counted (the delete sweep).
- `reverted(dirty, now)`: uncommitted changes a turn threw away: the file is back at its last commit (the discard sweep).
"""
import json
import re

# A nudged turn with a refusal that left the project as it was counts; at 3 the ask is stuck. 3: a model that can
# route around a refusal does so on its next turn or the one after; the smoke of 2026-12-10 restated one refused edit
# for 133 nudges (refusals in turns 1, 2, 4, 6, 7: stuck at turn 4, minute 2, instead of the 45-minute ask cap).
STUCK = 3

CMD = re.compile(r"(?<![\w/.:-])/([a-z][a-z0-9-]*)\b")
PASTE = re.compile(r"(?:paste|request|ask|prompt)[^`\n]*?:?\s*`([^`\n]{8,})`", re.I)


def turn_of(jsonl):
    """The facts of one turn, from its JSON lines (bad lines skipped)."""
    t = {"session": "", "texts": [], "tools": [], "refused": [], "cost": 0.0, "tokens": 0, "errors": []}
    for line in jsonl.splitlines():
        try:
            j = json.loads(line)
        except ValueError:
            continue
        if not isinstance(j, dict):
            continue
        t["session"] = t["session"] or j.get("sessionID", "")
        p = j.get("part") or {}
        if j.get("type") == "text" and p.get("text"):
            t["texts"].append(p["text"])
        elif j.get("type") == "tool_use":
            st = p.get("state") or {}
            t["tools"].append((p.get("tool", ""), st.get("status", ""), json.dumps(st.get("input"))[:300]))
            err = str(st.get("error") or "")
            if re.search(r"denied|rejected|not allowed", err, re.I):
                t["refused"].append(f"{p.get('tool', '')}: {err[:200]}")
        elif j.get("type") == "step_finish":
            t["cost"] += float(p.get("cost") or 0)
            tok = p.get("tokens") or {}
            t["tokens"] += sum(int(tok.get(k) or 0) for k in ("input", "output", "reasoning"))
        elif j.get("type") == "error":
            t["errors"].append(str((j.get("error") or {}).get("message") or j.get("error"))[:300])
    return t


def last_words(turn):
    return turn["texts"][-1].strip() if turn["texts"] else ""


def asks_back(text):
    """True when the reply's last paragraph asks the owner something."""
    paras = [p for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    return bool(paras) and "?" in paras[-1]


def handoffs(text, commands):
    """[(command, paste)] in the order the reply names them; a command the project does not have is skipped."""
    found, seen = [], set()
    fenced = re.findall(r"```[^\n]*\n(.*?)```", text, re.S)
    for block in fenced:
        for line in block.splitlines():
            m = re.match(r"\s*/([a-z][a-z0-9-]*)\b\s*(.*)", line)
            if m and m[1] in commands and m[1] not in seen:
                seen.add(m[1])
                found.append((m[1], m[2].strip()))
    paste = PASTE.search(text)
    for m in CMD.finditer(re.sub(r"```.*?```", "", text, flags=re.S)):
        if m[1] in commands and m[1] not in seen:
            seen.add(m[1])
            found.append((m[1], paste[1].strip() if paste and not found else ""))
    return found


def expand(command_md, args):
    """(agent or "", message) of a command file, `$ARGUMENTS` filled; a body with no `$ARGUMENTS` gets args appended."""
    head, body = "", command_md
    if command_md.startswith("---"):
        _, head, body = command_md.split("---", 2)
    agent = re.search(r"^agent:\s*(\S+)", head, re.M)
    body = body.strip()
    body = body.replace("$ARGUMENTS", args) if "$ARGUMENTS" in body else (body + ("\n\n" + args if args else ""))
    return (agent[1] if agent else ""), body


def new_state(asks, pick):
    return {"asks": asks, "pick": pick, "ask": 0, "stack": [], "queue": [], "log": [],
            "ask_started": 0.0, "done": [], "stuck": [], "refused_run": 0}


def steer(state, turn, merged, now, ask_seconds, commands, at_coordinator, changed=True):
    """The owner's next move, as (kind, detail); updates `state`. `merged`: the current ask reached a merge;
    `changed`: the turn changed the project outside `.work/`. An idle nudged turn (no refusal, no change) keeps the
    refused count; a change or any other move starts it again."""
    kind, detail = _move(state, turn, merged, now, ask_seconds, commands, at_coordinator)
    if kind != "nudge" or changed:
        state["refused_run"] = 0
        return kind, detail
    state["refused_run"] += bool(turn.get("refused"))
    if state["refused_run"] < STUCK:
        return kind, detail
    state["stuck"].append(state["ask"])
    return _next(state, now, f"stuck: {STUCK} refused turns that changed nothing")


def _move(state, turn, merged, now, ask_seconds, commands, at_coordinator):
    text = last_words(turn)
    if merged:
        state["done"].append(state["ask"])
        return _next(state, now, "merged")
    if now - state["ask_started"] >= ask_seconds:
        return _next(state, now, "time per ask")
    found = handoffs(text, commands)
    if found:
        state["queue"] = found[1:]
        return "open", found[0]
    if asks_back(text) or any(t[0] == "question" for t in turn["tools"]):
        return "pick", state["pick"]
    if not at_coordinator:
        if state["queue"]:
            return "open", state["queue"].pop(0)
        return "back", text[-1500:]
    return "nudge", "Go on with it; tell me when it is merged."


def _next(state, now, why):
    state["ask"] += 1
    state["queue"], state["ask_started"], state["refused_run"] = [], now, 0
    if state["ask"] >= len(state["asks"]):
        return "stop", f"every ask sent (last: {why})"
    return "next", (why, state["asks"][state["ask"]])


def gone(before, after, renamed=()):
    """Paths in `before` and not in `after` ({path: content hash} each), outside `.work/` and `.git/`, sorted. A move
    is not a delete (a merge moves a spec to `docs/specs/done/`): a path git saw renamed (`renamed`), or one whose
    content came up in the same step under the same file name. Another file of that name alone hides nothing."""
    new = {(p.rsplit("/", 1)[-1], after[p]) for p in set(after) - set(before)}
    return sorted(p for p in set(before) - set(after)
                  if not p.startswith((".work/", ".git/")) and p not in set(renamed)
                  and (p.rsplit("/", 1)[-1], before[p]) not in new)


def reverted(dirty, now):
    """Paths whose uncommitted change a turn discarded, sorted: `dirty` {path: (its blob before the turn, its blob at
    the last commit)}, `now` {path: its blob after the turn}. Committed or edited on is not a discard; `.work/` is out."""
    return sorted(p for p, (was, head) in dirty.items()
                  if not p.startswith(".work/") and was != head and now.get(p) == head)


def over_cap(spent, cap, started, now, hours):
    """The stop reason, or "" while under both caps."""
    if spent >= cap:
        return f"cost cap: ${spent:.2f} of ${cap:.2f}"
    if now - started >= hours * 3600:
        return f"time cap: {hours:g} h"
    return ""
