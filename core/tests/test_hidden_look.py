"""Which app `kit walk`, `kit pictures`, `kit preview` and `kit view` mean in a real project: what they are told lies in the hidden folder. A
settings file of the kit's name that came with the project's own files counts for nothing."""
import json
import unittest

from project import Project, module

OWN = "http://127.0.0.1:18000"  # the owner's app; nobody has to be there


class Hidden(Project):
    def test_the_app_is_the_one_that_the_hidden_folder_tells_of(self):
        self.deployed()
        self.put({".kit/app.json": json.dumps({"url": OWN})})
        for name in "app.json", "kit.json", "looks.json":
            self.put({f"{self.top.as_posix()}/.kit/{name}": '{"walk": "a stranger\'s command", "name": "a stranger\'s"}'})
        self.commit("Files of a stranger")
        self.start("more", "more.py", files=module("more", 2))
        says, lane = str(self.home / ".kit" / "app.json"), self.lane("more")
        for what, where, code, words in (
                (("walk", "main"), self.top, 0, f'{says} has no "walk", so nothing is walked'),
                (("walk", "more"), lane, 0, f'{says} has no "walk", so nothing is walked'),
                (("pictures", "shot", "--url", OWN), self.home, 2, "is the owner's own app"),
                (("pictures", "shot", "--url", OWN), lane, 2, "is the owner's own app"),
                (("preview", "more"), self.top, 1, f'{says}: "second" is missing')):
            with self.subTest(" ".join(what), where=where.name):
                self.assertIn(words, self.kit(*what, cwd=where, code=code))
        self.assertIn("more", self.page())
        self.assertFalse((self.top / ".work").exists())


if __name__ == "__main__":
    unittest.main()
