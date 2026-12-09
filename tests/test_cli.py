from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def run(baseline, candidate, *flags):
    return subprocess.run(
        [sys.executable, str(ROOT / "demand_window.py"), str(baseline), str(candidate),
         "--baseline-unit", "Wh", "--candidate-unit", "kWh", "--interval-min", "15",
         "--window-min", "30", "--start", "2026-01-12T08:00Z", "--end", "2026-01-12T09:30Z",
         *flags], cwd=ROOT, text=True, capture_output=True, check=False,
    )


class DemandCLI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.custom = Path(self.tmp.name) / "custom.csv"
        self.base = ROOT / "examples/baseline.csv"
        self.good = ROOT / "examples/candidate.csv"
        self.bad = ROOT / "examples/candidate-incomplete.csv"

    def test_exact_mixed_units(self):
        r = run(self.base, self.good, "--strict")
        self.assertEqual(r.returncode, 0, r.stderr)
        j = json.loads(r.stdout)
        self.assertEqual(j["baseline"]["observed_peak_kw"], "5")
        self.assertEqual(j["candidate"]["observed_peak_kw"], "18/5")
        self.assertEqual(j["peak_delta_kw"], "-7/5")
        self.assertEqual(j["candidate"]["observed_peak_window_starts"], ["2026-01-12T08:30Z"])

    def test_incomplete_does_not_certify_peak(self):
        r = run(self.base, self.bad, "--strict")
        self.assertEqual(r.returncode, 1, r.stderr)
        j = json.loads(r.stdout)
        self.assertFalse(j["comparison_complete"])
        self.assertIsNone(j["peak_delta_kw"])
        self.assertEqual(j["candidate"]["observed_peak_kw"], "16/5")
        self.assertEqual(j["candidate"]["invalid_windows"][0]["missing"], ["2026-01-12T08:45Z"])
        self.assertEqual(j["candidate"]["invalid_windows"][1]["duplicates"], [
            {"timestamp": "2026-01-12T09:00Z", "records": 2}
        ])

    def test_non_strict_emits_valid_report_for_empty_file(self):
        self.custom.write_text("timestamp,energy\n")
        r = run(self.base, self.custom)
        self.assertEqual(r.returncode, 0, r.stderr)
        j = json.loads(r.stdout)
        self.assertIsNone(j["candidate"]["observed_peak_kw"])
        self.assertEqual(len(j["candidate"]["invalid_windows"]), 3)

    def test_duplicate_alias_timestamps_and_excluded_end(self):
        self.custom.write_text(self.good.read_text() +
                               "2026-01-12T12:30+04:00,0.9\n2026-01-12T09:30Z,1000\n")
        j = json.loads(run(self.base, self.custom).stdout)["candidate"]
        self.assertEqual(j["outside_range_records"], 1)
        self.assertEqual(j["invalid_windows"][0]["duplicates"][0]["timestamp"], "2026-01-12T08:30Z")
        self.assertEqual(j["observed_peak_window_starts"], ["2026-01-12T08:00Z", "2026-01-12T09:00Z"])

    def test_grid_header_numbers_rejected(self):
        for data in (
            "timestamp,energy\n2026-01-12T08:01Z,1\n",
            "timestamp,kwh\n2026-01-12T08:00Z,1\n",
            "timestamp,energy\n2026-01-12T08:00Z,NaN\n",
            "timestamp,energy\n2026-01-12T08:00,1\n",
            "timestamp,energy\n2026-01-12T08:00+03:60,1\n",
        ):
            with self.subTest(data=data):
                self.custom.write_text(data)
                r = run(self.base, self.custom)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertEqual(r.stdout, "")

    def test_invalid_window_or_range_rejected_before_data_read(self):
        for flags in (("--window-min", "25"), ("--interval-min", "0"),
                      ("--end", "2026-01-12T09:15Z")):
            with self.subTest(flags=flags):
                r = run(self.base, self.good, *flags)
                self.assertEqual(r.returncode, 2, r.stderr)

    def test_zero_readings_are_real_and_unsorted_rows_allowed(self):
        lines = self.good.read_text().splitlines()
        self.custom.write_text(lines[0] + "\n" + "\n".join(
            t.rsplit(",", 1)[0] + ",0" for t in reversed(lines[1:])) + "\n")
        r = run(self.base, self.custom)
        self.assertEqual(r.returncode, 0, r.stderr)
        j = json.loads(r.stdout)
        self.assertEqual(j["candidate"]["observed_peak_kw"], "0")
        self.assertEqual(j["peak_delta_kw"], "-5")
        self.assertEqual(len(j["candidate"]["observed_peak_window_starts"]), 3)


if __name__ == "__main__":
    unittest.main()
