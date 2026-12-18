"use client";

import * as React from "react";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { api } from "@/lib/api-client";
import type { PairedEvaluationEvidence } from "@/lib/types";

export function PairedEvaluationCard({ scenarioId }: { scenarioId: string }) {
  const [evidence, setEvidence] =
    React.useState<PairedEvaluationEvidence | null>(null);
  React.useEffect(() => {
    let cancelled = false;
    api.getPairedEvaluation(scenarioId).then(
      (data) => {
        if (!cancelled) setEvidence(data);
      },
      () => {
        if (!cancelled) setEvidence(null);
      },
    );
    return () => {
      cancelled = true;
    };
  }, [scenarioId]);

  if (!evidence || evidence.scenarioId !== scenarioId) return null;
  const complete = evidence.rows.every((row) => row.completed === row.offered);
  const noIncidents = evidence.rows.every(
    (row) => row.teleports === 0 && row.collisions === 0,
  );

  return (
    <Card>
      <CardHeader>
        <CardTitle className="font-heading text-base font-semibold">
          Recorded paired evaluation ·{" "}
          {scenarioId === "sapon-peak" ? "Peak" : "Off-peak"}
        </CardTitle>
        <CardDescription>
          {evidence.seeds.length} identical arrival schedules per controller ·{" "}
          {evidence.demandDurationSec}s demand window, followed by drain. Delay
          includes stopped waiting and insertion delay. Emergency journey
          includes insertion delay and route duration.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Controller</TableHead>
                <TableHead className="text-right">Delay (s)</TableHead>
                <TableHead className="text-right">
                  Emergency journey (s)
                </TableHead>
                <TableHead className="text-right">Mean queue (veh)</TableHead>
                <TableHead className="text-right">Throughput (veh/h)</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {evidence.rows.map((row) => (
                <TableRow
                  key={row.kind}
                  className={
                    row.kind === "automatic"
                      ? "bg-primary/10 font-medium"
                      : undefined
                  }
                >
                  <TableCell>{row.label}</TableCell>
                  <TableCell className="text-right tabular-nums">
                    {row.delaySec.toFixed(2)}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {row.emergencyJourneySec.toFixed(2)}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {row.meanQueue.toFixed(2)}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {row.throughputVehPerHour.toFixed(0)}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
        <p className="text-xs text-muted-foreground">
          Seeds {evidence.seeds.join(", ")}. Recorded evidence from the
          synthetic simulation experiments.{" "}
          {complete
            ? "All offered journeys completed."
            : "Some journeys remained incomplete."}{" "}
          {noIncidents && "Zero recorded collisions or teleports."}
        </p>
      </CardContent>
    </Card>
  );
}
