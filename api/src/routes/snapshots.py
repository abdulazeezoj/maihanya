"""GET /api/snapshots/*: current-state, decision-log, and evaluation queries."""

from __future__ import annotations

import json
from pathlib import Path
from statistics import mean
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from core.deps import SessionRegistry, get_model, get_registry, get_settings
from mahanya.config import Config
from mahanya.evaluation import FixedTimeController, MetricsCollector, run_scenario
from mahanya.model.infer import ModelRecommender
from mahanya.scenarios import SCENARIO_CATALOG, get_scenario_def
from mahanya.scheduler import Controller
from mahanya.schemas import EvaluationMetrics, SchedulerDecision, TrafficState
from mahanya.sumo.traci_client import TraciClient

router = APIRouter(prefix="/snapshots", tags=["snapshots"])

#: Ticks to run for an on-demand evaluation comparison: short enough to
#: answer within one HTTP request, long enough to be a meaningful sample.
EVALUATION_TICKS = 900
PAIRED_EVIDENCE_PATH = Path(__file__).resolve().parents[3] / "docs" / "WARDEN_RESULTS.json"


def _check_known(scenario_id: str) -> None:
    if scenario_id not in SCENARIO_CATALOG:
        raise HTTPException(status_code=404, detail=f"unknown scenario {scenario_id!r}")


@router.get("/{scenario_id}/paired-evaluation")
def get_paired_evaluation(scenario_id: str) -> dict[str, Any] | None:
    """Summarise the versioned, completed-cohort evidence for the selected period."""
    _check_known(scenario_id)
    if not PAIRED_EVIDENCE_PATH.is_file():
        return None
    evidence = json.loads(PAIRED_EVIDENCE_PATH.read_text(encoding="utf-8-sig"))
    period = "offpeak" if scenario_id == "sapon-offpeak" else "peak"
    runs = [run for run in evidence["results"] if run["period"] == period]
    labels = {
        "fixed-time": "Fixed 20 s",
        "fixed30": "Fixed 30 s",
        "fixed40": "Fixed 40 s",
        "transformer": "Original Transformer",
        "automatic": "Demand-aware automatic",
        "automatic-warden-only": "Demand-aware teacher only",
        "automatic-retrained": "Demand-aware + retrained model",
    }
    rows = []
    for kind, label in labels.items():
        group = [run for run in runs if run["kind"] == kind]
        if not group:
            continue
        rows.append(
            {
                "kind": kind,
                "label": label,
                "runs": len(group),
                "delaySec": mean(run["trip_delay"] for run in group),
                "emergencyJourneySec": mean(run["emergency_duration"] for run in group),
                "meanQueue": mean(run["window"]["avg_queue_length"] for run in group),
                "throughputVehPerHour": mean(
                    run["window"]["throughput_veh_per_hour"] for run in group
                ),
                "offered": sum(run["offered"] for run in group),
                "completed": sum(run["complete"] for run in group),
                "teleports": sum(run["teleports"] for run in group),
                "collisions": sum(run["collisions"] for run in group),
            }
        )
    return {
        "scenarioId": scenario_id,
        "seeds": evidence["seeds"],
        "demandDurationSec": evidence["demand_duration_sec"],
        "maximumDrainHorizonSec": evidence["maximum_drain_horizon_sec"],
        "rows": rows,
    }


@router.get("/{scenario_id}/state")
def get_state(
    scenario_id: str, registry: SessionRegistry = Depends(get_registry)
) -> TrafficState | None:
    _check_known(scenario_id)
    return registry.get_or_create(scenario_id).latest_state()


@router.get("/{scenario_id}/decision")
def get_decision(
    scenario_id: str, registry: SessionRegistry = Depends(get_registry)
) -> SchedulerDecision | None:
    _check_known(scenario_id)
    return registry.get_or_create(scenario_id).latest_decision()


@router.get("/{scenario_id}/decisions")
def get_decision_log(
    scenario_id: str,
    limit: int = Query(default=100, le=500),
    registry: SessionRegistry = Depends(get_registry),
) -> list[SchedulerDecision]:
    _check_known(scenario_id)
    return registry.get_or_create(scenario_id).decision_log(limit)


@router.get("/{scenario_id}/evaluation")
def get_evaluation(
    scenario_id: str,
    settings: Config = Depends(get_settings),
    model: ModelRecommender | None = Depends(get_model),
) -> list[EvaluationMetrics]:
    """Run a short head-to-head: intelligent controller vs. fixed-time
    baseline, on identical scenario conditions (same seed). Synchronous:
    FastAPI runs non-async routes in a threadpool, so this doesn't block
    other requests, but it does take a few seconds.
    """

    _check_known(scenario_id)
    scenario_def = get_scenario_def(scenario_id)
    sumocfg = settings.simulation.sumocfg_path_for(scenario_def.sumocfg_file)
    dt = settings.simulation.control_interval_sec

    intelligent_client = TraciClient(
        sumocfg,
        tls_id=settings.simulation.tls_id,
        seed=scenario_def.seed,
        step_length=settings.simulation.step_length_sec,
        sumo_binary=settings.simulation.sumo_binary,
        label=f"eval-intelligent-{scenario_id}-{id(settings)}",
    )
    intelligent_client.start()
    controller = Controller(
        settings.scheduler, dt=dt, model=model, sequence_length=settings.model.sequence_length
    )
    intelligent_collector = MetricsCollector(controller="intelligent", scenario_id=scenario_id)
    try:
        intelligent_metrics = run_scenario(
            intelligent_client,
            scenario_id,
            EVALUATION_TICKS,
            dt,
            lambda traffic: controller.step(traffic).applied_phase,
            intelligent_collector,
        )
    finally:
        intelligent_client.close()

    fixed_client = TraciClient(
        sumocfg,
        tls_id=settings.simulation.tls_id,
        seed=scenario_def.seed,
        step_length=settings.simulation.step_length_sec,
        sumo_binary=settings.simulation.sumo_binary,
        label=f"eval-fixed-{scenario_id}-{id(settings)}",
    )
    fixed_client.start()
    fixed_controller = FixedTimeController(
        green_sec=settings.scheduler.min_green_sec * 2,
        yellow_sec=settings.scheduler.yellow_sec,
        all_red_sec=settings.scheduler.all_red_sec,
    )
    fixed_collector = MetricsCollector(controller="fixed-time", scenario_id=scenario_id)
    try:
        fixed_metrics = run_scenario(
            fixed_client,
            scenario_id,
            EVALUATION_TICKS,
            dt,
            lambda _traffic: fixed_controller.step(dt),
            fixed_collector,
        )
    finally:
        fixed_client.close()

    return [intelligent_metrics, fixed_metrics]
