"""POST /api/controls/{scenario_id}/{run,pause,step,reset}: session lifecycle."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from core.deps import SessionRegistry, get_registry
from core.simulation import ScenarioSession
from mahanya.scenarios import SCENARIO_CATALOG
from mahanya.schemas import ManualCommand, ManualRequest, Scenario

router = APIRouter(prefix="/controls", tags=["controls"])


def _resolve(scenario_id: str, registry: SessionRegistry) -> ScenarioSession:
    if scenario_id not in SCENARIO_CATALOG:
        raise HTTPException(status_code=404, detail=f"unknown scenario {scenario_id!r}")
    return registry.get_or_create(scenario_id)


@router.post("/{scenario_id}/run")
def run(
    scenario_id: str,
    seed: int | None = Query(default=None, ge=0, le=2147483647),
    registry: SessionRegistry = Depends(get_registry),
) -> Scenario:
    session = _resolve(scenario_id, registry)
    if seed is None:
        session.start()
    else:
        session.start(seed)
    return session.scenario


@router.post("/{scenario_id}/pause")
def pause(scenario_id: str, registry: SessionRegistry = Depends(get_registry)) -> Scenario:
    session = _resolve(scenario_id, registry)
    session.pause()
    return session.scenario


@router.post("/{scenario_id}/step")
def step(scenario_id: str, registry: SessionRegistry = Depends(get_registry)) -> Scenario:
    session = _resolve(scenario_id, registry)
    session.step()
    return session.scenario


@router.post("/{scenario_id}/reset")
def reset(scenario_id: str, registry: SessionRegistry = Depends(get_registry)) -> Scenario:
    session = _resolve(scenario_id, registry)
    session.reset()
    return session.scenario


@router.post("/{scenario_id}/manual")
def manual(
    scenario_id: str,
    request: ManualRequest,
    registry: SessionRegistry = Depends(get_registry),
) -> ManualCommand:
    session = _resolve(scenario_id, registry)
    try:
        return session.set_manual_command(request)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{scenario_id}/manual")
def latest_manual(
    scenario_id: str, registry: SessionRegistry = Depends(get_registry)
) -> ManualCommand | None:
    return _resolve(scenario_id, registry).latest_manual_command()
