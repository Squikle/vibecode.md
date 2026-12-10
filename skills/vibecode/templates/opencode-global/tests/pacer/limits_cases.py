# python3 -I tests/pacer/limits_cases.py   (pacer.py's limits reader: Claude's windows, `agy usage --json`'s groups)
"""Fixture: a real `agy usage --json` (agy 1.5.28, 2026-12-10). No network and no agy run: `limits()` takes both
readers patched."""
import json
import pathlib
import sys
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "plugins" / "pacer"))
import pacer  # noqa: E402

AGY = json.loads((HERE / "fixtures" / "agy-usage.json").read_text(encoding="utf-8"))
WEEKLY_ONLY = {"five_hour": None, "seven_day": {"utilization": 25.0, "resets_at": "2026-12-14T08:00:00+00:00"},
               "limits": [{"kind": "weekly_scoped", "percent": 40, "scope": {"model": {"display_name": "Opus"}}}]}


class Limits(unittest.TestCase):
    def test_google_both_groups_weekly_and_5h(self):
        g = pacer.google_groups(AGY)
        self.assertEqual([x["name"] for x in g], ["Gemini Models", "Claude and GPT models"])
        self.assertEqual([[w["window"] for w in x["windows"]] for x in g], [["weekly", "5h"], ["weekly", "5h"]])
        self.assertEqual(g[0]["windows"][1]["left_pct"], 99.1)
        self.assertEqual(g[0]["windows"][0]["reset"], AGY["command"]["data"]["groups"][0]["buckets"][0]["reset_time"])
        self.assertIsNone(g[1]["windows"][0]["reset"])
        self.assertEqual(pacer.google_groups({"status": "ERROR"}), [])

    def test_claude_shows_only_the_windows_the_api_returns(self):
        g = pacer.claude_groups(WEEKLY_ONLY)
        self.assertEqual(g[0], {"name": "All models", "windows": [
            {"window": "weekly", "left_pct": 75.0, "reset": "2026-12-14T08:00:00+00:00"}]})
        self.assertEqual((g[1]["name"], g[1]["windows"][0]["left_pct"]), ("Opus", 60.0))
        self.assertEqual(pacer.claude_groups(None), [])

    def test_a_provider_not_set_up_is_left_out_and_pacing_reads_the_same_claude_json(self):
        with mock.patch.object(pacer, "claude_raw", return_value=(None, "no valid token")), \
                mock.patch.object(pacer, "agy_raw", return_value=AGY):
            self.assertEqual([p["name"] for p in pacer.limits()["providers"]], ["Google"])
        with mock.patch.object(pacer, "claude_raw", return_value=(WEEKLY_ONLY, None)):
            u, err = pacer.usage()
        self.assertEqual((err, u["d7"]["pct"], u["scoped"]), (None, 25.0, {"Opus": 40}))
        with mock.patch.object(pacer, "AGY", ""):
            self.assertIsNone(pacer.agy_raw())  # no agy: no Google rows, no error


if __name__ == "__main__":
    unittest.main()
