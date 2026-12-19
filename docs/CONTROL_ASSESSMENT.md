# MaHanya control assessment and evaluation evidence

18 December 2026

Data provenance and pipeline commands are maintained in [Product Flow](PRODUCT_FLOW.md#traffic-data-provenance). Runtime recording, operator labels and export contracts are in [Architecture](ARCHITECTURE.md#run-recording-and-observability). This report contains the measured controller comparisons and experiment evidence.

## Selected controller and results

The selected implementation is the default demand-aware automatic controller, with the reproduced Transformer checkpoint and deterministic scheduler. It includes manual green requests on the dashboard.
Each selection is stored against the exact displayed run and tick, along with
the original model recommendation, applied phase and scheduler reason. A
separate export supports human decisions as model-training labels. Ordinary
automatic control uses demand-aware advice, with the model able to
choose between competing approaches of similar demand. Emergency priority,
minimum green and clearance are enforced by the scheduler.

The implemented controller was evaluated on 56 paired simulations using four
new independent explicit-arrival schedules per period (seeds 11101–11104).
These include ordinary arrivals, platoons and a strongly asymmetric demand
case. Every offered journey completed within the 3,600-second drain horizon
and there were zero recorded collisions or teleports.

| Controller | Peak delay (s) | Peak emergency journey (s) | Off-peak delay (s) | Off-peak emergency journey (s) |
| --- | ---: | ---: | ---: | ---: |
| Fixed 20 s | 239.0 | 130.6 | 62.5 | 74.7 |
| Fixed 30 s | 203.8 | 109.3 | 61.9 | 82.1 |
| Fixed 40 s | 191.4 | 107.4 | 67.5 | 89.0 |
| Original Transformer | 274.0 | 85.0 | 63.3 | 31.8 |
| Implemented demand-aware automatic | 151.4 | 71.1 | 14.9 | 29.2 |
| Implemented demand-aware, teacher only | 151.4 | 71.1 | 14.9 | 29.2 |
| Implemented demand-aware with experimental retraining (archived) | 151.2 | 70.2 | 14.9 | 29.2 |

Compared with the 20-second fixed baseline, the implemented controller
reduced mean waiting plus insertion delay by approximately 36.7% in peak
traffic and 76.2% in off-peak traffic. Emergency journey time fell by
approximately 45.5% and 60.9%, respectively. The stronger fixed-time
alternatives and teacher-only ablation are retained in the comparison.
Peak fixed 40 s had lower mean delay on seeds 11101, 11102 and 11104.
On asymmetric seed 11103, the selected controller reduced delay from 460.74 s
to 248.60 s, reversing the overall peak mean comparison. Across the four peak
seeds, MaHanya's mean delay was 20.9% lower than fixed 40 s (151.37 versus
191.35 s). The largest benefit occurred under uneven traffic demand.
The original model contributes no measurable improvement over the
demand-aware teacher in these runs, and the experimental retraining offers
only a marginal peak improvement. The selected controller retains the reproduced
checkpoint because the experimental checkpoint offers no substantial improvement
across both periods. Further training data should include
actual operator selections collected in simulation using the dashboard.

The full per-run results and hashes are in [WARDEN_RESULTS.json](WARDEN_RESULTS.json).
The Evaluation dashboard displays the recorded paired comparison for the
selected period, sourced from this evidence. Its live evaluation action
continues to provide a separate 900-tick comparison.
Reproduce the six implemented comparison variants (48 runs) from `api/` with
`uv run python scripts/warden_evidence.py` after recreating the selected checkpoint
as described in [Product Flow](PRODUCT_FLOW.md#reproduce-calibration-and-the-selected-checkpoint).
The direct output is `data/processed/warden-evidence/results.json`.
The seventh variant (eight runs) is archived evidence. If the separate
experimental checkpoint is available, pass
`--experimental-checkpoint data/processed/warden-assessment/warden-v2-model.pt`
to include the experimental retraining comparison. The checkpoint, original
24-run teacher dataset, research harnesses and explicit routes were local
generated artifacts in `api/data/processed/warden-assessment/` and are excluded
from a fresh checkout. The example CLI commands for new advisory datasets are
not a recreation of this archived experiment. `docs/WARDEN_RESULTS.json` and
`docs/SUBMISSION_RESULTS.json` are saved evidence records. The submission
reproduction script writes `data/processed/submission_evidence.json` and
explicitly selects the original scheduler configuration for its diagnostic runs.

## Development assessment

The original Transformer and safety scheduler did not adapt sufficiently to ordinary traffic demand. The model was trained to imitate already-applied signal phases, and the validation split allows overlapping sequences from the same simulation. The scheduler provides the emergency-priority benefit but often holds a green while another approach has waiting vehicles.

The assessment exercised 421 SUMO 1.28.0 simulations, including eight original-flow reproduction and diagnostic runs and 413 explicit-arrival runs across several independent experiments. No collision vehicle events or teleports were reported. Four initial fixed-time runs with severe approach imbalance had vehicles outstanding at the 1,800-second cutoff; those comparisons were rerun with a 3,600-second cutoff and all offered journeys completed. The final independent comparison includes every offered vehicle.

We generated a traffic-warden-inspired labelled dataset containing 21,600 rows from 24 separate simulations, trained an experimental Transformer and examined a rule-enforced hybrid. A direct demand-aware policy provided a strong starting point for the implemented demand-aware controller. The more explicit warden policy gives the requested small-group service behaviour and performs well under uneven demand. The experimental Transformer shows substantial peak benefits in the final stress cases but weaker off-peak adaptation. The hybrid replicated the direct warden results in the final eight cases, so there is no measured incremental model contribution in that hybrid.



## Diagnosis of the original controller

- The submission validation set contains 166 windows. All 166 overlap training windows from the same 1,200-tick simulation. The trained model scored 96.4% against applied-phase labels; retaining the last observed green scored 84.3%. Across all 831 labelled windows, 91.6% already had the labelled green active at the target tick. The labels exclude 353 yellow/all-red ticks.
- The model's runtime advice includes the current observation, but training windows end one tick before the label observation. The teacher labels reflect the scheduler's output and frequently reward holding the current green.
- In the reproduced peak run, 4 of 30 initiated phase changes had the model-accepted reason; 21 were starvation-forced, one was maximum-green-forced and four were emergency-triggered.
- In the reproduced off-peak run, the model proposed zero different phases across 525 eligible, non-emergency green ticks. All 28 initiated phase changes came from scheduler rules. The controller spent 295 of 900 seconds with green on an empty approach while another approach had vehicles.
- In the original controller, the scheduler's red timer advanced even when an approach is empty. A long red timer can force a phase with no vehicles, and the default fallback holds the current green. The implemented demand-aware rule resets the red timer for empty approaches and chooses demanded approaches for starvation/max-green decisions where available.
- The original network permits a single approach's green at a time. Five seconds of clearance are needed for each switch. At peak load, pipeline and departure delay matter too: frequent switching spends clearance time, while long queues can fill the simulated 150 m approach. The geometry, turn probabilities and fleet mix are assumptions pending field validation.
- The original waiting metric averages the sum of accumulated vehicle waits on each incoming edge across time. The per-trip waiting metric is more interpretable, and the insertion delay exposes vehicles waiting before entering the simulated network. The first-seen emergency response metric also excludes pending entrance time and incomplete emergency journeys. [SUMO edge value retrieval](https://sumo.dlr.de/docs/TraCI/Edge_Value_Retrieval.html), [SUMO TripInfo output](https://sumo.dlr.de/docs/Simulation/Output/TripInfo.html), [SUMO comparative statistics](https://sumo.dlr.de/userdoc/Simulation/Output/StatisticOutput.html).

## Warden-inspired data and control policy

The raw five-minute count CSV supplies synthetic traffic-volume calibration. Warden decision labels are generated in a separate simulation dataset. The 24 runs include peak and off-peak traffic, independent arrival schedules, periodic bursts representing platoons and a stress case with 62% of civilian demand concentrated on one direction. The latter redistributes the expected aggregate volume across approaches. These are plausible modelled conditions derived from synthetic counts and explicit traffic assumptions. Actual field observations are needed for empirical calibration of arrival bursts, approach geometry, emergency frequency and human choices.

At each observation the teacher inspects current vehicle count, halted vehicle count, waiting time, current green duration and recent queue history.

| Situation | Teacher action |
| --- | --- |
| Current approach is clear and vehicles wait elsewhere | Request the most appropriate demanded green |
| A group of one to three vehicles is already being served | Allow it to finish within the operational constraints |
| A larger stream has had green and a small group is waiting | Briefly serve the small group when the service and waiting thresholds justify it |
| A long or growing competing queue needs service | Yield after adequate discharge and use relative demand and waiting to choose the next approach |
| Traffic is still discharging | Continue the existing green when appropriate |
| Emergency vehicle is detected | Allow the safety scheduler to pre-empt and hold for the emergency |

The experimental teacher uses a 15–35 second demand-dependent service budget for contested queues, with additional small-group and queue-clearing decisions. The scheduler remains the signal authority, with 10-second minimum green, 60-second ordinary maximum green, 3-second yellow, 2-second all-red and 90-second starvation threshold. Emergency pre-emption follows the existing scheduler's priority semantics. The safety rules override the teacher when required.

A concrete observation from peak run 8103 demonstrates the requested behaviour. At tick 207, south had 12 vehicles and three halted, while north had only two vehicles, one halted. South had already received 15 seconds of green. The teacher recommended north. The applied phase went through south yellow for three seconds and all-red for two seconds. North received green at tick 212; its inbound vehicle count reached zero at tick 215. After the minimum green and clearance, south resumed green at tick 227, with 16 vehicles present. This is a simulated example of clearing a small group and returning to a sustained stream.

The final dataset contains 18 training runs and six held-out validation runs. It includes separate raw requested green and actual applied phase columns, run identifiers, split identifiers and reason labels. There are 44 small-waiting-group recommendations at ticks initiating yellow, 4,838 finish-small-group observations and 2,372 green-approach-cleared observations. These figures count individual simulation ticks and phase-change opportunities. A traffic incident can span multiple ticks.

## Evaluation methodology

Each paired comparison receives the same explicit vehicle IDs, planned departures, routes and vehicle types, generated from the calibrated flow rates and assumed vehicle/movement mix. SUMO's microscopic dynamics still contain stochastic behaviour. Arrivals stop at 900 seconds, after which the network drains. The eight development comparisons use a 3,600-second limit and all vehicles finish. The reported delay is SUMO journey waitingTime plus departDelay, including pre-insertion waiting. Emergency journey time is duration plus departDelay. Throughput is measured during the first 900 seconds. Values are equal-weight averages of the individual run means.

The ordinary fixed-time baseline uses a 20-second green, with 30- and 40-second alternatives to avoid relying on a single cycle duration. The fixed-priority comparison uses a 20-second round-robin advisor with the existing scheduler and emergency handling. Adaptive control is also compared directly against its deterministic demand-aware teacher. Gap-based actuation is an established approach for adapting green durations to demand. [SUMO actuated traffic lights](https://sumo.dlr.de/docs/Simulation/Traffic_Lights.html).

### Initial paired tests, normal demand

Four seeds per period, 2001–2004. Every offered vehicle completed.

| Controller | Peak delay (s) | Peak emergency journey (s) | Off-peak delay (s) | Off-peak emergency journey (s) |
| --- | ---: | ---: | ---: | ---: |
| Fixed 20 s | 132.2 | 153.9 | 32.1 | 68.6 |
| Fixed round-robin with priority | 134.8 | 73.6 | 34.9 | 30.8 |
| Original Transformer | 125.3 | 51.8 | 56.5 | 30.8 |
| Scheduler only | 138.9 | 64.0 | 56.5 | 30.8 |
| Longest queue advisor | 150.3 | 89.9 | 20.5 | 30.8 |
| Gap/relative demand advisor | 124.8 | 69.7 | 17.2 | 29.0 |
| Demand-aware gap advisor and scheduler | 121.6 | 69.6 | 17.0 | 30.1 |

The simple longest-queue teacher can repeatedly interrupt flows and increase peak delay. The demand-aware gap advisor provides a substantially better off-peak result by reducing wasted green.

### Development traffic-warden comparison

Four new seeds per period, 10101–10104, including two ordinary/bursty and two strongly asymmetric demand schedules. Every vehicle completed under every controller. No collision vehicle events or teleports were reported.

| Controller | Peak delay (s) | Peak emergency journey (s) | Off-peak delay (s) | Off-peak emergency journey (s) |
| --- | ---: | ---: | ---: | ---: |
| Fixed 20 s | 304.5 | 170.9 | 78.0 | 85.0 |
| Fixed 30 s | 276.0 | 156.0 | 77.6 | 78.3 |
| Fixed 40 s | 256.3 | 182.1 | 77.4 | 97.6 |
| Fixed with priority | 301.5 | 110.1 | 78.7 | 42.7 |
| Original Transformer | 225.3 | 102.3 | 74.9 | 43.0 |
| Demand-aware gap advisor | 105.3 | 53.8 | 12.1 | 29.7 |
| Warden-inspired rule teacher | 125.2 | 62.9 | 16.2 | 28.8 |
| Retrained warden Transformer | 89.6 | 55.1 | 32.0 | 32.2 |
| Warden with learned advice and rule enforcement | 125.2 | 62.9 | 16.2 | 28.8 |

The aggregate gains are particularly influenced by the asymmetric scenarios. Separating those scenarios shows the limits of the evidence.

| Controller | Ordinary/bursty peak delay (s) | Asymmetric peak delay (s) | Ordinary/bursty off-peak delay (s) | Asymmetric off-peak delay (s) |
| --- | ---: | ---: | ---: | ---: |
| Fixed 20 s | 99.8 | 509.2 | 36.4 | 119.5 |
| Fixed 40 s | 85.3 | 427.3 | 58.1 | 96.7 |
| Original Transformer | 131.4 | 319.2 | 44.1 | 105.8 |
| Demand-aware gap advisor | 96.3 | 114.2 | 13.9 | 10.3 |
| Warden-inspired rule teacher | 94.0 | 156.3 | 15.8 | 16.6 |
| Retrained warden Transformer | 97.7 | 81.5 | 36.7 | 27.3 |

Longer fixed greens remain competitive in balanced, heavy traffic. The warden policy provides the largest gains when demand is uneven or sparse. Those are precisely the cases in which the ability to observe and allocate green dynamically is most useful. The direct demand-aware baseline is necessary when evaluating the added value of the Transformer.

## Learning assessment

The experimental v2 Transformer uses the existing lightweight architecture. The input window ends at the observation at which its raw advisory label was generated. Only eligible non-emergency green decisions are used for training, and the split is by complete simulation run. The training run used 20 epochs, batch size 64 and a 1.5 weight for labels requiring a change. The 3,798 training windows and 1,318 validation windows are drawn from disjoint runs.

The final validation accuracy was 69.0%, against 73.4% for current-green persistence. Accuracy on the 350 validation windows genuinely calling for a switch was 35.4%. An earlier, simpler warden teacher achieved 80.6% and 74.8% switch accuracy but produced no examples of the explicit small-waiting-group action. Model selection needs to account for control behaviour and classification metrics. The v2 model reduces peak delay substantially in the independent stress cases but has materially weaker off-peak performance than the teacher. The hybrid accepts learned advice only on qualifying competing queues and follows explicit warden decisions for queue clearing and small-group service, but produced identical aggregate results to the direct teacher in the final test.

The learning target should continue to describe the intended action, including hold/serve decisions and target approach. Generate more diverse trajectories that oversample rare small-group and sustained-demand scenarios, evaluate switch recall and per-action performance as well as trip delay, and retain deterministic demand-based behaviour for the cases the model cannot reliably reproduce. More actual warden observations would support validating the teacher's assumptions.

## Review artifacts

Generated evidence is stored under api/data/processed/warden-assessment/. This is an ignored generated-data location.

- warden-v2-dataset.parquet and warden-v2-dataset.csv: the full 21,600-row labelled dataset.
- small-group-examples.csv: 44 reviewable small-group phase-change examples.
- warden-v2-model.pt: experimental checkpoint. The experimental checkpoint has its own filename and location.
- results.json, candidate-results.json, ablation-results.json, warden-results.json, warden-v2-results.json, hybrid-results.json: per-run metrics, policy decisions, completion counts and training evidence.
- assessment.py, candidate.py, ablation.py, warden.py, warden_v2.py, hybrid.py: experimental harnesses. They are research scripts using local SUMO and the isolated libsumo 1.28.0 package. These reproduce their experiments using the currently calibrated route files and existing submission model. hybrid.py requires the v2 experimental checkpoint. Generated route files for the latest training and evaluation cases are also present.

The experiments use a dedicated review folder with separate checkpoints, route inputs, and results. These development experiments informed the selected implementation and the paired results above.
