"""Plot the per-minute cluster timeline as an SVG (no extra packages needed).

Run from N:\\supercloud:

    python scripts\\plot_timeline.py

Reads  derived\\timeline_minute.csv
Writes derived\\timeline_minute.svg  (open it in Edge or Chrome)

Top panel: measured GPU power (solid) and estimated total with the assumed
40 W for unallocated GPUs (dashed). Bottom panel: GPUs allocated.
Local output only (dataset license CC BY-NC-ND 4.0).
"""

import csv
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
W, H = 960, 520
LEFT, RIGHT, TOP = 80, 30, 40
PANEL1_H, PANEL2_H, GAP = 260, 120, 60


def scale(v, lo, hi, a, b):
    if hi == lo:
        return (a + b) / 2
    return a + (v - lo) / (hi - lo) * (b - a)


def polyline(xs, ys, color, dash=None):
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2"{d}/>'


def axis_labels(lo, hi, x0, x1, y0, y1, fmt, ticks=5):
    out = []
    for i in range(ticks + 1):
        v = lo + (hi - lo) * i / ticks
        y = scale(v, lo, hi, y1, y0)
        out.append(f'<line x1="{LEFT}" y1="{y:.1f}" x2="{W - RIGHT}" y2="{y:.1f}" stroke="#eee"/>')
        out.append(f'<text x="{LEFT - 8}" y="{y + 4:.1f}" font-size="11" text-anchor="end">{fmt(v)}</text>')
    return out


def main() -> int:
    src = ROOT / "derived" / "timeline_minute.csv"
    if not src.exists():
        print("Missing", src)
        return 1

    times, measured, est, gpus = [], [], [], []
    with open(src, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            times.append(datetime.fromisoformat(r["minute_utc"]))
            measured.append(float(r["measured_W"]) / 1000.0)
            est.append(float(r["estimated_total_W"]) / 1000.0)
            gpus.append(int(r["gpus_allocated"]))
    if not times:
        print("No rows in", src)
        return 2

    n = len(times)
    x_of = lambda i: scale(i, 0, max(n - 1, 1), LEFT, W - RIGHT)
    xs = [x_of(i) for i in range(n)]

    p1_top, p1_bot = TOP, TOP + PANEL1_H
    p2_top, p2_bot = p1_bot + GAP, p1_bot + GAP + PANEL2_H

    ymax1 = max(est) * 1.05
    ys_meas = [scale(v, 0, ymax1, p1_bot, p1_top) for v in measured]
    ys_est = [scale(v, 0, ymax1, p1_bot, p1_top) for v in est]
    ymax2 = max(gpus) * 1.1 or 1
    ys_gpu = [scale(v, 0, ymax2, p2_bot, p2_top) for v in gpus]

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{p2_bot + 60}" '
        'font-family="Segoe UI, Arial, sans-serif" fill="#222">',
        f'<text x="{LEFT}" y="22" font-size="16" font-weight="600">'
        f'Cluster GPU power, {times[0].strftime("%Y-%m-%d %H:%M")} to {times[-1].strftime("%H:%M")} UTC</text>',
    ]
    svg += axis_labels(0, ymax1, LEFT, W - RIGHT, p1_top, p1_bot, lambda v: f"{v:.0f} kW")
    svg.append(polyline(xs, ys_est, "#999", dash="6,4"))
    svg.append(polyline(xs, ys_meas, "#1f6feb"))
    svg.append(f'<text x="{W - RIGHT}" y="{p1_top + 12}" font-size="12" text-anchor="end" fill="#999">'
               "dashed: estimated total (40 W per unallocated GPU)</text>")
    svg.append(f'<text x="{W - RIGHT}" y="{p1_top + 28}" font-size="12" text-anchor="end" fill="#1f6feb">'
               "solid: measured from jobs</text>")

    svg += axis_labels(0, ymax2, LEFT, W - RIGHT, p2_top, p2_bot, lambda v: f"{v:.0f}")
    svg.append(polyline(xs, ys_gpu, "#2da44e"))
    svg.append(f'<text x="{LEFT}" y="{p2_top - 8}" font-size="12" fill="#2da44e">GPUs allocated</text>')

    for i in range(0, n, max(n // 6, 1)):
        label = times[i].strftime("%H:%M")
        svg.append(f'<text x="{xs[i]:.1f}" y="{p2_bot + 18}" font-size="11" text-anchor="middle">{label}</text>')
    svg.append(f'<text x="{(LEFT + W - RIGHT) / 2:.0f}" y="{p2_bot + 40}" font-size="11" '
               'text-anchor="middle" fill="#666">time, UTC (minute resolution)</text>')
    svg.append("</svg>")

    out = ROOT / "derived" / "timeline_minute.svg"
    out.write_text("\n".join(svg), encoding="utf-8")
    print("wrote", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
