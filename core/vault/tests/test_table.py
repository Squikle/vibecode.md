"""A table (`*.base`) that the owner changed in Obsidian, when the build brings new columns or views."""
from vault import bases, views
from vault.tests.test_keep import Vault


class Table(Vault):
    """It merges by meaning: Obsidian writes it anew in its own form."""
    REL = "views/Batches.base"
    TEXT = views.table(("and", 'file.hasTag("vault/batch")'), views.view("Next up", "order, file.name, waits_on", sort=[("order", "ASC")]),
                       views.view("By status", "file.name, title", "status"))

    def setUp(self):
        super().setUp()
        self.at = self.vault / self.REL
        self.build({self.REL: self.TEXT.encode()})

    def tree(self):
        return bases.load(self.at.read_text(encoding="utf-8"))

    def test_obsidians_own_form_is_no_edit_and_your_view_stays_while_the_docs_come_in(self):
        mine = self.tree()
        self.at.write_bytes(bases.dump(mine).replace("property: note.status", "property: 'note.status'").encode())
        self.assertEqual(self.said(self.build({self.REL: self.TEXT.encode()})), (0, 0, 0, [], []))
        mine["views"][1]["groupBy"]["property"] = "note.title"
        mine["views"].append({"type": "table", "name": "Mine", "order": ["file.name"]})
        self.at.write_bytes(bases.dump(mine).encode())
        k = self.build({self.REL: self.TEXT.replace("note.waits_on\n", "note.waits_on\n      - note.new\n").encode()})
        got = self.tree()
        self.assertEqual(self.said(k), (0, 1, 0, [], []))
        self.assertEqual((got["views"][1]["groupBy"]["property"], got["views"][0]["order"][-1], got["views"][2]["name"]), ("note.title", "note.new", "Mine"))

    def test_a_key_both_changed_is_named(self):
        mine = self.edit("property: note.status", "property: note.mine", self.at)
        k = self.build({self.REL: self.TEXT.replace("property: note.status", "property: note.theirs").encode()})
        self.assertEqual((k.conflicts, k.clashes, self.at.read_bytes()), ([self.REL], {self.REL: [".views[By status].groupBy.property"]}, mine))

    def test_a_comment_of_yours_stays(self):
        self.edit("views:\n", "# my views\nviews:\n", self.at)
        self.build({self.REL: self.TEXT.replace("note.waits_on\n", "note.waits_on\n      - note.new\n").encode()})
        self.assertIn("# my views", self.text(self.at))
        self.assertIn("note.new", self.text(self.at))

    def test_what_yaml_reads_otherwise_stays_what_it_was(self):
        """A line break is kept inside double quotes; a comment behind a value is no part of it, so that file merges by line."""
        for value in ("a\nb", 'a\t"b"\n', "it's\n: x"):
            self.assertEqual(bases.load(bases.dump({"k": value, "l": [value]})), {"k": value, "l": [value]})
            self.assertEqual(bases.dump({"k": value}).count("\n"), 1)
        self.edit("direction: ASC", "direction: ASC # mine", self.at)
        self.build({self.REL: self.TEXT.replace("note.waits_on\n", "note.waits_on\n      - note.new\n").encode()})
        self.assertIn("direction: ASC # mine\n", self.text(self.at))
        self.assertIn("note.new", self.text(self.at))

    def test_the_tables_of_an_older_tools_vault_stay_and_ask_for_todays_names(self):
        older = self.TEXT.replace("note.waits_on", "waits_for") + "# for_me == true\n"
        self.base(self.REL).write_bytes(older.encode())
        self.at.write_bytes((older.replace("By status", "Board") + "# for_later == true\n").encode())      # a name of the owner's own
        self.build({self.REL: self.TEXT.encode()}, fresh=True)
        self.assertEqual(self.text(self.at), self.TEXT.replace("By status", "Board").replace("note.waits_on", "waits_on")
                         + "# for_owner == true\n# for_later == true\n")
        whole = self.text(self.at)
        self.build({self.REL: self.TEXT.encode()})
        self.assertEqual(self.text(self.at), whole)

    def test_columns_both_sides_changed_merge_unless_both_reordered(self):
        for cur, new, want in (
                (["a", "b", "yours", "c"], ["a", "b", "c", "new"], ["a", "b", "yours", "c", "new"]),  # both add: both stay
                (["a", "c"], ["a", "b", "c", "new"], ["a", "c", "new"]),                         # you drop b, the build adds
                (["c", "a", "b"], ["a", "c", "new"], ["c", "new", "a"]),     # your order, b dropped, new after its neighbour c
                (["a", "b", "c", "yours"], ["c", "b", "a"], ["c", "yours", "b", "a"]),          # the build's order, yours after c
                (["b", "a", "c"], ["a", "c", "b"], None)):                                       # both reorder: a conflict
            with self.subTest(cur=cur, new=new):
                merged, clash = bases.merge3({"order": cur}, {"order": ["a", "b", "c"]}, {"order": new})
                self.assertEqual((clash, merged["order"]) if want else clash, ([], want) if want else [".order"])
        self.assertEqual(bases.load(bases.dump({"no": bases.Q("no"), "k": "no", "n": bases.Q("1"), "s": "3 Planned, can start"})),
                         {"no": "no", "k": "no", "n": "1", "s": "3 Planned, can start"})        # YAML 1.1's `no` stays text
