r"""
compare_runs.py - put all PSCAD runs side by side (table + plot).

Usage (from N:\supercloud, after run_pipeline.py):
    python scripts\compare_runs.py
Reads   pscad_runs\<run>\run_data.csv and run_summary.csv for every run folder
Writes  pscad_runs\comparison.csv   one row per run: load range, UPS/PCC min-max-final, fastest change
        pscad_runs\comparison.svg   mP_ups and mP_pcc of all runs on the same axes
"""
import csv
import glob
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "pscad_runs"
SIGNALS = ["mP_ups", "mP_pcc"]
COLORS = ["#1f6fd1", "#d1471f", "#2a9d4b", "#8e44ad", "#e69f00", "#17becf", "#7f7f7f", "#bcbd22", "#000000"]


def read_summary(path):
    with open(path, newline="") as f:
        return {r["channel"]: r for r in csv.DictReader(f)}


def read_series(path, names, step=20):
    t, out = [], {n: [] for n in names}
    with open(path, newline="") as f:
        r = csv.DictReader(f)
        for i, row in enumerate(r):
            if i % step:
                continue
            t.append(float(row["time_s"]))
            for n in names:
                out[n].append(float(row[n]) if n in row and row[n] != "" else float("nan"))
    return t, out


def max_rate(t, v, t0, t1, window_s=0.01):
    """Largest |change| per second between t0 and t1 (values window_s apart, filters ripple)."""
    best, j = 0.0, 0
    for i in range(len(t)):
        if t[i] < t0 or t[i] > t1:
            continue
        j = max(j, i)
        while j < len(t) and t[j] - t[i] < window_s:
            j += 1
        if j >= len(t) or t[j] >= t1:
            break
        best = max(best, abs(v[j] - v[i]) / (t[j] - t[i]))
    return best


def phase_metrics(path):
    """Split the run into phases so start-up and the voltage dip do not hide the load effect."""
    t, o = read_series(path, SIGNALS + ["UPS_mode"], step=1)
    mode = o["UPS_mode"]
    on_batt = [a for a, m in zip(t, mode) if m == m and m > 0.5]
    b0, b1 = (min(on_batt), max(on_batt)) if on_batt else (float("nan"), float("nan"))
    after = max(10.0, (b1 if b1 == b1 else 0) + 1.0)
    end = t[-1]
    m = {"battery_from_s": f"{b0:.2f}", "battery_to_s": f"{b1:.2f}", "post_dip_from_s": f"{after:.2f}"}
    for sig in SIGNALS:
        v = o[sig]
        pre = [b for a, b in zip(t, v) if 2.0 <= a < (b0 if b0 == b0 else 5.0)]
        rec = [b for a, b in zip(t, v) if (b1 if b1 == b1 else 5.0) <= a < after]
        post = [b for a, b in zip(t, v) if a >= after]
        m[f"{sig}_rate_pre_dip"] = f"{max_rate(t, v, 2.0, b0 if b0 == b0 else 5.0):.1f}"
        m[f"{sig}_rate_post_dip"] = f"{max_rate(t, v, after, end):.1f}"
        m[f"{sig}_peak_recovery"] = f"{max(rec):.2f}" if rec else ""
        m[f"{sig}_pre_dip_mean"] = f"{sum(pre)/len(pre):.2f}" if pre else ""
        m[f"{sig}_post_dip_min"] = f"{min(post):.2f}" if post else ""
        m[f"{sig}_post_dip_max"] = f"{max(post):.2f}" if post else ""
    return m


def load_table_range(run_dir):
    p = os.path.join(run_dir, "load_table.txt")
    if not os.path.exists(p):
        return "", ""
    ys = [float(l.split()[1]) for l in open(p) if l.strip()][1:]  # skip the start-up point
    return f"{min(ys):.3f}", f"{max(ys):.3f}"


def main():
    runs = sorted(d for d in glob.glob(os.path.join(ROOT, "*")) if os.path.exists(os.path.join(d, "run_summary.csv")))
    if not runs:
        raise SystemExit(f"no runs with run_summary.csv under {ROOT}")
    rows, series = [], {}
    for d in runs:
        name = os.path.basename(d)
        s = read_summary(os.path.join(d, "run_summary.csv"))
        lo, hi = load_table_range(d)
        row = {"run": name, "load_pu_min": lo, "load_pu_max": hi}
        for sig in SIGNALS:
            if sig in s:
                for k in ("min", "max", "final", "max_rate_per_s"):
                    row[f"{sig}_{k}"] = s[sig][k]
        row.update(phase_metrics(os.path.join(d, "run_data.csv")))
        rows.append(row)
        series[name] = read_series(os.path.join(d, "run_data.csv"), SIGNALS)
        print(f"  {name}: battery {row['battery_from_s']}-{row['battery_to_s']} s | " + ", ".join(
            f"{sig} final {row.get(sig + '_final', '?')}, fastest after dip {row[sig + '_rate_post_dip']}/s, "
            f"recovery peak {row[sig + '_peak_recovery']}" for sig in SIGNALS))

    keys = list(rows[0].keys())
    for r in rows[1:]:
        keys += [k for k in r if k not in keys]
    out_csv = os.path.join(ROOT, "comparison.csv")
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    print("wrote", out_csv)

    # plot
    W, H, L, R, TOP = 960, 260, 70, 220, 40
    total = TOP + H * len(SIGNALS) + 40
    tmax = max(max(t) for t, _ in series.values())
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{total}" font-family="Segoe UI, Arial" font-size="12">',
           '<rect width="100%" height="100%" fill="white"/>',
           f'<text x="{L}" y="24" font-size="16" font-weight="bold">PSCAD runs compared</text>']
    for k, sig in enumerate(SIGNALS):
        vals = [v for _, o in series.values() for v in o[sig] if v == v]
        lo, hi = min(vals), max(vals)
        pad = 0.05 * (hi - lo or 1)
        lo, hi = lo - pad, hi + pad
        y0 = TOP + k * H

        def X(t):
            return L + t / tmax * (W - L - R)

        def Y(v):
            return y0 + 10 + (hi - v) / (hi - lo) * (H - 40)

        svg.append(f'<rect x="{L}" y="{y0+10}" width="{W-L-R}" height="{H-40}" fill="none" stroke="#ccc"/>')
        svg.append(f'<text x="{L+6}" y="{y0+24}" font-weight="bold">{sig}</text>')
        for frac in (0, 0.5, 1):
            v = lo + frac * (hi - lo)
            svg.append(f'<text x="{L-6}" y="{Y(v)+4:.1f}" text-anchor="end" fill="#555">{v:.3g}</text>')
        for i, (name, (t, o)) in enumerate(series.items()):
            pts = " ".join(f"{X(a):.1f},{Y(b):.1f}" for a, b in zip(t, o[sig]) if b == b)
            svg.append(f'<polyline points="{pts}" fill="none" stroke="{COLORS[i % len(COLORS)]}" stroke-width="1.2"/>')
    for i, name in enumerate(series):
        y = TOP + 20 + i * 18
        svg.append(f'<rect x="{W-R+15}" y="{y-9}" width="12" height="3" fill="{COLORS[i % len(COLORS)]}"/>')
        svg.append(f'<text x="{W-R+32}" y="{y-4}">{name}</text>')
    yb = TOP + H * len(SIGNALS)
    for i in range(6):
        t = i * tmax / 5
        svg.append(f'<text x="{L + i*(W-L-R)/5:.1f}" y="{yb}" text-anchor="middle" fill="#555">{t:.0f} s</text>')
    svg.append("</svg>")
    out_svg = os.path.join(ROOT, "comparison.svg")
    with open(out_svg, "w") as f:
        f.write("\n".join(svg))
    print("wrote", out_svg)


if __name__ == "__main__":
    main()
