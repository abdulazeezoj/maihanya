"use client";

import { Bar, BarChart, CartesianGrid, Cell, XAxis, YAxis } from "recharts";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  type ChartConfig,
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
} from "@/components/ui/chart";
import type { EvaluationMetrics } from "@/lib/types";

const chartConfig = {
  intelligent: {
    label: "Intelligent controller",
    color: "var(--primary)",
  },
  fixedTime: {
    label: "Fixed-time baseline",
    color: "var(--muted-foreground)",
  },
} satisfies ChartConfig;

const METRICS = [
  {
    key: "avgWaitingTimeSec",
    label: "Mean approach wait",
    unit: "s",
    lower: true,
  },
  {
    key: "avgQueueLength",
    label: "Mean approach queue",
    unit: "veh",
    lower: true,
  },
  {
    key: "throughputVehPerHour",
    label: "Throughput",
    unit: "veh/h",
    lower: false,
  },
  {
    key: "priorityResponseTimeSec",
    label: "Priority response",
    unit: "s",
    lower: true,
  },
] as const;

export function EvaluationComparisonChart({
  intelligent,
  fixedTime,
}: {
  intelligent: EvaluationMetrics | undefined;
  fixedTime: EvaluationMetrics | undefined;
}) {
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      {METRICS.map(({ key, label, unit, lower }) => {
        // Each metric has its own scale, so counts and durations remain distinct.
        const data = [
          {
            name: "Intelligent",
            value: intelligent?.[key] ?? 0,
            fill: "var(--color-intelligent)",
          },
          {
            name: "Fixed-time",
            value: fixedTime?.[key] ?? 0,
            fill: "var(--color-fixedTime)",
          },
        ];
        return (
          <Card key={key}>
            <CardHeader>
              <CardTitle className="font-heading text-base font-semibold">
                {label} ({unit})
              </CardTitle>
              <CardDescription>
                {lower ? "Lower is better." : "Higher is better."}
              </CardDescription>
            </CardHeader>
            <CardContent className="px-2 sm:px-6">
              <ChartContainer
                config={chartConfig}
                className="aspect-auto h-[200px] w-full"
              >
                <BarChart data={data}>
                  <CartesianGrid vertical={false} />
                  <XAxis dataKey="name" tickLine={false} axisLine={false} />
                  <YAxis tickLine={false} axisLine={false} tickMargin={8} />
                  <ChartTooltip
                    content={<ChartTooltipContent hideLabel />}
                    formatter={(value) =>
                      `${Number(value).toLocaleString()} ${unit}`
                    }
                  />
                  <Bar dataKey="value" radius={4} isAnimationActive={false}>
                    {data.map((entry) => (
                      <Cell key={entry.name} fill={entry.fill} />
                    ))}
                  </Bar>
                </BarChart>
              </ChartContainer>
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}
