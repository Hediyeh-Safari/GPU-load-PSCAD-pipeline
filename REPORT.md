# Report: real GPU-cluster load in a data-center EMT model

## 1. Goal
Data-center EMT models are usually tested with a synthetic 0.5 Hz square-wave load. This study replaces that load with
measured GPU-cluster power (MIT SuperCloud) and asks: what do the UPS and the grid connection (PCC) actually see,
and how does that compare with the square-wave test?

## 2. Model
![single-line diagram](media/single_line_diagram.png)

- PSCAD/EMTDC 5.0 (Educational), time step 10 µs, plot step 250 µs, run length 20 s.
- 35 kV grid equivalent → 35 kV / 480 V transformer (Yg/Δ) → 480 V bus feeding:
  - a double-conversion UPS with static bypass (rectifier, 800 V DC link with battery DC-DC, inverter; breakers BRKR, BRKI, BRKBP set by the VRT / UPS control) → per-phase PSU (PFC → 800 V DC → buck → 48 V) → computing load,
  - cooling (VFD + induction motor + mechanical load),
  - static load (lighting, P + jQ).
- A voltage dip in the grid profile switches the UPS to battery at 5.26 s; it returns to the grid at 8.26 s.
- The only change to the original model: inside each `Load Square` block the square wave was replaced by an X-Y table
  driven by `TIME` (details in [MODEL_CHANGES.md](MODEL_CHANGES.md)).

![PSCAD schematic](media/pscad_schematic.png)

## 3. Data and load windows
- MIT SuperCloud dataset, 2-hour period on 2021-03-18; cluster power rebuilt minute by minute:
  3.9–5.3 kW measured, 41–67 GPUs active.
- 7 windows of 9 minutes each: 5 with the largest load changes (critical), 2 calm (steady), at least 10 minutes apart.
- Each window → a 10-point table: t = 0 s → 0.1 pu (start-up), minute k → t = 2 + 2k s
  (1 s of simulation = 30 s of real time). The peak of the whole profile = 0.8 pu.

## 4. Automation
Python (`mhi.pscad`) writes each table into the model, builds, runs 20 s, collects the output and restores the model.
7 runs of about 12–16 minutes each ran unattended. Scripts: see [scripts/](scripts/) and the README.

## 5. Results: real GPU load windows
![comparison](media/comparison.png)

| Window | Load range (pu) | Load at end (pu) | Load change | UPS at 20 s | PCC at 20 s | PCC − UPS | UPS ÷ load | Fastest UPS change after the dip (per s) |
|---|---|---|---|---|---|---|---|---|
| Critical 1 | 0.586 – 0.780 | 0.780 | 33% | 50.51 | 66.84 | 16.33 | 64.7 | 7.0 |
| Critical 2 | 0.621 – 0.716 | 0.621 | 15% | 39.84 | 56.17 | 16.33 | 64.2 | 5.8 |
| Critical 3 | 0.667 – 0.795 | 0.795 | 19% | 51.52 | 67.84 | 16.32 | 64.8 | 7.0 |
| Critical 4 | 0.652 – 0.701 | 0.677 | 8% | 43.59 | 59.92 | 16.33 | 64.4 | 5.3 |
| Critical 5 | 0.639 – 0.677 | 0.653 | 6% | 41.95 | 58.28 | 16.33 | 64.3 | 6.8 |
| Steady 1 | 0.728 – 0.737 | 0.737 | 1% | 47.56 | 63.88 | 16.32 | 64.6 | 6.4 |
| Steady 2 | 0.673 – 0.691 | 0.691 | 3% | 44.51 | 60.83 | 16.32 | 64.4 | 6.0 |

Power is in the model's own units (P channels of the PSCAD model); runs are compared with each other.
"Fastest change" = largest |ΔP| / Δt over 10 ms, measured from t = 10 s (after the UPS is back on the grid).

**Findings**
1. **The UPS follows the real load linearly:** UPS power ÷ load = 64.2–64.8 in all 7 runs.
2. **Cooling and lighting do not follow the GPU load:** PCC − UPS = 16.32–16.33 in all 7 runs.
3. **Real GPU load changes slowly:** after the dip, the fastest UPS change is 5.3–7.0 per second, also in the window
   with a 33% load change.
4. **The grid event is the fast event:** at the voltage dip (5.26 s) the UPS power drops from its load level (about 38–47) to 0 in a
   fraction of a second, stays on battery for 3.0 s and is handed back to the grid over about 1.5 s.
5. **The cluster was calm:** all windows lie between 0.59 and 0.80 pu, which is why the runs look alike.

## 6. Square-wave baseline (original test load)
The original 0.5 Hz square-wave load was run with the same settings (20 s, same voltage dip, battery 5.26–8.26 s)
using `scripts/run_square_baseline.py`.

![square vs real](media/square_vs_real.png)

| Load | Fastest UPS change after the dip (per s) | Fastest PCC change after the dip (per s) | UPS max | UPS mean (0–20 s) |
|---|---|---|---|---|
| Square wave (original test load) | **513** | 610 | 48.71 | 27.93 |
| Real GPU load, 7 windows | **5.3 – 7.0** | 103.4 – 104.9 * | 50.67 – 59.38 | – |

\* For the real-load runs the PCC value is the same in every run (103–105) and comes from the model's switching ripple,
not from the load; the UPS channel is the clean comparison.

**Findings**
- The square-wave test load makes the UPS power change **about 73–97× faster** (513 vs 5.3–7.0 per second) than
  any of the 7 real GPU windows.
- The square wave is therefore a strong worst-case stress test; the measured GPU load in this data set moved in slow
  steps over seconds of simulation (minutes of real time).
- Both are run through the same voltage dip; the dip itself (UPS to zero in under a second) remains the fastest event
  in the real-load runs.

## 7. Limitations
- 30× time compression: a real ramp looks 30× steeper in the simulation.
- The voltage dip covers 5–10 s of every run; real-data effects are read from 2–5 s and 10–20 s.
- Cooling (VFD) runs at constant speed and does not follow IT load.
- Absolute units of the power channels are not confirmed; results are compared relatively.
- One 2-hour period of one cluster; a busier cluster may show larger changes.

## 8. Credits
- EMT model: "Generic EMT Modeling of Data Center Load", [original authors and link]. Model files are not redistributed.
- Data: MIT SuperCloud Dataset, [citation]. Raw and derived data are not redistributed.
- PSCAD/EMTDC by Manitoba Hydro International (Educational licence).
