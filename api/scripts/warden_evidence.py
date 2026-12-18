"""Reproduce paired warden-controller comparisons with explicit offered traffic.

Run from api/ with SUMO installed:
    uv run python scripts/warden_evidence.py
"""

from __future__ import annotations

import argparse
import copy
import json
import random
import xml.etree.ElementTree as ET
from pathlib import Path
from statistics import mean

import torch

from mahanya.config import get_config
from mahanya.evaluation import FixedTimeController, MetricsCollector
from mahanya.model.infer import ModelRecommender
from mahanya.scheduler import Controller
from mahanya.sumo.traci_client import TraciClient

PERIODS = ("peak", "offpeak")
SEEDS = (11101, 11102, 11103, 11104)
DEMAND_SECONDS = 900
DRAIN_LIMIT = 3600
DIRECTIONS = ("north", "south", "east", "west")


def explicit_routes(source: Path, output: Path, seed: int) -> list[dict[str, str]]:
    root = ET.parse(source).getroot()
    target = ET.Element("routes")
    civilian_types = [v for v in root.findall("vType") if v.get("id") != "emergency"]
    types = [v.attrib["id"] for v in civilian_types]
    probabilities = [float(v.attrib["probability"]) for v in civilian_types]
    for vehicle_type in root.findall("vType"):
        target.append(copy.deepcopy(vehicle_type))
    alternatives = {}
    for distribution in root.findall("routeDistribution"):
        ids, weights = [], []
        for i, route in enumerate(distribution):
            route_id = f"{distribution.attrib['id']}_{i}"
            ET.SubElement(target, "route", id=route_id, edges=route.attrib["edges"])
            ids.append(route_id)
            weights.append(float(route.attrib["probability"]))
        alternatives[distribution.attrib["id"]] = (ids, weights)
    flows = root.findall("flow")
    rates = {
        flow.attrib["id"].split("_")[0]: float(flow.attrib["period"][4:-1])
        for flow in flows
        if flow.attrib["type"] == "civilian"
    }
    rng = random.Random(seed)
    vehicles = []
    for flow in flows:
        rate = float(flow.attrib["period"][4:-1])
        civilian = flow.attrib["type"] == "civilian"
        asymmetric = seed % 3 == 0 and civilian
        if asymmetric:
            dominant = DIRECTIONS[(seed // 3) % 4]
            total = sum(rates.values())
            direction = flow.attrib["id"].split("_")[0]
            rate = (
                total * 0.62
                if direction == dominant
                else total * 0.38 * rates[direction] / (total - rates[dominant])
            )
        platoon = (seed % 2 == 0 or asymmetric) and civilian
        rate_max = rate * 1.7 if platoon else rate
        offset = rng.randrange(60) if platoon else 0
        depart = rng.expovariate(rate_max)
        index = 0
        while depart < DEMAND_SECONDS:
            if platoon and (depart + offset) % 60 >= 30 and rng.random() > 0.3 / 1.7:
                depart += rng.expovariate(rate_max)
                continue
            vehicle_type = rng.choices(types, probabilities)[0] if civilian else "emergency"
            ids, weights = alternatives[flow.attrib["route"]]
            vehicles.append(
                {
                    "id": f"{flow.attrib['id']}_{index}",
                    "type": vehicle_type,
                    "route": rng.choices(ids, weights)[0],
                    "depart": f"{depart:.3f}",
                    "departLane": "best",
                    "departSpeed": "max",
                }
            )
            index += 1
            depart += rng.expovariate(rate_max)
    vehicles.sort(key=lambda vehicle: float(vehicle["depart"]))
    for vehicle in vehicles:
        ET.SubElement(target, "vehicle", vehicle)
    ET.ElementTree(target).write(output, encoding="utf-8", xml_declaration=True)
    return vehicles


def run(
    period: str,
    seed: int,
    kind: str,
    route: Path,
    vehicles: list[dict[str, str]],
    model: ModelRecommender | None,
    output: Path,
) -> dict[str, object]:
    config = get_config()
    stem = f"{period}-{seed}-{kind}"
    trip_file = output / f"{stem}.trip.xml"
    cfg_file = output / f"{stem}.sumocfg"
    settings = ET.parse(config.simulation.network_dir / f"sapon_{period}.sumocfg")
    root = settings.getroot()
    root.find("./input/net-file").set("value", str(config.simulation.net_path.resolve()))
    root.find("./input/route-files").set("value", str(route.resolve()))
    root.find("./time/end").set("value", str(DRAIN_LIMIT))
    trip_output = ET.SubElement(root, "output")
    ET.SubElement(trip_output, "tripinfo-output", value=str(trip_file.resolve()))
    ET.SubElement(trip_output, "tripinfo-output.write-unfinished", value="true")
    settings.write(cfg_file, encoding="utf-8", xml_declaration=True)
    fixed = kind.startswith("fixed")
    thresholds = config.scheduler.model_copy(update={"demand_aware": kind.startswith("automatic")})
    controller = Controller(thresholds, 1, model=model)
    fixed_controller = FixedTimeController(int(kind.removeprefix("fixed")) if fixed else 20, 3, 2)
    collector = MetricsCollector("fixed-time" if fixed else "intelligent", period)
    client = TraciClient(cfg_file, seed=seed, label=stem)
    teleports = collisions = 0
    client.start()
    try:
        for tick in range(DRAIN_LIMIT):
            state = client.observe(period, tick)
            if tick < DEMAND_SECONDS:
                collector.observe_state(state, 1)
                collector.record_emergency_present(client.emergency_vehicle_ids_present())
            phase = fixed_controller.step(1) if fixed else controller.step(state).applied_phase
            client.apply(phase)
            client.advance()
            teleports += client._conn.simulation.getStartingTeleportNumber()
            collisions += client._conn.simulation.getCollidingVehiclesNumber()
            if tick < DEMAND_SECONDS:
                arrived = client.arrived_vehicle_ids()
                collector.record_arrivals(len(arrived))
                collector.record_departures(arrived)
            if tick >= DEMAND_SECONDS - 1 and not client.time_remaining():
                break
    finally:
        client.close()
    records = [entry.attrib for entry in ET.parse(trip_file).getroot().findall("tripinfo")]
    complete = [entry for entry in records if float(entry["arrival"]) >= 0]
    emergency = [entry for entry in complete if entry["vType"] == "emergency"]
    offered_emergency = sum(v["type"] == "emergency" for v in vehicles)
    if len(complete) != len(vehicles) or len(emergency) != offered_emergency:
        raise RuntimeError(f"Incomplete offered cohort: {stem}; examine {trip_file}")

    def combined(entries: list[dict[str, str]], metric: str) -> float | None:
        return (
            mean(float(entry[metric]) + float(entry["departDelay"]) for entry in entries)
            if entries
            else None
        )

    return {
        "period": period,
        "seed": seed,
        "kind": kind,
        "offered": len(vehicles),
        "complete": len(complete),
        "emergency_offered": offered_emergency,
        "emergency_complete": len(emergency),
        "ticks": tick + 1,
        "teleports": teleports,
        "collisions": collisions,
        "trip_delay": combined(complete, "waitingTime"),
        "total_time_loss": combined(complete, "timeLoss"),
        "emergency_duration": combined(emergency, "duration"),
        "window": collector.finalize().model_dump(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("data/processed/warden-evidence"))
    parser.add_argument("--seed", type=int, action="append")
    parser.add_argument("--period", choices=PERIODS, action="append")
    parser.add_argument("--experimental-checkpoint", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    config = get_config()
    torch.set_num_threads(2)
    original = ModelRecommender.load(config.model.checkpoint_path, config.model)
    controllers = {
        "fixed20": None,
        "fixed30": None,
        "fixed40": None,
        "transformer": original,
        "automatic": original,
        "automatic-warden-only": None,
    }
    if args.experimental_checkpoint:
        controllers["automatic-retrained"] = ModelRecommender.load(
            args.experimental_checkpoint, config.model
        )
    results = []
    for period in args.period or PERIODS:
        for seed in args.seed or SEEDS:
            route = output / f"{period}-{seed}.rou.xml"
            vehicles = explicit_routes(
                config.simulation.network_dir / f"sapon_{period}.rou.xml", route, seed
            )
            for kind, model in controllers.items():
                result = run(period, seed, kind, route, vehicles, model, output)
                results.append(result)
                (output / "results.json").write_text(
                    json.dumps(results, indent=2), encoding="utf-8"
                )
                print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
