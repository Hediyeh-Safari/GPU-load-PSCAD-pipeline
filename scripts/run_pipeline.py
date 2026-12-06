r"""
run_pipeline.py - run every load window through PSCAD automatically.

For each window table made by make_load_tables.py it:
  1. writes the table to a text file and points the X-Y table block at that file
  2. sets the run length to match the table
  3. builds and runs DCsample in PSCAD and waits for it to finish
  4. copies the .out/.inf output into pscad_runs\<window>_<column>\
  5. makes run_data.csv, run_summary.csv and run_plot.svg there (read_pscad_run.py)
At the end it puts the X-Y block and run length back as they were (the model file is not saved).

Usage (from N:\supercloud, PSCAD may be open or closed):
    python scripts\run_pipeline.py --model "N:\PSCAD\...\DC-EMT_v0\DC-EMT_v0" --windows critical1
    python scripts\run_pipeline.py --model "..." --windows all
    python scripts\run_pipeline.py --model "..." --windows all --dry-run     # show plan only
"""
import argparse
import csv
import glob
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import read_pscad_run  # noqa: E402

TABLE_FILE = "load_table.txt"
MAX_ROWS = 10  # PSCAD X-Y table limit


def read_table(path):
    with open(path, newline="") as f:
        return [(float(r["time_s"]), float(r["load_pu"])) for r in csv.DictReader(f)]


def write_table_txt(pts, path):
    with open(path, "w") as f:
        for t, y in pts:
            f.write(f"{t:.6f} {y:.6f}\n")


def set_table_in_pscx(pscx_path, pts):
    """Write the load points into the X-Y table stored inside DCsample.pscx (PSCAD's own format)."""
    with open(pscx_path, encoding="utf-8") as f:
        text = f.read()
    start_tag = '<param name="datatable"'
    if text.count(start_tag) != 1:
        raise SystemExit(f"expected exactly one X-Y data table in {pscx_path}, found {text.count(start_tag)}")
    a = text.index(start_tag)
    b = text.index("</param>", a)
    head_end = text.index(">", a) + 1
    indent = "\n              "
    rows = []
    last_t, last_y = pts[-1]
    for i in range(MAX_ROWS):
        if i < len(pts):
            t, y = pts[i]
        else:  # unused rows: keep x ascending anyway
            t, y = last_t + 2 * (i - len(pts) + 1), last_y
        vals = [t, y] + [0] * 9
        rows.append("<row><![CDATA[" + ",".join(f"{v:g}" for v in vals) + "]]></row>")
    new_block = text[a:head_end] + indent + indent.join(rows) + "\n            "
    text = text[:a] + new_block + text[b:]
    # number of effective rows: the first nrows param after the table
    n = text.index('<param name="nrows"', a)
    n_end = text.index("/>", n) + 2
    text = text[:n] + f'<param name="nrows" value="{len(pts)}" />' + text[n_end:]
    with open(pscx_path, "w", encoding="utf-8") as f:
        f.write(text)


def find_xy(proj):
    canvas = proj.canvas("Square_Resistor_Load")
    for c in canvas.find_all():
        if "xy_table" in str(c.defn_name):
            return c
    raise SystemExit("could not find the xy_table block inside Square_Resistor_Load")


def choice(xy, key, want):
    """Pick the allowed value of an option parameter whose name contains `want`."""
    try:
        allowed = xy._param_codec().range(key)
    except Exception as err:  # pragma: no cover
        raise SystemExit(f"cannot read allowed values of {key!r}: {err}")
    allowed = list(allowed) if allowed else []
    print(f"  allowed values of {key}: {allowed}")
    for a in allowed:
        if want.upper() in str(a).upper() and str(a).upper() != "TABLE":
            return a
    raise SystemExit(f"no value containing {want!r} for {key!r} - send this output")


def connect(model_folder):
    import mhi.pscad
    pscad = mhi.pscad.application()
    names = [p["name"] for p in pscad.projects()]
    if "DCsample" not in names:
        files = [os.path.join(model_folder, n) for n in ("DC_EMT_lib.pslx", "DCsample.pscx")]
        for f in files:
            if not os.path.exists(f):
                raise SystemExit(f"missing {f}")
        print("loading DC_EMT_lib + DCsample ...")
        pscad.load(*files)
    return pscad, pscad.project("DCsample")


def newest_out(folder):
    files = glob.glob(os.path.join(folder, "*.out"))
    return max((os.path.getmtime(f) for f in files), default=0.0)


def wait_done(proj, temp_dir, before, limit_s=3600):
    """Wait until PSCAD is idle AND the .out files are newer than before the run."""
    t0 = time.time()
    last_print = 0
    idle_since = None
    while time.time() - t0 < limit_s:
        state, pct = proj.run_status()
        fresh = newest_out(temp_dir) > before
        if state is None and fresh:
            time.sleep(3)  # let PSCAD finish writing
            return
        if state is None:
            idle_since = idle_since or time.time()
            if time.time() - idle_since > 60:
                raise RuntimeError("PSCAD is idle but wrote no new output - the build probably failed. "
                                   "Look at Build Messages in the PSCAD window Python uses.")
        else:
            idle_since = None
        if time.time() - last_print > 15:
            print(f"  ... {state or 'waiting'} {pct if pct is not None else ''}")
            last_print = time.time()
        time.sleep(2)
    raise TimeoutError("run did not finish (or no new .out files were written)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, help="folder with DCsample.pscx and DC_EMT_lib.pslx (use the N:\\ path)")
    ap.add_argument("--tables", default=os.path.join("derived", "pscad_tables"))
    ap.add_argument("--column", default="measured_W")
    ap.add_argument("--windows", default="critical1", help="comma list or 'all'")
    ap.add_argument("--runs", default="pscad_runs")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    tables = sorted(glob.glob(os.path.join(args.tables, f"*_{args.column}.csv")))
    plan = {os.path.basename(p)[: -len(f"_{args.column}.csv")]: p for p in tables}
    if args.windows != "all":
        wanted = [w.strip() for w in args.windows.split(",")]
        missing = [w for w in wanted if w not in plan]
        if missing:
            raise SystemExit(f"no table for {missing} in {args.tables} (run make_load_tables.py first)")
        plan = {w: plan[w] for w in wanted}
    if not plan:
        raise SystemExit(f"no tables found in {args.tables}")

    print("plan:")
    for name, path in plan.items():
        pts = read_table(path)
        print(f"  {name}: {len(pts)} points, run {pts[-1][0]:.0f} s")
    if args.dry_run:
        return

    pscx = os.path.join(args.model, "DCsample.pscx")
    if not os.path.exists(pscx):
        raise SystemExit(f"missing {pscx}")
    backup = pscx + ".pipeline_backup"
    shutil.copy2(pscx, backup)
    print("backup of your model:", backup)

    pscad, proj = connect(args.model)
    proj_orig = {"time_duration": proj.parameters()["time_duration"]}

    try:
        for name, path in plan.items():
            pts = read_table(path)
            duration = pts[-1][0]
            # the X-Y table holds at most MAX_ROWS rows: drop the repeated "hold" point if needed
            if len(pts) > MAX_ROWS and pts[-1][1] == pts[-2][1]:
                pts = pts[:-1]
            if len(pts) > MAX_ROWS:
                raise SystemExit(f"{name}: {len(pts)} points but the table holds {MAX_ROWS}; use fewer --minutes")
            run_dir = os.path.join(args.runs, f"{name}_{args.column}")
            os.makedirs(run_dir, exist_ok=True)
            print(f"\n=== {name}: {len(pts)} points, {duration:.0f} s ===")
            write_table_txt(pts, os.path.join(run_dir, TABLE_FILE))

            # write the table into the model file exactly like PSCAD does, then reload it
            set_table_in_pscx(pscx, pts)
            proj.reload()
            proj = pscad.project("DCsample")
            proj.parameters(time_duration=duration)
            model_dir = os.path.dirname(proj.filename)
            tf = proj.temp_folder
            temp_dir = tf if os.path.isabs(tf) else os.path.join(model_dir, tf)

            before = newest_out(temp_dir)
            t0 = time.time()
            proj.run()
            wait_done(proj, temp_dir, before)
            print(f"run finished in {time.time()-t0:.0f} s")

            outs = glob.glob(os.path.join(temp_dir, "*.out")) + glob.glob(os.path.join(temp_dir, "*.inf"))
            for old in glob.glob(os.path.join(run_dir, "*.out")) + glob.glob(os.path.join(run_dir, "*.inf")):
                os.remove(old)
            for f in outs:
                shutil.copy2(f, run_dir)
            t, data, units = read_pscad_run.load_run(run_dir)
            if not t:
                raise RuntimeError("PSCAD wrote empty output - the simulation stopped early. "
                                   "Look at Build Messages in the PSCAD window Python uses.")
            read_pscad_run.write_csv(run_dir, t, data)
            read_pscad_run.write_summary(run_dir, t, data, units)
            read_pscad_run.write_svg(run_dir, t, data, f"{name} ({args.column})")
            if "mP_ups" in data:
                print(f"  check: mP_ups final = {data['mP_ups'][-1]:.2f}, time ends at {t[-1]:.1f} s")
            print("saved to", run_dir)
    finally:
        print("\nputting your model file back as it was ...")
        shutil.copy2(backup, pscx)
        try:
            proj.reload()
            pscad.project("DCsample").parameters(**proj_orig)
        except Exception as err:
            print("  (reload after restore failed:", err, ")")
        print("done")


if __name__ == "__main__":
    main()
