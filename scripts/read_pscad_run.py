r"""
read_pscad_run.py - read a PSCAD "Legacy (*.out)" run and make a CSV, summary and plot.

Usage (from N:\supercloud):
    python scripts\read_pscad_run.py pscad_runs\run01_critical1_20s

The folder must contain the .inf file and all .out files of ONE run.
Outputs (written into the same folder):
    run_data.csv      all channels, one column each (time in seconds)
    run_summary.csv   min / max / mean / final value and fastest change per channel
    run_plot.svg      stacked plot of the main channels (open in Edge/Chrome)

Only the Python standard library is used.
"""
import csv
import glob
import math
import os
import re
import sys

MAIN_CHANNELS = ["mP_pcc", "mP_ups", "mP_vfd", "mP_static", "Vrms", "UPS_mode"]


def parse_inf(path):
    """Return list of (index, name, units) from a PSCAD legacy .inf file."""
    chans = []
    pat = re.compile(r'PGB\((\d+)\).*?Desc="([^"]*)"(?:.*?Units="([^"]*)")?', re.I)
    with open(path, errors="replace") as f:
        for line in f:
            m = pat.search(line)
            if m:
                chans.append((int(m.group(1)), m.group(2).strip(), (m.group(3) or "").strip()))
    chans.sort()
    return chans


def read_out(path):
    """Return list of rows (floats). Skips header / non-numeric lines."""
    rows = []
    with open(path, errors="replace") as f:
        for line in f:
            parts = line.split()
            if not parts:
                continue
            try:
                rows.append([float(p) for p in parts])
            except ValueError:
                continue
    return rows


def out_files_in_order(folder, inf_path):
    base = os.path.splitext(os.path.basename(inf_path))[0]
    files = glob.glob(os.path.join(folder, base + "_*.out"))
    if not files:
        files = glob.glob(os.path.join(folder, base + ".out"))
    if not files:
        files = glob.glob(os.path.join(folder, "*.out"))

    def num(p):
        m = re.search(r"_(\d+)\.out$", p)
        return int(m.group(1)) if m else 0

    return sorted(files, key=num)


def load_run(folder):
    infs = glob.glob(os.path.join(folder, "*.inf"))
    if not infs:
        sys.exit(f"no .inf file in {folder}")
    if len(infs) > 1:
        print("warning: several .inf files, using", infs[0])
    chans = parse_inf(infs[0])
    if not chans:
        sys.exit("could not read channel names from the .inf file")
    files = out_files_in_order(folder, infs[0])
    if not files:
        sys.exit(f"no .out files in {folder}")
    print(f"channels in .inf: {len(chans)}, .out files: {len(files)}")

    blocks = [read_out(p) for p in files]
    n = min(len(b) for b in blocks)
    time = [blocks[0][i][0] for i in range(n)]
    data = {}
    # PSCAD legacy: 10 channels per file, column 0 is time
    for idx, name, units in chans:
        fi, col = (idx - 1) // 10, (idx - 1) % 10 + 1
        if fi >= len(blocks):
            print(f"warning: channel {name} (#{idx}) has no .out file, skipped")
            continue
        key = name
        k = 2
        while key in data:
            key = f"{name}_{k}"
            k += 1
        data[key] = [blocks[fi][i][col] if col < len(blocks[fi][i]) else float("nan") for i in range(n)]
    return time, data, {name: u for _, name, u in chans}


def max_rate(time, vals, window_s=0.01):
    """Largest |change| per second, using values window_s apart (filters switching ripple)."""
    best, j = 0.0, 0
    for i in range(len(time)):
        while j < len(time) and time[j] - time[i] < window_s:
            j += 1
        if j >= len(time):
            break
        r = abs(vals[j] - vals[i]) / (time[j] - time[i])
        best = max(best, r)
    return best


def write_csv(folder, time, data):
    path = os.path.join(folder, "run_data.csv")
    names = list(data)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time_s"] + names)
        for i, t in enumerate(time):
            w.writerow([f"{t:.6g}"] + [f"{data[n][i]:.6g}" for n in names])
    return path


def write_summary(folder, time, data, units):
    path = os.path.join(folder, "run_summary.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["channel", "units", "min", "max", "mean", "final", "max_rate_per_s"])
        for n, v in data.items():
            good = [x for x in v if not math.isnan(x)]
            if not good:
                continue
            w.writerow([n, units.get(n, ""), f"{min(good):.4g}", f"{max(good):.4g}",
                        f"{sum(good)/len(good):.4g}", f"{good[-1]:.4g}",
                        f"{max_rate(time, v):.4g}"])
    return path


def write_svg(folder, time, data, title):
    names = [n for n in MAIN_CHANNELS if n in data] or list(data)[:6]
    W, H, pad_l, pad_r, top = 900, 150, 70, 20, 40
    total_h = top + H * len(names) + 40
    t0, t1 = time[0], time[-1]
    step = max(1, len(time) // 2000)  # thin points for the drawing only
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{total_h}" '
           f'font-family="Segoe UI, Arial" font-size="12">',
           f'<rect width="100%" height="100%" fill="white"/>',
           f'<text x="{pad_l}" y="24" font-size="16" font-weight="bold">{title}</text>']
    for k, n in enumerate(names):
        v = data[n]
        y0 = top + k * H
        lo, hi = min(v), max(v)
        if hi - lo < 1e-9:
            hi, lo = hi + 1, lo - 1
        span = hi - lo
        lo, hi = lo - 0.05 * span, hi + 0.05 * span

        def X(t):
            return pad_l + (t - t0) / (t1 - t0) * (W - pad_l - pad_r)

        def Y(x):
            return y0 + 10 + (hi - x) / (hi - lo) * (H - 30)

        out.append(f'<rect x="{pad_l}" y="{y0+10}" width="{W-pad_l-pad_r}" height="{H-30}" '
                   f'fill="none" stroke="#ccc"/>')
        for frac in (0, 0.5, 1):
            val = lo + frac * (hi - lo)
            out.append(f'<text x="{pad_l-6}" y="{Y(val)+4:.1f}" text-anchor="end" fill="#555">{val:.3g}</text>')
        pts = " ".join(f"{X(time[i]):.1f},{Y(v[i]):.1f}" for i in range(0, len(time), step))
        out.append(f'<polyline points="{pts}" fill="none" stroke="#1f6fd1" stroke-width="1.2"/>')
        out.append(f'<text x="{pad_l+6}" y="{y0+24}" font-weight="bold">{n}</text>')
    yb = top + H * len(names)
    for i in range(6):
        t = t0 + i * (t1 - t0) / 5
        x = pad_l + i * (W - pad_l - pad_r) / 5
        out.append(f'<text x="{x:.1f}" y="{yb}" text-anchor="middle" fill="#555">{t:.1f} s</text>')
    out.append("</svg>")
    path = os.path.join(folder, "run_plot.svg")
    with open(path, "w") as f:
        f.write("\n".join(out))
    return path


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    folder = sys.argv[1]
    time, data, units = load_run(folder)
    print(f"time: {time[0]:.4g} to {time[-1]:.4g} s, {len(time)} points")
    print("channels:", ", ".join(data))
    print("wrote", write_csv(folder, time, data))
    print("wrote", write_summary(folder, time, data, units))
    print("wrote", write_svg(folder, time, data, os.path.basename(os.path.normpath(folder))))


if __name__ == "__main__":
    main()
