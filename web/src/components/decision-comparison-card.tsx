"use client";

import { ArrowRightIcon } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import type { SchedulerDecision } from "@/lib/types";

const REASON_VARIANT: Record<
  SchedulerDecision["reasonCode"],
  "default" | "secondary" | "destructive" | "outline"
> = {
  model_accepted: "outline",
  manual_accepted: "default",
  warden_accepted: "secondary",
  min_green_hold: "secondary",
  max_green_force: "secondary",
  anti_starvation_force: "default",
  emergency_preempt: "destructive",
};

export function DecisionComparisonCard({
  decision,
}: {
  decision: SchedulerDecision | null;
}) {
  const matched =
    decision?.recommendation != null &&
    decision.recommendation.recommendedPhase === decision.appliedPhase;

  if (!decision) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="font-heading text-base font-semibold">
            Model vs. Scheduler
          </CardTitle>
          <CardDescription>
            The model's recommendation is advisory only: the scheduler is the
            sole authority over what's applied.
          </CardDescription>
        </CardHeader>
        <CardContent className="text-xs text-muted-foreground">
          No decision recorded yet. Select and run a scenario above.
        </CardContent>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="font-heading text-base font-semibold">
          Model vs. Scheduler
        </CardTitle>
        <CardDescription>
          The model's recommendation is advisory only: the scheduler is the sole
          authority over what's applied.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {decision.manualCommand?.phase && (
          <div className="flex items-center justify-between gap-2 rounded-md border border-border p-2">
            <span className="text-xs text-muted-foreground">
              Warden request
            </span>
            <span className="text-sm font-semibold">
              {decision.manualCommand.phase}
            </span>
          </div>
        )}
        {decision.wardenRecommendation && (
          <div className="flex items-center justify-between gap-2 rounded-md border border-border p-2">
            <span className="text-xs text-muted-foreground">
              Demand-aware advice
            </span>
            <span className="text-sm font-semibold">
              {decision.wardenRecommendation.recommendedPhase}
            </span>
          </div>
        )}
        <div className="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-3">
          <div className="flex min-w-0 flex-col gap-1">
            <span className="text-xs text-muted-foreground">Model rec.</span>
            <span className="break-words text-sm font-semibold">
              {decision.recommendation
                ? decision.recommendation.recommendedPhase
                : decision.reasonCode === "emergency_preempt"
                  ? "bypassed (emergency pre-emption)"
                  : "no recommendation"}
            </span>
            <span className="text-xs text-muted-foreground">
              {decision.recommendation
                ? `${Math.round(decision.recommendation.confidence * 100)}% confidence`
                : " "}
            </span>
          </div>
          <ArrowRightIcon className="size-4 shrink-0 text-muted-foreground" />
          <div className="flex min-w-0 flex-col gap-1 text-right">
            <span className="text-xs text-muted-foreground">Applied</span>
            <span className="break-words text-sm font-semibold">
              {decision.appliedPhase}
            </span>
            <span className="text-xs text-muted-foreground">
              {!decision.recommendation
                ? "scheduler decision"
                : matched
                  ? "matched recommendation"
                  : "overridden"}
            </span>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant={REASON_VARIANT[decision.reasonCode]}>
            {decision.reasonCode}
          </Badge>
          {decision.reasonDetail && (
            <span className="text-xs text-muted-foreground">
              {decision.reasonDetail}
            </span>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
