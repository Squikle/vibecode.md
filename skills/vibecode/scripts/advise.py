"""The setups /vibecode advises, with their rough $ a week: the figure comes from here, never from the model.

Usage: python3 -I -X utf8 advise.py <size> <cap|tokens|local> [--top M] [--mid M] [--small M]
       python3 -I -X utf8 advise.py keys
- <size> is a key of setups.json "sizes"; the second word is how use is paid (a subscription cap, tokens, local models).
- Prints the recommended setup, a cheaper one and one with more checks or hands, each: its shape, the weekly cap (the sum
  of `budget.week` of the roles that are on, in the template registry), a typical week where one is measured, what it
  gets, what it risks, and its speed last. Every $ has two significant digits and the word "rough".
- --top/--mid/--small name the model of each tier (provider/model[#variant]); one with no entry in model-prices.json
  is printed as `price unknown`, never guessed.
- `keys` prints the answers' model keys: tier, effort, role (SKILL.md section 5).
- --table, --roles, --prices read other files than the kit's (the tests use them).
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import json
import math
import pathlib

SKILL = pathlib.Path(__file__).resolve().parents[1]
FILES = {"--table": SKILL / "setups.json", "--roles": SKILL / "templates/always/tools/work/roles.json",
         "--prices": SKILL / "templates/always/tools/work/model-prices.json"}
TESTS = {"unit": "unit", "e2e": "unit + browser", "perf": "unit + browser + performance"}
REVIEW = {"all": "every batch", "risky": "risky batches", "none": "none"}


def rough(usd: float) -> str:
    """Two significant digits: 412 -> $410, 2390 -> $2,400, 7.43 -> $7.4."""
    if usd <= 0:
        return "$0"
    r = round(usd, 1 - int(math.floor(math.log10(usd))))
    return f"${r:.1f}" if r < 10 else f"${int(r):,}"  # 7.43 -> $7.4


def priced(model: str, prices: dict) -> bool:
    provider, _, name = model.split("#")[0].partition("/")
    if provider in prices.get("local", []):
        return True
    name = name or provider
    return prices.get("aliases", {}).get(name, name) in prices.get("models", {})


def shape(s: dict) -> str:
    n = s["executors"]
    hands = f"{n} executors (builder sessions side by side)" if n > 1 else "1 executor (one builder session)"
    return f"{s['scale']}, {hands}, review: {REVIEW[s['reviewers']]}, tests: {TESTS[s['tests']]}"


def lines(name: str, label: str, table: dict, seeds: dict, use: str, models: dict, prices: dict) -> list:
    s = table["setups"][name]
    on = [r for r in seeds if s["modes"].get(r, seeds[r]["mode"]) == "on"]
    cap = sum(s["budget_week"].get(r, seeds[r]["budget"]["week"]) for r in on)
    out = [f"{label}: {name} ({shape(s)})",
           f"   cost: rough cap {rough(cap)}/week, the weekly caps of the {len(on)} roles that are on"]
    t = table.get("typical", {}).get(name)
    out.append(f"   typical: rough {rough(t['usd'])}/week ({t['source']}, {t['date']})" if t else "   typical: not measured")
    if use == "cap":
        out.append("   list-price equivalent; your plan's limit decides")
    for tier, model in models.items():
        users = [r for r in on if s.get("tiers", {}).get(r, table["tiers"].get(r)) == tier]
        if model and users and not priced(model, prices):
            out.append(f"   price unknown: {model} ({', '.join(users)}), so the cap is a stop line, not a forecast")
    return out + [f"   gets: {s['gets']}", f"   risks: {s['risks']}", f"   speed: {s['speed']}"]


def main(argv: list) -> int:
    files = dict(FILES)
    models = {"top": None, "mid": None, "small": None}
    rest = []
    while argv:
        x = argv.pop(0)
        if x in files or x[2:] in models:
            if not argv:
                print(f"advise: {x} needs a value", file=sys.stderr)
                return 2
            if x in files:
                files[x] = pathlib.Path(argv.pop(0))
            else:
                models[x[2:]] = argv.pop(0)
        else:
            rest.append(x)
    load = {k: json.loads(p.read_text(encoding="utf-8")) for k, p in files.items()}
    table, seeds, prices = load["--table"], load["--roles"]["roles"], load["--prices"]
    if rest == ["keys"]:
        for k in table["keys"]:
            print(f"{k['key']}: {k['tier']}, {k['effort']}: {k['role']} ({k['why']})")
        return 0
    pick = table["advice"].get(rest[0], {}).get(rest[1]) if len(rest) == 2 else None
    if pick is None:
        print(__doc__.strip().split("\n\n")[1].splitlines()[0], file=sys.stderr)
        for size, what in table["sizes"].items():
            print(f"size: {size}: {what}", file=sys.stderr)
        print(f"paid: {', '.join(next(iter(table['advice'].values())))}", file=sys.stderr)
        return 2
    rec, cheaper, more, more_is = pick
    for n, (name, label) in enumerate(((rec, "recommended"), (cheaper, "cheaper"), (more, f"more {more_is}")), 1):
        print("\n".join(lines(name, f"{n}. {label}", table, seeds, rest[1], models, prices)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
