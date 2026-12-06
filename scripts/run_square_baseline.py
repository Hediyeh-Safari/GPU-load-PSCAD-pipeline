r"""
run_square_baseline.py - run the ORIGINAL square-wave load once, for comparison.

It points the three Load Square blocks back to the untouched Square_Resistor_Load
in DC_EMT_lib (square wave), runs 20 s, saves the output to pscad_runs\square_wave_baseline,
and then puts your model file back exactly as it was (X-Y table version).

Usage (from N:\supercloud):
    python scripts\run_square_baseline.py --model "N:\PSCAD\...\DC-EMT_v0\DC-EMT_v0" --check   # only count, change nothing
    python scripts\run_square_baseline.py --model "N:\PSCAD\...\DC-EMT_v0\DC-EMT_v0"
"""
import argparse
import glob
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import read_pscad_run  # noqa: E402
from run_pipeline import connect, newest_out, wait_done  # noqa: E402

LOCAL = "DCsample:Square_Resistor_Load"
LIB = "DC_EMT_lib:Square_Resistor_Load"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--runs", default="pscad_runs")
    ap.add_argument("--duration", type=float, default=20.0)
    ap.add_argument("--check", action="store_true", help="only show what would change")
    args = ap.parse_args()

    pscx = os.path.join(args.model, "DCsample.pscx")
    text = open(pscx, encoding="utf-8").read()
    n_local, n_lib = text.count(LOCAL), text.count(LIB)
    print(f"Load Square blocks using the X-Y table version ({LOCAL}): {n_local}")
    print(f"Load Square blocks using the square-wave version ({LIB}): {n_lib}")
    if n_local == 0:
        raise SystemExit("nothing to switch - send this output")
    if args.check:
        return

    backup = pscx + ".square_backup"
    shutil.copy2(pscx, backup)
    print("backup of your model:", backup)
    pscad, proj = connect(args.model)
    orig = {"time_duration": proj.parameters()["time_duration"]}
    run_dir = os.path.join(args.runs, "square_wave_baseline")
    os.makedirs(run_dir, exist_ok=True)
    try:
        with open(pscx, "w", encoding="utf-8") as f:
            f.write(text.replace(LOCAL, LIB))
        proj.reload()
        proj = pscad.project("DCsample")
        proj.parameters(time_duration=args.duration)
        model_dir = os.path.dirname(proj.filename)
        tf = proj.temp_folder
        temp_dir = tf if os.path.isabs(tf) else os.path.join(model_dir, tf)

        print(f"\n=== square wave: {args.duration:.0f} s ===")
        before = newest_out(temp_dir)
        t0 = time.time()
        proj.run()
        wait_done(proj, temp_dir, before)
        print(f"run finished in {time.time()-t0:.0f} s")

        for old in glob.glob(os.path.join(run_dir, "*.out")) + glob.glob(os.path.join(run_dir, "*.inf")):
            os.remove(old)
        for f in glob.glob(os.path.join(temp_dir, "*.out")) + glob.glob(os.path.join(temp_dir, "*.inf")):
            shutil.copy2(f, run_dir)
        t, data, units = read_pscad_run.load_run(run_dir)
        if not t:
            raise RuntimeError("PSCAD wrote empty output - look at Build Messages in the PSCAD window Python uses.")
        read_pscad_run.write_csv(run_dir, t, data)
        read_pscad_run.write_summary(run_dir, t, data, units)
        read_pscad_run.write_svg(run_dir, t, data, "square wave baseline")
        if "mP_ups" in data:
            print(f"  check: mP_ups final = {data['mP_ups'][-1]:.2f}, time ends at {t[-1]:.1f} s")
        print("saved to", run_dir)
    finally:
        print("\nputting your model file back as it was ...")
        shutil.copy2(backup, pscx)
        try:
            proj.reload()
            pscad.project("DCsample").parameters(**orig)
        except Exception as err:
            print("  (reload after restore failed:", err, ")")
        print("done")


if __name__ == "__main__":
    main()
