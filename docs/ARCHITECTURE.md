# MaHanya: Architecture

## Scope

This is the technical design reference: justified technology choices, component
boundaries, data contracts, and how the pieces fit together. It is not a
restatement of the [Product Spec](PRODUCT_SPEC.md) or [Product Flow](PRODUCT_FLOW.md);
read those first for *what* and *why*; this document is *how*.

`api/` and `web/` are both implemented. This document specifies the
source layout and component design they were built against, and remains the
reference for how the pieces fit together.

## System context

```mermaid
flowchart LR
    NetEdit["NetEdit\n(human-authored junction geometry)"] --> Repo[(Checked-in\nSUMO scenario files)]
    Repo --> SimBackend["FastAPI simulation backend\n(TraCI + scheduler + PyTorch inference)"]
    SUMO["SUMO simulator process"] <--> SimBackend
    SimBackend --> Log[(Decision log)]
    SimBackend <--> Web["Next.js SPA export\n(Shadcn UI dashboard at /*)"]
    Log --> Eval["Evaluation module"]
    Eval --> Report[(Evaluation report)]
    Report --> Web
    User(("Dashboard user")) --> Web
```

The checked-in SUMO plain network files are rebuilt with `api/scripts/build_network.py` and NetConvert. NetEdit supports geometry inspection. Calibration generates the route and scenario files from fitted arrival rates. The network, routes and scenario files are checked in.

## Actors and use cases

```mermaid
flowchart LR
    Operator["Traffic Operator"]
    Emergency["Emergency Vehicle"]

    subgraph MaHanya
        direction TB
        Monitor(["Monitor live junction state"])
        Log(["View decision log (reason codes)"])
        Eval(["Run evaluation vs. fixed-time baseline"])
        Manual(["Request a green as a traffic warden"])
        Recommend(["Recommend signal phase (model)"])
        Validate(["Validate & apply signal decision (scheduler)"])
        Preempt(["Receive priority pre-emption"])
    end

    Operator --> Monitor
    Operator --> Log
    Operator --> Eval
    Operator --> Manual
    Manual --> Validate
    Emergency --> Preempt
    Recommend -. include .-> Validate
    Preempt -. "extend (short-circuits the model)" .-> Validate
```

A traffic operator monitors live junction state, the scheduler's decision log,
and evaluation results through the dashboard, while an emergency vehicle
detected by the simulation triggers pre-emption directly, short-circuiting the
model's own automatic phase-recommendation path. Both paths converge on a
single use case, "Validate & apply signal decision," which is the scheduler's
rule engine and the only path by which any signal state is ever actually
applied. Manual requests and demand-aware automatic advice also converge on
this scheduler. The operator's observations and requested phases are
persisted separately from the model outputs and applied phases, allowing
human-labelled simulation sequences to be exported for training. See
[Run recording](#run-recording-and-observability) for the command and export contracts.

## Tech stack

| Concern | Choice | Why |
|---|---|---|
| Language | Python 3.13 | Pinned in `api/.python-version`; the recorded experiments used Python 3.13.15. |
| Python env / dependency manager | **uv** | Standing project convention for Python toolchains; used for FastAPI, PyTorch, TraCI, data, evaluation, and tests. |
| Web toolchain | Next.js configured for static SPA export, managed with `pnpm` | Provides a modern TypeScript/React UI while still producing static assets served at `/*`; `web/` is a fully self-contained Next.js project with its own `package.json` and `web/src` source tree. |
| Raw data storage | CSV for arrival counts; Parquet for generated training sequences | The synthetic count dataset is auditable and replaceable by field counts. Generated time series and operator labels use Parquet. |
| Distribution fitting | `scipy.stats` (Poisson, negative binomial) with descriptive chi-square goodness-of-fit | Poisson is the standard first choice for independent, low-to-moderate-volume arrivals; negative binomial is the documented fallback when arrivals are over-dispersed. Both are directly supported by `scipy.stats`. |
| Microsimulation | SUMO + TraCI (`traci`, `sumolib`) | Directly mandated by the project synopsis; SUMO is the de facto open-source standard for microscopic traffic simulation with a mature Python control API. |
| Junction geometry | NetConvert, NetEdit and plain XML | The build script constructs the checked-in simplified network; NetEdit supports inspection. |
| Schemas / config | pydantic v2 + `pydantic-settings` | Continues the pattern from the retired `aitrafix` prototype's `types.py`, which already modeled per-direction traffic state cleanly. |
| Model | PyTorch, a small custom `nn.TransformerEncoder` | The synopsis specifically calls for a "lightweight Transformer Encoder": a small number of layers/heads (roughly 2-4 layers, 2-4 heads, small `d_model`) over an engineered per-timestep feature vector, following the pattern in recent lightweight transformer-based signal-control literature. This explicitly replaces the retired prototype's `RandomForestClassifier` placeholder. |
| Scheduler | Plain deterministic Python (no FSM library) | The rule set (min/max green, transitions, anti-starvation, pre-emption) covers a small, fixed number of states and rules for a single junction. Plain, exhaustively-unit-testable code is more transparent and auditable here than introducing a general FSM library (e.g. `transitions`) for marginal benefit. |
| CLI | Typer | Provides a typed, testable Python CLI for simulation/data/model/internal relay commands with minimal ceremony and good help output. |
| Evaluation | A custom metrics module (waiting time, queue length, throughput, priority response time) | These are standard traffic-engineering metrics with no off-the-shelf library that meaningfully saves effort here; computing them from logged TraCI state is straightforward. |
| Internal web relay | FastAPI + WebSockets | The backend owns the SUMO process and TraCI connection, exposes dashboard-only scenario controls, and relays simulation ticks, model recommendations, scheduler decisions, and evaluation metrics through internal `/api/*` routes. |
| Web | Next.js (SPA static export) + Shadcn UI | Owns the dashboard mounted at `/*`, giving it a componentized React UI, typed UI data shapes, and polished accessible primitives while keeping deployment simple through static export. |
| Testing | `pytest` | Standard; scheduler rules are pure functions and the highest-value unit-test target. |
| Lint / type-check | `ruff`, `mypy --strict` + `pydantic.mypy` plugin | Continues the configuration already present in the retired prototype's `pyproject.toml`. |

### Dependency management

Python dependencies and the virtual environment for `api/` are managed with
**uv** (`uv sync`, `uv run`, a committed `uv.lock` inside `api/`). The retired
prototype used PDM with a `[[tool.pdm.source]]` entry to pull a CPU-only
PyTorch wheel index; `api/pyproject.toml` uses the `uv` equivalent: a
`[[tool.uv.index]]` entry naming the PyTorch CPU wheel index, combined with a
`[tool.uv.sources]` entry pinning `torch` to it.

`api/` and `web/` are independent, self-contained projects, each with its own
manifest and no shared root manifest: `api/pyproject.toml` for Python
packaging/tooling, `web/package.json` for JS/TS scripts/dependencies. Next.js
source lives in `web/src`, and Next.js must be configured for SPA/static
export (`output: "export"`) so the built dashboard is deployable as static
files. Runtime simulation state does not live in the static bundle; it is
requested from the internal FastAPI backend under `/api/*` and streamed from
FastAPI over WebSockets under `/api/*`.

### Structure review notes

This layout is intentional, but it has a few implementation constraints:

- The Python side follows the PyPA-recommended `src/` layout, nested inside
  `api/`: importable packages (`mahanya`, `core`, `routes`, and `cli`) live
  under `api/src/`, separate from `api/`'s own tooling files and tests.
- `web/` is a normal, self-contained Next.js project: `next` runs natively
  from within `web/` against its own `package.json`, with Next-specific
  config files (`next.config.ts`, `tsconfig.json`) at `web/`'s root and app
  source under `web/src`. `web/` must not define a conflicting `app/` or
  `pages/` tree outside `web/src` that would confuse ownership.
- The FastAPI app should include routers from `routes/` with a single `/api`
  prefix at the app boundary (`core/app.py`) rather than duplicating `/api` in
  every route module.
- The Typer CLI should be exposed through `api/pyproject.toml` console-script
  metadata that points to `cli.main:app`, while implementation code remains in
  `api/src/cli`.
- The `api/`/`web/` split maps to independently deployable units and
  independent toolchains (`uv` vs `pnpm`): each can be built, tested, and
  containerized without reaching outside its own folder. The Typer CLI's
  `build-web` subcommand is the one deliberate exception: it shells out
  across the boundary using `pnpm run build` to trigger the
  Next.js static export from the Python CLI.
- The dashboard is built exclusively from Shadcn UI components and the
  variants they expose, styled through Shadcn's theme tokens (e.g.
  `text-foreground`, `bg-background`, `border`) rather than ad hoc colors,
  custom CSS classes, or one-off inline styles.

## Component breakdown

The implementation is split into two top-level, self-contained projects:
`api/` (where `mahanya` owns simulation, model, scheduler, data, schemas, and
evaluation internals; `core` and `routes` own the internal FastAPI relay; and
`cli` owns the Typer CLI, all under `api/src/`) and `web/`, which owns the
Next.js SPA source under `web/src` (see
[Proposed source layout](#proposed-source-layout)).

- **`schemas`**: shared data contracts (see [Data contracts](#data-contracts)
  below). No other module's dependency; every other module depends on this one.
- **`data`**: ingests arrival-count CSVs, fits statistical distributions,
  generates labelled sequences, archives runs and exports operator labels.
- **`sumo`**: a thin TraCI client (connect, step, read state, set phase) and a
  translator from raw SUMO state into the `schemas` traffic-state contract.
  Owns all direct TraCI/SUMO interaction so nothing else needs to know TraCI's
  API shape.
- **`model`**: feature engineering, the transformer encoder definition,
  training loop, and inference. Depends only on `schemas`.
- **`scheduler`**: the demand-aware advisor, deterministic rule engine (min/max green, transitions,
  anti-starvation, pre-emption) and the orchestration of one control-loop tick
  (observe → predict → validate → apply → log). Depends only on `schemas`, and
  calls into `sumo` and `model` through their public interfaces rather than
  reaching into their internals.
- **`core`**: the FastAPI app factory (`core/app.py`) and shared
  settings/dependency-injection callables (`core/deps.py`) under
  `api/src/core`. `core/app.py` constructs the app and includes routers from
  `routes/` under a single `/api` prefix. Does not implement traffic-control
  policy.
- **`routes`**: resource-specific FastAPI routers under `api/src/routes`
  (`scenarios`, `controls`, `snapshots`, `streams`, `runs`): `/api/*` scenario
  lifecycle endpoints, run/pause/step/reset and manual green-request controls, health/config endpoints,
  current-state and decision-log queries, and the realtime relay that streams
  simulation ticks to clients. Each depends on `mahanya` for domain logic and
  on `core.deps` (only) for shared dependency callables/settings, never on
  `core.app`, since `core.app` is what imports and includes these routers;
  depending the other way would create a circular import at startup. None
  implement traffic-control policy themselves; they call `mahanya` services
  and serialize the outputs.
- **`evaluation`**: a fixed-time baseline controller plus the metrics module
  (waiting time, queue length, throughput, priority response time), run against
  logged data from both controllers.
- **`web`**: the Next.js static-export SPA under `web/src`, built
  exclusively from Shadcn UI components/variants and Shadcn theme tokens. It
  owns the dashboard at `/*`, rendering the live simulation, control panels,
  decision explanations, and evaluation charts by consuming internal FastAPI
  snapshot endpoints and realtime streams under `/api/*`.
- **`cli`**: the Typer CLI under `api/src/cli`, exposing the pipeline stages
  (fit distribution, calibrate, generate sequences, generate-warden, export-warden,
  export-run, train, run, evaluate, serve-api, build-web) as subcommands, replacing the retired prototype's ad
  hoc `demo/main.py` train/sim split. `build-web` is the one command that
  crosses the `api/`/`web/` boundary, shelling out to `web/`'s own build
  script.

### Module dependency direction

```mermaid
flowchart TD
    schemas[schemas] 
    sumo[sumo] --> schemas
    model[model] --> schemas
    scheduler[scheduler] --> schemas
    scheduler --> sumo
    scheduler --> model
    evaluation[evaluation] --> schemas
    evaluation --> sumo
    coreApp["core.app"] --> mahanya[mahanya]
    coreApp --> routes[routes]
    coreDeps["core.deps"] --> mahanya
    routes --> mahanya
    routes --> coreDeps
    cli[cli] --> mahanya
    cli --> coreApp
```

Within `mahanya`, `schemas` is the shared kernel; `sumo`, `model`, and
`evaluation` each depend on it but not on each other. `scheduler` is the only
`mahanya` module allowed to depend on both `sumo` and `model`, since
orchestrating a control-loop tick is its job. `core` and `routes` (together,
the former `api` package) depend on `mahanya`; `routes` also depends on
`core.deps` for shared dependency callables/settings, deliberately not on
`core.app`, which is what imports and includes `routes` to build the app, so
depending the other way would create a circular import. `cli` depends on
`mahanya` and `core.app` (to obtain the app instance for `serve-api`). `web`'s
relationship to the rest of the system is an HTTP boundary,
not a Python import; it talks only to the internal `/api/*` endpoints (see
[System context](#system-context)), never to Python internals directly.
This deliberately avoids the retired prototype's tight coupling, where
`helpers.py` (the SUMO driver) imported `traffic/__init__.py` (the controller)
directly, making the two impossible to test or evolve independently.

## Data contracts

The retired `aitrafix` prototype had a clean starting shape worth keeping and
extending, not discarding:

```python
# old: src/aitrafix/types.py
class TrafficDirection(Generic[T], BaseModel):
    north: T
    south: T
    east: T
    west: T

class TrafficModel(BaseModel):
    timestamp: str
    vehicles: TrafficDirection[int]
    emergency: TrafficDirection[int]
    light: TrafficDirection[Literal["red", "yellow", "green"]]
```

Implemented data contracts in `api/src/mahanya/schemas/traffic.py`:

- **`TrafficDirection[T]`**: kept as-is; it's a useful generic primitive for any
  per-direction value.
- **`TrafficState`**: run ID, observation tick, approach counts, queues,
  waiting-time sums, emergency flags, active phase, elapsed phase time and
  vehicle positions.
- **`PhaseRecommendation`** (new): the model's output: a recommended phase id
  plus a confidence/logit distribution over phases. Didn't exist in the old
  prototype, which conflated "model output" and "applied state."
- **`ManualRequest` / `ManualCommand`**: the viewed run and tick, requested
  green, timestamp, command ID and processing tick.
- **`SchedulerDecision`**: the model recommendation, demand-aware advice,
  active manual command, applied phase and reason code (`model_accepted`,
  `warden_accepted`, `manual_accepted`, `min_green_hold`,
  `anti_starvation_force`, `emergency_preempt`, ...). This is
  what makes every override auditable, per the [Product Spec](PRODUCT_SPEC.md#non-functional-requirements)
  requirement.

**Open assumption, flagged for revisit:** the retired prototype enumerated a
fixed 9-state phase space (one direction green, or its yellow, or all-red) for a
simple single-ring 4-leg junction. This is kept as the default assumption for
MaHanya's phase space unless the actual Sapon Under-bridge Junction geometry,
once surveyed, requires protected-turn phases (e.g. simultaneous
non-conflicting greens), which would expand both `PhaseRecommendation`'s output
space and the SUMO network's phase definitions. This should be confirmed once
the real junction layout is available, not assumed permanently. The current
simulation permits straight, left and right movements from each approach under
that approach's existing green; it does not grant simultaneous opposing greens.
The 60% straight / 20% left / 20% right route shares are placeholder assumptions,
not measured Sapon turning counts. No U-turns are modelled.

## Config strategy

A single `pydantic-settings`-based `Config` object, layered: in-code defaults →
an optional `config.yaml`/`.env` → CLI overrides. One config surface covers
simulation parameters (SUMO scenario paths, control interval), model
hyperparameters (sequence length, model dimensions), scheduler thresholds
(minimum/maximum green seconds, anti-starvation threshold, transition interval
lengths, demand-aware selection), and dashboard refresh interval, avoiding the retired prototype's
pattern of scattering magic numbers (e.g. hardcoded phase maps, a hardcoded
traffic-light id) across multiple classes.

## Selected automatic controller

The evaluated runtime configuration enables demand-aware advice and loads the reproduced `models/phase_recommender.pt` checkpoint. Competing approaches are ranked by queue length plus 0.25 times vehicle count plus capped approach waiting time divided by 80. When the current approach has cleared, a competing queue needs service, or a small waiting group meets the service criteria, the advisor may request another green. A learned recommendation can choose a demanded alternative scoring at least 85% of the leading candidate. The deterministic scheduler validates all requests.

Configured thresholds are 10 s nominal minimum green, 60 s normal maximum, 3 s yellow, 2 s all-red and 90 s anti-starvation. Emergency holding can exceed the ordinary maximum. An emergency detected during clearance does not retarget the committed transition. The selected green is served, and a still-detected conflicting emergency must wait for minimum green and further clearance. The first-green counting convention can request the initial change at tick 9 after nine applied one-second green steps. Startup timing and deferred emergency response require correction or verification before physical deployment.

The selected checkpoint was trained on scheduler-applied labels from one peak run with overlapping training and validation windows. The [paired evaluation](CONTROL_ASSESSMENT.md#selected-controller-and-results) supports selection of this implemented controller. The experimental run-split warden checkpoint was evaluated separately and its eight runs are archived evidence.

A deterministic one-second tick check of the existing scheduler illustrates the timing. A request for south initiates north yellow at tick 9. An east emergency detected from tick 10 leaves the committed sequence intact: all-red at tick 12, south green at tick 14, south yellow at tick 24, all-red at tick 27 and east green at tick 29. The emergency remains detected throughout this example.

## Testing strategy

- **Unit tests** for `scheduler` rules (pure functions, no I/O): the highest
  priority target since this is the safety-critical layer. Should exhaustively
  cover minimum/maximum green edge cases, transition sequencing, anti-starvation
  triggering, and pre-emption interrupting/resuming normal control.
- **Contract/shape tests** for `model`: verify input/output shapes and that
  inference never raises on well-formed input; explicitly not accuracy
  assertions (accuracy is an evaluation concern, not a unit-test concern).
- **One headless integration test** running a short scenario via `sumo` (not
  `sumo-gui`) end-to-end through the control loop, to catch integration
  regressions between `sumo`, `scheduler`, and `schemas`.
- Fixtures for synthetic `TrafficState` sequences live under
  `api/tests/fixtures/`, so scheduler and model tests don't depend on a
  running SUMO instance.

## Run recording and observability

Dashboard runs and `uv run mahanya run` create a unique run in the local SQLite
file `api/data/processed/runs.sqlite3`. Each completed simulation tick records the
observed traffic state, vehicle positions and dimensions, model recommendation
when present, and the scheduler's applied decision and reason. The write happens
after SUMO accepts the signal and advances. The existing
`api/data/processed/decision_log.jsonl` is retained; older JSONL entries are not
imported into the new database and may mix scenarios and repeated tick numbers.

The database includes a run ID, scenario, seed, start/end times, status, config,
model-loaded flag and hashes of the network, scenario, routes, checkpoint and
raw-count file as they existed at run start. The raw-count hash is a snapshot,
not proof those counts were used to produce the loaded scenario. A process crash
can leave a run marked `running`; inspect its last tick and end time rather than
assuming it is still active. The database is local, gitignored and is not a
backup. SQLite uses WAL; use SQLite's backup facility when copying an active DB.

While the relay is running, browse `http://127.0.0.1:8000/docs` or query:

- `GET /api/runs?limit=100&offset=0` — list runs, newest first.
- `GET /api/runs/{run_id}` — run details and input hashes.
- `GET /api/runs/{run_id}/ticks?after_tick=-1&limit=100` — ordered records;
  pass the last returned `state.tick` as `after_tick` for the next page. Limits
  are 1–500, and records can be queried while the run is active.

For offline inspection, from `api/`:

```powershell
uv run mahanya export-run <run_id> --output data/processed/my-run.jsonl
```

This creates the tick JSONL and a `.metadata.json` sidecar, and refuses to
overwrite either. Exporting an active run captures the records available during
the export; export again to a new filename for a later snapshot.

The records are simulated observations and **applied scheduler decisions**. They
are useful source data for future training and evaluation, but they are not
independent ground-truth labels or real Sapon field observations. Training consumes labelled Parquet sequences. Raw JSONL exports require
label preparation; the explicit warden export supplies advisory labels. Prepare and
validate labels, prevent overlapping runs from leaking across train/test splits,
and record the dataset version before using them for a model. The supplied field
counts and turning proportions are synthetic or assumed until surveyed.

### Traffic-warden selections

On the Live State dashboard, start a scenario (or select **New arrivals** to
start with a different simulation seed). Select North, South, East or West
in the Traffic warden card to request that approach's green. Reselect the
same approach to record an explicit hold preference. Copy the run ID for
later export using the card's button. The request
persists across ticks until another selection or **Resume automatic**.
The deterministic scheduler enforces timing, clearance, fairness and emergency
priority throughout. Pause and Step can be used for deliberate observations.

Each selection is archived as a distinct command, with its run ID, displayed
observation tick, next eligible processing tick, target phase and timestamp.
The tick record separately contains the model advice, demand-aware advice,
active manual request and actual scheduler decision. Explicit selections are
operator labels from a simulation session. Returning to automatic mode is
also recorded, with an empty requested phase.

The commands are available from `GET /api/runs/{run_id}/manual-commands`
and can be exported from completed or stopped runs:

```powershell
uv run mahanya export-warden RUN_ID_1 RUN_ID_2 --output data/processed/human-warden.parquet
uv run mahanya train --sequences-path data/processed/human-warden.parquet --checkpoint-path models/human-warden.pt
```

Explicit operator choices are labelled at the observation the operator saw.
Use `--include-held` when repeated held preferences are appropriate for the
training objective; these are identified as derived operator labels.
Full-run splitting and current-inclusive sequence windows keep independent
advisory training and validation runs separate. Collect sufficiently many
varied sessions to cover ordinary decisions, transitions, sustained queues
and small arriving groups.

For simulated teacher labels, use:

```powershell
uv run mahanya generate-warden --seed 3001 --seed 3002 --seed 3003 --seed 3004 --output data/processed/synthetic-warden.parquet
```

Synthetic teacher requests and human selections carry distinct label-source
values in their exported data.

<a id="dashboard"></a>
<a id="api-and-dashboard"></a>

## Internal API and dashboard

FastAPI is an internal process boundary between simulation/control and
presentation, not a public third-party API surface. It starts or attaches to
SUMO through the `sumo` module, advances the scheduler's control loop, persists
per-tick decision records, and relays each tick to the web app. All FastAPI
routes are mounted under `/api/*` for the bundled web app; the preferred live
channel is WebSockets for read-only state and decision telemetry, with HTTP
requests for controls. Internal endpoints under `/api/*`
cover scenario discovery, run/pause/step/reset commands, current state
snapshots, historical decisions, operator command archives, live evaluation
and recorded paired-evaluation reports. The paired evidence is served by
`GET /api/snapshots/{scenario_id}/paired-evaluation` from
`docs/WARDEN_RESULTS.json`.

The dashboard is a Next.js app in `web/src`, built exclusively from Shadcn UI
components/variants and Shadcn theme tokens, and configured for SPA/static
export. It owns `/*`, while the internal FastAPI relay owns `/api/*`. The exported assets are intentionally dumb/static: they do not embed a
simulation engine and do not talk directly to TraCI. All simulation state flows
through the internal FastAPI relay, which keeps the SUMO process, PyTorch model,
and scheduler on
the Python side where their dependencies are native. See [Product Flow](PRODUCT_FLOW.md#dashboard-data-source)
for the operational view of this.

## Execution model

This is simulation-only; there is no "deployment" in a production sense, only
"how to run a scenario locally." A single scenario run involves: the SUMO
process (started via TraCI), the internal FastAPI relay in `api/` (serving
`/api/*` and relaying state), and the Next.js SPA in `web/` (serving `/*`
and rendering the dashboard from FastAPI data). For development, run FastAPI
through the Typer CLI (from within `api/`, via `uv run`) and run the Next.js
dev server through `web/`'s own `package.json` scripts (run from within
`web/`). For a simple local demo, build the Next.js SPA export from `web/`
and serve it as static files at `/*` while proxying or mounting FastAPI only
at `/api/*`.

## Proposed source layout

Implemented as documented below (kept as "proposed" in the heading only for
link stability with other docs that reference `#proposed-source-layout`).

```
api/                                # Python service: sim/model/scheduler + internal relay + CLI
├── pyproject.toml                  # Python metadata, uv config, [project.scripts] -> cli.main:app
├── .python-version                 # pins the Python version for this project
├── src/
│   ├── mahanya/
│   │   ├── __init__.py
│   │   ├── config.py                  # pydantic-settings Config: paths, sim params, hyperparams, thresholds
│   │   ├── schemas/
│   │   │   ├── __init__.py
│   │   │   └── traffic.py              # TrafficDirection[T], TrafficState, PhaseRecommendation, SchedulerDecision
│   │   ├── data/
│   │   │   ├── ingest.py                # load raw field-count CSVs
│   │   │   ├── distribution_fit.py      # scipy.stats fitting (Poisson/NB) + goodness-of-fit
│   │   │   ├── sequence_gen.py          # Generate labelled sequences (Parquet)
│   │   │   ├── run_store.py             # SQLite run/tick and command archive
│   │   │   └── warden_export.py         # Operator-labelled sequence export
│   │   ├── sumo/
│   │   │   ├── network/                 # generated SUMO network, route and scenario data
│   │   │   ├── traci_client.py          # thin TraCI wrapper: connect/step/get-state/set-phase
│   │   │   └── state_extractor.py       # SUMO state -> TrafficState
│   │   ├── model/
│   │   │   ├── features.py              # per-timestep feature engineering
│   │   │   ├── transformer.py           # lightweight nn.TransformerEncoder definition
│   │   │   ├── train.py                 # training loop, checkpointing
│   │   │   └── infer.py                 # load model, produce PhaseRecommendation
│   │   ├── scheduler/
│   │   │   ├── rules.py                 # min/max green, transitions, anti-starvation, pre-emption
│   │   │   ├── warden.py                # demand-aware advice
│   │   │   └── controller.py            # one control-loop tick: observe -> predict -> validate -> apply -> log
│   │   └── evaluation/
│   │       ├── baseline.py              # fixed-time baseline controller
│   │       └── metrics.py               # waiting time, queue length, throughput, priority response time
│   ├── core/
│   │   ├── __init__.py
│   │   ├── app.py                   # FastAPI app factory; includes routers under a single /api prefix
│   │   ├── deps.py                  # shared settings/dependency-injection used by routes
│   │   └── simulation.py            # live scenario sessions
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── scenarios.py             # scenario discovery/lifecycle
│   │   ├── controls.py              # lifecycle and operator phase requests
│   │   ├── runs.py                  # run archive and manual commands
│   │   ├── snapshots.py             # state, decision and evaluation queries
│   │   └── streams.py               # /api/* WebSocket simulation relay
│   └── cli/
│       ├── __init__.py
│       └── main.py                  # Typer app: fit, calibrate, generate, train, run, evaluate, serve-api, build-web
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
├── data/                            # tracked raw counts; gitignored generated datasets
└── models/                          # gitignored: trained model artifacts
web/                                 # JS/TS service: Next.js SPA dashboard, fully self-contained
├── package.json
├── next.config.ts                  # output: "export"
├── tsconfig.json
└── src/
    ├── app/                         # Next.js SPA routes mounted at /*
    ├── components/                  # Shadcn-based UI components
    └── lib/                         # internal relay client, stream client, shared UI types
```

## Migration notes from aitrafix

**Kept (as inspiration, not verbatim code; the old code is deleted):**
- The `TrafficDirection[T]` / `TrafficModel` pydantic shape, extended into
  `TrafficState`.
- The general pattern of a thin TraCI wrapper translating SUMO state into a
  typed schema.
- Per-tick JSON logging, evolved from one big end-of-run blob into
  per-line JSON-lines records.

**Discarded:**
- The `RandomForestClassifier` placeholder: the synopsis calls for a
  transformer encoder, not a random forest.
- The duplicated `TrafficController` / `VehicleCounter` classes (near-identical
  code with no clear reason for the split).
- The fixed 9-state enumeration treated as the *only possible* phase space
  (kept as a documented default assumption instead, see
  [Data contracts](#data-contracts)).
- The `"manual"` `input()`-driven control mode in `SUMOTrafficSimulation.run`:
  useful for early prototyping, not part of the evaluated system.
- PDM as the dependency manager, in favor of `uv` for Python (`api/`) and `pnpm` for the JS/TS toolchain (`web/`).

## Not yet built

No CI workflow exists yet. `api/` (`uv run pytest`) and `web/` (`pnpm test`,
`pnpm test:e2e`) both have test suites a workflow could run; it just hasn't
been requested or set up.

## References

The literature cited in the underlying project synopsis, tied to the specific
design decisions above they ground:

- Vaswani, A., Shazeer, N., Parmar, N., Uszkoreit, J., Jones, L., Gomez, A. N.,
  Kaiser, L., & Polosukhin, I. (2017). Attention is all you need. *Advances in
  Neural Information Processing Systems*, 30, 5998-6008. The foundational
  Transformer architecture; underlies choosing a `nn.TransformerEncoder` (see
  [Tech stack](#tech-stack): Model) over the retired prototype's RandomForest
  placeholder.
- Zhao, R., Hu, H., Li, Y., Fan, Y., Gao, F., & Gao, Z. (2024). Sequence
  decision transformer for adaptive traffic signal control. *Sensors*,
  24(19), 6202. The synopsis's own precedent for treating a window of
  traffic-state sequences as input to a transformer-based phase recommender;
  directly motivates the `model` component's design (see
  [Component breakdown](#component-breakdown) and [Data contracts](#data-contracts)).
- Lopez, P. A., Behrisch, M., Bieker-Walz, L., Erdmann, J., Flötteröd, Y. P.,
  Hilbrich, R., Lücken, L., Rummel, J., Wagner, P., & Wießner, E. (2018).
  Microscopic traffic simulation using SUMO. In *2018 21st International
  Conference on Intelligent Transportation Systems (ITSC)* (pp. 2575-2582).
  IEEE. The reference paper for SUMO itself; justifies SUMO + TraCI as the
  microsimulation choice (see [Tech stack](#tech-stack): Microsimulation) over
  building or adopting a different simulator.
- Abdulhai, B., Pringle, R., & Karakoulas, G. J. (2003). Reinforcement
  learning for true adaptive traffic signal control. *Journal of
  Transportation Engineering*, 129(3), 278-285. An early precedent for
  learned (rather than fixed-time) signal control validated in simulation;
  supports the overall approach of pairing a learned recommender with a
  deterministic safety layer rather than trusting a learned controller's
  output directly (see [Scope](#scope) and the `scheduler` component in
  [Component breakdown](#component-breakdown)).
- Python Packaging Authority. [*src layout vs flat layout*](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/). Supports keeping
  importable Python packages under `api/src/`, separate from `api/`'s own
  tooling files and tests (see [Dependency management](#dependency-management) and
  [Proposed source layout](#proposed-source-layout)).
- Python Packaging Authority. [*Creating and packaging command-line tools*](https://packaging.python.org/en/latest/guides/creating-command-line-tools/).
  Supports exposing the Typer application through `pyproject.toml` console
  scripts while keeping implementation under `api/src/cli` (see [Tech stack](#tech-stack): CLI).
- Next.js documentation. [*File-system conventions: src Directory*](https://nextjs.org/docs/pages/api-reference/file-conventions/src-folder) and [*next CLI*](https://nextjs.org/docs/pages/api-reference/cli/next).
  Grounds keeping web source/config under `web/src` as Next's own
  self-contained project, with `next` invoked natively from within `web/`
  (see [Structure review notes](#structure-review-notes)).
- Next.js documentation. [*Static Exports*](https://nextjs.org/docs/app/guides/static-exports). Grounds `output: "export"` for a
  static dashboard served at `/*` (see [Internal API and dashboard](#internal-api-and-dashboard)).
- FastAPI documentation. [*Bigger Applications - Multiple Files*](https://fastapi.tiangolo.com/tutorial/bigger-applications/). Grounds using
  routers (`core`/`routes`) and a single `/api` prefix at the internal
  application boundary (see [Internal API and dashboard](#internal-api-and-dashboard)).
- Typer documentation. [*Building a Package*](https://typer.tiangolo.com/tutorial/package/). Grounds keeping a packaged Typer
  app in `api/src/cli` and exposing it as the project CLI (see [Component breakdown](#component-breakdown)).
