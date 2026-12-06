r"""
test_pscad_link.py - READ-ONLY test: can Python talk to your PSCAD?

1. Open PSCAD yourself first, with the workspace that has DCsample and DC_EMT_lib.
2. From N:\supercloud run:   python scripts\test_pscad_link.py
   If DCsample is not loaded in the PSCAD that Python finds, give the model folder:
       python scripts\test_pscad_link.py "N:\PSCAD\<model folder>"
   and the script loads DC_EMT_lib.pslx + DCsample.pscx from that folder.
Nothing in the model is changed.
"""
import glob
import os
import sys

import mhi.pscad

print("connecting to the running PSCAD (or launching one)...")
pscad = mhi.pscad.application()
print("connected.\n")

print("projects in the workspace:")
for p in pscad.projects():
    print(f"  {p['name']:25s} {p['type']:8s} {p['description']}")

names = [p["name"] for p in pscad.projects()]
if "DCsample" not in names:
    if len(sys.argv) < 2:
        raise SystemExit("\nDCsample is not loaded in this PSCAD. Run again with the model folder, e.g.\n"
                         '  python scripts\\test_pscad_link.py "N:\\PSCAD\\<model folder>"')
    folder = sys.argv[1]
    files = []
    for pattern in ("DC_EMT_lib.pslx", "DCsample.pscx"):
        found = glob.glob(os.path.join(folder, pattern))
        if not found:
            raise SystemExit(f"cannot find {pattern} in {folder}")
        files.append(found[0])
    print("\nloading:", *files, sep="\n  ")
    pscad.load(*files)
    print("projects now:", [p["name"] for p in pscad.projects()])

proj = pscad.project("DCsample")
params = proj.parameters()
print("\nDCsample run settings:")
for key in ("time_duration", "time_step", "sample_step", "PlotType", "output_filename"):
    if key in params:
        print(f"  {key} = {params[key]}")

print("\ncomponents inside Square_Resistor_Load (our edited copy):")
canvas = proj.canvas("Square_Resistor_Load")
for c in canvas.find_all():
    try:
        name = c.defn_name
    except Exception:
        name = "?"
    if "xy" in str(name).lower() or "table" in str(name).lower():
        print(f"  FOUND table block: {name}  id={c.iid}")
        for k, v in c.parameters().items():
            print(f"      {k} = {str(v)[:80]}")
print("\ntest finished - send this whole output.")
