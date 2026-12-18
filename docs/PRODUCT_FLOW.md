# MaHanya: Product Flow

This document describes the end-to-end flow of data and control through MaHanya:
from a field traffic count to a dashboard on someone's screen. For *what* the
system must do, see [Product Spec](PRODUCT_SPEC.md). For *how* it's built, see
[Architecture](ARCHITECTURE.md).

## Pipeline overview

```mermaid
flowchart LR
    A[Field data collection\nSapon Under-bridge Junction] --> B[Distribution fitting\nscipy.stats]
    B --> C[SUMO calibration\nnetedit + TraCI]
    C --> D[Sequence generation\nlabelled traffic-state sequences]
    D --> E[Model training\nlightweight Transformer Encoder]
    E --> F[Runtime control loop]
    C --> F
    F --> G[Evaluation vs.\nfixed-time baseline]
    F --> I["Internal FastAPI relay\n/api/*"]
    I --> H["Next.js dashboard\n/*"]
    G --> I
    G --> H
```

## Stage-by-stage

### 1. Field data collection
- **Input:** manual/observed vehicle counts at the Sapon Under-bridge Junction,
  per direction, across peak and off-peak sessions.
- **Output:** raw count records (timestamped, per direction, per period).
- **Tooling:** manual data entry / CSV.
- **Owner:** offline, one-time (per calibration cycle) field work, not a
  runtime component.

### 2. Distribution fitting
- **Input:** raw count records from stage 1.
- **Output:** fitted distribution family + parameters (e.g. Poisson λ per
  direction/period, or negative binomial parameters if arrivals are
  over-dispersed) plus goodness-of-fit results.
- **Tooling:** `scipy.stats`.
- **Owner:** offline batch step.

### 3. SUMO calibration
- **Input:** fitted distribution parameters; junction geometry authored in
  `netedit`.
- **Output:** a calibrated multi-phase SUMO scenario (`.net.xml`, `.rou.xml`,
  `.sumocfg`) whose vehicle-insertion process matches the fitted real-world
  arrival pattern.
- **Tooling:** `netedit` (network geometry, human-authored, checked in as data)
  + a route-generation step driven by the fitted parameters.
- **Owner:** offline batch step, re-run whenever calibration data changes.

### 4. Sequence generation
- **Input:** the calibrated SUMO scenario and optional archived operator selections.
- **Output:** labelled time-series traffic-state sequences (per-direction
  counts, queue length, waiting time, emergency flags, signal phase, elapsed
  phase time) suitable for supervised training.
- **Tooling:** TraCI-driven simulation runs with warden-inspired advice, or
  archived explicit operator selections exported to Parquet. Advisory datasets
  include the observation's run identifier and requested green phase.
- **Owner:** offline batch step.

### 5. Model training
- **Input:** labelled sequences from stage 4.
- **Output:** a trained lightweight Transformer Encoder that maps a window of
  traffic state to a recommended signal phase.
- **Tooling:** PyTorch. Advisory windows include the labelled current observation
  and are divided into training and validation by complete run.
- **Owner:** offline batch step; produces a versioned model artifact.

### 6. Runtime control loop
The live loop that actually drives a simulated junction. See the detailed
diagram below. Consumes the calibrated SUMO scenario (stage 3) and the trained
model (stage 5); produces a live decision log. Demand-aware advice helps clear
idle approaches and allocate service to competing queues. A dashboard
operator can request a green while recording a human-labelled session. Every
request follows the same timing, fairness and priority scheduler rules.

### 7. Evaluation vs. fixed-time baseline
- **Input:** the same calibrated scenarios, run once under the runtime control
  loop and once under a fixed-time baseline controller.
- **Output:** comparative metrics: average waiting time, queue length,
  throughput, priority-vehicle response time.
- **Tooling:** a metrics module operating on logged run data.
- **Owner:** offline batch step, re-run per evaluation cycle.

### 8. Dashboard
- **Input:** the live decision log from stage 6, and evaluation reports from
  stage 7.
- **Output:** a real-time-ish view of junction state, active phase, priority
  events, and the model's recommendation vs. the scheduler's actual decision;
  plus evaluation results and the traffic-warden controls.
- **Tooling:** Next.js SPA static export with Shadcn UI, reading snapshots and
  realtime telemetry from the internal FastAPI relay under `/api/*` (see
  [Architecture](ARCHITECTURE.md#internal-api-and-dashboard) for the process boundary).

## Runtime control loop (detail)

```mermaid
flowchart TD
    Observe[Observe: read traffic state via TraCI] --> Emergency{Emergency vehicle\ndetected?}
    Emergency -- yes --> Preempt[Pre-empt: force safe green\nfor priority approach]
    Preempt --> Apply
    Emergency -- no --> Predict[Predict: transformer recommends\na phase]
    Predict --> Validate[Validate: scheduler checks\nmin/max green, transitions,\nanti-starvation]
    Validate --> Apply[Apply: set phase via TraCI]
    Apply --> Log[Log: state + decision + reason code]
    Log --> Observe
```

Emergency pre-emption is a short-circuit: it bypasses the model entirely and
goes straight to a rule-determined safe state. In all other ticks, the model's
recommendation is advisory; the scheduler is free to hold, delay, or override
it, and every such decision is logged with a reason code (e.g.
`emergency_preempt`, `min_green_hold`, `anti_starvation_force`,
`model_accepted`).

## Data lineage

| Artifact | Produced by | Consumed by |
|---|---|---|
| Raw count records (CSV) | Field data collection | Distribution fitting |
| Fitted distribution parameters | Distribution fitting | SUMO calibration |
| Calibrated scenario (`.net.xml`/`.rou.xml`/`.sumocfg`) | SUMO calibration (+ `netedit`) | Sequence generation, runtime control loop, evaluation |
| Labelled sequences (Parquet) | Sequence generation | Model training |
| Trained model weights | Model training | Runtime control loop |
| Runtime decision log (JSON-lines) | Runtime control loop | Offline inspection; dashboard retains a bounded in-memory decision view |
| Run-scoped tick archive (SQLite) | Dashboard or CLI scenario run | Live run/tick queries and JSONL export for later review and data preparation |
| Evaluation report | Evaluation | internal FastAPI relay, dashboard |

## Failure and fallback behavior

The runtime control loop is safety-critical, so failure modes are handled
explicitly rather than left to crash:

- **TraCI disconnects mid-run.** The control loop must fail loudly at the
  process boundary (log and stop), not silently continue on stale state.
- **Model inference fails or times out.** The scheduler must fall back to a
  safe default phase (e.g. hold current phase until minimum/maximum green
  rules force a change) rather than blocking on or propagating the failure;
  the deterministic layer never depends on the model succeeding.
- **Emergency detected while a phase is mid-transition.** Pre-emption still
  takes effect at the next legal transition point; it does not skip a
  yellow/all-red clearance interval, since that would itself be unsafe.

## Dashboard data source

The dashboard does not attach to the control loop or TraCI directly. The control
loop writes a record per tick to the logged state store (JSON-lines or SQLite),
and the internal FastAPI relay exposes that state through `/api/*` snapshot
endpoints plus a WebSocket or Server-Sent Events stream. The Next.js SPA renders
the latest state from that internal app boundary, keeping SUMO, PyTorch, and
scheduler dependencies on the Python side while the browser receives only
serialized telemetry and reports.
