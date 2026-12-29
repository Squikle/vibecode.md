"""The file of the list: written whole with its copy, never over one that cannot be read, and by one at a time."""
import sys
import threading

import common

sys.path.insert(1, str(common.HERE / "branch" / "tests"))
import scratch  # noqa: E402
from owed import book  # noqa: E402


class Book(scratch.Project):
    def add(self, says):
        with book.change() as have:
            return book.new(have, says, ["3f2a9c1e"], ["word"])["n"]

    def test_none_is_there(self):
        self.assertFalse(book.there())
        self.assertEqual(book.read()["boxes"], [])
        with book.change():
            pass
        self.assertFalse(book.path().exists(), "a look at nothing writes nothing")

    def test_numbers_are_never_used_again(self):
        self.assertEqual([self.add("one"), self.add("two")], [1, 2])
        with book.change() as have:
            have["boxes"].pop()
        self.assertEqual(self.add("three"), 3)

    def test_an_error_writes_nothing(self):
        self.add("one")
        before = book.path().read_bytes()
        with self.assertRaises(ValueError), book.change() as have:
            book.new(have, "two", [], ["word"])
            raise ValueError
        self.assertEqual(book.path().read_bytes(), before)

    def test_broken_and_brought_back(self):
        self.add("\u00c4rger mit \u4e2d\u6587")
        good = book.read()
        for name, spoil in (("half a file", lambda: book.path().write_text('{"boxes": [', "utf-8")), ("empty", lambda: book.path().write_text("", "utf-8")),
                            ("another form", lambda: common.write(book.path(), {"boxes": [{"n": "x"}]})), ("gone", lambda: book.path().unlink())):
            with self.subTest(name):
                spoil()
                self.assertTrue(book.there())
                left = book.path().read_bytes() if book.path().exists() else None
                with self.assertRaises(common.Refused) as no:
                    self.add("two")
                self.assertIn("owe restore", str(no.exception))
                self.assertEqual(book.path().read_bytes() if book.path().exists() else None, left, "it is not written over")
                book.restore()
                self.assertEqual(book.read(), good)
        with self.assertRaises(common.Refused):  # it can be read: an old copy must not take its place
            book.restore()
        book.path().write_text("{", "utf-8")
        book.last().write_text("{", "utf-8")
        with self.assertRaises(common.Refused) as no:
            book.restore()
        self.assertIn(str(common.notes()), str(no.exception))

    def test_two_at_once(self):
        both = [threading.Thread(target=self.add, args=(x,)) for x in ("one", "two", "three")]
        for x in both:
            x.start()
        for x in both:
            x.join(20)
        self.assertEqual([x["n"] for x in book.read()["boxes"]], [1, 2, 3])
