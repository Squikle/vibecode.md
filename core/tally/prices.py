"""What a request costs at list prices, by its own size. `roles.models` has the prices, a project's own
among them. What has no price costs `None`, never 0."""
import collections
import contextlib
import time

import common
from roles import roles

KINDS = ("in", "out", "read", "write")
HERE = ("local", "ollama", "llama.cpp", "lmstudio")  # providers that run on this machine: they cost nothing
FRESH_S, AGAIN_S = 86400, 600  # the names are asked for again after a day; for an unknown one after 10 minutes


class Prices:
    """`ask`: may the coding tool be asked, 0.3 s, which model a name of its settings stands for? `old`: it should be."""

    def __init__(self, ask=True):
        kit = common.read(common.HERE / "roles/models.json")["older"]
        self.ask, self.old, self.path, self.trust = ask, False, names_file(), collections.defaultdict(set)
        self.rows = {}
        for one in (*roles.models(common.home()).values(), *kit):
            if one.get("price"):
                for name in (one["id"], one["id"].rpartition("/")[2]):
                    self.rows.setdefault(name, _steps(one["price"], name))
        self.known = common.read(self.path) or {"first": 0, "asked": 0, "names": {}}

    def steps(self, model, at):
        """The price rows of `<provider>/<id>`, or None."""
        for name in (model, model.partition("/")[2]):
            if name in self.rows:
                return self.rows[name]
        real = self.real(model, at)
        for since, _, *before in self.known["names"].get(model, []) if real in self.rows else ():
            low, high = (before[0], since) if before else (0, self.known["first"] * 1000)
            if low <= at < high:  # nobody looked then
                self.trust[low, high].add(f"{model.partition('/')[2]} as {real}")
        return self.rows.get(real)

    def real(self, model, at):
        """What a name of the owner's settings stood for at `at`, by the look before; before the first look: by that one. `trust`
        names both."""
        late = time.time() - self.known["asked"]
        if late > (FRESH_S if model in self.known["names"] else AGAIN_S):
            self.old = True
            if self.ask:
                self.look()
        return next((real for since, real, *_ in reversed(self.known["names"].get(model, [])) if since <= at), None)

    def look(self):
        """What the names stand for now. Only a look that was answered counts as one: `first`, `answered`."""
        self.known["asked"], self.old = time.time(), False
        engine, before = common.engine(), self.known.get("answered", 0)
        with contextlib.suppress(common.Refused, AttributeError, KeyError, TypeError):  # no server, or another coding tool
            for one in engine._api("GET", "/api/model" + engine._here()) or []:
                name, real = f"{one['providerID']}/{one['id']}", one.get("modelID")
                self.known["answered"] = self.known["asked"]
                self.known["first"] = self.known["first"] or self.known["asked"]
                had = self.known["names"].setdefault(name, []) if real and real != one["id"] else None
                if had is not None and (not had or had[-1][1] != real):
                    had.append([int(time.time() * 1000), real, int(before * 1000)] if had else [0, real])
        common.write(self.path, self.known)

    def cost(self, model, at, tokens, paid=0):
        """$ of a request, as [in, out, read, write], or None. `tokens` in the same order. `paid`: what the provider billed."""
        steps = [{}] if model.partition("/")[0] in HERE else self.steps(model, at)
        if not steps:
            return [0.0, float(paid), 0.0, 0.0] if paid else None
        size = tokens[0] + tokens[2] + tokens[3]
        row = [one for one in steps if size > one.get("over", -1)][-1]
        if steps != [{}] and any(n and kind not in row for n, kind in zip(tokens, KINDS)):
            return [0.0, float(paid), 0.0, 0.0] if paid else None
        parts = [n * row.get(kind, 0) / 1e6 for n, kind in zip(tokens, KINDS)]
        return [x * paid / sum(parts) for x in parts] if paid and sum(parts) else parts


def names_file():
    return common.work() / "kit" / "tally-names.json"


def _steps(price, name):
    rows = price if isinstance(price, list) else [price]
    if not all(isinstance(one, dict) and all(isinstance(one.get(k, 0), (int, float)) for k in (*KINDS, "over")) for one in rows):
        common.refuse(f"the price of {name} is no number: {price}", 'in `.kit/kit.json` write it as "in": 7, without quotes round the 7', 2)
    return sorted(rows, key=lambda one: one.get("over", -1))
