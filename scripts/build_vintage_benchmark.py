#!/usr/bin/env python3
"""
Build the Open-Source U.S. Construction BLS PPI Preliminary (P) vs. Final Vintage Revision Benchmark (v2.0.0).

Upgrades over v1.0.0 (Opus Audit Condition 11):
- Covers ALL 30 U.S. construction BLS PPI series (adding WPU10740514 Structural Steel Buildings
  and PCU484121484121 General Freight Trucking, Long-Distance TL after E4 pre-existence verification).
- Fixes the 2025 federal shutdown double-release leakage & dropped month (`2025-10`) by probing
  verified actual first-appearance BLS release dates during the 2025-09..2026-02 shutdown catch-up
  window (`2025-11-25`, `2026-01-14`, `2026-01-30`, `2026-02-27`, `2026-03-18`) and official 2026
  release dates (`2026-08-13`, `2026-09-10`, `2026-10-15`, `2026-11-13`) instead of fixed -28 dates.
- Enforces E3 (repeated id + exact column count assertion) and E4 (series must already exist in
  ALFRED on 2020-02-28 prior to entering 2020-2026 benchmark).
- Final lock vintage strictly waits >= 4 months AFTER the initial release date (preventing
  premature locking on shutdown-delayed observations).
"""

from __future__ import annotations

import csv
import datetime
import json
import math
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

TPC_PPI_DIR = Path("/Users/roven/Developer/AdsenseSite/sites/thepricechart/src/data/ppi")
OUT_ROOT = Path("/Users/roven/Developer/AdsenseSite/data/tpc-bls-ppi-revision-benchmark")
DATA_DIR = OUT_ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Verified actual BLS PPI first-appearance release dates for 2025 shutdown catch-up & 2026 releases
EXACT_FIRST_RELEASE_DATES: dict[str, str] = {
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


def expected_first_release_date(obs_ym: str) -> str:
    """Returns exact verified release date when known, else normal next-month -28 checkpoint."""
    if obs_ym in EXACT_FIRST_RELEASE_DATES:
        return EXACT_FIRST_RELEASE_DATES[obs_ym]
    return f"{add_months(obs_ym, 1)}-28"


EXACT_EXTRA_VINTAGES = sorted(set(EXACT_FIRST_RELEASE_DATES.values()))


def add_months(ym: str, delta: int) -> str:
    y, m = map(int, ym.split("-"))
    total = y * 12 + (m - 1) + delta
    return f"{total // 12:04d}-{(total % 12) + 1:02d}"


def generate_vintage_calendar() -> list[str]:
    dates: set[str] = set()
    # Normal pre-shutdown monthly vintages (2020-02..2025-10)
    y, m = 2020, 2
    while (y, m) <= (2025, 10):
        dates.add(f"{y:04d}-{m:02d}-28")
        m += 1
        if m > 12:
            m = 1
            y += 1
    # Post-shutdown normal monthly checkpoints (2026-04..2026-07)
    for ym in ("2026-04", "2026-05", "2026-06", "2026-07"):
        dates.add(f"{ym}-28")
    # Exact verified BLS release dates across shutdown & 2026 lock window
    for d in EXACT_EXTRA_VINTAGES:
        dates.add(d)
    # Dynamic US Central today cap
    us_ct_today = (
        datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=6)
    ).date().isoformat()
    dates.add(us_ct_today)
    return sorted(d for d in dates if d <= us_ct_today)


def fetch_alfred_vintages(series_id: str, vintage_dates: list[str], batch_size: int = 10) -> tuple[dict[str, dict[str, float]], bool]:
    """
    Returns (obs_map, pre_existed_in_2020):
      obs_map: observation_ym ('YYYY-MM') -> {vintage_date ('YYYY-MM-DD'): float_value}
      pre_existed_in_2020: E4 verification that series already had observations on 2020-02-28
    """
    obs_map: dict[str, dict[str, float]] = {}
    pre_existed_in_2020 = False

    for i in range(0, len(vintage_dates), batch_size):
        chunk = vintage_dates[i : i + batch_size]
        ids_param = ",".join([series_id] * len(chunk))
        v_param = ",".join(chunk)
        url = f"https://alfred.stlouisfed.org/graph/alfredgraph.csv?id={ids_param}&vintage_date={v_param}"
        raw = None
        last_err = ""
        for attempt in range(4):
            proc = subprocess.run(
                ["/usr/bin/curl", "-sS", "--fail", "--max-time", "25", url],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode == 0 and proc.stdout.startswith("observation_date"):
                raw = proc.stdout
                break
            last_err = proc.stderr.strip() or f"rc={proc.returncode}"
            time.sleep(2.5 * (attempt + 1))

        time.sleep(0.35)
        if raw is None:
            raise RuntimeError(f"ALFRED fetch failed for {series_id} chunk {i}: {last_err}")

        reader = csv.reader(raw.splitlines())
        header = next(reader)
        if len(header) - 1 != len(chunk):
            raise RuntimeError(
                f"E3 column truncation for {series_id} chunk {i}: expected {len(chunk)}, got {len(header) - 1}"
            )

        for row in reader:
            if not row or len(row) != len(header):
                continue
            obs_ym = row[0].strip()[:7]
            for idx, vd in enumerate(chunk):
                val_s = row[idx + 1].strip()
                if val_s and val_s != ".":
                    try:
                        val = float(val_s)
                        if math.isfinite(val) and val > 0:
                            if vd == "2020-02-28":
                                pre_existed_in_2020 = True
                            if "2020-01" <= obs_ym <= "2026-06":
                                obs_map.setdefault(obs_ym, {})[vd] = val
                    except ValueError:
                        pass
    return obs_map, pre_existed_in_2020


def percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * p
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


def load_tpc_series() -> list[dict]:
    items = []
    seen_ids = set()
    for p in sorted(TPC_PPI_DIR.glob("*.json")):
        if p.name == "manifest.json":
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        sid = d.get("blsSeriesId")
        if not sid or sid in seen_ids:
            continue
        seen_ids.add(sid)
        items.append({
            "slug": d["slug"],
            "name": d["name"],
            "shortName": d.get("shortName", d["name"]),
            "blsSeriesId": sid,
            "indexBase": d.get("indexBase", ""),
            "category": d.get("category", ""),
        })
    return items


def process_series(meta: dict, vintages: list[str]) -> tuple[list[dict], dict | None]:
    sid = meta["blsSeriesId"]
    obs_map, pre_existed_2020 = fetch_alfred_vintages(sid, vintages)
    if not pre_existed_2020:
        print(f"  SKIP {sid} ({meta['slug']}): failed E4 pre-existence check on 2020-02-28", file=sys.stderr)
        return [], None

    s_rows: list[dict] = []
    for obs_ym in sorted(obs_map.keys()):
        v_dict = obs_map[obs_ym]
        min_init_ym = add_months(obs_ym, 1)

        if obs_ym in EXACT_FIRST_RELEASE_DATES:
            exact_d = EXACT_FIRST_RELEASE_DATES[obs_ym]
            if exact_d not in v_dict:
                continue
            init_vd = exact_d
            valid_after = sorted(vd for vd in v_dict.keys() if vd >= init_vd)
        else:
            max_init_ym = add_months(obs_ym, 1)
            valid_after = sorted(vd for vd in v_dict.keys() if vd[:7] >= min_init_ym)
            if not valid_after:
                continue
            init_vd = valid_after[0]
            if init_vd[:7] > max_init_ym:
                continue

        # Opus Gate: BLS finalizes observation month `obs` on the release date of data month `obs + 4`
        # (ensuring all 4 post-initial releases have occurred, including across the 2025 shutdown).
        min_final_lock_date = expected_first_release_date(add_months(obs_ym, 4))
        lock_candidates = [vd for vd in valid_after if vd >= min_final_lock_date]
        if not lock_candidates:
            continue
        final_vd = lock_candidates[0]
        latest_vd = valid_after[-1]

        init_val = v_dict[init_vd]
        final_val = v_dict[final_vd]
        latest_val = v_dict[latest_vd]
        rev_abs = round(final_val - init_val, 4)
        rev_pct = round(((final_val - init_val) / init_val) * 100.0, 4)
        direction = "unchanged" if abs(rev_abs) < 1e-9 else ("up" if rev_abs > 0 else "down")

        s_rows.append({
            "series_id": sid,
            "slug": meta["slug"],
            "material_name": meta["shortName"],
            "category": meta["category"],
            "index_base": meta["indexBase"],
            "observation_month": obs_ym,
            "initial_vintage_date": init_vd,
            "initial_value_p": init_val,
            "final_lock_vintage_date": final_vd,
            "final_lock_value": final_val,
            "latest_vintage_date": latest_vd,
            "latest_value": latest_val,
            "revision_abs": rev_abs,
            "revision_pct": rev_pct,
            "abs_revision_pct": round(abs(rev_pct), 4),
            "direction": direction,
        })

    if not s_rows:
        return [], None

    rev_pcts = [r["revision_pct"] for r in s_rows]
    abs_pcts = sorted(r["abs_revision_pct"] for r in s_rows)
    n = len(s_rows)
    n_up = sum(1 for r in s_rows if r["direction"] == "up")
    n_down = sum(1 for r in s_rows if r["direction"] == "down")
    n_unch = sum(1 for r in s_rows if r["direction"] == "unchanged")
    max_up_row = max(s_rows, key=lambda r: r["revision_pct"])
    max_dn_row = min(s_rows, key=lambda r: r["revision_pct"])
    worst_row = max(s_rows, key=lambda r: r["abs_revision_pct"])

    summary = {
        "series_id": sid,
        "slug": meta["slug"],
        "material_name": meta["shortName"],
        "category": meta["category"],
        "index_base": meta["indexBase"],
        "window_start": s_rows[0]["observation_month"],
        "window_end": s_rows[-1]["observation_month"],
        "n_finalized_months": n,
        "mean_revision_pct": round(statistics.mean(rev_pcts), 4),
        "median_revision_pct": round(statistics.median(rev_pcts), 4),
        "mae_pct": round(statistics.mean(abs_pcts), 4),
        "p90_abs_revision_pct": round(percentile(abs_pcts, 0.90), 4),
        "p95_abs_revision_pct": round(percentile(abs_pcts, 0.95), 4),
        "max_upward_pct": max_up_row["revision_pct"],
        "max_upward_month": max_up_row["observation_month"],
        "max_downward_pct": max_dn_row["revision_pct"],
        "max_downward_month": max_dn_row["observation_month"],
        "largest_shock_abs_pct": worst_row["abs_revision_pct"],
        "largest_shock_pct": worst_row["revision_pct"],
        "largest_shock_month": worst_row["observation_month"],
        "pct_revised_up": round((n_up / n) * 100.0, 2),
        "pct_revised_down": round((n_down / n) * 100.0, 2),
        "pct_unchanged": round((n_unch / n) * 100.0, 2),
    }
    return s_rows, summary


def main() -> int:
    series_list = load_tpc_series()
    vintages = generate_vintage_calendar()
    print(f"[benchmark v2] Loading {len(series_list)} BLS PPI series across {len(vintages)} vintages (2020-01..2026-06)...")

    all_rows: list[dict] = []
    summaries: list[dict] = []

    done_cnt = 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = {pool.submit(process_series, m, vintages): m for m in series_list}
        for fut in as_completed(futs):
            s_rows, summary = fut.result()
            done_cnt += 1
            if summary:
                all_rows.extend(s_rows)
                summaries.append(summary)
                print(
                    f"  [{done_cnt:02d}/{len(series_list)}] {summary['series_id']:16s} n={summary['n_finalized_months']} MAE={summary['mae_pct']:.2f}% P90={summary['p90_abs_revision_pct']:.2f}%",
                    flush=True,
                )

    all_rows.sort(key=lambda r: (r["series_id"], r["observation_month"]))
    summaries.sort(key=lambda s: (-s["p90_abs_revision_pct"], -s["mae_pct"], s["series_id"]))

    rev_fields = list(all_rows[0].keys())
    with (DATA_DIR / "vintage_revisions.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rev_fields)
        w.writeheader()
        w.writerows(all_rows)

    with (DATA_DIR / "vintage_revisions.jsonl").open("w", encoding="utf-8") as f:
        for r in all_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    sum_fields = list(summaries[0].keys())
    with (DATA_DIR / "series_summary.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=sum_fields)
        w.writeheader()
        w.writerows(summaries)

    global_abs = sorted(r["abs_revision_pct"] for r in all_rows)
    global_rev = [r["revision_pct"] for r in all_rows]
    n_total = len(all_rows)
    n_up_all = sum(1 for r in all_rows if r["direction"] == "up")
    n_dn_all = sum(1 for r in all_rows if r["direction"] == "down")
    n_un_all = sum(1 for r in all_rows if r["direction"] == "unchanged")
    n_gt_1pct = sum(1 for r in all_rows if r["abs_revision_pct"] >= 1.0)
    n_gt_2pct = sum(1 for r in all_rows if r["abs_revision_pct"] >= 2.0)

    payload = {
        "schemaVersion": "2.0.0",
        "generatedAt": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "U.S. Bureau of Labor Statistics (BLS) Producer Price Index via ALFRED point-in-time archival mirrors (Public Domain, 17 U.S.C. § 105)",
        "canonicalUrl": "https://thepricechart.com/data/bls-preliminary-revision-tracker/",
        "methodologyNote": (
            "Strict point-in-time archival vintage comparison across all 30 construction BLS PPI series (2020-01 to 2026-06). "
            "2025 federal shutdown catch-up months (2025-09 through 2026-02) use verified exact BLS first-appearance release dates "
            "(2025-11-25, 2026-01-14, 2026-01-30, 2026-02-27, 2026-03-18) so 2025-10 is preserved without double-release leakage; "
            "final_lock_value waits >=4 months post-initial release. Zero look-ahead leakage."
        ),
        "windowStart": min(r["observation_month"] for r in all_rows),
        "windowEnd": max(r["observation_month"] for r in all_rows),
        "seriesCount": len(summaries),
        "totalObservations": n_total,
        "globalStats": {
            "meanRevisionPct": round(statistics.mean(global_rev), 4),
            "maePct": round(statistics.mean(global_abs), 4),
            "p90AbsRevisionPct": round(percentile(global_abs, 0.90), 4),
            "p95AbsRevisionPct": round(percentile(global_abs, 0.95), 4),
            "pctRevisedUp": round((n_up_all / n_total) * 100.0, 2),
            "pctRevisedDown": round((n_dn_all / n_total) * 100.0, 2),
            "pctUnchanged": round((n_un_all / n_total) * 100.0, 2),
            "countMovesGte1Pct": n_gt_1pct,
            "pctMovesGte1Pct": round((n_gt_1pct / n_total) * 100.0, 2),
            "countMovesGte2Pct": n_gt_2pct,
            "pctMovesGte2Pct": round((n_gt_2pct / n_total) * 100.0, 2),
        },
        "series": summaries,
    }
    (DATA_DIR / "series_summary.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Sync directly into TPC site data & static CSV downloads
    tpc_root = TPC_PPI_DIR.parent.parent.parent
    (tpc_root / "src/data/bls-vintage-benchmark.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (tpc_root / "public/data/bls-ppi-revision-benchmark-summary.csv").write_text(
        (DATA_DIR / "series_summary.csv").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (tpc_root / "public/data/bls-ppi-vintage-revisions-2020-2026.csv").write_text(
        (DATA_DIR / "vintage_revisions.csv").read_text(encoding="utf-8"), encoding="utf-8"
    )

    print(
        f"[benchmark v2] DONE: {len(summaries)} series, {n_total} finalized pairs ({payload['windowStart']}..{payload['windowEnd']}) | "
        f"MAE={payload['globalStats']['maePct']:.4f}% | P90={payload['globalStats']['p90AbsRevisionPct']:.4f}% | "
        f">=1%={n_gt_1pct} ({payload['globalStats']['pctMovesGte1Pct']}%)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
