"""Audit and compare block demand from two interval-energy CSVs."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import json
from pathlib import Path
import re
import sys

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
MAX_INTERVALS = 60000
MAX_ROWS = 240000
STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::00)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)", re.ASCII)
DECIMAL = re.compile(r"[0-9]{1,12}(?:\.[0-9]{1,9})?")


def minute(value):
    if not STAMP.fullmatch(value):
        raise ValueError("expected an ISO timestamp at minute precision with Z or UTC offset")
    delta = datetime.fromisoformat(value.replace("Z", "+00:00")) - EPOCH
    return delta.days * 1440 + delta.seconds // 60


def stamp(value):
    return (EPOCH + timedelta(minutes=value)).isoformat(timespec="minutes").replace("+00:00", "Z")


def quantity(value, unit):
    if not DECIMAL.fullmatch(value):
        raise ValueError("energy must be a nonnegative decimal (up to 12 whole, 9 fractional digits)")
    return Fraction(value) / (1000 if unit == "Wh" else 1)


def load(path, unit, start, end, step):
    values, counts = {}, Counter()
    outside = 0
    try:
        with Path(path).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            if next(reader, None) != ["timestamp", "energy"]:
                raise ValueError("expected exact CSV header timestamp,energy")
            for i, row in enumerate(reader, 1):
                if i > MAX_ROWS:
                    raise ValueError(f"exceeds {MAX_ROWS} data rows")
                try:
                    if len(row) != 2:
                        raise ValueError("expected two fields")
                    t = minute(row[0])
                    q = quantity(row[1], unit)
                    if (t - start) % step:
                        raise ValueError("timestamp off the requested interval grid")
                except ValueError as e:
                    raise ValueError(f"CSV record {i + 1}: {e}") from e
                if not start <= t < end:
                    outside += 1
                    continue
                counts[t] += 1
                values.setdefault(t, q)
    except (ValueError, OSError, csv.Error) as e:
        raise ValueError(f"{path}: {e}") from e
    return values, counts, outside


def audit(path, unit, start, end, step, window):
    values, counts, outside = load(path, unit, start, end, step)
    bad = []
    valid = []
    for a in range(start, end, window):
        b = a + window
        missing, duplicates = [], []
        energy = Fraction(0)
        for t in range(a, b, step):
            if counts[t] == 0:
                missing.append(stamp(t))
            elif counts[t] > 1:
                duplicates.append({"timestamp": stamp(t), "records": counts[t]})
            else:
                energy += values[t]
        if missing or duplicates:
            bad.append({"start": stamp(a), "missing": missing, "duplicates": duplicates})
        else:
            valid.append((energy * 60 / window, a))
    peak = max((power for power, _ in valid), default=None)
    return {
        "complete": not bad,
        "valid_windows": len(valid),
        "outside_range_records": outside,
        "observed_peak_kw": str(peak) if peak is not None else None,
        "observed_peak_window_starts": [stamp(a) for power, a in valid if power == peak],
        "invalid_windows": bad,
    }, peak


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline")
    parser.add_argument("candidate")
    parser.add_argument("--baseline-unit", required=True, choices=("Wh", "kWh"))
    parser.add_argument("--candidate-unit", required=True, choices=("Wh", "kWh"))
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--interval-min", required=True, type=int)
    parser.add_argument("--window-min", required=True, type=int)
    parser.add_argument("--strict", action="store_true", help="exit 1 when windows are incomplete")
    args = parser.parse_args(argv)
    try:
        start, end = minute(args.start), minute(args.end)
        # Also confirm converted timestamps can be represented as UTC for output.
        stamp(start)
        stamp(end)
        step, window = args.interval_min, args.window_min
        if step <= 0 or window <= 0 or window % step:
            raise ValueError("window-min must be a positive multiple of positive interval-min")
        if end <= start or (end - start) % window:
            raise ValueError("range must contain a positive whole number of demand windows")
        if (end - start) // step > MAX_INTERVALS:
            raise ValueError(f"range exceeds {MAX_INTERVALS} expected intervals; split the audit")
        baseline, before = audit(args.baseline, args.baseline_unit, start, end, step, window)
        candidate, after = audit(args.candidate, args.candidate_unit, start, end, step, window)
        complete = baseline["complete"] and candidate["complete"]
        print(json.dumps({
            "start": stamp(start), "end": stamp(end),
            "interval_minutes": step, "window_minutes": window,
            "baseline": baseline, "candidate": candidate,
            "comparison_complete": complete,
            "peak_delta_kw": str(after - before) if complete else None,
        }, indent=2))
        return int(args.strict and not complete)
    except (ValueError, OverflowError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
