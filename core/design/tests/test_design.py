"""The rule sets of design: each is listed and licensed, and a number or word finds the right one."""
import contextlib
import io
import unittest
from pathlib import Path

import common
from design import cli, shelf

FOLDER = Path(__file__).resolve().parents[1]


class Shelf(unittest.TestCase):
    def test_every_file_is_listed_and_a_copy_names_source_and_licence(self):
        listed = shelf.sets(FOLDER)
        self.assertEqual([n for n, _, _ in listed], [f"{n:02}" for n in range(1, 13)])
        self.assertEqual(sorted(p for _, p, _ in listed), sorted((FOLDER / "rules").glob("[0-9]*.md")))
        for number, path, _ in listed:
            with self.subTest(number):
                head = path.read_text(encoding="utf-8")[:600]
                self.assertTrue("digest" in path.stem or ("**Source:**" in head and "**License:**" in head))

    def test_a_number_or_a_word_finds_its_sets(self):
        for words, found, inside, outside in (
                ([], True, ("01  ", "12  ", "how.md", "mistakes.md"), ()),
                (["3"], True, ("# Remove Animations",), ("Review Animations + ",)),
                (["03"], True, ("# Remove Animations",), ()),
                (["motion"], True, ("02  ", "03  ", "09  "), ("07  ",)),
                (["Writing"], True, ("# Better Writing",), ()),
                (["accent"], True, ("# Product-UI restraint",), ()),
                (["how"], True, ("# How design work is done",), ()),
                (["defaults"], True, ("# Starts, and how each line of",), ()),
                (["13"], False, ("01  ", "12  "), ()),
                (["plumbing"], False, ("01  ",), ())):
            with self.subTest(words=words):
                got, text = shelf.answer(FOLDER, words)
                self.assertEqual(got, found)
                for part in inside:
                    self.assertIn(part, text)
                for part in outside:
                    self.assertNotIn(part, text)

    def test_a_common_word_lists_the_sets_that_hold_it(self):
        for word, sets in (("color", "08 12"), ("colour", "08 12"), ("font", "08 12"), ("typography", "08 12"),
                           ("spacing", "05 12"), ("keyboard", "01 04 10"), ("loading", "01 08 11"),
                           ("tooltip", "01 09 10"), ("hover", "06 08 09 12"), ("dark", "01 12"), ("timing", "02 09"),
                           ("density", "08 11"), ("form", "01 04 07")):
            with self.subTest(word):
                got, text = shelf.answer(FOLDER, [word])
                self.assertTrue(got)
                self.assertEqual(" ".join(line[:2] for line in text.splitlines() if line[:2].isdigit()), sets)

    def test_the_command_ends_0_when_found_1_when_not_and_2_for_an_option(self):
        for argv, code in ((["design", "motion"], 0), (["design", "--help"], 0), (["design", "plumbing"], 1),
                           (["design", "--all"], 2)):
            with self.subTest(argv=argv), contextlib.redirect_stdout(io.StringIO()):
                try:
                    self.assertEqual(cli.main(argv), code)
                except common.Refused as e:
                    self.assertEqual(e.code, code)


if __name__ == "__main__":
    unittest.main()
