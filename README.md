---
license: cc0-1.0
pretty_name: U.S. Construction BLS PPI Preliminary (P) vs. Final Vintage Revision Benchmark (2020-2026)
task_categories:
  - tabular-regression
  - time-series-forecasting
tags:
  - construction
  - economics
  - bls-ppi
  - inflation
  - price-escalation
  - point-in-time
  - vintage-revisions
size_categories:
  - 1K<n<10K
---

# U.S. Construction BLS PPI Preliminary (P) vs. Final Vintage Revision Benchmark (2020–2026)

Point-in-time archival benchmark measuring exact 4-month **Preliminary `(P)` → Final** Producer Price Index (PPI) revision drift across **28 official U.S. construction & MEP material BLS PPI series** (`2,156` finalized monthly pairs, continuous `2020-01` through `2026-06`).

- **Canonical Methodology & Live 2026 Tracker**: [https://thepricechart.com/data/bls-preliminary-revision-tracker/](https://thepricechart.com/data/bls-preliminary-revision-tracker/)
- **Interactive Material Escalation Calculators**: [https://thepricechart.com/calculators/construction-material-escalation/](https://thepricechart.com/calculators/construction-material-escalation/)
- **License**: `CC0-1.0` (Underlying observations are U.S. Federal Government Public Domain BLS PPI data, `17 U.S.C. § 105`, retrieved via ALFRED point-in-time archival mirrors; zero proprietary third-party series).

## Headline Empirical Findings (`2020-01–2026-06`, `n = 2,156` Continuous Finalized Pairs)

- **Global Mean Absolute Revision (MAE)**: `0.66%`
- **Global P90 Absolute Revision Risk**: `1.55%` (P95 tail: `2.69%`)
- **Material Swings ≥ 1.0%**: `391 / 2,156` finalized months (`18.14%`)
- **Material Swings ≥ 2.0%**: `153 / 2,156` finalized months (`7.1%`)
- **Directional Symmetry**: `46.06%` revised **upward** vs. `45.55%` revised **downward** (`8.4%` unchanged).

### Top 10 Highest Revision-Risk Construction Series (Ranked by P90 Absolute Revision %)

| BLS Series | Material | Finalized Months | MAE % | P90 Risk % | Max Revision Shock | Shock Month |
|---|---|---:|---:|---:|---:|---|
| `WPU083` | Plywood & OSB | 77 | 2.16% | **5.66%** | `-20.18%` | `2021-08` |
| `WPU101704` | Steel Rebar | 77 | 1.19% | **3.87%** | `-12.12%` | `2025-01` |
| `WPU058102` | Asphalt Paving | 77 | 1.51% | **3.53%** | `+12.62%` | `2022-10` |
| `PCU332312332312` | Structural Steel | 77 | 1.25% | **3.24%** | `-5.78%` | `2026-05` |
| `WPU101706` | Steel Pipe & Tube | 77 | 0.89% | **3.02%** | `+5.69%` | `2021-07` |
| `WPU107405` | Fabricated Structural Metal | 77 | 1.45% | **2.79%** | `-9.45%` | `2024-04` |
| `WPU102502` | Copper Wire & Pipe | 77 | 0.82% | **2.10%** | `+3.68%` | `2025-08` |
| `WPU1026` | Electrical Wire & Cable | 77 | 0.93% | **1.94%** | `-4.95%` | `2023-02` |
| `WPU102501` | Aluminum Mill Shapes | 77 | 0.65% | **1.61%** | `-5.88%` | `2022-04` |
| `WPU1174` | Power Transformers | 77 | 0.56% | **1.59%** | `-3.00%` | `2022-12` |

## Files

- `data/vintage_revisions.csv` & `data/vintage_revisions.jsonl`: Complete `2,156`-row point-in-time dataset (`series_id`, `observation_month`, `initial_vintage_date`, `initial_value_p`, `final_lock_vintage_date`, `final_lock_value`, `revision_abs`, `revision_pct`, `direction`).
- `data/series_summary.csv` & `data/series_summary.json`: Per-series MAE, P90/P95 tail revision risk, directional split, and largest shock month.
- `scripts/build_vintage_benchmark.py`: 100% reproducible, zero-API-key builder (`batch_size=10`, strict column-truncation & lag guards).
- `tests/test_benchmark.py`: Deterministic integrity, continuity & anti-leakage verification suite (`python3 -m unittest tests/test_benchmark.py`).

## Anti-Leakage Point-in-Time Protocol

For every observation month `T` in `2020-01..2026-06` (77 finalized months × 28 series = 2,156 pairs; `2025-10` is transparently excluded because delayed federal release pushed initial publication past `T+2m`):
1. `initial_value_p` is captured strictly at the first end-of-month vintage in `[T+1m, T+2m]`.
2. `final_lock_value` is captured strictly at `[T+5m, T+6m]` (immediately after BLS's 4-month preliminary revision window locks Final), preventing both look-ahead leakage and multi-year re-benchmark contamination.
3. Zero synthetic or interpolated values.

## Citation (BibTeX)

```bibtex
@dataset{thepricechart_bls_ppi_revision_2026,
  title     = {U.S. Construction BLS PPI Preliminary (P) vs. Final Vintage Revision Benchmark (2020--2026)},
  author    = {{ThePriceChart Cost Engineering Desk}},
  year      = {2026},
  url       = {https://thepricechart.com/data/bls-preliminary-revision-tracker/},
  license   = {CC0-1.0}
}
```
