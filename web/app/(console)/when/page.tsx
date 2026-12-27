"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { ArrowRight, MapPin, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { Intro, Loading } from "@/components/bits";
import { around, MapView, type Dot } from "@/components/map";
import { useApi } from "@/lib/api";
import { count, from } from "@/lib/format";

type Stop = { lat: number; lon: number; name: string | null; first: string; last: string; photos: number };
type Trip = { id: string; title: string; first: string; last: string; people: string[]; photos: number; status: string; stops: Stop[] };
type All = { trips: Trip[]; people: { id: string; name: string; trips: number }[]; map: boolean };
const LANES = 8, DAY = 864e5, at = (d: string) => Date.parse(`${d}T00:00Z`);
const between = (a: string, b: string) => (a === b ? from(a) : `${from(a)} to ${from(b)}`);

/** One row for each person, one bar for each trip. */
function Lanes({ all, people, trips, chosen, choose, span }: { all: All; people: All["people"]; trips: Trip[]; chosen: string | null; choose: (id: string | null) => void; span: [number, number] }) {
  const [a, b] = span, left = (t: number) => (100 * (t - a)) / (b - a), wide = b - a > 400 * DAY, marks: { x: number; say: string }[] = [], day = new Date(a);
  if (wide) for (let y = day.getUTCFullYear(); Date.UTC(y, 0) < b; y++) marks.push({ x: left(Math.max(a, Date.UTC(y, 0))), say: String(y) });
  else for (let m = 0; m < 12; m++) marks.push({ x: left(Date.UTC(day.getUTCFullYear(), m)), say: new Date(Date.UTC(2024, m)).toLocaleDateString("en-GB", { month: "short", timeZone: "UTC" }) });
  const names = new Map(all.people.map((p) => [p.id, p.name]));
  return (
    <div className="overflow-x-auto"><div className="grid min-w-[36rem] grid-cols-[7rem_1fr] text-sm">
      <span /><div className="relative h-6 text-xs text-muted-foreground" aria-hidden>{marks.map((m) => <span key={m.say} className="absolute border-l pl-1" style={{ left: `${m.x}%` }}>{m.say}</span>)}</div>
      {people.map((p) => <div key={p.id} className="contents"><span className="truncate border-t py-2 pr-2 font-medium" title={p.name}>{p.name.split(" ")[0]}</span>
        <ul className="relative h-9 border-t" aria-label={`Trips of ${p.name}`}>{marks.map((m) => <li key={m.say} aria-hidden className="absolute inset-y-0 border-l" style={{ left: `${m.x}%` }} />)}
          {trips.filter((t) => t.people.includes(p.id)).map((t) => { const x = left(Math.max(a, at(t.first))), w = left(Math.min(b, at(t.last) + DAY)) - x, on = t.id === chosen; return (
            <li key={t.id}><Tooltip><TooltipTrigger asChild><button type="button" aria-pressed={on} aria-label={`${t.title}, ${between(t.first, t.last)}`} onClick={() => choose(on ? null : t.id)} className="group absolute inset-y-0 min-w-3 outline-none" style={{ left: `${x}%`, width: `${w}%` }}>
              <span className={`absolute inset-x-px inset-y-2 min-w-2 rounded-[3px] ring-2 ring-card group-hover:brightness-110 group-focus-visible:ring-3 group-focus-visible:ring-ring/50 ${on ? "z-10 bg-chart-2" : "bg-chart-1"}`} /></button></TooltipTrigger>
              <TooltipContent className="max-w-72"><p className="font-medium">{t.title}</p><p>{t.people.map((x) => (names.get(x) ?? "").split(" ")[0]).join(", ")}</p></TooltipContent></Tooltip></li>); })}</ul></div>)}
    </div></div>
  );
}

export default function Page() {
  const { data: all, error } = useApi<All>("journeys"), [who, setWho] = useState<string[]>([]), [how, setHow] = useState("all"), [year, setYear] = useState("all"), [chosen, setChosen] = useState<string | null>(null);
  const years = useMemo(() => [...new Set(all?.trips.flatMap((t) => [t.first.slice(0, 4), t.last.slice(0, 4)]))].sort().reverse(), [all]);
  const trips = useMemo(() => (all?.trips ?? []).filter((t) => (year === "all" || (t.first.slice(0, 4) <= year && t.last.slice(0, 4) >= year)) && (!who.length || (how === "all" ? who.every((p) => t.people.includes(p)) : who.some((p) => t.people.includes(p))))).sort((a, b) => b.first.localeCompare(a.first)), [all, who, how, year]);
  const one = trips.find((t) => t.id === chosen);
  const points = useMemo<Dot[]>(() => trips.flatMap((t) => (one && t.id !== one.id ? [] : t.stops.map((s) => ({ lat: s.lat, lon: s.lon, n: s.photos, id: t.id, name: one ? (s.name ?? "") : t.title, on: !!one })))), [trips, one]);
  const line = useMemo(() => one?.stops.map((s) => [s.lon, s.lat] as [number, number]), [one]), fit = useMemo(() => around(points), [points]);
  const span = useMemo<[number, number]>(() => { if (year !== "all") return [Date.UTC(+year, 0), Date.UTC(+year + 1, 0)]; const l = [...years].reverse(); return [Date.UTC(+(l[0] ?? 2022), 0), Date.UTC(+(l.at(-1) ?? 2026) + 1, 0)]; }, [year, years]);
  if (error) return <p className="text-sm text-destructive">{error.message}</p>;
  if (!all) return <Loading tall />;
  const lanes = all.people.filter((p) => who.includes(p.id) || (!who.length && all.people.indexOf(p) < LANES)), rest = all.people.filter((p, i) => i >= LANES && !who.includes(p.id));
  const names = new Map(all.people.map((p) => [p.id, p.name])), first = (id: string) => (names.get(id) ?? "").split(" ")[0];
  return (
    <div className="grid gap-4 md:gap-6">
      <Intro>Choose people to see where they were together. Choose a trip, in the rows or on the map, to follow its way.</Intro>
      <div className="flex flex-wrap items-end gap-4">
        <div className="grid gap-1.5"><Label>Who</Label><ToggleGroup type="multiple" variant="outline" value={who} onValueChange={setWho} aria-label="Who was there" className="flex-wrap">{all.people.filter((p, i) => i < LANES || who.includes(p.id)).map((p) => <ToggleGroupItem key={p.id} value={p.id}>{p.name.split(" ")[0]}<span className="ml-1.5 text-xs opacity-70 tabular-nums">{p.trips}</span></ToggleGroupItem>)}</ToggleGroup></div>
        {rest.length > 0 && <Select value="" onValueChange={(v) => setWho([...who, v])}><SelectTrigger className="w-40" aria-label="Somebody else"><SelectValue placeholder="Somebody else" /></SelectTrigger><SelectContent>{rest.map((p) => <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>)}</SelectContent></Select>}
        {who.length > 1 && <ToggleGroup type="single" variant="outline" value={how} onValueChange={(v) => v && setHow(v)} aria-label="Together or not"><ToggleGroupItem value="all">All together</ToggleGroupItem><ToggleGroupItem value="any">Any of them</ToggleGroupItem></ToggleGroup>}
        <div className="grid gap-1.5"><Label htmlFor="year">When</Label><Select value={year} onValueChange={setYear}><SelectTrigger id="year" className="w-32"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="all">All years</SelectItem>{years.map((y) => <SelectItem key={y} value={y}>{y}</SelectItem>)}</SelectContent></Select></div>
        <p className="pb-2 text-sm text-muted-foreground" aria-live="polite">{count(trips.length, "trip")}</p>
      </div>
      <Card><CardHeader><CardTitle>When</CardTitle><CardDescription>Everybody recognised in photos of a trip, or whose own photos are in it</CardDescription></CardHeader><CardContent><Lanes all={all} people={lanes} trips={trips} chosen={one?.id ?? null} choose={setChosen} span={span} /></CardContent></Card>
      <div className="grid gap-4 md:gap-6 lg:grid-cols-[1fr_22rem]">
        <MapView base={all.map} points={points} line={line} fit={fit} pick={setChosen} className="h-[55vh] min-h-80" />
        {one ? <Card className="max-h-[55vh] min-h-80"><CardHeader><CardTitle>{one.title}</CardTitle><CardDescription>{between(one.first, one.last)}. {one.people.map(first).join(", ")}. {count(one.photos, "photo")}.</CardDescription><CardAction><Button variant="ghost" size="icon" aria-label="Show all trips" onClick={() => setChosen(null)}><X /></Button></CardAction></CardHeader>
          <CardContent className="grid content-start gap-3 overflow-y-auto"><ol className="grid gap-3 text-sm">{one.stops.map((s, i) => <li key={i} className="flex gap-2.5"><MapPin className="mt-0.5 size-4 shrink-0 text-chart-2" /><div><p className="font-medium">{s.name ?? "Away from any town"}</p><p className="text-muted-foreground">{between(s.first, s.last)}, {count(s.photos, "photo")}</p></div></li>)}{!one.stops.length && <li className="text-muted-foreground">No photo of this trip says where it was taken.</li>}</ol>
            <Button asChild variant="outline" size="sm" className="justify-self-start"><Link href={`/trips?id=${one.id}`}>Open the trip<ArrowRight /></Link></Button></CardContent></Card>
          : <Card className="max-h-[55vh] min-h-80"><CardHeader><CardTitle>Trips</CardTitle></CardHeader><CardContent className="overflow-y-auto"><ul className="grid text-sm">{trips.map((t) => <li key={t.id}><button type="button" onClick={() => setChosen(t.id)} className="-mx-2 w-full rounded-md px-2 py-2 text-left hover:bg-muted"><span className="block font-medium">{t.title}</span><span className="text-muted-foreground">{t.people.map(first).join(", ")}</span></button></li>)}{!trips.length && <li className="text-muted-foreground">No trip where they were all together.</li>}</ul></CardContent></Card>}
      </div>
    </div>
  );
}
