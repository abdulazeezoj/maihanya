"""Prepare operator-labelled observations from explicitly selected simulation runs."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from mahanya.data.run_store import RunStore
from mahanya.data.sequence_gen import _flatten
from mahanya.schemas import DecisionLogRecord


def export_warden(
    store: RunStore, run_ids: list[str], output: Path, include_held: bool = False
) -> int:
    """Preserve complete time series, labelling explicit choices at viewed ticks.

    Held preferences may be included as a separate, derived label source.
    Earlier commands at the same observation remain available in the archive.
    """
    if output.exists():
        raise ValueError(f"Output already exists: {output}")
    rows = []
    for run_id in dict.fromkeys(run_ids):
        run = store.get_run(run_id)
        if run is None or run["status"] not in ("completed", "stopped"):
            raise ValueError(f"Select a completed or stopped run: {run_id}")
        commands = store.manual_commands(run_id)
        if not any(command.phase is not None for command in commands):
            raise ValueError(f"Run has no operator phase selections: {run_id}")
        by_observation = {command.observed_tick: command for command in commands}
        cursor = -1
        while records := store.ticks(run_id, after_tick=cursor, limit=500):
            for record in records:
                log = DecisionLogRecord.model_validate(record)
                state = log.state
                decision = log.decision
                # The dashboard displays the applied phase alongside the observed
                # vehicle positions. Match the phase visible to the operator.
                if state.active_phase != decision.applied_phase:
                    state = state.model_copy(
                        update={"active_phase": decision.applied_phase, "elapsed_phase_time_sec": 0}
                    )
                row = _flatten(state, decision.applied_phase)
                explicit = by_observation.get(state.tick)
                held = decision.manual_command
                label = explicit if explicit is not None else held if include_held else None
                row.update(
                    run_id=run_id,
                    seed=run["seed"],
                    raw_phase=label.phase if label else None,
                    command_id=label.id if label else None,
                    label_source=(
                        "operator_explicit"
                        if explicit is not None
                        else "operator_held"
                        if label is not None
                        else None
                    ),
                    manual_phase=held.phase if held else None,
                    scheduler_reason=decision.reason_code,
                )
                rows.append(row)
                cursor = state.tick
    if not rows:
        raise ValueError("No observations selected")
    output.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(output, index=False)
    return len(rows)
