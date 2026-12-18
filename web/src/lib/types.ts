export type ApproachDirection = "north" | "south" | "east" | "west";

export type TrafficDirection<T> = Record<ApproachDirection, T>;

/**
 * Single-ring, one-approach-at-a-time phase space: each direction's green
 * and yellow, plus one shared all-red clearance state. Must match
 * api/src/mahanya/schemas/traffic.py::Phase exactly.
 */
export type Phase =
  | "NORTH_GREEN"
  | "NORTH_YELLOW"
  | "SOUTH_GREEN"
  | "SOUTH_YELLOW"
  | "EAST_GREEN"
  | "EAST_YELLOW"
  | "WEST_GREEN"
  | "WEST_YELLOW"
  | "ALL_RED";

export type GreenPhase = Extract<Phase, `${string}_GREEN`>;

export const GREEN_PHASES: GreenPhase[] = [
  "NORTH_GREEN",
  "SOUTH_GREEN",
  "EAST_GREEN",
  "WEST_GREEN",
];

export interface ApproachState {
  vehicleCount: number;
  queueLength: number;
  waitingTimeSec: number;
  hasEmergencyVehicle: boolean;
}

export type VehicleType = "car" | "motorcycle" | "bus" | "truck" | "emergency";

export interface VehiclePosition {
  vehicleId: string;
  x: number;
  y: number;
  angleDeg: number;
  vehicleType: VehicleType;
  lengthMeters?: number | null;
  widthMeters?: number | null;
}

export interface TrafficState {
  scenarioId: string;
  runId?: string | null;
  tick: number;
  timestamp: string;
  approaches: TrafficDirection<ApproachState>;
  activePhase: Phase;
  elapsedPhaseTimeSec: number;
  vehicles: VehiclePosition[];
}

export type LaneKind = "in" | "out";

export interface LaneGeometry {
  id: string;
  edgeId: string;
  direction: ApproachDirection;
  kind: LaneKind;
  shape: [number, number][];
  widthMeters?: number;
}

export interface NetworkBounds {
  minX: number;
  minY: number;
  maxX: number;
  maxY: number;
}

export interface NetworkGeometry {
  bounds: NetworkBounds;
  lanes: LaneGeometry[];
}

export interface PhaseRecommendation {
  recommendedPhase: Phase;
  confidence: number;
  phaseScores?: Partial<Record<Phase, number>>;
}

export type SchedulerReasonCode =
  | "model_accepted"
  | "manual_accepted"
  | "warden_accepted"
  | "min_green_hold"
  | "max_green_force"
  | "anti_starvation_force"
  | "emergency_preempt";

export interface SchedulerDecision {
  tick: number;
  timestamp: string;
  /** null only when the tick was an emergency pre-emption short-circuit,
   * or when the model wasn't consulted for some other reason. */
  recommendation: PhaseRecommendation | null;
  appliedPhase: Phase;
  reasonCode: SchedulerReasonCode;
  reasonDetail?: string | null;
  manualCommand?: ManualCommand | null;
  wardenRecommendation?: PhaseRecommendation | null;
}

export interface ManualRequest {
  runId: string;
  observedTick: number;
  phase: GreenPhase | null;
}

export interface ManualCommand extends ManualRequest {
  id: string;
  requestedAt: string;
  effectiveTick: number;
}

export interface DecisionLogRecord {
  state: TrafficState;
  decision: SchedulerDecision;
}

export type ControllerKind = "intelligent" | "fixed-time";

export interface EvaluationMetrics {
  controller: ControllerKind;
  scenarioId: string;
  avgWaitingTimeSec: number;
  avgQueueLength: number;
  throughputVehPerHour: number;
  priorityResponseTimeSec: number;
}

export interface PairedEvaluationRow {
  kind: string;
  label: string;
  runs: number;
  delaySec: number;
  emergencyJourneySec: number;
  meanQueue: number;
  throughputVehPerHour: number;
  offered: number;
  completed: number;
  teleports: number;
  collisions: number;
}

export interface PairedEvaluationEvidence {
  scenarioId: string;
  seeds: number[];
  demandDurationSec: number;
  maximumDrainHorizonSec: number;
  rows: PairedEvaluationRow[];
}

export type ScenarioStatus = "idle" | "running" | "paused" | "completed";

export interface Scenario {
  id: string;
  name: string;
  status: ScenarioStatus;
  seed: number;
}
