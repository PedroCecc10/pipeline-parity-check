"""Run with:  python3 -m unittest discover tests"""
import contextlib
import io
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import make_sample_data  # noqa: E402
import parity_check      # noqa: E402


def statuses(res, period=None):
    return {(r["report_date"], r["campaign_name"]): r["status"] for r in res["rows"]
            if r["status"] != "match" and (period is None or r["period"] == period)}


class PlantedSample(unittest.TestCase):
    """The committed sample data, with its planted differences."""

    @classmethod
    def setUpClass(cls):
        cls.res = parity_check.run_check(ROOT / "sample_data")

    def test_window(self):
        self.assertEqual(str(self.res["as_of"]), "2025-03-31")
        self.assertEqual(str(self.res["settled_until"]), "2025-03-23")

    def test_settled_problems_are_found(self):
        self.assertEqual(statuses(self.res, "settled"), {
            ("2025-03-05", "Generic search"): "mismatch",
            ("2025-03-12", "Retargeting"): "only in old",
            ("2025-03-18", "Brand search"): "mismatch",
        })
        self.assertFalse(self.res["passed"])
        self.assertEqual(len(self.res["problems"]), 3)

    def test_recent_days_use_the_loose_tolerance(self):
        self.assertEqual(statuses(self.res, "recent"), {
            ("2025-03-27", "Display"): "within tolerance",
            ("2025-03-29", "Generic search"): "beyond tolerance",
        })
        self.assertEqual([r["report_date"] for r in self.res["watch"]], ["2025-03-29"])

    def test_v2_view_keeps_the_old_columns_and_hides_today(self):
        self.assertTrue(self.res["columns_match"])
        self.assertEqual(self.res["new_last"], "2025-03-30")
        self.assertNotIn("2025-03-31", {r["report_date"] for r in self.res["rows"]})

    def test_report_and_exit_code(self):
        text = parity_check.render(self.res)
        self.assertTrue(text.splitlines()[2].startswith("FAIL."))
        for needle in ("2025-03-05", "2025-03-12", "2025-03-18", "2025-03-29"):
            self.assertIn(needle, text)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(parity_check.main(["--data-dir", str(ROOT / "sample_data")]), 1)


class CleanSample(unittest.TestCase):
    """The same data without plants must pass."""

    def test_clean_data_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_sample_data.write(tmp, plant=False)
            res = parity_check.run_check(tmp)
        self.assertTrue(res["passed"])
        self.assertEqual(statuses(res), {})
        self.assertTrue(parity_check.render(res).splitlines()[2].startswith("PASS."))

    def test_late_new_feed_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_sample_data.write(tmp, plant=False)
            res = parity_check.run_check(tmp, as_of="2025-04-02")   # new feed stops at 03-30, two days late
        self.assertFalse(res["passed"])
        self.assertTrue(any(isinstance(p, str) and "late" in p for p in res["problems"]))


if __name__ == "__main__":
    unittest.main()
