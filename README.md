# Real GPU load vs. synthetic test load in a data-center EMT model

**What this is:** an automated pipeline that takes real, measured GPU-cluster power data, turns it into load profiles, runs them through a PSCAD/EMTDC electromagnetic-transient model of a data center, and compares the electrical response with the usual square-wave test load.

![single-line diagram](media/single_line_diagram.png)

_Demo video: see `media/` (coming soon)._

### Model
**The model in PSCAD:**

![PSCAD schematic](media/pscad_schematic.png)

Only the load signal inside the IT load blocks was changed: the square wave was replaced by an X-Y table driven by real GPU data (details in [MODEL_CHANGES.md](MODEL_CHANGES.md)).

**Full report:** [REPORT.md](REPORT.md)
More Ref: https://arxiv.org/abs/2604.06624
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

| Window | Load range (pu) | Load change | UPS power at 20 s | PCC power at 20 s | Fastest UPS change after the dip (per s) |
|---|---|---|---|---|---|
| Critical 1 | 0.59 – 0.78 | 33% | 50.5 | 66.8 | 7.0 |
| Critical 2 | 0.62 – 0.72 | 15% | 39.8 | 56.2 | 5.8 |
| Critical 3 | 0.67 – 0.80 | 19% | 51.5 | 67.8 | 7.0 |
| Critical 4 | 0.65 – 0.70 | 8% | 43.6 | 59.9 | 5.3 |
| Critical 5 | 0.64 – 0.68 | 6% | 42.0 | 58.3 | 6.8 |
| Steady 1 | 0.73 – 0.74 | 1% | 47.6 | 63.9 | 6.4 |
| Steady 2 | 0.67 – 0.69 | 3% | 44.5 | 60.8 | 6.0 |
| **Square wave (original test load)** | 0.5 Hz on/off | – | 20.3 † | 36.7 † | **513** |

Power is in the model's own units; compare the runs relative to each other. † instantaneous value at 20 s; the square wave is still switching.

![square vs real](media/square_vs_real.png)

**Key findings**
- **The UPS follows the real load linearly:** UPS power ÷ load (pu) = 64.2–64.8 in every run (≈ 64.5).
- **Cooling and lighting do not follow the GPU load:** PCC − UPS ≈ 16.3 in every run.
- **Real GPU load changes slowly:** even in the most "critical" window (33% change), the UPS power changes by at most about 7 units per second.
- **The square-wave test load is a far harsher case:** it makes the UPS power change about 73–97× faster (513 vs 5.3–7.0 per second) than any real GPU window.
- **With real GPU load, the grid event is the fast event:** during the voltage dip (5.26 s), the UPS switches to battery and its power drops from its load level (about 38–47) to 0 in a fraction of a second; the load is on battery for 3 s and is handed back to the grid over about 1.5 s.
- The cluster studied was fairly calm (3.9–5.3 kW over 2 hours), so all windows sit in a narrow band (0.59–0.80 pu).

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
