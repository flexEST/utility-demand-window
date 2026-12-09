# Utility Demand Window

Before comparing electrical demand across two exports, check that both cover the same blocks. A missing quarter-hour should not make a shift look like it reduced the peak. This offline Python CLI compares energy logs over the same explicitly selected period and shows the exact timestamps needing correction.

## Run the demo

Python 3.9+, standard library only. Run from this repo:

```sh
python3 demand_window.py examples/baseline.csv examples/candidate.csv \
  --baseline-unit Wh --candidate-unit kWh \
  --start 2026-01-12T08:00Z --end 2026-01-12T09:30Z \
  --interval-min 15 --window-min 30 --strict
```

The synthetic baseline peaks at **5 kW**, the candidate at **18/5 kW (3.6 kW)**, and candidate minus baseline is **-7/5 kW (-1.4 kW)**. Swap in `examples/candidate-incomplete.csv` and the report pinpoints a missing 08:45 interval and a duplicate 09:00 interval. It reports the candidate's best **observed complete window** but withholds the overall comparison.

## Input and output

- Provide CSV header `timestamp,energy`. Each row describes energy used from its timestamp (inclusive) until one interval later. Energy is an ordinary nonnegative decimal in the unit set for that file, **not** instantaneous kW or a cumulative register. Rows can be unsorted.
- Use ISO timestamps on whole minutes with `Z` or an explicit UTC offset. Specify an exclusive end. Non-overlapping demand windows are anchored to the supplied start; both files must use the declared interval grid, and the range must fit a whole number of windows. For 15-minute intervals and 30-minute windows, each complete window consists of two rows.
- Average kW = total kWh in a window × 60 ÷ its duration in minutes. JSON encodes exact values as integer or fraction strings, never rounded floats. The report includes every tied peak window start, in UTC. Aligned rows outside the range are counted and excluded.
- A missing reading or duplicate timestamp invalidates its window, even if duplicate quantities match. Missing data never becomes zero. Other malformed input (including an off-grid timestamp) fails with a diagnostic.
- Exit `0`: valid report, unless strict coverage fails. Exit `1`: incomplete coverage with `--strict`. Exit `2`: invalid input or arguments. A partial report never supplies a peak delta. Limits: 60,000 expected intervals and 240,000 CSV data rows per file; split larger audits into documented periods.
- This is a fixed-block comparison for QA, not a utility bill calculator, sliding-window demand estimator, or equipment-control tool. Check the source meter's interval-start convention and the provider's block alignment separately.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

MIT-licensed; included data is synthetic.
