"use client";
import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, LabelList, XAxis, YAxis } from "recharts";
import { ChartContainer, ChartLegend, ChartLegendContent, ChartTooltip, ChartTooltipContent, type ChartConfig } from "@/components/ui/chart";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { Usage } from "@/lib/api";
import { model, num, short, usd } from "@/lib/format";

// The colour belongs to the step, wherever it appears. Checked for colour-blind readers in this order, on both backgrounds.
export const STEPS = { score: { label: "Scoring", color: "var(--chart-1)" }, label: { label: "Labels", color: "var(--chart-2)" }, write: { label: "Titles and captions", color: "var(--chart-3)" } } satisfies ChartConfig;
export const TICK = { fill: "var(--muted-foreground)" };
/** The top of an axis with four even steps in round numbers. */
export const top = (n: number) => { const p = 10 ** Math.floor(Math.log10(Math.max(n, 1e-9))); return [1, 2, 4, 8, 10].map((k) => k * p).find((k) => k >= n) ?? n; };
export const ticks = (n: number) => [0, 1, 2, 3, 4].map((i) => (i * top(n)) / 4);
const KEYS = ["score", "label", "write"] as const;
const say = (d: string) => new Date(`${d}T12:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" });

/** What was spent on each day, by step. */
export function Daily({ rows, days, className = "h-64" }: { rows: Usage["rows"]; days: number; className?: string }) {
  const data = useMemo(() => {
    const end = new Date(), out = new Map<string, { day: string; score: number; label: number; write: number }>();
    for (let i = days - 1; i >= 0; i--) { const d = new Date(end.getFullYear(), end.getMonth(), end.getDate() - i, 12), day = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; out.set(day, { day, score: 0, label: 0, write: 0 }); }
    for (const r of rows) { const d = out.get(r.day); if (d) d[r.step] += r.usd; }
    return [...out.values()];
  }, [rows, days]);
  const most = Math.max(1, ...data.map((d) => d.score + d.label + d.write));
  return (
    <ChartContainer config={STEPS} className={`aspect-auto w-full ${className}`}>
      <BarChart data={data} accessibilityLayer margin={{ left: 0, right: 4, top: 8 }}>
        <CartesianGrid vertical={false} />
        <XAxis dataKey="day" tick={TICK} tickFormatter={say} tickLine={false} axisLine={false} minTickGap={28} tickMargin={8} />
        <YAxis tick={TICK} domain={[0, top(most)]} ticks={ticks(most)} tickFormatter={(v) => `$${+v.toFixed(2)}`} tickLine={false} axisLine={false} width={44} />
        <ChartTooltip content={<ChartTooltipContent labelFormatter={(d) => say(String(d))} formatter={(v, k) => <span className="flex w-full items-center gap-2"><i className="size-2.5 rounded-[2px]" style={{ background: STEPS[k as keyof typeof STEPS].color }} /><span className="text-muted-foreground">{STEPS[k as keyof typeof STEPS].label}</span><b className="ml-auto pl-3 font-medium tabular-nums">{usd(Number(v))}</b></span>} />} />
        <ChartLegend itemSorter={null} content={<ChartLegendContent />} />
        {KEYS.map((k, i) => <Bar key={k} dataKey={k} stackId="day" fill={`var(--color-${k})`} maxBarSize={24} stroke="var(--card)" strokeWidth={data.length > 45 ? 0 : 1} radius={i === 2 ? [4, 4, 0, 0] : 0} isAnimationActive={false} />)}
      </BarChart>
    </ChartContainer>
  );
}

/** Bars from the left, the longest first, each with its own number. */
export function Ranked({ data, format = usd, label }: { data: { name: string; value: number; more?: string }[]; format?: (n: number) => string; label: string }) {
  return (
    <ChartContainer config={{ value: { label, color: "var(--chart-1)" } }} className="aspect-auto w-full" style={{ height: data.length * 38 + 8 }}>
      <BarChart data={data} layout="vertical" accessibilityLayer margin={{ left: 0, right: 56, top: 0, bottom: 0 }}>
        <XAxis type="number" hide /><YAxis type="category" dataKey="name" tick={TICK} tickLine={false} axisLine={false} width={92} />
        <ChartTooltip cursor={false} content={<ChartTooltipContent hideIndicator formatter={(v, _, item) => <span>{format(Number(v))}{item.payload.more ? <span className="text-muted-foreground"> · {item.payload.more}</span> : null}</span>} />} />
        <Bar dataKey="value" fill="var(--color-value)" maxBarSize={18} radius={[0, 4, 4, 0]} isAnimationActive={false}><LabelList dataKey="value" position="right" formatter={(v) => format(Number(v))} className="fill-foreground" /></Bar>
      </BarChart>
    </ChartContainer>
  );
}

/** One column for each of many small steps: years, or scores from 0 to 10. */
export function Columns({ data, label, className = "h-52", strong }: { data: { x: string; n: number }[]; label: string; className?: string; strong?: (x: string) => boolean }) {
  const most = Math.max(4, ...data.map((d) => d.n));
  return (
    <ChartContainer config={{ n: { label, color: "var(--chart-1)" } }} className={`aspect-auto w-full ${className}`}>
      <BarChart data={data} accessibilityLayer margin={{ left: 0, right: 4, top: 8 }}>
        <CartesianGrid vertical={false} />
        <XAxis dataKey="x" tick={TICK} tickLine={false} axisLine={false} tickMargin={8} minTickGap={12} /><YAxis tick={TICK} domain={[0, top(most)]} ticks={ticks(most)} tickFormatter={short} tickLine={false} axisLine={false} width={44} />
        <ChartTooltip content={<ChartTooltipContent formatter={(v) => <span className="tabular-nums">{num(Number(v))} {label}</span>} />} />
        <Bar dataKey="n" maxBarSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false}>{data.map((d) => <Cell key={d.x} fill={!strong || strong(d.x) ? "var(--chart-1)" : "var(--muted-foreground)"} fillOpacity={!strong || strong(d.x) ? 1 : 0.35} />)}</Bar>
      </BarChart>
    </ChartContainer>
  );
}

export function Spending({ usage }: { usage: Usage }) {
  const [days, setDays] = useState("30");
  return (
    <>
      <div className="mb-3 flex"><ToggleGroup type="single" variant="outline" size="sm" value={days} onValueChange={(v) => v && setDays(v)} aria-label="How many days" className="ml-auto">{["14", "30", "90"].map((d) => <ToggleGroupItem key={d} value={d}>{d} days</ToggleGroupItem>)}</ToggleGroup></div>
      <Daily rows={usage.rows} days={+days} className="h-72" />
    </>
  );
}

export function UsageTable({ rows }: { rows: Usage["rows"] }) {
  const sums = new Map<string, { step: Usage["rows"][number]["step"]; model: string; calls: number; read: number; wrote: number; usd: number }>();
  for (const r of rows) { const k = `${r.step} ${r.model}`, s = sums.get(k) ?? { step: r.step, model: r.model, calls: 0, read: 0, wrote: 0, usd: 0 }; s.calls += r.calls; s.read += r.read; s.wrote += r.wrote; s.usd += r.usd; sums.set(k, s); }
  return (
    <Table>
      <TableHeader><TableRow><TableHead>Step</TableHead><TableHead>Model</TableHead>{["Questions", "Tokens read", "Tokens written", "Each 1,000", "Spent"].map((h) => <TableHead key={h} className="text-right">{h}</TableHead>)}</TableRow></TableHeader>
      <TableBody>{[...sums.values()].sort((a, b) => b.usd - a.usd).map((s) => (
        <TableRow key={`${s.step} ${s.model}`}><TableCell><span className="flex items-center gap-2"><i className="size-2.5 rounded-[2px]" style={{ background: STEPS[s.step].color }} />{STEPS[s.step].label}</span></TableCell><TableCell>{model(s.model)}</TableCell>
          {[num(s.calls), short(s.read), short(s.wrote), usd((s.usd / Math.max(1, s.calls)) * 1000), usd(s.usd)].map((v, i) => <TableCell key={i} className="text-right tabular-nums">{v}</TableCell>)}</TableRow>))}</TableBody>
    </Table>
  );
}
