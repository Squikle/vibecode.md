"""May this plain `git push` of the coordinator go out? The owner's newest word in this very chat is "push it", typed, and
that is enough: nobody hands them a line to paste. `guard/git_guard.mjs` asks before the call runs, and runs what stands here in its
place: one commit by its hash, so nothing that lands in between goes along, to one branch of `origin`, never forced. Their word holds
for a day, for one push, for what was there when they typed it, and until they send anything else, also what this chat was not given yet.

What goes to the server's `main`, or lies in ours, is held to what `kit send` asks: tested together, no job in it without its review,
nothing that came past `kit merge`, no secret by its name. A job that is not in `main` goes under its own name, once it could merge."""
import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

if __name__ == "__main__":  # a guard starts it by its path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import kit
    kit.no_box(), kit.built()

import common
from branch import missing, records, send, server, shared, state
from engine import said as quotes

DAYS = 1
SPENT = "pushed.json"  # [each word of the owner that a push went out by, and which push], as long as such a word may still hold


def yes(said: dict, to: str, sha: str, short: bool) -> bool:
    """Is this message of the owner a yes to the push of this commit to this branch? It is one of two fixed acts, and no sentence is read:
    what they wrote is compared as a whole. `short`: "push it" alone names this branch."""
    if said["question"]:  # they picked it, whatever language the question is in
        return said["text"] == "push it" and any(sha[:7] in x and re.search(rf"(?<![\w/.-]){re.escape(to)}(?![\w/-])", x)
                                                 for x in said["question"].split("\n"))  # one line: the same answer to two questions comes with both
    what = "|".join([re.escape(f" {to}"), *["", " it"] * short])
    return bool(re.fullmatch(rf"(?:(?:yes|ok),? )?push(?:{what})[.!]?", said["text"].strip(), re.I | re.A)) and \
        not said.get("command") and not quotes.printed(common.engine().commands())  # nor what they typed behind a `/command`, nor what its program may have printed


def word(chat: str, to: str, sha: str) -> dict:
    """The owner's yes to it: their newest word of any kind in this chat."""
    ask = _ask(to, sha)
    waits = common.engine().waits(chat) if chat else False  # before the messages: what the chat is given meanwhile stands among those
    if waits:
        common.refuse("something was sent into this chat that you were not given yet: if it is the owner's, it counts, and not what they said before",
                      "read it first: it comes with your next step, or when you end your turn")
    texts = common.engine().owner_texts(DAYS, sid=chat) if chat else []
    if not texts:
        common.refuse("the owner has said nothing in this chat in the last day", ask)
    at = texts[-1]["at"]
    last = [x for x in texts if x["at"] == at]  # the answers to one call of the question tool have one time
    # What waited while a step ran is given in one second, whenever it was sent: beside their word there it counts as sent after it.
    since = [m for m in common.engine().messages(chat, at) if m["at"] > at or m["text"] not in [x["text"] for x in last]]
    if any(m["who"] == "owner" for m in since):  # its text is no word of theirs, but they sent it
        common.refuse("the owner sent a `/command` in this chat after their newest word, or in the same second", ask)
    if odd := next((m for m in since if m.get("unsure")), None):
        common.refuse(f"something came into this chat after the owner's newest word, or in the same second, and OpenCode does not say who sent it: \"{' '.join(odd['text'].split())[:200]}\"", f"{ask}; or they push it themselves: {_theirs(sha, to)}")
    if len(last) == 1 or all(x["question"] for x in last):
        for said in last:
            if yes(said, to, sha, _short(to)):
                if waits is None and not said["question"]:
                    common.refuse("it cannot be seen here whether the owner wrote something since: OpenCode's table `session_inbox` is not there, or has another form",
                                  f"no typed yes counts here, so they push it themselves: {_theirs(sha, to)}")
                return said
    common.refuse(f"the owner's newest word in this chat is no yes to a push of {sha[:7]} to {to}: \"{' '.join(quotes.shown(common.engine(), last[-1]).split())[:200]}\"", ask)


def _ask(to: str, sha: str) -> str:
    return f"ask in your reply, with {to} and {sha[:7]} in one line, and end your turn: they send exactly `push{' it' if _short(to) else f' {to}'}`"


def _there_then(sha: str, to: str, at: datetime) -> None:
    """What they typed means what was there when they typed it: a job that landed after it, also in that very second, was not. The log is
    read here, for `main@{<time>}` gives the oldest entry where the log does not reach back."""
    if not shared.in_main(sha):
        if (job := _job(sha)) and datetime.fromisoformat(records.here(job["ready"])).replace(tzinfo=None) >= at:
            common.refuse(f"{job['id']} was handed in after the owner said it", _ask(to, sha))
        return
    held = None
    for now, time in reversed(re.findall(r"^(\w{40}) \S+@\{(\d+)\}$", shared.git("log", "-g", "--date=unix", "--format=%H %gd", "refs/heads/main").stdout, re.M)):
        if int(time) >= at.timestamp():
            break
        held = now
    if not held:
        common.refuse("git's log of main here does not reach back to when the owner said it", _ask(to, sha))
    if not shared.within(sha, held):
        common.refuse(f"main has gone on since the owner said it: {sha[:7]} came later", _ask(to, sha))


def _short(to: str) -> bool:
    """Does "push it" name this branch? It is the way finished work goes out here: to `main`, or, where the server alone changes that, to the
    branch of `kit send` or a job's own. Any other one, such as `release`, may start something there: they name it."""
    return to in (send.branch(), *(b["branch"] for b in state.batches())) if server.on() else to == "main"


def may(call: dict) -> str:
    """The command to run. `call`: {"chat", "dir": where it would run, "from": a hash or a branch here, "to": a branch there}."""
    common.refuse_planted()
    main, to = common.main_checkout(common.place()), call["to"]
    if common.main_tree(call["dir"]) not in (common.main_tree(main), common.home()):
        common.refuse(f"{call['dir']} is another repository than the project", _theirs("<commit>", to))
    if server.on() and to == "main":
        common.refuse("the server alone changes its main here (`ship` is request)", "push it to a branch, or kit send")
    sha = shared.sha(call["from"] if re.fullmatch(r"[0-9a-f]{7,40}", call["from"]) else f"refs/heads/{call['from']}")
    if not sha:
        common.refuse(f"no commit {call['from']} here", "name the commit that is to go out")
    said = word(call["chat"], to, sha)
    if not said["question"]:  # a pick names its commit
        _there_then(sha, to, datetime.fromisoformat(said["at"]))
    _one_place()
    with common.lock("send"):
        try:
            send._asked(*server.FETCH, env={**os.environ, **send.ENV})
        except common.Refused as e:
            if "find remote ref" not in e.why:
                raise
            common.refuse("the server has no main yet, so nothing there says what is new", f"the owner makes the first push: {_theirs(sha, to)}")
        there = state.main()["shipped"]
        _of_main(sha, to) if shared.in_main(sha) else _of_a_job(sha, to)
        if secret := send._secrets([sha, "--not", there], there):
            common.refuse(f"by its name this is a secret, and git keeps it for good: {shared.names(secret)}", "tell the owner; it is theirs to take it out of the commits")
        if keys := send._keys([sha, "--not", there], there):
            common.refuse(f"a key stands in the lines of {shared.names(keys)}, and git keeps it for good",
                          "tell the owner. If it opens anything, the owner replaces it where it comes from. It is theirs to take it out of the commits")
        said = word(call["chat"], to, sha)  # once more: the server took its time, and a push cannot be taken back
        _spend(said, sha, to)
    if set(main.as_posix()) & set("'\"$`"):
        common.refuse(f"the path {main} cannot be written so that every shell reads it the same", "the owner moves the project")
    return f"git -C '{main.as_posix()}' push --no-follow-tags --no-recurse-submodules origin {sha}:refs/heads/{to}"


def _theirs(sha: str, to: str) -> str:
    """The line that the owner pastes where it is theirs alone."""
    return f'git -C "{common.main_checkout().as_posix()}" push origin {sha[:12]}:refs/heads/{to}'


def _one_place() -> None:
    """`origin` as it stands, and pushed to where it is fetched from. No address is said: it may hold a password."""
    if "origin" not in shared.told("remote").split():
        common.refuse("the project has no server: no git remote `origin`", "the owner names one")
    at, to = (shared.told("remote", "get-url", *more, "--all", "origin").split("\n") for more in ((), ("--push",)))
    if at != to or len(at) != 2:
        common.refuse("a push to `origin` goes to another place than a fetch from it, or to several", "the owner gives `origin` one address")


def _of_main(sha: str, to: str) -> None:
    m = state.main()
    if m["behind"] or m["shipped"] and not shared.in_main(m["shipped"]):
        common.refuse("the server's main has moved on", "kit pull, or git pull --ff-only; then test main again", 3)
    if m["stop"] or m["red"]:
        common.refuse(f"the tests of main do not pass, or cannot be read{': ' + m['stop']['why'] if m['stop'] else ''}", "a batch that repairs them, or kit check main", 1)
    if sha == m["shipped"]:
        common.refuse(f"the server's main has {sha[:12]} already", "nothing to push", 1)
    ship = f'kit gate ship {str(m["covered"])[:12]} --words "<their words>"'
    if sha != m["covered"]:
        tested = m["covered"] and m["covered"] != m["shipped"]
        common.refuse(f"{sha[:12]} is not tested as it stands", "kit check main, then push" + (f"; or now the newest that is: {ship if to == 'main' else m['covered'][:12]}" if tested else ""), 3)
    missing.hold(sha)
    new = [sha, "--not", *filter(None, [m["shipped"], shared.sha(server.JOIN)])]
    if odd := [b["title"] for b in send._came(new) if b["merged"].get("unreviewed")]:
        common.refuse(f"no review passed {shared.names(odd)}", f"kit review of it first; or tell the owner which, it is theirs to push: {_theirs(sha, to)}")
    if his := send._by_hand(new, ":(exclude)docs"):
        common.refuse(f"these did not come through kit merge, so no review of them is on record here: {shared.names(his)}", f"tell the owner which, it is theirs to push: {_theirs(sha, to)}")
    if to == "main" and _starts_the_app():
        common.refuse("the owner's app starts anew with each publish, and a plain push would leave it as it is", ship)
    if to == "main" and sha != shared.sha("refs/heads/main"):  # the hook `pre-push` takes nothing else (`guard/main_hook.mjs`)
        common.refuse(f"main has gone on since {sha[:12]}, and a plain push of it stops at the project's own hook", ship, 3)


def _starts_the_app() -> bool:
    top = common.home() / ".kit"
    return bool((common.read(top / "app.json") or {}).get("up") or ((common.read(top / "ci.json") or {}).get("ship") or {}).get("deploy"))


def _job(sha: str) -> dict | None:
    return next((b for b in state.batches() if b["ready"] and b["ready"]["head"] == sha and not (b["batch"] or {}).get("of")), None)


def _of_a_job(sha: str, to: str) -> None:
    job = _job(sha)
    if not job:
        common.refuse(f"{sha[:12]} is neither in main nor what a job handed in, so nobody has tested or reviewed it", "make it a job, or push what is in main")
    if job["state"] != "mergeable":
        common.refuse(f"{job['id']} is not tested and reviewed yet: {job['state']}", f"kit batch {job['id']} says what is missing", 3)
    if to != job["branch"]:
        common.refuse(f"{job['id']} goes out under its own name", server.push(job))


def _spend(said: dict, sha: str, to: str) -> None:
    """One word, one push: tried again it is the same one. Written before it goes out, for nobody hears whether it did."""
    path, new = common.work() / "kit" / SPENT, {"at": said["at"], "words": said["text"], "sha": sha, "to": to}
    since = (datetime.now() - timedelta(days=DAYS + 1)).isoformat(timespec="seconds")
    have = [x for x in common.read(path) or [] if x["at"] >= since and x != new]
    # of any chat: a fork of this one holds the same word, with its time
    was = next((x for x in have if (x["at"], x["words"]) == (new["at"], new["words"]) and (x["sha"], x["to"]) != (sha, to)), None)
    if was:
        common.refuse(f"that word of the owner was for {was['sha'][:12]} to {was['to']}", "ask them again for this one")
    common.write(path, [*have, new])


def main() -> int:
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        os.environ.pop(name, None)
    try:
        print(json.dumps({"command": may(json.loads(sys.stdin.buffer.read().decode("utf-8")))}))
        return 0
    except common.Refused as e:
        print(e, file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
