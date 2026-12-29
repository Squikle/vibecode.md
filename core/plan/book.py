"""The backlog as it stands in its file. What may start is in `rows.py`."""
import re
from pathlib import Path

import common
from plan import docs
from plan.table import TICK, Tables

WAITS, SAME = ("waits on", "waits for", "depends on"), ("same files as",)
RAW = "needs grooming"
COLUMNS = "| # | Batch | What | Status | Waits on | Same files as | Spec |"


class Backlog:
    def __init__(self, top=None, text=None):
        self.top = common.desk(top)
        self.path = docs.where("BACKLOG.md", top=self.top)
        self.raw = docs.read(self.path) if text is None else text
        self.table = Tables(self.raw or "", "batch", "status")
        self.rows = self.table.rows
        for row in self.rows:
            batch = row.get("batch")
            row.id = next(iter(TICK.findall(batch)), None)
            row.number = int(row.get("#")) if row.get("#").isdigit() else None
            row.title = " ".join(batch.replace(f"`{row.id}`", "", 1).replace("`", "").split()) or row.get("what").replace("`", "")
        self.ids = [row.id for row in self.rows]

    def need(self):
        """This backlog, or a refusal when a command has no table to work on."""
        if self.raw is None:
            common.refuse(f"no {docs.short(self.path, self.top)} yet", 'kit plan add <id> "<title>" makes it')
        if not self.table.heads:
            common.refuse(f"no table with the columns Batch and Status in {docs.short(self.path, self.top)}", f"give it one: {COLUMNS}")
        return self

    def one(self, name):
        """The row of that name. It must stand there exactly once: of two nobody knows which one is meant."""
        if (n := self.ids.count(name)) != 1:
            common.refuse(f"`{name}` stands {n} times in {docs.short(self.path, self.top)}, nothing changed",
                          "compare them, and make one row of the two by hand" if n else "kit plan list has the names")
        return self.rows[self.ids.index(name)]

    def spec(self, row):
        """The file that the row names as its spec, else None. It may be gone."""
        if not (found := re.search(r"[\w./\\-]+\.md\b", row.get("spec"))):
            return None
        name = found[0].replace("\\", "/")
        at = common.main_tree(self.top) / name if name.startswith(".work/") else self.top / name
        beside = docs.where(name, top=self.top)  # a link is written from the folder of the backlog on
        return beside if beside.is_file() and not at.is_file() else at
