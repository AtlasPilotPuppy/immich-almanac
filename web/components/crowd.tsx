"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts";
import { Button } from "@/components/ui/button";
import { ChartContainer, ChartTooltip, ChartTooltipContent } from "@/components/ui/chart";
import { Table, TableBody, TableCell, TableFooter, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Shots, type Asked } from "@/components/shots";
import { TICK, ticks, top } from "@/components/charts";
import { Ago } from "@/components/reach";
import { EACH_MINUTE, useApi, type Counted, type Person } from "@/lib/api";
import { count, num, short } from "@/lib/format";
import { cn } from "@/lib/utils";

const WHAT = [["all", "All"], ["kept", "Kept"], ["scored", "Scored"], ["trips", "On trips"], ["placed", "With a place"], ["camera", "With a camera"], ["out", "Left out"]] as const;
const SAY: Record<string, string> = { all: "Every image", kept: "The best frame of each view, without what was left out", scored: "Photos a model scored", trips: "Photos in a trip that was found", placed: "Photos whose file says where they were taken", camera: "Photos whose file names a camera", out: "Screenshots, documents, private and received pictures" };
/** How far a photo is, in the order of the bar above: every photo is in one of them. */
const STATES = [
  { key: "sent", name: "Sent to a model", of: ["sent"], colour: "var(--chart-1)" }, { key: "send", name: "Still to send", of: ["to_send"], colour: "var(--chart-4)" },
  { key: "free", name: "Done without a model", of: ["repeat", "weak", "ordinary", "no_memory", "people"], colour: "var(--chart-3)" }, { key: "private", name: "Held back", of: ["private"], colour: "var(--chart-7)" },
  { key: "later", name: "Not sorted yet", of: ["later"], colour: "color-mix(in oklab, var(--muted-foreground) 30%, var(--card))" },
  { key: "aside", name: "Set aside", of: ["misdated", "archived"], colour: "color-mix(in oklab, var(--muted-foreground) 65%, var(--card))" }];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], COLOURS = 5, OTHERS = "others", FIRST = 1826;  // the first photo there is
type Part = { key: string; name: string; colour: string; ids: string[]; whats: string[] };
type Row = { at: string; name: string } & Record<string, number | string>;

function Pick_<T extends string>({ value, all, set, label, className }: { value: T; all: readonly (readonly [T, string])[]; set: (v: T) => void; label: string; className?: string }) {
  return <ToggleGroup type="single" variant="outline" size="sm" value={value} onValueChange={(v) => v && set(v as T)} aria-label={label} className={cn("flex-wrap", className)}>{all.map(([k, n]) => <ToggleGroupItem key={k} value={k}>{n}</ToggleGroupItem>)}</ToggleGroup>;
}

/** Images over time, in two readings: whose they are, and how far Almanac is with them. A person or a state keeps its colour, whatever else is shown. */
export function Crowd({ crowd }: { crowd: Person[] }) {
  const { data: d, error } = useApi<Counted>("counted", EACH_MINUTE);
  const [by, setBy] = useState<"who" | "state">("state"), [what, setWhat] = useState("all"), [as, setAs] = useState<"chart" | "grid" | "table">("chart"), [year, setYear] = useState<string | null>(null), [ten, setTen] = useState<string | null>(null), [tens, setTens] = useState(false), [share, setShare] = useState<"n" | "share">("n");
  const [off, setOff] = useState<string[]>([]), [hidden, setHidden] = useState<string[]>([]), [open, setOpen] = useState<{ part: string; at: string } | null>(null);
  const people = useMemo(() => [...crowd].filter((p) => p.images).sort((a, b) => b.images - a.images), [crowd]);
  const groups = useMemo<Part[]>(() => { const rest = people.slice(COLOURS); return [...people.slice(0, COLOURS).map((p, i) => ({ key: p.id, name: p.name.split(" ")[0], ids: [p.id], colour: `var(--chart-${i + 1})`, whats: [] })), ...(rest.length ? [{ key: OTHERS, name: "Others", ids: rest.map((p) => p.id), colour: "var(--muted-foreground)", whats: [] }] : [])]; }, [people]);
  // By state every person can be chosen alone; by person the smallest libraries are one part.
  const who = by === "who" ? groups : people.map((p) => ({ key: p.id, name: p.name.split(" ")[0], ids: [p.id], colour: "", whats: [] })), on = who.filter((p) => !off.includes(p.key));
  const parts: Part[] = by === "who" ? on.map((p) => ({ ...p, whats: [what] })) : STATES.filter((s) => !hidden.includes(s.key)).map((s) => ({ ...s, ids: on.flatMap((p) => p.ids), whats: s.of }));
  const span = useMemo(() => {
    const sum = new Map<string, number>();
    Object.values(d?.n ?? {}).forEach((x) => Object.entries(x.all ?? {}).forEach(([m, n]) => m && sum.set(m.slice(0, 4), (sum.get(m.slice(0, 4)) ?? 0) + n)));
    const l = [...sum].filter(([y, n]) => n > 0 && +y >= FIRST).map(([y]) => +y), now = new Date().getFullYear();
    return l.length ? Array.from({ length: now - Math.min(...l) + 1 }, (_, i) => String(Math.min(...l) + i)) : [];
  }, [d]);
  const steps = year ? MONTHS.map((name, i) => ({ at: `${year}-${String(i + 1).padStart(2, "0")}`, name })) : tens ? [...new Set(span.map((y) => y.slice(0, 3)))].map((t) => ({ at: t, name: `${t}0s` })) : span.filter((y) => !ten || y.startsWith(ten)).map((y) => ({ at: y, name: y })), long = steps.length > 30;
  if (error) return <p className="text-sm text-warn">{error.message}</p>;
  if (!d) return <p className="grid h-64 place-items-center text-sm text-muted-foreground">Counting</p>;

  const many = (ids: string[], whats: string[], at: string) => ids.reduce((a, id) => a + whats.reduce((b, w) => b + Object.entries(d.n[id]?.[w] ?? {}).reduce((c, [m, n]) => c + (m && m.startsWith(at) ? n : 0), 0), 0), 0);
  const all: Row[] = steps.map((s) => ({ ...s, ...Object.fromEntries(parts.map((p) => [p.key, many(p.ids, p.whats, s.at)])) }) as Row), first = all.findIndex((r) => parts.some((p) => Number(r[p.key]) > 0)), rows = year || ten ? all : all.slice(Math.max(0, first));
  const sum = (r: Row) => parts.reduce((a, p) => a + Number(r[p.key]), 0), total = rows.reduce((a, r) => a + sum(r), 0), part = share === "share", most = Math.max(4, ...rows.map(sum));
  const drawn = part ? rows.map((r) => ({ ...r, ...Object.fromEntries(parts.map((p) => [p.key, sum(r) ? (Number(r[p.key]) / sum(r)) * 100 : 0])) })) : rows;
  const bare = year ? on.flatMap((p) => p.ids).reduce((a, id) => a + (by === "who" ? [what] : ["all"]).reduce((b, w) => b + (d.n[id]?.[w]?.[year] ?? 0), 0), 0) : 0;
  const kind = (p: Part) => (by === "who" ? (what === "out" ? null : what) : p.key === "sent" ? "scored" : null), looks = (p: Part) => kind(p) !== null, one = open && parts.find((p) => p.key === open.part);
  const start = (at: string) => (at.length === 3 ? `${at}0-01-01` : at.length === 4 ? `${at}-01-01` : `${at}-01`), end = (at: string) => (at.length === 3 ? `${at}9-12-31` : at.length === 4 ? `${at}-12-31` : `${at}-${new Date(+at.slice(0, 4), +at.slice(5), 0).getDate()}`), named = (at: string) => (at.length === 3 ? `${at}0s` : at.length === 4 ? at : `${MONTHS[+at.slice(5) - 1]} ${at.slice(0, 4)}`);
  const ask: Asked | null = open && one ? { people: one.ids, from: start(open.at), to: end(open.at), ...(kind(one) !== "all" && { kind: kind(one)! }) } : null;
  const press = (p: Part, at: string) => { if (looks(p)) setOpen({ part: p.key, at }); else if (!year) into(at); }, into = (y: string | null) => { setOpen(null); setTens(false); if (y?.length === 3) { setTen(y); setYear(null); } else setYear(y); }, wide = (g: string) => { setOpen(null); setTen(null); setTens(g === "tens"); setYear(g === "month" ? (year ?? span.at(-1) ?? null) : null); }, alone = (id: string) => { setOff(who.filter((p) => p.key !== id).map((p) => p.key)); setOpen(null); };
  const step = (n: number) => { const i = span.indexOf(year!) + n; if (span[i]) into(span[i]); }, names = Object.fromEntries(crowd.map((p) => [p.id, p.name]));
  const legend = (p: { key: string; name: string; colour: string }, is: boolean, turn: () => void) => <Button key={p.key} variant="ghost" size="sm" aria-pressed={is} onClick={turn} className={is ? "" : "text-muted-foreground line-through"}>{p.colour && <i className="size-2.5 rounded-[2px]" style={{ background: p.colour, opacity: is ? 1 : 0.3 }} />}{p.name}</Button>;
  const flip = (l: string[], k: string) => (l.includes(k) ? l.filter((x) => x !== k) : [...l, k]);
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Pick_ label="What the colours show" value={by} all={[["state", "How far"], ["who", "Whose"]]} set={(v) => { setBy(v); setOff([]); setOpen(null); if (v === "who" && as === "grid") setAs("chart"); }} />
        <span className="flex items-center gap-1"><Pick_ label="By decade, year or month" value={year ? "month" : tens ? "tens" : "year"} all={[["tens", "Decades"], ["year", "Years"], ["month", "Months"]]} set={wide} />
          {!year && !tens && ten && <Button variant="outline" size="sm" onClick={() => setTen(null)}>{ten}0s<X aria-label="Show all years" /></Button>}
          {year && <span className="flex items-center"><Button variant="ghost" size="icon-sm" aria-label="The year before" disabled={year === span[0]} onClick={() => step(-1)}><ChevronLeft /></Button><b className="text-sm font-medium tabular-nums" aria-live="polite">{year}</b><Button variant="ghost" size="icon-sm" aria-label="The next year" disabled={year === span.at(-1)} onClick={() => step(1)}><ChevronRight /></Button></span>}</span>
        {as === "chart" && <Pick_ label="Numbers or shares" value={share} all={[["n", "Numbers"], ["share", "Share"]]} set={setShare} />}
        <Pick_ label="Chart, grid or table" value={as} all={by === "state" ? [["chart", "Chart"], ["grid", "Each person"], ["table", "Table"]] : [["chart", "Chart"], ["table", "Table"]]} set={setAs} className="sm:ml-auto" />
      </div>
      {by === "who" && <Pick_ label="What to count" value={what} all={WHAT.map(([k, n]) => [k, n] as const) as [string, string][]} set={(v) => { setWhat(v); setOpen(null); }} />}
      <div className="grid gap-1">
        {as !== "grid" && <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Whose images">{who.map((p) => legend(p, on.includes(p), () => setOff(on.length === who.length ? who.filter((x) => x.key !== p.key).map((x) => x.key) : on.length === 1 && on[0].key === p.key ? [] : who.filter((x) => (x.key === p.key ? on.includes(x) : !on.includes(x))).map((x) => x.key))))}{on.length < who.length && <Button variant="outline" size="xs" onClick={() => setOff([])}>Everybody</Button>}</div>}
        {by === "state" && <div className="flex flex-wrap gap-1" role="group" aria-label="How far they are">{STATES.map((s) => legend(s, !hidden.includes(s.key), () => setHidden(flip(hidden, s.key))))}</div>}</div>
      <p className="text-sm text-muted-foreground" aria-live="polite">{by === "who" ? SAY[what] : on.length === 1 ? names[on[0].key] : "Every image, by how far Almanac is with it"}{year ? `, ${year}` : ten && !tens ? `, ${ten}0s` : ""}: <b className="font-medium text-foreground tabular-nums">{num(total)}</b>. Counted <Ago at={d.at} />.</p>
      {as === "chart" ? <div ref={newest} key={`${long}`} className="overflow-x-auto"><ChartContainer config={Object.fromEntries(parts.map((p) => [p.key, { label: p.name, color: p.colour }]))} className="aspect-auto h-64 w-full" style={long ? { minWidth: steps.length * 13 } : undefined}>
        <BarChart data={drawn} accessibilityLayer margin={{ left: 0, right: 4, top: 8 }}><CartesianGrid vertical={false} />
          <XAxis dataKey="name" tick={TICK} tickLine={false} axisLine={false} tickMargin={8} minTickGap={12} /><YAxis orientation={long ? "right" : "left"} tick={TICK} domain={[0, part ? 100 : top(most)]} ticks={part ? [0, 25, 50, 75, 100] : ticks(most)} tickFormatter={(v) => (part ? `${v}%` : short(v))} tickLine={false} axisLine={false} width={44} />
          <ChartTooltip content={<ChartTooltipContent formatter={(v, k, x) => { const p = parts.find((q) => q.key === k), r = rows.find((q) => q.at === (x.payload as Row).at); return <span className="flex w-full items-center gap-2"><i className="size-2.5 rounded-[2px]" style={{ background: p?.colour }} />{p?.name}<b className="ml-auto pl-3 font-medium tabular-nums">{num(Number(r?.[String(k)] ?? 0))}{part && ` · ${Math.round(Number(v))}%`}</b></span>; }} />} />
          {parts.map((p, i) => <Bar key={p.key} dataKey={p.key} stackId="a" fill={p.colour} maxBarSize={28} minPointSize={(v) => (Number(v) > 0 ? 3 : 0)} stroke="var(--card)" strokeWidth={1} radius={i === parts.length - 1 ? [4, 4, 0, 0] : 0} isAnimationActive={false} className={looks(p) || !year ? "cursor-pointer" : ""} onClick={(x) => press(p, (x.payload as Row).at)} />)}
        </BarChart></ChartContainer></div>
        : as === "grid" ? <Everyone people={people} steps={rows.map((r) => ({ at: r.at, name: r.name }))} parts={parts} many={many} pick={(id, at) => { alone(id); setAs("chart"); if (!year) into(at); }} long={long} />
        : <Table><TableHeader><TableRow><TableHead>{year ? "Month" : tens ? "Decade" : "Year"}</TableHead>{parts.map((p) => <TableHead key={p.key} className="text-right">{p.name}</TableHead>)}<TableHead className="text-right">Together</TableHead></TableRow></TableHeader>
          <TableBody>{[...rows].reverse().map((r) => <TableRow key={r.at}><TableCell>{year ? r.name : <button type="button" className="underline decoration-dotted underline-offset-4" title="Look closer" onClick={() => into(r.at)}>{r.name}</button>}</TableCell>{parts.map((p) => <TableCell key={p.key} className="text-right tabular-nums">{Number(r[p.key]) && looks(p) ? <button type="button" className="underline decoration-dotted underline-offset-4" onClick={() => setOpen({ part: p.key, at: r.at })}>{num(Number(r[p.key]))}</button> : num(Number(r[p.key]))}</TableCell>)}<TableCell className="text-right font-medium tabular-nums">{num(sum(r))}</TableCell></TableRow>)}</TableBody>
          <TableFooter><TableRow><TableCell>Together</TableCell>{parts.map((p) => <TableCell key={p.key} className="text-right tabular-nums">{num(rows.reduce((a, r) => a + Number(r[p.key]), 0))}</TableCell>)}<TableCell className="text-right tabular-nums">{num(total)}</TableCell></TableRow></TableFooter></Table>}
      {year && bare > 0 && <p className="text-xs text-muted-foreground">{count(bare, "more photo")} of {year} {bare === 1 ? "has" : "have"} no month: only a name or folder tells the year.</p>}
      {by === "who" && what === "out" ? <p className="text-sm text-muted-foreground">What was left out can be looked at under <Link href="/held" className="underline underline-offset-4">Held back</Link>, each person their own.</p>
        : !open && <p className="text-xs text-muted-foreground">{by === "who" ? "Choose a part of a column to see its photos." : as === "grid" ? "Each row is one library, on a scale of its own. Choose a column to see that person by month." : `Choose a blue part to see its photos${year ? "." : tens ? ", any other to see that decade by year." : ", any other to see that year by month."}`} Choose a name to see it alone.</p>}
      {open && one && ask && <section className="grid gap-2 border-t pt-4" aria-label="Photos"><div className="flex items-center gap-2"><h3 className="font-medium">{one.name}, {named(open.at)}{by === "who" && what !== "all" && `: ${WHAT.find(([k]) => k === what)![1].toLowerCase()}`}</h3><Button variant="ghost" size="icon-sm" className="ml-auto" aria-label="Close" onClick={() => setOpen(null)}><X /></Button></div>
        <Shots ask={ask} names={names} note={(of) => `${num(of)} that you can open and that were not held back, the latest first`} empty="None that you can open in Immich." /></section>}
    </div>
  );
}

/** Opens at the newest years, which are at the right. */
const newest = (e: HTMLDivElement | null) => { if (e) e.scrollLeft = e.scrollWidth; };

/** One small chart for each library, below each other, each on a scale of its own: who is done, and where something is still open. */
function Everyone({ people, steps, parts, many, pick, long }: { long: boolean; people: Person[]; steps: { at: string; name: string }[]; parts: Part[]; many: (ids: string[], whats: string[], at: string) => number; pick: (id: string, at: string) => void }) {
  const rows = people.map((p) => ({ p, cells: steps.map((s) => ({ ...s, n: parts.map((x) => many([p.id], x.whats, s.at)) })) }));
  const open = parts.map((x) => x.key === "send" || x.key === "later"), cols = { gridTemplateColumns: `minmax(5.5rem,8rem) repeat(${steps.length}, minmax(${long ? ".55rem" : "1.25rem"},1fr)) 3.5rem` };
  return (
    <div ref={newest} className="overflow-x-auto pb-1"><div className="grid min-w-fit gap-y-1.5">
      {rows.map(({ p, cells }) => { const all = cells.reduce((a, c) => a + c.n.reduce((x, y) => x + y, 0), 0), most = Math.max(1, ...cells.map((c) => c.n.reduce((x, y) => x + y, 0))), todo = cells.reduce((a, c) => a + c.n.reduce((x, y, i) => x + (open[i] ? y : 0), 0), 0); return all > 0 && (
        <div key={p.id} className={cn("grid items-end border-b pb-1.5", long ? "gap-x-0.5" : "gap-x-1")} style={cols}>
          <span className="sticky left-0 z-1 grid content-center self-stretch bg-card pr-2 text-sm"><span className="truncate">{p.name.split(" ")[0]}</span><span className="text-xs text-muted-foreground tabular-nums">{short(all)}</span></span>
          {cells.map((c) => { const n = c.n.reduce((a, b) => a + b, 0), say = `${p.name}, ${c.name}: ${n ? parts.map((x, i) => c.n[i] && `${num(c.n[i])} ${x.name.toLowerCase()}`).filter(Boolean).join(", ") : "none"}`; return (
            <button key={c.at} type="button" disabled={!n} title={say} aria-label={say} onClick={() => pick(p.id, c.at.slice(0, 4))} className="flex h-12 items-end rounded-sm outline-none enabled:hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50"><span className="flex w-full flex-col-reverse gap-px overflow-hidden rounded-t-sm" style={{ height: n ? `${Math.max(6, (n / most) * 100)}%` : 0 }}>{c.n.map((x, i) => x > 0 && <i key={parts[i].key} style={{ flexGrow: x, flexBasis: 0, background: parts[i].colour }} />)}</span></button>); })}
          <span className="self-center text-right text-sm tabular-nums" title="What is sorted, and sent if it was worth sending">{Math.floor(((all - todo) / all) * 100)}%<span className="block text-xs text-muted-foreground">done</span></span></div>); })}
      <div className={cn("grid text-center text-xs whitespace-nowrap text-muted-foreground", long ? "gap-x-0.5" : "gap-x-1")} style={cols}><span className="sticky left-0 z-1 bg-card" />{steps.map((s, i) => <span key={s.at} className="tabular-nums">{s.at.length !== 4 ? s.name : long ? (+s.name % 10 === 0 ? <span className="-mx-3">{s.name}</span> : "") : i % 2 === (steps.length - 1) % 2 ? `’${s.name.slice(2)}` : ""}</span>)}<span /></div>
    </div></div>
  );
}
