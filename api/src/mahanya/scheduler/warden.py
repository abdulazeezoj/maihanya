"""Demand-aware advice for the automatic controller."""

from __future__ import annotations

from mahanya.scheduler.rules import DIRECTION_ORDER, DIRECTION_TO_GREEN, GREEN_TO_DIRECTION
from mahanya.schemas import ApproachDirection, PhaseRecommendation, TrafficState


def demand_advice(
    traffic: TrafficState,
    model: PhaseRecommendation | None,
) -> PhaseRecommendation | None:
    """Clear idle greens and serve waiting queues with sufficient discharge time.

    The model can choose between similarly demanding competing approaches.
    The scheduler still validates the resulting advice.
    """
    current = GREEN_TO_DIRECTION.get(traffic.active_phase)
    if current is None:
        return model

    def score(direction: ApproachDirection) -> float:
        approach = traffic.approaches.get(direction)
        return (
            approach.queue_length
            + 0.25 * approach.vehicle_count
            + min(approach.waiting_time_sec, 240) / 80
        )

    others = [
        direction
        for direction in DIRECTION_ORDER
        if direction != current and traffic.approaches.get(direction).vehicle_count > 0
    ]
    if not others:
        return PhaseRecommendation(recommended_phase=traffic.active_phase, confidence=1.0)
    other = max(others, key=score)
    active = traffic.approaches.get(current)
    elapsed = traffic.elapsed_phase_time_sec
    small_waiting = [
        direction
        for direction in others
        if 1 <= traffic.approaches.get(direction).vehicle_count <= 3
        and traffic.approaches.get(direction).queue_length > 0
        and traffic.approaches.get(direction).waiting_time_sec >= 12
    ]
    if active.vehicle_count >= 6 and elapsed >= 15 and small_waiting:
        target = max(small_waiting, key=score)
        return PhaseRecommendation(recommended_phase=DIRECTION_TO_GREEN[target], confidence=1.0)
    competing = traffic.approaches.get(other)
    should_yield = (
        active.vehicle_count == 0
        or (active.queue_length == 0 and competing.queue_length >= 2)
        or (elapsed >= 15 and competing.queue_length >= active.queue_length + 3)
    )
    if not should_yield:
        return PhaseRecommendation(recommended_phase=traffic.active_phase, confidence=1.0)
    if model is not None:
        proposed = GREEN_TO_DIRECTION.get(model.recommended_phase)
        if proposed in others and proposed is not None and score(proposed) >= 0.85 * score(other):
            return model
    return PhaseRecommendation(recommended_phase=DIRECTION_TO_GREEN[other], confidence=1.0)
