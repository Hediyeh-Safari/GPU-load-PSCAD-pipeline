"""Pick critical and steady windows from the 2-hour cluster timeline for PSCAD runs.

Run from N:\\supercloud:

    python scripts\\pick_windows.py
    python scripts\\pick_windows.py --window-min 5 --sim-sec 10 --critical 5 --steady 2 --min-gap-min 10

Reads  derived\\timeline_minute.csv
Writes derived\\pscad_windows.csv        one row per chosen window
       derived\\pscad_<name>.csv         per-profile table: sim time, measured kW, estimated kW

Each window is window-min real minutes compressed into sim-sec seconds of
PSCAD time. The compression factor is written in every output row so it is
never lost in the report. Local output only (dataset license CC BY-NC-ND 4.0).
"""

import argparse
import csv
import statistics
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(path):
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append({
                "t": datetime.fromisoformat(r["minute_utc"]),
                "gpus": int(r["gpus_allocated"]),
                "meas_kW": float(r["measured_W"]) / 1000.0,
                "est_kW": float(r["estimated_total_W"]) / 1000.0,
                "unalloc": int(r["unallocated_gpus"]),
            })
    return rows


def overlaps(a, b):
    return not (a[1] < b[0] or b[1] < a[0])


def pick_critical(rows, half, count, min_gap):
    deltas = []
    for i in range(1, len(rows)):
        dg = abs(rows[i]["gpus"] - rows[i - 1]["gpus"])
        dm = abs(rows[i]["meas_kW"] - rows[i - 1]["meas_kW"])
        deltas.append((i, dg, dm))
    max_g = max((d[1] for d in deltas), default=1) or 1
    max_m = max((d[2] for d in deltas), default=1) or 1
    scored = sorted(deltas, key=lambda d: d[1] / max_g + d[2] / max_m, reverse=True)

    chosen = []
    for i, _, _ in scored:
        lo, hi = max(i - half, 0), min(i + half, len(rows) - 1)
        span = (lo, hi)
        if any(overlaps(span, (c[0], c[1])) for c in chosen):
            continue
        if any(abs(i - c[2]) < min_gap for c in chosen):
            continue
        chosen.append((lo, hi, i))
        if len(chosen) >= count:
            break
    return chosen


def pick_steady(rows, length, count, taken):
    scored = []
    for lo in range(0, len(rows) - length + 1):
        hi = lo + length - 1
        seg = [r["meas_kW"] for r in rows[lo:hi + 1]]
        if len(set(r["gpus"] for r in rows[lo:hi + 1])) > 1:
            continue
        scored.append((statistics.pstdev(seg), lo, hi))
    scored.sort()
    chosen = []
    for _, lo, hi in scored:
        if any(overlaps((lo, hi), (t[0], t[1])) for t in taken + chosen):
            continue
        chosen.append((lo, hi, None))
        if len(chosen) >= count:
            break
    return chosen


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window-min", type=int, default=5, help="real minutes per window")
    ap.add_argument("--sim-sec", type=float, default=10.0, help="PSCAD seconds per window")
    ap.add_argument("--critical", type=int, default=5)
    ap.add_argument("--steady", type=int, default=2)
    ap.add_argument("--min-gap-min", type=int, default=10, help="minimum minutes between critical triggers")
    ap.add_argument("--derived", type=Path, default=ROOT / "derived")
    args = ap.parse_args()

    rows = load(args.derived / "timeline_minute.csv")
    if len(rows) < args.window_min + 2:
        print("Timeline too short")
        return 1

    half = args.window_min // 2
    crit = pick_critical(rows, half, args.critical, args.min_gap_min)
    steady = pick_steady(rows, args.window_min, args.steady, [(c[0], c[1]) for c in crit])
    compression = args.window_min * 60.0 / args.sim_sec
    sec_per_min = args.sim_sec / args.window_min

    windows = [("critical", i + 1, c) for i, c in enumerate(crit)] + \
              [("steady", i + 1, s) for i, s in enumerate(steady)]

    with open(args.derived / "pscad_windows.csv", "w", newline="", encoding="utf-8") as wf:
        w = csv.writer(wf)
        w.writerow(["name", "type", "start_utc", "end_utc", "real_minutes", "sim_seconds",
                    "compression", "trigger_minute_utc", "max_gpu_step", "max_measured_step_kW"])
        for kind, idx, (lo, hi, trig) in windows:
            name = f"{kind}{idx}"
            seg = rows[lo:hi + 1]
            gsteps = [abs(seg[i]["gpus"] - seg[i - 1]["gpus"]) for i in range(1, len(seg))] or [0]
            msteps = [abs(seg[i]["meas_kW"] - seg[i - 1]["meas_kW"]) for i in range(1, len(seg))] or [0.0]
            w.writerow([name, kind, seg[0]["t"].isoformat(), seg[-1]["t"].isoformat(),
                        len(seg), args.sim_sec, round(compression, 1),
                        rows[trig]["t"].isoformat() if trig is not None else "",
                        max(gsteps), round(max(msteps), 3)])

            with open(args.derived / f"pscad_{name}.csv", "w", newline="", encoding="utf-8") as pf:
                p = csv.writer(pf)
                p.writerow(["t_sim_s", "minute_utc", "gpus_allocated", "measured_kW", "estimated_kW", "unallocated_gpus"])
                for i, r in enumerate(seg):
                    p.writerow([round(i * sec_per_min, 3), r["t"].isoformat(), r["gpus"],
                                round(r["meas_kW"], 3), round(r["est_kW"], 3), r["unalloc"]])

    print(f"windows: {len(crit)} critical, {len(steady)} steady, compression {compression:.0f}x")
    for kind, idx, (lo, hi, trig) in windows:
        print(f"  {kind}{idx}: {rows[lo]['t'].isoformat()} to {rows[hi]['t'].isoformat()}")
    print("wrote", args.derived / "pscad_windows.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
