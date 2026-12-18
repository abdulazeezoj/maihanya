"""Reproduce the submission experiment and save metrics and run diagnostics.

Run from api/ after generating the synthetic count CSV:
    uv run python scripts/submission_evidence.py
"""

from __future__ import annotations

import hashlib
import json
import platform
from dataclasses import asdict

import torch

from mahanya.config import get_config
from mahanya.data.distribution_fit import fit_all, save_fit_results
from mahanya.data.ingest import load_raw_counts
from mahanya.data.sequence_gen import generate_sequences
from mahanya.evaluation import FixedTimeController, MetricsCollector, run_scenario
from mahanya.model.infer import ModelRecommender
from mahanya.model.train import train
from mahanya.scenarios import SCENARIO_CATALOG
from mahanya.scheduler import Controller
from mahanya.sumo.calibrate import generate_routes, write_sumocfg
from mahanya.sumo.traci_client import TraciClient, traci


class ObservedClient(TraciClient):
    """Count congestion diagnostics for a run using the normal TraCI client."""

    def __init__(self, *args, label: str, **kwargs):
        super().__init__(*args, label=label, **kwargs)
        self.label = label
        self.departed = 0
        self.arrived = 0
        self.teleports = 0
        self.collision_events = 0
        self.max_pending = 0
        self.pending = 0
        self.departure_delay = 0.0

    def advance(self) -> None:
        super().advance()
        conn = traci.getConnection(self.label)
        departed = conn.simulation.getDepartedIDList()
        self.departed += len(departed)
        self.arrived += conn.simulation.getArrivedNumber()
        self.teleports += conn.simulation.getStartingTeleportNumber()
        self.collision_events += conn.simulation.getCollidingVehiclesNumber()
        self.pending = len(conn.simulation.getPendingVehicles())
        self.max_pending = max(self.max_pending, self.pending)
        self.departure_delay += sum(conn.vehicle.getDepartDelay(vid) for vid in departed)


def main() -> None:
    config = get_config()
    # Reproduce the original submission controller, before demand-aware assistance.
    config = config.model_copy(
        update={"scheduler": config.scheduler.model_copy(update={"demand_aware": False})}
    )
    torch.set_num_threads(2)
    fits = fit_all(load_raw_counts(config.raw_counts_csv))
    save_fit_results(fits, config.data_dir / "processed" / "calibration.json")
    for period in ("peak", "offpeak"):
        route_name = f"sapon_{period}.rou.xml"
        generate_routes(fits, period, 1800, config.simulation.network_dir / route_name)
        write_sumocfg(
            config.simulation.net_file,
            route_name,
            config.simulation.network_dir / f"sapon_{period}.sumocfg",
            1800,
            config.simulation.step_length_sec,
        )
    print("Calibrated both scenarios", flush=True)
    scenario = SCENARIO_CATALOG["sapon-peak"]
    generate_sequences(
        config.simulation.sumocfg_path_for(scenario.sumocfg_file),
        scenario.id,
        1200,
        config.scheduler,
        config.simulation.control_interval_sec,
        0,
        config.sequences_path,
    )
    training = train(config.sequences_path, config.model, epochs=10, seed=0)
    print(training, flush=True)
    model = ModelRecommender.load(config.model.checkpoint_path, config.model)
    results = []
    samples = {}
    sumo_version = None
    dt = config.simulation.control_interval_sec
    for definition in SCENARIO_CATALOG.values():
        for kind in ("transformer", "scheduler-only", "fixed-time"):
            label = f"submission-{definition.id}-{kind}"
            client = ObservedClient(
                config.simulation.sumocfg_path_for(definition.sumocfg_file),
                tls_id=config.simulation.tls_id,
                seed=definition.seed,
                step_length=config.simulation.step_length_sec,
                sumo_binary=config.simulation.sumo_binary,
                label=label,
            )
            collector = MetricsCollector(
                controller="fixed-time" if kind == "fixed-time" else "intelligent",
                scenario_id=definition.id,
            )
            controller = Controller(
                config.scheduler,
                dt=dt,
                model=model if kind == "transformer" else None,
                sequence_length=config.model.sequence_length,
            )
            fixed = FixedTimeController(
                green_sec=config.scheduler.min_green_sec * 2,
                yellow_sec=config.scheduler.yellow_sec,
                all_red_sec=config.scheduler.all_red_sec,
            )

            def decide(
                traffic,
                kind=kind,
                fixed=fixed,
                controller=controller,
                capture_samples=kind == "transformer" and definition.id == "sapon-peak",
            ):
                if kind == "fixed-time":
                    return fixed.step(dt)
                decision = controller.step(traffic)
                if capture_samples and decision.reason_code not in samples:
                    samples[decision.reason_code] = decision.model_dump(mode="json", by_alias=True)
                return decision.applied_phase

            client.start()
            try:
                if sumo_version is None:
                    sumo_version = traci.getConnection(label).getVersion()[1]
                metrics = run_scenario(client, definition.id, 900, dt, decide, collector)
                diagnostics = {
                    "departed": client.departed,
                    "completed": client.arrived,
                    "pending_at_end": client.pending,
                    "max_pending": client.max_pending,
                    "teleports": client.teleports,
                    "collision_vehicle_events": client.collision_events,
                    "mean_insertion_delay_sec": client.departure_delay / max(client.departed, 1),
                    "emergency_completed": len(collector._priority_response_times),
                    "emergency_incomplete": len(collector._emergency_first_seen),
                }
                result = {
                    "kind": kind,
                    "seed": definition.seed,
                    "ticks": 900,
                    **metrics.model_dump(mode="json", by_alias=True),
                    "diagnostics": diagnostics,
                }
                results.append(result)
                print(json.dumps(result), flush=True)
            finally:
                client.close()

    output = config.data_dir / "processed" / "submission_evidence.json"
    evidence = {
        "python_version": platform.python_version(),
        "pytorch_version": torch.__version__,
        "sumo_version": sumo_version,
        "raw_counts_sha256": hashlib.sha256(config.raw_counts_csv.read_bytes()).hexdigest(),
        "checkpoint_sha256": hashlib.sha256(config.model.checkpoint_path.read_bytes()).hexdigest(),
        "network_sha256": hashlib.sha256(config.simulation.net_path.read_bytes()).hexdigest(),
        "route_sha256": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(config.simulation.network_dir.glob("sapon_*.rou.xml"))
        },
        "calibration": json.loads((config.data_dir / "processed" / "calibration.json").read_text()),
        "training_seed": 0,
        "training_ticks": 1200,
        "training": asdict(training),
        "evaluation": results,
        "decision_samples": samples,
    }
    output.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print(f"Saved {output}", flush=True)


if __name__ == "__main__":
    main()
