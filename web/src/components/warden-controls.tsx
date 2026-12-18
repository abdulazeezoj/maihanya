"use client";

import * as React from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { usePolling } from "@/hooks/use-polling";
import { api } from "@/lib/api-client";
import {
  type ApproachDirection,
  GREEN_PHASES,
  type GreenPhase,
  type ManualCommand,
  type ScenarioStatus,
  type SchedulerDecision,
  type TrafficState,
} from "@/lib/types";

const DIRECTIONS: Record<GreenPhase, string> = {
  NORTH_GREEN: "North",
  SOUTH_GREEN: "South",
  EAST_GREEN: "East",
  WEST_GREEN: "West",
};
const APPROACHES: Record<GreenPhase, ApproachDirection> = {
  NORTH_GREEN: "north",
  SOUTH_GREEN: "south",
  EAST_GREEN: "east",
  WEST_GREEN: "west",
};

export function WardenControls({
  state,
  decision,
  status,
  connected,
}: {
  state: TrafficState | null;
  decision: SchedulerDecision | null;
  status: ScenarioStatus | undefined;
  connected: boolean;
}) {
  const [pending, setPending] = React.useState(false);
  const [sent, setSent] = React.useState<ManualCommand | null>(null);
  const { data: remote, refresh } = usePolling(
    () =>
      state?.runId
        ? api.getManualPhase(state.scenarioId)
        : Promise.resolve(null),
    2000,
    [state?.runId],
  );
  const command = [sent, remote, decision?.manualCommand]
    .filter(
      (item): item is ManualCommand => !!item && item.runId === state?.runId,
    )
    .sort((a, b) => b.requestedAt.localeCompare(a.requestedAt))[0];
  const waitingForTick =
    command != null && (decision?.tick ?? -1) < command.effectiveTick;
  const phase = command?.phase ?? null;
  const enabled =
    !!state?.runId &&
    connected &&
    (status === "running" || status === "paused");

  async function selectPhase(next: GreenPhase | null) {
    if (!state?.runId || !enabled || pending) return;
    setPending(true);
    try {
      const result = await api.setManualPhase(state.scenarioId, {
        runId: state.runId,
        observedTick: state.tick,
        phase: next,
      });
      setSent(result);
      refresh();
      toast.success(
        next
          ? `Requested ${DIRECTIONS[next]} green`
          : "Automatic control resumed",
      );
    } catch (error) {
      toast.error("Could not send warden request", {
        description: error instanceof Error ? error.message : String(error),
      });
    } finally {
      setPending(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between gap-2">
          <CardTitle className="font-heading text-base font-semibold">
            Traffic warden
          </CardTitle>
          <Badge variant={phase ? "default" : "outline"}>
            {phase ? "Manual" : "Automatic"}
          </Badge>
        </div>
        <CardDescription>
          Select or reselect a green. Safety timing and emergency priority
          apply. Your selections and traffic conditions are recorded.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <ToggleGroup
          aria-label="Request approach green"
          value={phase ? [phase] : []}
          variant="outline"
          spacing={1}
          className="grid w-full grid-cols-4 gap-1"
          disabled={!enabled || pending}
          onValueChange={(values) => {
            const next = values[0] as GreenPhase | undefined;
            if (next && GREEN_PHASES.includes(next)) void selectPhase(next);
            else if (phase) void selectPhase(phase);
          }}
        >
          {GREEN_PHASES.map((value) => (
            <ToggleGroupItem
              key={value}
              value={value}
              aria-label={`Request ${DIRECTIONS[value]} green`}
              className={`h-auto min-w-0 flex-col gap-1 py-2 ${phase === value ? "bg-primary! text-primary-foreground! hover:bg-primary/90!" : ""}`}
            >
              {DIRECTIONS[value]}
              <span className="text-[10px] font-normal">
                {state?.approaches[APPROACHES[value]].queueLength ?? 0} queued
              </span>
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs text-muted-foreground" role="status">
            {!enabled
              ? "Run a scenario to start recording."
              : phase
                ? waitingForTick
                  ? `Requested ${DIRECTIONS[phase]} · next tick`
                  : `Requested ${DIRECTIONS[phase]} · ${decision?.appliedPhase === phase ? "green applied" : "awaiting safe service"}`
                : "Automatic phase recommendations active."}
          </p>
          <Button
            variant="outline"
            size="sm"
            disabled={!enabled || pending || !phase}
            onClick={() => selectPhase(null)}
          >
            Resume automatic
          </Button>
        </div>
        {state?.runId && (
          <Button
            variant="ghost"
            size="sm"
            className="self-start"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(state.runId ?? "");
                toast.success("Run ID copied");
              } catch {
                toast.error("Could not copy the run ID");
              }
            }}
          >
            Copy run ID
          </Button>
        )}
      </CardContent>
    </Card>
  );
}
