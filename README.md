# MaHanya

Priority-aware intelligent traffic control for a simulated Sapon Under-bridge Junction.

> **Status: implemented.** `api/` (SUMO simulation, transformer model, rule-based
> scheduler, FastAPI relay, Typer CLI) and `web/` (Next.js dashboard) are both
> built per [Architecture](docs/ARCHITECTURE.md); see [How to run it](#how-to-run-it)
> below.

## Background

Most road junctions in growing Nigerian cities, Zaria, Kaduna, Abuja among them,
run on fixed-time traffic signal plans: green time is allocated on a predetermined
schedule regardless of actual demand. This wastes green time on light directions,
adds avoidable delay on heavy ones, and gives emergency vehicles no way to get
priority through the junction.

MaHanya uses a SUMO simulation, a lightweight Transformer Encoder and
demand-aware traffic-warden advice. A deterministic scheduler validates requests
and controls applied signal phases. The dashboard supports automatic control,
manual green requests and recording of operator decisions.

This is an Ahmadu Bello University final-year project based on the
**Sapon Under-bridge Junction, Abeokuta**. Research-informed synthetic counts
provide the current calibration while a field survey remains outstanding.

## What it does

1. Fits the research-informed synthetic traffic counts (peak and off-peak) to a statistical arrival
   distribution.
2. Uses that distribution to calibrate a SUMO microscopic simulation of the
   junction.
3. Trains a lightweight Transformer Encoder on simulated traffic-state sequences
   to recommend signal phases.
4. Combines demand-aware advice, learned recommendations and operator requests
   with deterministic scheduling constraints.
5. Evaluates the selected controller against fixed-time plans using identical
   offered vehicle journeys and independent arrival schedules.
6. Shows applied phases, priority events, recommendations and recorded evaluation
   results on a dashboard that can collect operator labels for further training.

## Selected controller and results

The implemented demand-aware automatic controller uses the reproduced Transformer
checkpoint with demand-aware advice and the priority scheduler. Four independent
paired schedules per period were evaluated across seven controller variants.

| Metric | Peak fixed 20 s | Peak MaHanya | Off-peak fixed 20 s | Off-peak MaHanya |
| --- | ---: | ---: | ---: | ---: |
| Mean waiting + insertion delay (s) | 238.99 | 151.37 | 62.52 | 14.87 |
| Emergency journey time (s) | 130.58 | 71.13 | 74.66 | 29.20 |

All offered journeys completed in the selected evaluation, with zero recorded
collisions or teleports. Teacher-only and experimental retraining comparisons
show that demand-aware rules account for most of the observed benefit. The full
results include queue lengths, throughput, stronger fixed-time baselines and
limitations in [Control assessment](docs/CONTROL_ASSESSMENT.md).

Read the full details in the docs:

- **[Product Spec](docs/PRODUCT_SPEC.md)**: problem, goals, requirements,
  non-goals, success criteria.
- **[Product Flow](docs/PRODUCT_FLOW.md)**: the end-to-end pipeline, from synthetic traffic
  counts to dashboard, including the runtime control loop.
- **[Architecture](docs/ARCHITECTURE.md)**: the technical design, tech-stack
  choices and justification, data contracts, and module boundaries.
- **[Project Synopsis](docs/PROJECT_SYNOPSIS.docx)**: the original university
  project synopsis this repo is based on.
- **[Project Writing Guidelines](docs/Project_Writing_Guideline.md)**:
  formatting rules for the final project write-up
  (`docs/PROJECT_SUBMISSION_FINAL.docx`), not for code.
- **Final submission:** [Word document](docs/PROJECT_SUBMISSION_FINAL.docx) and
  [PDF](docs/PROJECT_SUBMISSION_FINAL.pdf). These are the authoritative
  combined submission. The individual chapter documents are earlier drafts.
- **[Control assessment](docs/CONTROL_ASSESSMENT.md)**: measured experimental
  comparisons, dataset diagnostics and paired evaluation evidence.

## Tech stack

Python + web: SUMO + TraCI for simulation, PyTorch for the transformer encoder,
`scipy.stats` for distribution fitting, FastAPI for the internal `/api/*` simulation relay,
Typer for the CLI, and a Next.js SPA static export with Shadcn UI for the
`/*` dashboard. See [Architecture](docs/ARCHITECTURE.md#tech-stack) for the full
reasoning. Dependency and environment management uses [`uv`](https://docs.astral.sh/uv/)
for the `api/` Python toolchain and [`pnpm`](https://pnpm.io/) for the
`web/` JS/TS toolchain.

## Repo layout

```
mvp-mahanya/
├── README.md
├── CLAUDE.md
├── AGENTS.md
├── docs/
│   ├── PRODUCT_SPEC.md
│   ├── PRODUCT_FLOW.md
│   ├── ARCHITECTURE.md
│   ├── CONTROL_ASSESSMENT.md
│   ├── WARDEN_RESULTS.json
│   ├── PROJECT_SUBMISSION_FINAL.docx
│   └── PROJECT_SUBMISSION_FINAL.pdf
├── api/          # Python: sim/model/scheduler + internal FastAPI relay + CLI
└── web/          # Next.js SPA dashboard
```

Two independent, self-contained projects, per
[Architecture](docs/ARCHITECTURE.md#proposed-source-layout): `api/` (own
`pyproject.toml`, with `mahanya`, `core`, `routes`, and `cli` under
`api/src`) for the simulation/model/scheduler internals, the internal FastAPI
relay, and the Typer CLI; and `web/` (own `package.json`, Next.js source
under `web/src`) for the SPA dashboard.

## How to run it

Requires SUMO installed and `SUMO_HOME` set (`apt-get install sumo
sumo-tools`).

```sh
# api/ - from inside api/
uv sync --extra dev
uv run python scripts/submission_evidence.py          # reproduce calibration and selected checkpoint
uv run python scripts/warden_evidence.py              # reproduce the paired controller comparison
uv run mahanya serve-api                               # FastAPI relay on :8000
uv run pytest                                          # full test suite

# web/ - from inside web/, in another terminal
pnpm install
pnpm dev                                               # dashboard on :3000, talks to :8000
pnpm test && pnpm test:e2e                             # vitest + Playwright
```

A synthetic placeholder field-count CSV
(`api/data/raw/sapon_traffic_counts.csv`) stands in for a real Sapon
Under-bridge Junction survey; swapping it in is a drop-in file replacement.
Straight and turning routes use assumed 60% / 20% / 20% shares, not measured
turning movements. Dashboard and CLI runs record per-tick state and decisions
in local SQLite; see [Run recordings](docs/ARCHITECTURE.md#run-recording-and-observability)
for live queries and operator-label export. See [traffic data provenance](docs/PRODUCT_FLOW.md#traffic-data-provenance)
for the synthetic calibration assumptions and [control assessment](docs/CONTROL_ASSESSMENT.md)
for paired evaluation results.

## Prior art

An earlier rough prototype (`aitrafix`) explored the same problem space with a
`RandomForestClassifier` standing in for the transformer and no rule-based
scheduler. It's been retired in favor of this more rigorous plan; the ideas worth
keeping from it are called out in [Architecture](docs/ARCHITECTURE.md#migration-notes-from-aitrafix).

## License

MIT. Author: Abdulazeez Jimoh.
