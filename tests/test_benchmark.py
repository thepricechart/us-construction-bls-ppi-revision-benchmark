#!/usr/bin/env python3
"""Deterministic integrity & anti-leakage tests for the BLS Construction PPI Vintage Revision Benchmark."""
import csv
import json
import math
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


class TestVintageBenchmark(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary = json.loads((DATA / "series_summary.json").read_text(encoding="utf-8"))
        with (DATA / "vintage_revisions.csv").open(encoding="utf-8") as f:
            cls.rows = list(csv.DictReader(f))
        with (DATA / "series_summary.csv").open(encoding="utf-8") as f:
            cls.sum_rows = list(csv.DictReader(f))

    def test_minimum_coverage(self):
        self.assertEqual(self.summary["schemaVersion"], "2.0.0")
        self.assertEqual(self.summary["seriesCount"], 30)
        self.assertEqual(len(self.sum_rows), self.summary["seriesCount"])
        self.assertEqual(len(self.rows), self.summary["totalObservations"])
        # 2020-01..2026-06 = 78 calendar months * 30 series = 2,340 minus 1 BLS-suppressed month (WPU1197 2026-04) = 2,339
        self.assertEqual(len(self.rows), 2339)

    def test_anti_leakage_and_exact_math(self):
        def ym_index(ym: str) -> int:
            y, m = map(int, ym.split("-"))
            return y * 12 + (m - 1)

        exact_releases = {
            "2025-09": "2025-11-25",
            "2025-10": "2026-01-14",
            "2025-11": "2026-01-14",
            "2025-12": "2026-01-30",
            "2026-01": "2026-02-27",
            "2026-02": "2026-03-18",
            "2026-07": "2026-08-13",
            "2026-08": "2026-09-10",
            "2026-09": "2026-10-15",
            "2026-10": "2026-11-13",
        }

        def add_months(ym: str, delta: int) -> str:
            y, m = map(int, ym.split("-"))
            total = y * 12 + (m - 1) + delta
            return f"{total // 12:04d}-{(total % 12) + 1:02d}"

        def expected_first_release(ym: str) -> str:
            return exact_releases.get(ym, f"{add_months(ym, 1)}-28")

        by_series: dict[str, list[int]] = {}
        for r in self.rows:
            obs = r["observation_month"]
            init_vd = r["initial_vintage_date"]
            final_vd = r["final_lock_vintage_date"]
            latest_vd = r["latest_vintage_date"]
            init_lag = ym_index(init_vd[:7]) - ym_index(obs)
            min_final_vd = expected_first_release(add_months(obs, 4))

            if obs in exact_releases:
                self.assertEqual(init_vd, exact_releases[obs], f"Shutdown release mismatch on {r['series_id']} {obs}")
            else:
                self.assertEqual(init_lag, 1, f"Initial vintage lag must be 1 on normal month {r['series_id']} {obs} (got {init_lag})")

            # Opus anti-premature-lock invariant: lock date MUST be on or after the release date of data month obs+4
            self.assertGreaterEqual(
                final_vd,
                min_final_vd,
                f"Premature final lock on {r['series_id']} {obs}: locked {final_vd} before obs+4 release {min_final_vd}",
            )
            self.assertGreater(final_vd, init_vd, f"Final vintage not after initial on {r['series_id']} {obs}")
            self.assertGreaterEqual(latest_vd, final_vd)
            by_series.setdefault(r["series_id"], []).append(ym_index(obs))

            init_v = float(r["initial_value_p"])
            final_v = float(r["final_lock_value"])
            rev_abs = float(r["revision_abs"])
            rev_pct = float(r["revision_pct"])
            abs_pct = float(r["abs_revision_pct"])
            self.assertTrue(math.isfinite(init_v) and init_v > 0)
            self.assertTrue(math.isfinite(final_v) and final_v > 0)
            self.assertAlmostEqual(rev_abs, round(final_v - init_v, 4), places=4)
            self.assertAlmostEqual(rev_pct, round(((final_v - init_v) / init_v) * 100.0, 4), places=4)
            self.assertAlmostEqual(abs_pct, round(abs(rev_pct), 4), places=4)

        for sid, months in by_series.items():
            months.sort()
            if sid == "WPU1197":
                # BLS suppressed/did not publish 2026-04 for WPU1197
                self.assertEqual(len(months), 77)
                gaps = [(a, b, b - a) for a, b in zip(months, months[1:]) if b - a != 1]
                self.assertEqual(gaps, [(ym_index("2026-03"), ym_index("2026-05"), 2)])
            else:
                self.assertEqual(len(months), 78, f"{sid} expected all 78 months (2020-01..2026-06), got {len(months)}")
                gaps = [(a, b, b - a) for a, b in zip(months, months[1:]) if b - a != 1]
                self.assertEqual(gaps, [], f"Unexpected gaps in {sid}: {gaps}")

    def test_jsonl_matches_csv(self):
        jsonl_lines = (DATA / "vintage_revisions.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(jsonl_lines), len(self.rows))
        first = json.loads(jsonl_lines[0])
        self.assertEqual(first["series_id"], self.rows[0]["series_id"])

    def test_directional_percentages_sum_to_100(self):
        gs = self.summary["globalStats"]
        total_pct = gs["pctRevisedUp"] + gs["pctRevisedDown"] + gs["pctUnchanged"]
        self.assertAlmostEqual(total_pct, 100.0, delta=0.1)


if __name__ == "__main__":
    unittest.main()
