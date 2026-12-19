# MaHanya: Product Flow

This document describes the end-to-end flow of data and control through MaHanya:
from research-informed traffic counts to a dashboard on someone's screen. For *what* the
system must do, see [Product Spec](PRODUCT_SPEC.md). For *how* it's built, see
[Architecture](ARCHITECTURE.md).

## Pipeline overview

```mermaid
flowchart LR
    A[Synthetic arrival counts\nSapon Under-bridge Junction] --> B[Distribution fitting\nscipy.stats]
    B --> C[SUMO calibration\nnetwork + fitted arrivals]
    C --> D[1,200-tick peak simulation\nscheduler-applied labels]
    D --> E[Selected model training\noverlapping 80/20 window split]
    E --> F[Runtime control loop\nselected checkpoint and scheduler]
    C --> F
    F --> G[Paired evaluation\n48 reproducible runs]
    C --> K[24 synthetic warden runs\nraw advisory labels]
    K --> L[Experimental model training\nrun-based split]
    L --> M[Experimental checkpoint\n8 archived comparison runs]
    F --> I["Internal FastAPI relay\n/api/*"]
    I --> H["Next.js dashboard\n/*"]
    G --> I
    G --> H
    H --> J[Recorded operator requests]
    J --> N[Future operator-labelled training]
```

## Stage-by-stage

### 1. Traffic counts
- **Input:** research-informed synthetic five-minute vehicle-arrival counts,
  per direction and period, pending a field survey at the Sapon Under-bridge Junction.
- **Output:** raw count records (timestamped, per direction, per period).
- **Tooling:** manual data entry / CSV.
- **Owner:** offline calibration. Actual field collection remains outstanding.

### 2. Distribution fitting
- **Input:** raw count records from stage 1.
- **Output:** fitted distribution family + parameters (e.g. Poisson λ per
  direction/period, or negative binomial parameters if arrivals are
  over-dispersed) plus goodness-of-fit results.
- **Tooling:** `scipy.stats`.
- **Owner:** offline batch step.

### 3. SUMO calibration
- **Input:** fitted distribution parameters; junction geometry built from plain XML.
- **Output:** a calibrated multi-phase SUMO scenario (`.net.xml`, `.rou.xml`,
  `.sumocfg`) whose vehicle-insertion process matches the fitted synthetic arrival rates.
- **Tooling:** NetConvert and the checked-in network build script
  + a route-generation step driven by the fitted parameters.
- **Owner:** offline batch step, re-run whenever calibration data changes.

#### Traffic data provenance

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
assumptions. The fitted civilian totals are 1,197.7 arrivals/hour at peak and 586.3 off-peak.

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

#### Reproduce calibration and the selected checkpoint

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

The calibration, checkpoint training and original-controller diagnostics are preserved in
[`SUBMISSION_RESULTS.json`](SUBMISSION_RESULTS.json).

### 4. Sequence generation
- **Input:** the calibrated SUMO scenario and optional archived operator selections.
- **Output:** labelled time-series traffic-state sequences (per-direction
  counts, queue length, waiting time, emergency flags, signal phase, elapsed
  phase time) suitable for supervised training.
- **Tooling:** The selected checkpoint uses scheduler-applied labels from a
  single 1,200-tick peak simulation with longest-queue advice. The separate
  experimental path uses synthetic warden requests from independent runs.
  Explicit operator selections can also be exported to Parquet for future
  advisory training, with run identifiers and requested green phases.
- **Owner:** offline batch step.

### 5. Model training
- **Input:** labelled sequences from stage 4.
- **Output:** a trained lightweight Transformer Encoder that maps a window of
  traffic state to a recommended signal phase.
- **Tooling:** PyTorch. The selected checkpoint was trained for ten epochs using 831 overlapping windows from a 1,200-tick peak simulation. Its 96.4% validation result is a within-run imitation diagnostic. The separate experimental checkpoint uses windows ending at the labelled observation and complete simulation runs for the split. It achieved 69.0% against 73.4% current-green persistence and remains an archived experimental variant.
- **Owner:** offline batch step; produces a versioned model artifact.

### 6. Runtime control loop
The live loop that actually drives a simulated junction. See the detailed
diagram below. Consumes the calibrated SUMO scenario (stage 3) and the trained
model (stage 5); produces a live decision log. Demand-aware advice helps clear
idle approaches and allocate service to competing queues. A dashboard
operator can request a green while recording a human-labelled session. Every
request follows the same timing, fairness and priority scheduler rules. The implemented demand-aware automatic configuration is the selected controller.

### 7. Evaluation vs. fixed-time baseline
- **Input:** the same calibrated scenarios, with explicit paired arrival schedules
  for the recorded multiseed comparison and matching seeds for the live comparison.
- **Output:** paired mean waiting plus insertion delay, emergency journey duration,
  first-window queue length and throughput. The live evaluation reports approach
  wait sum, queue, throughput and first-observed emergency response separately.
- **Tooling:** `uv run python scripts/warden_evidence.py` reproduces six variants (48 runs) and writes `data/processed/warden-evidence/results.json` from `api/`. The seventh variant (eight runs) is archived evidence and requires the separately generated experimental checkpoint via `--experimental-checkpoint PATH`. The evaluation endpoint provides
  the single-seed live comparison. See the
  [control assessment](CONTROL_ASSESSMENT.md) and [paired results](WARDEN_RESULTS.json).
- **Result:** the 56 saved paired simulations show that MaHanya reduced mean trip delay from 238.99 to 151.37 s at peak and 62.52 to 14.87 s off-peak relative to fixed 20 s. Emergency journey times were 71.13 and 29.20 s, respectively. Teacher-only control matched the selected controller. Fixed 40 s had lower peak delay on three of four seeds; the benefit on asymmetric seed 11103 reversed the overall average.
- **Owner:** offline batch step, re-run per evaluation cycle.

### 8. Dashboard
- **Input:** the live decision log from stage 6, and evaluation reports from
  stage 7.
- **Output:** a real-time-ish view of junction state, active phase, priority
  events, and the model's recommendation vs. the scheduler's actual decision;
  plus recorded paired results, live evaluation and the traffic-warden controls.
  Operator requests are archived and exported as described in
  [run recording](ARCHITECTURE.md#run-recording-and-observability).
- **Tooling:** Next.js SPA static export with Shadcn UI, reading snapshots and
  realtime telemetry from the internal FastAPI relay under `/api/*` (see
  [Architecture](ARCHITECTURE.md#internal-api-and-dashboard) for the process boundary).

## Runtime control loop (detail)

```mermaid
flowchart TD
    Observe[Observe: read traffic state via TraCI] --> Emergency{Emergency vehicle\ndetected?}
    Emergency -- yes --> Preempt[Priority green request]
    Emergency -- no --> Manual{Operator request active?}
    Manual -- yes --> Request[Use operator request]
    Manual -- no --> Predict[Model and demand-aware advice]
    Preempt --> Validate
    Request --> Validate
    Predict --> Validate[Validate: scheduler checks\nmin/max green, transitions,\nanti-starvation and priority]
    Validate --> Apply[Apply: set phase via TraCI]
    Apply --> Log[Log: state + decision + reason code]
    Log --> Observe
```

Emergency requests take priority over ordinary advice. The scheduler validates each target, including operator selections, and enforces clearance and timing. Decisions record reason codes such as `emergency_preempt`, `min_green_hold`, `anti_starvation_force`, `warden_accepted`, `manual_accepted` and `model_accepted`.

## Data lineage

| Artifact | Produced by | Consumed by |
|---|---|---|
| Raw count records (CSV) | Synthetic count generation (field survey pending) | Distribution fitting |
| Fitted distribution parameters | Distribution fitting | SUMO calibration |
| Calibrated scenario (`.net.xml`/`.rou.xml`/`.sumocfg`) | SUMO calibration | Sequence generation, runtime control loop, evaluation |
| Labelled sequences (Parquet) | Sequence generation | Model training |
| Trained model weights | Model training | Runtime control loop |
| Runtime decision log (JSON-lines) | Runtime control loop | Offline inspection; dashboard retains a bounded in-memory decision view |
| Run-scoped tick archive (SQLite) | Dashboard or CLI scenario run | Live run/tick queries and JSONL export for later review and data preparation |
| Operator command archive | Dashboard requests | Explicit operator-label export and advisory training |
| Evaluation report | Evaluation | Internal FastAPI relay, dashboard |

## Failure and fallback behavior

The runtime control loop is safety-critical, so failure modes are handled
explicitly rather than left to crash:

- **TraCI disconnects mid-run.** The control loop must fail loudly at the
  process boundary (log and stop), not silently continue on stale state.
- **Model inference fails or times out.** The scheduler falls back to
  deterministic demand-aware advice, subject to the timing and priority rules;
  the deterministic layer never depends on the model succeeding.
- **Emergency detected while a phase is mid-transition.** The scheduler
  completes the committed yellow/all-red sequence and serves the already-selected
  green. If an emergency remains on another approach, it is prioritised subject
  to the current minimum green and additional clearance. The opening-green
  counting convention and deferred response require further verification before
  field deployment.

## Dashboard data source

The dashboard does not attach to the control loop or TraCI directly. The control
loop writes a record per tick to the logged state store (JSON-lines or SQLite),
and the internal FastAPI relay exposes that state through `/api/*` snapshot
endpoints plus a WebSocket stream. The Next.js SPA renders
the latest state from that internal app boundary, keeping SUMO, PyTorch, and
scheduler dependencies on the Python side while the browser receives only
serialized telemetry and reports.
