# Real GPU load vs. synthetic test load in a data-center EMT model

**What this is:** an automated pipeline that takes real, measured GPU-cluster power data, turns it into load profiles, runs them through a PSCAD/EMTDC electromagnetic-transient model of a data center, and compares the electrical response with the usual square-wave test load.

![single-line diagram](media/single_line_diagram.png)

_Demo video: see `media/` (coming soon)._

### Model
**The model in PSCAD:**

![PSCAD schematic](media/pscad_schematic.png)

Only the load signal inside the IT load blocks was changed: the square wave was replaced by an X-Y table driven by real GPU data (details in [MODEL_CHANGES.md](MODEL_CHANGES.md)).

### Why
Data-center EMT models are usually tested with a synthetic load (a square wave). AI/GPU loads are often described as fast and spiky. How does a *real* GPU cluster load compare, and what does the grid connection (PCC) and the UPS actually see?

### Data
- MIT SuperCloud dataset (GPU job power traces, 448 GPUs), 2-hour window on 2021-03-18.
- Built a minute-by-minute cluster power profile: measured power 3.9–5.3 kW (41–67 GPUs active).
- Raw and derived data are **not** included here (dataset licence: non-commercial, no derivatives). Only plots and summary numbers.

### Method
1. **Profile:** match jobs to power files, rebuild the cluster timeline (`build_timeline.py`).
2. **Critical windows:** automatically pick the 5 largest load changes and 2 steady periods, at least 10 min apart (`pick_windows.py`).
3. **Load tables:** each 9-minute window becomes a 10-point table; 1 real minute = 2 s of simulation (30× compression); peak of the profile = 0.8 pu (`make_load_tables.py`).
4. **PSCAD automation:** Python (`mhi.pscad`) writes each table into the model, builds, runs (20 s, 10 µs step) and collects the output (`run_pipeline.py`).
5. **Analysis:** per-run summary (min/max/final, fastest change per second) and an overlay plot of all runs (`read_pscad_run.py`, `compare_runs.py`).

```
real GPU data → timeline → critical windows → load tables → PSCAD (automated) → results → comparison
```

### Results
![comparison](media/comparison.png)

| Window | Load change in window | UPS power final | Fastest UPS change (per s) |
|---|---|---|---|
| critical1 | 33% | 50.5 | [ ] |
| critical2 | 15% | 39.8 | [ ] |
| … | | | |
| square-wave test load | — | — | [ ] |

**Key findings**
- Real GPU load changed [1–33]% over several minutes, in steps (jobs starting together), not fast oscillation.
- The square-wave test load jumps every 2 s: a worst-case stress test, [X]× faster than anything in the real data.
- During the model's voltage dip the UPS goes to battery and the IT load disappears from the grid's view; it is handed back gradually.

### Limitations
- 30× time compression makes real ramps look 30× steeper in the simulation.
- Cooling (VFD) runs at constant speed and does not follow IT load.
- Absolute units of the model's power channels are not confirmed; results are compared relatively.
- One 2-hour period of one cluster.

### Credits
- EMT model: "Generic EMT Modeling of Data Center Load" by [original authors / source + link]. The model files are not redistributed here.
- Data: MIT SuperCloud Dataset, [citation].
- PSCAD/EMTDC by Manitoba Hydro International (Educational licence).


### How to run
```
pip install -r requirements.txt
python scripts/make_load_tables.py --minutes 9
python scripts/run_pipeline.py --model "<folder with DCsample.pscx>" --windows all
python scripts/compare_runs.py
```
Needs PSCAD 5 with a licence and the `mhi-pscad` Python package.
