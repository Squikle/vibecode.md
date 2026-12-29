"""`kit send`: what is tested together goes to a branch of its own on the server, and its merge request is opened there. The
coordinator's alone, and only once the owner said yes in a chat; the server's `main` is for people."""
import fnmatch
import os
import re
import shutil

import common
from branch import missing, server, shared, state
from find import mask

ENV = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GH_PROMPT_DISABLED": "1"}
REQUEST = re.compile(r"https?://(?!\S*/api/v\d)\S+/(?:pull|merge_requests)/\d+")  # one that is there
ASK = re.compile(r"https?://\S+/(?:pull/new/|merge_requests/new)\S*")  # the page that opens one
KEYS = "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "*.pem", "*.key", "*.pfx", "*.p12", "*.ppk"
KEY = mask.RULES[1][1]  # the forms that the keys of known services have
PUSH_S, TOOL_S = 900, 120
JOINS = """

All of it was tested together before it came here, and each job was reviewed where this project's rules ask for it.
**While this request is open, newly finished work joins it as more commits.**
Reading it now? Tell its author, who can hold new work back until you are done. The list of commits shows what came later."""


def on() -> bool:
    """The owner's own word only: no file that comes with the project can turn it on."""
    return (common.word("send") or {}).get("value") == "yes"


def branch() -> str:
    """One for each person: it only ever moves forward, so there is one open request at most, and none of a colleague's is touched."""
    who = shared.git("config", "user.email").stdout.split("@")[0]
    return "kit-work-" + (re.sub(r"[^a-z0-9]+", "-", who.lower()).strip("-") or "main")


def send(told: bool = False, words: str | None = None) -> int:
    common.refuse_planted()
    if not server.on():
        common.refuse("`ship` is not request, so nothing goes out by a merge request", "kit owner set ship request --words \"<the owner's words>\"", 2)
    if not on():
        common.refuse("the owner has not said yes to pushes by the coordinator", "give them the line of Now.md, or ask them once: kit owner set send yes "
                      "--words \"<their words>\"")
    env, name = {**os.environ, **ENV}, branch()
    with common.lock("send"):
        _asked(*server.FETCH, env=env)
        main = state.main()
        there, sha = main["shipped"], main["covered"]
        if main["behind"]:
            common.refuse("the server's main has moved on", "kit pull, and kit send once main is tested again", 3)
        if main["stop"]:
            common.refuse(f"what the tests of main said cannot be read: {main['stop']['why']}", "kit check main, then kit send", 3)
        if main["red"]:
            common.refuse("the tests of main do not pass", "a batch that repairs them", 1)
        if server.has_all(there):
            print("SENT nothing: the server's main has all of it. More commits here than there are those that it squashed")
            return 0
        if server.has_all(there, sha):
            common.refuse("what is new in main is not tested together yet", "kit check main, then kit send", 3)
        missing.hold(sha)
        before, by_owner = _stands(name, sha, there, env), f"git push origin {sha[:12]}:refs/heads/{name}"
        request = [sha, "--not", there, *filter(None, [shared.sha(server.JOIN)])]  # that one: ours of which the server has a squash
        new = request + [before] * bool(before)
        if odd := [b["title"] for b in _came(new) if b["merged"].get("unreviewed")]:
            common.refuse(f"no review passed {shared.names(odd)}", f"the owner sends it: {by_owner}")
        if secret := _secrets([sha, "--not", there] + [before] * bool(before), there):
            common.refuse(f"by its name this is a secret, and git keeps it for good: {shared.names(secret)}", "tell the owner. It is theirs to take it out of the "
                          f"commits, or, if it holds none, to send it: {by_owner}")
        if keys := _keys([sha, "--not", there] + [before] * bool(before), there):
            common.refuse(f"a key stands in the lines of {shared.names(keys)}, and git keeps it for good", "tell the owner. If it opens anything, the owner replaces it where it comes from." f" It is theirs to take it out of the commits, or, if it opens nothing, to send it: {by_owner}")
        if his := _past(new, ":(exclude)docs"):
            _their_yes(his, words if told else None)
        done = shared.git("push", "--porcelain", "--no-follow-tags", "--no-recurse-submodules", "origin", f"{sha}:refs/heads/{name}", wait=PUSH_S, env=env)
        if done.returncode:
            _refused(name, done)
    titles, hand = _titles(new), _by_hand(new)
    print(f"SENT {sha[:12]} to {name}: {', '.join(titles) or ('only what did not come through kit merge' if hand else 'nothing new, it was there')}")
    if hand:
        print(f"No review on record here: {'; '.join(hand)}")
    all_of_it, by_hand = _titles(request), _by_hand(request)
    title = all_of_it[0] + (f" and {len(all_of_it) - 1} more" if all_of_it[1:] else "") if all_of_it else by_hand[0] if by_hand else name
    text = ("\n".join(f"- {x}" for x in all_of_it) + JOINS).lstrip() + ("\n\nCommits with no review on record in this kit:\n" + "\n".join(f"- {x}" for x in by_hand) if by_hand else "")
    opened = _request(name, title, text, done.stderr, env)
    if before and before != sha and not opened and not shared.within(before, there) and not server.holds(there, before):
        print("The work JOINED the request that is open, if one is. Someone may be reading it: tell the owner in one line what came on top"
              + ", and that the request's text does not name what has no review on record" * bool(hand)
              + ". They want it held back while someone reads: kit owner set send no --words \"<their words>\", and yes again on their word")
    print("People merge it there, as a merge commit or a squash. Once the owner says it is in: kit pull")
    return 0


def _asked(*args, env):
    """What the server says to a question; nothing goes out."""
    done = shared.git(*args, wait=server.FETCH_S, env={**env, "LC_ALL": "C"})  # `asked.may` reads git's own words
    if done.returncode:
        common.refuse(f"the server gives no answer: {shared.said(done)}", "run this again once git fetch works", 3)
    return done.stdout


def _stands(name: str, sha: str, there: str, env) -> str | None:
    """Where the branch is on the server. It only moves forward, so a commit there that is not ours ends it here."""
    ref = f"refs/heads/{name}"
    at = next((row.split()[0] for row in _asked("ls-remote", "origin", ref, env=env).splitlines() if row.split()[1:] == [ref]), None)
    if at and not shared.sha(at):
        _asked("fetch", "-q", "--no-tags", "--no-prune", "--no-recurse-submodules", "--refmap=", "origin", ref, env=env)
    if not at or shared.within(at, sha):
        return at
    if server.holds(there, at):
        common.refuse(f"the request of {name} is merged, and the branch is still on the server with a commit that is not ours",
                      f"somebody deletes the branch {name} there, then kit send")
    theirs = shared.told("log", "--format=%an: %s", at, "--not", sha, there).splitlines()
    common.refuse(f"someone else has put commits on {name}: {shared.names(theirs)}", "people merge that request on the server; once the owner says it is in: "
                  "kit pull, then kit send")


def _refused(name: str, done) -> None:
    """The server's own words: `Done` is git's last line even then."""
    why = [x[7:].strip() for x in done.stderr.splitlines() if x.startswith("remote:")] + [x.split("\t")[-1] for x in done.stdout.splitlines() if x.startswith("!")]
    why = " ".join(x for x in why if x)[:400] or next((x for x in reversed(done.stderr.splitlines()) if x.strip()), f"exit {done.returncode}")
    common.refuse(f"the server does not take {name}: {why}", "the owner asks who runs the server for the right to push branches, then kit send. "
                  "Never another branch, never by force")


def _titles(new: list[str]) -> list[str]:
    return [b["title"] for b in _came(new)]


def _came(new: list[str]) -> list[dict]:
    """The batches whose merge is one of these commits: their records say so, for the commits themselves do not."""
    some = set(shared.told("rev-list", *new).split())
    return [b for b in state.batches() if b["merged"] and b["merged"]["merge"] in some]


def _their_yes(his: list[tuple[str, str]], words: str | None) -> None:
    """Work with no review on record leaves this computer only on a clear yes of the owner's to a message that names the newest of these
    commits: with it all the others below it are fixed, whatever date they bear. A yes in other words is asked for once more."""
    from roles import owner
    names, newest = shared.names([title for _, title in his]), his[0][0][:7]
    ask = (f'ask the owner in one message that names these and `{newest}`, the newest of them, and that they answer with yes or no; '
           'only on their yes: kit send --told --words "<their words>"')
    if not (words or "").strip():
        common.refuse(f"these did not come through kit merge, so no review of them is on record here: {names}", ask, 3)
    found = owner._said(words)
    before, after = owner.around(found)
    if newest not in owner.asked(found, before)["text"]:
        common.refuse(f"the owner's words of {found['at']} answer no message that names `{newest}`, so nothing says that they are about these: {names}", ask, 3)
    if not owner.agrees(found["text"]) or any(m["who"] != "agent" and owner.NO.search(m["text"]) for m in after):
        common.refuse(f"the owner's words of {found['at']} are no clear yes, or what they wrote after them may take it back", ask, 3)
    print(owner._whole(found).strip())


def _by_hand(new: list[str], *but: str) -> list[str]:
    return [title for _, title in _past(new, *but)]


def _past(new: list[str], *but: str) -> list[tuple[str, str]]:
    """What went into `main` past `kit merge` and `kit pull`: the commit and the first line of each, the newest first."""
    rows = (x.partition(" ") for x in shared.told("log", "-z", "--first-parent", "--format=%H %B", *new, "--", ".", *but).split("\0") if x)
    known = {b["merged"]["merge"] for b in _came(new)}
    return [(at, text.strip().splitlines()[0] if text.strip() else at[:7]) for at, _, text in rows
            if at not in known and not re.search(r"\ATake in the server's main$", text)]


def _secrets(new: list[str], there: str) -> list[str]:
    """Files named like a secret in any of these commits, also one that a later commit deletes; not as the server's `main` has it.
    `--root`: a setting of git's (`log.showRoot`) leaves what the first commit of all brought out of its log."""
    out = []
    for row in shared.told("log", "--root", "-z", "-c", "--no-renames", "--name-only", "--format=%x01%h", *new).split("\x01")[1:]:
        at, *files = row.split("\0")
        for file in (x.lstrip("\n") for x in files):
            if any(fnmatch.fnmatchcase(file.rsplit("/", 1)[-1].lower(), x) for x in (*common.SECRETS, *KEYS)):
                blob, known = (shared.git("rev-parse", "-q", "--verify", f"{x}:{file}").stdout for x in (at, there))
                if blob and blob != known:
                    out.append(f"{file} ({at})")
    return out


def _keys(new: list[str], there: str) -> list[str]:
    """Files into which any of these commits writes a key, also one that a later commit takes away; not one that the server's `main`
    has in that file. The key itself is never printed."""
    lines, at, file, above = {}, "", "", False
    for row in shared.told("log", "--root", "-p", "-c", "-U0", "--no-renames", "--no-color", "--no-ext-diff", "--no-textconv", "--dst-prefix=b/", "--format=commit %h", *new).split("\n"):
        if row.startswith("commit "):
            at = row[7:]
        elif row.startswith("diff "):
            above = True
        elif row.startswith("@@"):
            above = False
        elif above and row.startswith("+++ "):  # below the @@ it is a line that begins with `++ `
            file = row[6:].rstrip("\t")
        elif "+" in row[:2] and row[0] in "+ ":  # a merge has a sign for each side
            lines.setdefault((file, at), []).append(row[1:])
    out = []
    for (file, at), text in ((x, "\n".join(some)) for x, some in lines.items()):
        found = [m[0] for m in KEY.finditer(text) if re.search(r"\d", m[0])]  # `sk-` begins names of styles too
        found += [body[0] for m in mask.HEADER.finditer(text) if (body := mask.BODY.match(text, m.end()))]
        if found and any(x not in known for known in [shared.git("show", f"{there}:{file}").stdout] for x in found):
            out.append(f"{file} ({at})")
    return out


def _request(name: str, title: str, text: str, pushed: str, env) -> bool:
    """Was it opened now, by `gh` or `glab`, whichever is signed in there. Prints where it is, or what is left to do."""
    why, said = "", ""
    host, path = place(_url()) or ("", "")
    for tool, args in (("gh", ("pr", "create", "--repo", f"{host}/{path}", "--head", name, "--base", "main", "--body", text)),
                       ("glab", ("mr", "create", "--repo", f"https://{host}/{path}", "--source-branch", name, "--target-branch", "main", "--yes", "--description", text))):
        if host and (exe := _tool(tool)) and common.run([exe, "auth", "status", "--hostname", host], TOOL_S, env=env).returncode == 0:
            made = common.run([exe, *args, "--title", title], TOOL_S, cwd=common.main_checkout(), env=env)
            said, link = made.stdout + made.stderr, REQUEST.findall(made.stdout + made.stderr)
            if made.returncode == 0:
                print(f"The merge request, opened now: {link[-1] if link else f'from {name}, in the list on the server'}")
                return True
            why = f"{tool} could not open it: {shared.said(made)[:300]}. "
            break
    if link := REQUEST.findall(said) or REQUEST.findall(pushed):
        print(f"The merge request is open already: {link[-1]}")
    elif re.search(r"already exists|\b409\b", said):
        print(f"The merge request is open already: from {name} to main, in the list on the server")
    else:
        ask = ASK.findall(pushed)
        print(f"NO MERGE REQUEST was opened. {why}If none is open from {name}, the owner opens it: " + (ask[-1] if ask else f"on the server, from {name} to main")
              + f"\nIts title: {title}\nIts text:\n{text}\n")
    return False


def _tool(name: str) -> str | None:
    """A batch file would read a title as commands."""
    found = shutil.which(name)
    return found if found and not found.lower().endswith((".cmd", ".bat")) else None


def _url() -> str:
    return shared.told("remote", "get-url", "--push", "origin").strip()


def place(url: str) -> tuple[str, str] | None:
    """(host, path) of a server's address, with no name or password in it; `None` for a folder."""
    web = re.fullmatch(r"(https?|ssh)://(?:[^@/]*@)?([^/:]+)(:\d+)?/(.+?)(?:\.git)?/?", url)
    if web:
        return web[2] + (web[3] or "") * (web[1] != "ssh"), web[4]
    short = re.fullmatch(r"(?:[\w.-]+@)([\w.-]+):(?!//)(.+?)(?:\.git)?/?", url)
    return (short[1], short[2]) if short else None
