"""Build a cluster-level GPU power timeline for one short window (default 2 hours).

Run from N:\\supercloud:

    python scripts\\build_timeline.py --dry-run
    python scripts\\build_timeline.py --start 1616083200 --end 1616090400 --max-gb 2

Steps:
  1. Find every GPU job whose Slurm run overlaps the window.
  2. --dry-run: print how many jobs and how many MB, then stop.
  3. Otherwise download the job's GPU file if it is not already in raw\\gpu.
  4. Convert GPU timestamps (Toronto wall clock) and keep only rows in the window.
  5. Per minute: sum the measured power of all GPUs of each job, then sum all jobs.
  6. Add an assumed 40 W for each GPU that no job used (the paper's idle assumption).

Outputs (local only, dataset license CC BY-NC-ND 4.0):
  derived\\timeline_jobs.csv       list of jobs in the window and their files
  derived\\timeline_minute.csv     per-minute cluster totals
"""

import argparse
import csv
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BUCKET = "s3://mit-supercloud-dataset/"
PREFIX = "datacenter-challenge/202201/"
TORONTO = ZoneInfo("America/Toronto")
STATE_COMPLETED = "3"
CLUSTER_GPUS = 448          # 224 nodes x 2 V100 (from the dataset description)
IDLE_W = 40.0               # assumed draw of an unallocated GPU

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw"
GPU_DIR = RAW / "gpu"
DERIVED = ROOT / "derived"
SLURM = RAW / "slurm-log.csv"
LISTING = RAW / "gpu_listing.txt"


def aws(*args: str) -> str:
    cmd = [sys.executable, "-m", "awscli", *args, "--no-sign-request"]
    return subprocess.run(cmd, check=True, capture_output=True).stdout.decode("utf-8", errors="replace")


def load_listing() -> dict:
    """Map id_job -> (S3 key, size). Uses the cached listing from build_sample.py if present."""
    if not LISTING.exists():
        print("Building GPU file listing (one time)...")
        LISTING.write_text(aws("s3", "ls", BUCKET + PREFIX + "gpu/", "--recursive"), encoding="utf-8")
    index = {}
    for line in LISTING.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) < 4 or not parts[-1].endswith(".csv"):
            continue
        size, key = int(parts[-2]), parts[-1]
        name = key.rsplit("/", 1)[-1]
        index[name.split("-", 1)[0]] = (key, size, name)
    return index


def overlapping_jobs(start: int, end: int) -> list:
    jobs = []
    with open(SLURM, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["state"] != STATE_COMPLETED or "1002=" not in r["tres_req"]:
                continue
            t0, t1 = int(r["time_start"]), int(r["time_end"])
            if t1 <= start or t0 >= end:
                continue
            gpus = 0
            for part in r["tres_req"].split(","):
                if part.startswith("1002="):
                    gpus = int(part.split("=")[1])
            if gpus < 1:
                continue
            jobs.append({"id_job": r["id_job"], "gpus": gpus, "t0": t0, "t1": t1})
    return jobs


def wall_clock_to_epoch(ts: float) -> float:
    naive = datetime.fromtimestamp(ts, tz=timezone.utc).replace(tzinfo=None)
    return naive.replace(tzinfo=TORONTO).timestamp()


def minute_power(path: Path, start: int, end: int) -> dict:
    """minute_epoch -> total measured W of this job's GPUs (mean per GPU, summed over GPUs)."""
    sums = defaultdict(float)
    counts = defaultdict(int)
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                t = wall_clock_to_epoch(float(r["timestamp"]))
                p = float(r["power_draw_W"])
            except (KeyError, ValueError, TypeError):
                continue
            if not (start <= t < end):
                continue
            key = (int(t // 60) * 60, r["gpu_index"])
            sums[key] += p
            counts[key] += 1
    total = defaultdict(float)
    for (minute, _gpu), s in sums.items():
        total[minute] += s / counts[(minute, _gpu)]
    return total


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=int, default=1616083200, help="UTC epoch, default 18 Mar 2021 16:00")
    ap.add_argument("--end", type=int, default=1616090400, help="UTC epoch, default 18 Mar 2021 18:00")
    ap.add_argument("--max-gb", type=float, default=2.0, help="stop downloading after this many GB")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--scan", action="store_true", help="count GPU jobs per 2-hour block in the week 15-22 Mar 2021")
    args = ap.parse_args()

    if args.scan:
        week_start, week_end, block = 1615766400, 1616371200, 7200
        week_jobs = overlapping_jobs(week_start, week_end)
        index = load_listing()
        print("start_utc,start_toronto,gpu_jobs_overlapping,file_MB")
        t = week_start
        while t < week_end:
            hit = [j for j in week_jobs if j["t1"] > t and j["t0"] < t + block]
            mb = sum(index[j["id_job"]][1] for j in hit if j["id_job"] in index) / 1024**2
            local = datetime.fromtimestamp(t, tz=timezone.utc).astimezone(TORONTO).strftime("%Y-%m-%d %H:%M")
            print(f"{t},{local},{len(hit)},{mb:.0f}")
            t += block
        return 0

    GPU_DIR.mkdir(parents=True, exist_ok=True)
    DERIVED.mkdir(parents=True, exist_ok=True)

    jobs = overlapping_jobs(args.start, args.end)
    allocated = sum(j["gpus"] for j in jobs)
    print(f"GPU jobs overlapping window: {len(jobs)}, GPUs requested: {allocated}")

    index = load_listing()
    plan = []
    missing = 0
    total_bytes = 0
    for j in jobs:
        hit = index.get(j["id_job"])
        if hit is None:
            missing += 1
            continue
        key, size, name = hit
        plan.append((j, key, size, name))
        total_bytes += size
    print(f"files found: {len(plan)}, not found: {missing}, total size: {total_bytes / 1024**2:.0f} MB")

    if args.dry_run:
        print("dry run: nothing downloaded")
        return 0

    budget = args.max_gb * 1024**3
    used = 0
    done = []
    with open(DERIVED / "timeline_jobs.csv", "w", newline="", encoding="utf-8") as jf:
        jw = csv.writer(jf)
        jw.writerow(["id_job", "gpus", "file", "size_bytes"])
        for j, key, size, name in plan:
            if used + size > budget:
                print("stopping: --max-gb budget reached")
                break
            local = GPU_DIR / name
            if not local.exists():
                aws("s3", "cp", BUCKET + key, str(local))
            used += size
            jw.writerow([j["id_job"], j["gpus"], name, size])
            done.append((j, local))

    cluster = defaultdict(float)
    active = defaultdict(int)
    gpus_in_use = defaultdict(int)
    for j, local in done:
        per_min = minute_power(local, args.start, args.end)
        for minute, watts in per_min.items():
            cluster[minute] += watts
            active[minute] += 1
            gpus_in_use[minute] += j["gpus"]

    with open(DERIVED / "timeline_minute.csv", "w", newline="", encoding="utf-8") as mf:
        mw = csv.writer(mf)
        mw.writerow(["minute_utc", "jobs_measured", "gpus_allocated", "measured_W", "unallocated_gpus", "estimated_total_W"])
        m = args.start
        while m < args.end:
            minute = (m // 60) * 60
            measured = cluster.get(minute, 0.0)
            allocated_now = gpus_in_use.get(minute, 0)
            unalloc = max(CLUSTER_GPUS - allocated_now, 0)
            est = measured + unalloc * IDLE_W
            mw.writerow([
                datetime.fromtimestamp(minute, tz=timezone.utc).isoformat(),
                active.get(minute, 0), allocated_now, round(measured, 1), unalloc, round(est, 1),
            ])
            m += 60

    print(f"downloaded/used {used / 1024**2:.0f} MB for {len(done)} jobs")
    print("wrote", DERIVED / "timeline_minute.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
