# Traffic data provenance

`api/data/raw/sapon_traffic_counts.csv` contains 288 synthetic five-minute
vehicle-arrival observations (36 per approach and period). The three session
dates are simulated survey dates. Generate the CSV from `api/` with
`uv run python scripts/generate_placeholder_counts.py --seed 42`.

The demand profile is informed by Ogunkan, Olaleye, Akinpelu, and Oyeleye's
study of Abeokuta road corridors (2024 preprint, Table 2), which reports a
morning peak of 2,367 vehicles/hour on the Sapo-Ijaye-Iyana Mortuary corridor.
The simplified single-lane-per-approach network uses an assumed target of
1,200 civilian arrivals/hour at peak and 600 off-peak. The off-peak volume
and the division of arrivals across the four approaches are modelling
assumptions. The sampled and fitted means may differ from those targets.

Table 3 of the same study reports corridor composition of 40.3% cars and
taxis, 29.0% motorcycles, 21.5% buses, and 9.2% lorries/tippers. These shares
are used for the simulated civilian mixture. Straight/left/right turning
shares of 60%/20%/20% remain assumptions pending classified turning counts.
Six emergency arrivals/hour per approach are injected independently to
exercise pre-emption.

The study covers a road corridor rather than the four inbound approaches of
this particular junction. The supplied CSV and the simulation results remain
synthetic, and a genuine junction survey is required for field calibration.

Source: Ogunkan, D. V., Olaleye, E. O., Akinpelu, O. P., & Oyeleye, I. O.
(2024). *Navigating urban gridlock: Traffic congestion and sustainable mobility
solutions in Abeokuta metropolis, Nigeria*. Research Square.
https://doi.org/10.21203/rs.3.rs-3939032/v1

## Reproduce the submission experiment

From `api/`, with SUMO available:

```powershell
uv run python scripts/generate_placeholder_counts.py --seed 42
uv run python scripts/submission_evidence.py
```

The final command fits the counts, calibrates both scenarios, generates a
1,200-tick peak training run with seed 0,
trains for ten epochs, and evaluates Transformer-assisted, scheduler-only,
and fixed-time control for 900 ticks each on both scenarios. It writes
`data/processed/submission_evidence.json` with input hashes, fitted parameters,
training results, scenario seeds, metrics, congestion diagnostics, and sample
decisions. All three configurations use the same network and scenario seed
within each period.

The reproduced submission values and diagnostics are preserved in
[`SUBMISSION_RESULTS.json`](SUBMISSION_RESULTS.json).
