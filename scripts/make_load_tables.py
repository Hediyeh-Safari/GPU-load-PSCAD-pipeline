r"""
make_load_tables.py - build the PSCAD load table for every window automatically.

Reads  derived\timeline_minute.csv  (from build_timeline.py)
Writes derived\pscad_tables\<window>_<column>.csv   (time_s, load_pu) for each window
       derived\pscad_tables\all_tables.csv           everything in one file (for the report)

Usage (from N:\supercloud):
    python scripts\make_load_tables.py                     # 7 default windows, 5 real minutes each
    python scripts\make_load_tables.py --minutes 9         # longer windows (9 min -> 20 s run)
    python scripts\make_load_tables.py --column estimated_total_W

Mapping (same as we agreed):
    t = 0 s        load = 0.1 pu (start-up, like the original model)
    t = 2 s + 2k   minute k of the window (1 real minute = 2 s of PSCAD, 30x compression)
    last point     repeated 2 s later so the load holds at the end
    scale          the highest value of the chosen column over the whole 2-hour profile = 0.8 pu
"""
import argparse
import csv
import os
from datetime import datetime, timedelta

# window name -> start minute (UTC), from pick_windows.py --min-gap-min 10
DEFAULT_WINDOWS = {
    "critical1": "2021-03-18T21:37:00",
    "critical2": "2021-03-18T21:24:00",
    "critical3": "2021-03-18T21:08:00",
    "critical4": "2021-03-18T20:23:00",
    "critical5": "2021-03-18T20:57:00",
    "steady1": "2021-03-18T20:03:00",
    "steady2": "2021-03-18T20:34:00",
}


def parse_minute(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")[:19])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeline", default=os.path.join("derived", "timeline_minute.csv"))
    ap.add_argument("--out", default=os.path.join("derived", "pscad_tables"))
    ap.add_argument("--column", default="measured_W", help="measured_W or estimated_total_W")
    ap.add_argument("--minutes", type=int, default=5, help="real minutes per window")
    ap.add_argument("--peak-pu", type=float, default=0.8)
    ap.add_argument("--start-pu", type=float, default=0.1)
    ap.add_argument("--sec-per-min", type=float, default=2.0)
    ap.add_argument("--settle-s", type=float, default=2.0)
    args = ap.parse_args()

    with open(args.timeline, newline="") as f:
        rows = list(csv.DictReader(f))
    series = {parse_minute(r["minute_utc"]): float(r[args.column]) for r in rows}
    peak = max(series.values())
    scale = args.peak_pu / peak
    print(f"{args.column}: profile peak {peak:.1f} W -> {args.peak_pu} pu (1 pu = {peak/args.peak_pu:.1f} W)")

    os.makedirs(args.out, exist_ok=True)
    all_rows = []
    for name, start in DEFAULT_WINDOWS.items():
        t0 = parse_minute(start)
        pts = [(0.0, args.start_pu)]
        missing = 0
        for k in range(args.minutes):
            m = t0 + timedelta(minutes=k)
            if m not in series:
                missing += 1
                continue
            pts.append((args.settle_s + k * args.sec_per_min, round(series[m] * scale, 4)))
        if missing:
            print(f"  {name}: {missing} minute(s) missing in timeline, skipped them")
        pts.append((pts[-1][0] + args.sec_per_min, pts[-1][1]))  # hold last value
        duration = pts[-1][0]
        path = os.path.join(args.out, f"{name}_{args.column}.csv")
        with open(path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["time_s", "load_pu"])
            w.writerows(pts)
        vals = [p[1] for p in pts[1:]]
        print(f"  {name}: {len(pts)} points, run {duration:.0f} s, load {min(vals):.3f}-{max(vals):.3f} pu "
              f"(change {100*(max(vals)-min(vals))/min(vals):.1f}%)")
        for t, y in pts:
            all_rows.append([name, args.column, t, y])
    with open(os.path.join(args.out, "all_tables.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["window", "column", "time_s", "load_pu"])
        w.writerows(all_rows)
    print("wrote", args.out)


if __name__ == "__main__":
    main()
