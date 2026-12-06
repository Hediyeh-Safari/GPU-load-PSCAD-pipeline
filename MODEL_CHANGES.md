# Changes made to the PSCAD model

The EMT model itself is not included in this repository (it belongs to its original authors).
To reproduce the results, start from the original "Generic EMT Modeling of Data Center Load"
project (DCsample.pscx + DC_EMT_lib.pslx) and make these changes:

1. Copy the `Square_Resistor_Load` definition from `DC_EMT_lib` into the `DCsample` project
   and point all three Load Square instances to the local copy (right-click → Switch Reference).
2. Inside `Square_Resistor_Load`:
   - delete the wire from the square-wave summer to the `SbaseMVA` gain;
   - add a `master:xy_table` (1 output channel);
   - connect a `TIME` data label to the table input;
   - connect the table output to the `SbaseMVA` gain input through a data label (`Ptab`);
   - keep `Pload_pu` connected to the summer output.
3. Project settings: time step 10 µs, plot step 250 µs, duration 20 s,
   "Save channels to disk" = Legacy (*.out).

`scripts/run_pipeline.py` then writes each load table (max 10 points) into the X-Y table,
runs the model and collects the output automatically.
