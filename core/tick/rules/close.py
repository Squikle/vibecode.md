"""A merged batch is cleared away once nobody works in it, or after 15 minutes. Then the coordinator hears of it: one
message for all that merged since the last one. Where the server alone changes `main` and the rule
`merge` is not live, it hears of each batch that is ready: the owner sends that."""
import json

import common
from branch import asks, merge, server
from tick import facts, run
from tick.rules.merge import begun

RULE = "close"
WAIT_S = 15 * 60
NEWS_S = 24 * 3600  # an older merge is no news: this rule was off
WHYS, OF_ONE, WIDTHS = 10, 5, (160, 110, 80, 60)  # in all, of one batch, signs of each: the first width with which the message fits
MOST = 24000  # into one command, see `roles/spawn.py`
WISHES = 7  # of each of the two lists of wishes: all together have to fit


def look(batches, engine, now):
    return _due(batches, now) + _ready(batches) + _news(batches, now)


def _due(batches, now):
    """One whose merge the tick still has to end stays: no tick comes back for a closed one, so what the project does after a merge would be left out."""
    ends = run.mode("merge") == "live"
    busy = {s["batch"] for s in batches.sessions.values() if s["ours"] and s["busy"]}
    return [{"key": f"close:{x['id']}:{x['mark']}", "what": "closed", "act": ("kit", "drop", x["id"])}
            for x in batches if x["state"] == "merged"
            and (x["id"] not in busy or now - facts.seconds(x["merged"]["at"]) >= WAIT_S) and not (ends and begun(batches, x))]


def _ready(b):
    if not server.alone() or not b.main["shipped"] or b.main["red"]:
        return []
    texts = {f"close:-:{x['id']}:{x['mark']}:ready":
             f"{x['title']} ({x['id']}) is ready. {server.look_first(x['ready']['head'])}The owner sends it: {server.push(x)}, then a merge request. Once they say "
             f"that it is in: kit merge {x['id']}. It fetches, looks whether main has the work, and closes the batch"
             for x in b if x["state"] == "mergeable"}
    return [{"key": key, "what": text, "act": ("tell", text)} for key, text in texts.items()]


def _news(b, now):
    """A message that a killed tick had begun goes first, in its own words. The first of the new batches holds the
    message, `with` the others. One whose merge still writes its notes waits for them, but not for ever."""
    told = {key: act for key, act in b.acts.items() if key.startswith("close:-:")}
    out = [{"key": key, "what": act["what"], "act": ("tell", act["what"])} for key, act in told.items() if not act["done"]]
    known = {*told, *run.riding(b.acts, "close")}
    new = {key: x for x in b if x["state"] == "closed" and x["closed"].get("as") == "merged"
           and now - facts.seconds(x["since"]) < NEWS_S and not (_runs(x) and now - facts.seconds(x["merged"]["at"]) < WAIT_S)
           and (key := f"close:-:{x['id']}:{x['mark']}") not in known}
    if new:
        first, *more = new
        text = next(said for wide in WIDTHS if len(json.dumps(said := _text(new.values(), wide))) < MOST or wide == WIDTHS[-1])
        out.append({"key": first, "what": text, "act": ("tell", text), "with": more})
    return out


def _runs(x):
    return (x["merged"] or {}).get("after_error") in merge.RUNS


def _text(new, wide):
    """The one message. `wide`: signs of each thing on its lists."""
    names = ", ".join(f"{(x['batch'] or {}).get('title') or x['id']} ({x['id']})" for x in new)
    if kept := [f"{x['title']}: {x['closed']['kept']}" for x in new if x["closed"].get("kept")]:
        names += ". Tell the owner in plain words, with the path, what is left of the job's own folder." \
                 f" {'. '.join(kept)}"
    text = f"Merged: {names}. Tell the owner in one line what works now."
    if gone := _list(new, lambda x: (x["merged"] or {}).get("untested"), "closed.json", wide):
        text += f" And in one plain line which old tests went, and why; they need not answer. {'. '.join(gone)}"
    if left := [f"{x['title']}: {y}" for x in new for y in [f"what follows its merge did not end: kit merge {x['id']}"] * _runs(x) + ((x["merged"] or {}).get("notes") or [])]:
        shown = [y if len(y) <= 2 * wide else f"{y[:wide]}...{y[3 - wide:]}" for y in left[:WHYS]] + [f"{len(left) - WHYS} more under notes in the closed.json of each"] * (len(left) > WHYS)
        text += f" Then look at what the merge left to you: {'. '.join(shown)}"
    if undone := _list(new, lambda x: [f"{asks.short(y['shown'], 80)}: {asks.state(y)}" for y in asks.ended(x["id"], *asks.LEFT, "replaced")], "asks.md", wide, WISHES):
        text += f" And one plain line for each wish of theirs that is not done, and why. {'. '.join(undone)}"
    if on := _list(new, lambda x: _aside(x["id"], wide) + [_whole(y, wide) for y in asks.ended(x["id"], "went on")], "asks.md, or `kit words <job>`", wide, WISHES):
        text += f" The builder took these for words that ask for nothing new, or they were typed into another chat of the job; does one ask for something, it is not done. {'. '.join(on)}"
    if blind := _list(new, _blind, "unread.json", wide):
        text += f" Merged though nobody could read what was typed to the builder; instead was said: {'. '.join(blind)}"
    return text


def _whole(x, wide):
    """A wish may stand behind the first words: one that is cut says where it is whole."""
    cut = asks.short(x["shown"], wide - 50)
    return f"\"{cut}\"" + f" (whole: number {x['n']} in asks.md)" * cut.endswith("...")


def _aside(job, wide):
    most = max(20, wide - 80)
    try:
        return [f"to its {role}: \"{asks.short(text, most)}\"" + f" (whole: `kit words {job}`)" * (len(text) > most) for role, text in asks.aside(job)]
    except Exception as e:  # another version of the coding tool may fail in any way; the news goes out all the same
        return [f"what was typed into its other chats cannot be read ({asks.short(str(e), 80)})"]


def _blind(x):
    """What `kit merge --unread` was told at this very commit."""
    said = common.read(common.work() / x["id"] / "unread.json") or {}
    return [f"{said['words']} ({said['error']})"] if said.get("head") == x["mark"] else []


def _list(news, of, file, wide, left=WHYS):
    """Of each batch what `of` gives. A list that is too long says in which file the rest is."""
    out = []
    for x in news:
        if whys := of(x):
            shown = [y if len(y) <= wide else y[:wide - 3] + "..." for y in whys[:min(OF_ONE, left)]]
            left -= len(shown)
            more = len(whys) - len(shown)
            rest = [f"{more} more in .work/{x['id']}/{file}"] if more else []
            out.append(f"{x['title']}: {'; '.join(shown + rest)}")
    return out
