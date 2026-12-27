"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { X } from "lucide-react";
import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts";
import { Button } from "@/components/ui/button";
import { ChartContainer, ChartTooltip, ChartTooltipContent } from "@/components/ui/chart";
import { Table, TableBody, TableCell, TableFooter, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Shots, type Asked } from "@/components/shots";
import { TICK, ticks, top } from "@/components/charts";
import { useApi, type Person } from "@/lib/api";
import { num, short } from "@/lib/format";

const WHAT = [["all", "All"], ["kept", "Kept"], ["scored", "Scored"], ["trips", "On trips"], ["placed", "With a place"], ["camera", "With a camera"], ["out", "Left out"]] as const;
const SAY: Record<string, string> = { all: "Every image", kept: "The best frame of each view, without what was left out", scored: "Photos a model scored", trips: "Photos in a trip that was found", placed: "Photos whose file says where they were taken", camera: "Photos whose file names a camera", out: "Screenshots, documents, private and received pictures" };
const COLOURS = 5, OTHERS = "others";

/** Images by year, stacked by person. A person keeps the colour, whoever else is shown; the smallest libraries are one part. */
export function Crowd({ crowd }: { crowd: Person[] }) {
  const { data: facts } = useApi<Record<string, Record<string, Record<string, number>>>>("counted"), [what, setWhat] = useState("all"), [as, setAs] = useState("chart"), [open, setOpen] = useState<{ who: string; year: string } | null>(null);
  const parts = useMemo(() => {
    const big = [...crowd].filter((p) => p.images).sort((a, b) => b.images - a.images), rest = big.slice(COLOURS);
    return [...big.slice(0, COLOURS).map((p, i) => ({ key: p.id, name: p.name.split(" ")[0], ids: [p.id], colour: `var(--chart-${i + 1})` })), ...(rest.length ? [{ key: OTHERS, name: "Others", ids: rest.map((p) => p.id), colour: "var(--muted-foreground)" }] : [])];
  }, [crowd]);
  const [off, setOff] = useState<string[]>([]), shown = parts.filter((p) => !off.includes(p.key)), ready = what === "all" || !!facts;
  const rows = useMemo(() => {
    const years = (id: string) => (what === "all" ? crowd.find((p) => p.id === id)?.taken : facts?.[id]?.[what]) ?? {}, all = new Map<string, number>();
    crowd.forEach((p) => Object.entries(p.taken).forEach(([y, n]) => all.set(y, (all.get(y) ?? 0) + n)));
    const l = [...all].filter(([, n]) => n > 500).map(([y]) => +y).sort((a, b) => a - b), end = Math.max(0, ...[...all.keys()].map(Number));
    const out = Array.from({ length: l.length ? end - l[0] + 1 : 0 }, (_, i) => { const y = String(l[0] + i); return { year: y, ...Object.fromEntries(parts.map((p) => [p.key, p.ids.reduce((a, id) => a + (years(id)[y] ?? 0), 0)])) } as { year: string } & Record<string, number | string>; });
    return out.slice(Math.max(0, out.findIndex((r) => parts.some((p) => Number(r[p.key]) > 0))));
  }, [crowd, facts, what, parts]);
  const sum = (r: Record<string, number | string>) => shown.reduce((a, p) => a + Number(r[p.key]), 0), most = Math.max(4, ...rows.map(sum)), total = rows.reduce((a, r) => a + sum(r), 0), one = open && parts.find((p) => p.key === open.who);
  const names = Object.fromEntries(crowd.map((p) => [p.id, p.name])), ask = useMemo<Asked | null>(() => (open && one ? { people: one.ids, from: `${open.year}-01-01`, to: `${open.year}-12-31`, ...(what !== "all" && { kind: what }) } : null), [open, one, what]);
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <ToggleGroup type="single" variant="outline" size="sm" value={what} onValueChange={(v) => { if (v) { setWhat(v); setOpen(null); } }} aria-label="What to count" className="flex-wrap">{WHAT.map(([k, n]) => <ToggleGroupItem key={k} value={k}>{n}</ToggleGroupItem>)}</ToggleGroup>
        <ToggleGroup type="single" variant="outline" size="sm" value={as} onValueChange={(v) => v && setAs(v)} aria-label="Chart or table" className="ml-auto"><ToggleGroupItem value="chart">Chart</ToggleGroupItem><ToggleGroupItem value="table">Table</ToggleGroupItem></ToggleGroup>
      </div>
      <p className="text-sm text-muted-foreground" aria-live="polite">{SAY[what]}: {ready ? num(total) : "counting"}</p>
      <div className="flex flex-wrap gap-1" role="group" aria-label="Whose images">{parts.map((p) => { const on = !off.includes(p.key); return <Button key={p.key} variant="ghost" size="sm" aria-pressed={on} onClick={() => setOff(on ? [...off, p.key] : off.filter((x) => x !== p.key))} className={on ? "" : "text-muted-foreground line-through"}><i className="size-2.5 rounded-[2px]" style={{ background: p.colour, opacity: on ? 1 : 0.3 }} />{p.name}</Button>; })}</div>
      {as === "chart" ? <ChartContainer config={Object.fromEntries(parts.map((p) => [p.key, { label: p.name, color: p.colour }]))} className={`aspect-auto h-64 w-full ${ready ? "" : "opacity-50"}`}>
        <BarChart data={rows} accessibilityLayer margin={{ left: 0, right: 4, top: 8 }}><CartesianGrid vertical={false} />
          <XAxis dataKey="year" tick={TICK} tickLine={false} axisLine={false} tickMargin={8} minTickGap={12} /><YAxis tick={TICK} domain={[0, top(most)]} ticks={ticks(most)} tickFormatter={short} tickLine={false} axisLine={false} width={44} />
          <ChartTooltip content={<ChartTooltipContent formatter={(v, k) => <span className="flex w-full items-center gap-2"><i className="size-2.5 rounded-[2px]" style={{ background: parts.find((p) => p.key === k)?.colour }} />{parts.find((p) => p.key === k)?.name}<b className="ml-auto pl-3 font-medium tabular-nums">{num(Number(v))}</b></span>} />} />
          {shown.map((p, i) => <Bar key={p.key} dataKey={p.key} stackId="a" fill={p.colour} maxBarSize={24} stroke="var(--card)" strokeWidth={1} radius={i === shown.length - 1 ? [4, 4, 0, 0] : 0} isAnimationActive={false} className={what === "out" ? "" : "cursor-pointer"} onClick={(d) => what !== "out" && setOpen({ who: p.key, year: String((d.payload as { year: string }).year) })} />)}
        </BarChart></ChartContainer>
        : <Table><TableHeader><TableRow><TableHead>Year</TableHead>{shown.map((p) => <TableHead key={p.key} className="text-right">{p.name}</TableHead>)}<TableHead className="text-right">Together</TableHead></TableRow></TableHeader>
          <TableBody>{[...rows].reverse().map((r) => <TableRow key={r.year}><TableCell>{r.year}</TableCell>{shown.map((p) => <TableCell key={p.key} className="text-right tabular-nums">{Number(r[p.key]) && what !== "out" ? <button type="button" className="underline decoration-dotted underline-offset-4" onClick={() => setOpen({ who: p.key, year: r.year })}>{num(Number(r[p.key]))}</button> : num(Number(r[p.key]))}</TableCell>)}<TableCell className="text-right font-medium tabular-nums">{num(sum(r))}</TableCell></TableRow>)}</TableBody>
          <TableFooter><TableRow><TableCell>All years</TableCell>{shown.map((p) => <TableCell key={p.key} className="text-right tabular-nums">{num(rows.reduce((a, r) => a + Number(r[p.key]), 0))}</TableCell>)}<TableCell className="text-right tabular-nums">{num(total)}</TableCell></TableRow></TableFooter></Table>}
      {what === "out" ? <p className="text-sm text-muted-foreground">What was left out can be looked at under <Link href="/held" className="underline underline-offset-4">Held back</Link>, each person their own.</p> : !open && <p className="text-xs text-muted-foreground">Choose a part of a column to see its photos.</p>}
      {open && one && ask && <section className="grid gap-2 border-t pt-4" aria-label="Photos"><div className="flex items-center gap-2"><h3 className="font-medium">{one.name}, {open.year}{what !== "all" && `: ${WHAT.find(([k]) => k === what)![1].toLowerCase()}`}</h3><Button variant="ghost" size="icon-sm" className="ml-auto" aria-label="Close" onClick={() => setOpen(null)}><X /></Button></div>
        <Shots ask={ask} names={names} note={(of) => `${num(of)} that you can open and that were not held back, the latest first`} empty="None that you can open in Immich." /></section>}
    </div>
  );
}
