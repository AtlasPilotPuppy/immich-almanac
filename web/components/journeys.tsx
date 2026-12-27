"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { Pause, Play, SlidersHorizontal } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { count, from, list, num } from "@/lib/format";

export type Stop = { lat: number; lon: number; name: string | null; country: string | null; first: string; last: string; photos: number };
export type Trip = { id: string; title: string; first: string; last: string; people: string[]; photos: number; status: string; near: boolean; stops: Stop[] };
export type Person = { id: string; name: string; trips: number };
export type All = { trips: Trip[]; people: Person[]; map: boolean; views: string[] };
export const LANES = 8, DAY = 864e5, at = (d: string) => Date.parse(`${d}T00:00Z`);
export const between = (a: string, b: string) => (a === b ? from(a) : `${from(a)} to ${from(b)}`);
const short = (p: Person) => p.name.split(" ")[0], days = (a: string, b: string) => Math.round((at(b) - at(a)) / DAY) + 1;
/** The same colour for the same person in every view, whatever is filtered. After the eighth: grey. */
export const colour = (all: All, id: string) => { const i = all.people.findIndex((p) => p.id === id); return i >= 0 && i < 8 ? `var(--chart-${i + 1})` : "var(--muted-foreground)"; };
/** Where a trip mostly was, in a word or two. */
const place = (t: Trip) => { const s = t.stops.length ? t.stops.reduce((a, b) => (b.photos > a.photos ? b : a)) : null, n = (s?.name ?? t.title).replace(/^near /, "").split(/[,:]/)[0]; return n.length > 13 ? `${n.slice(0, 12)}…` : n; };
const press = (f: () => void) => ({ role: "button", tabIndex: 0, onClick: f, onKeyDown: (e: React.KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); f(); } } });
const inOrder = (trips: Trip[]) => [...trips].sort((a, b) => a.first.localeCompare(b.first) || a.last.localeCompare(b.last));

export const VIEWS: [string, string, string][] = [
  ["lines", "Life lines", "A line for each person, meeting on shared trips"], ["replay", "Replay", "Plays the trips one after another on the map"], ["pairs", "Companions", "Who is on trips with whom"],
  ["places", "People and places", "Days of each person in each country"], ["weeks", "Weeks together", "Every week, brighter the more of you were there"], ["facts", "What stands out", "Firsts, longest, most often together"], ["rows", "Timeline", "A row for each person, a bar for each trip"]];

export function Views({ on, set }: { on: string[]; set: (v: string[] | null) => void }) {
  return <Popover><PopoverTrigger asChild><Button variant="outline"><SlidersHorizontal />Views</Button></PopoverTrigger>
    <PopoverContent align="end" className="grid w-80 gap-4"><p className="text-sm text-muted-foreground">Choose what this page shows you. Others keep their own choice.</p>
      {VIEWS.map(([k, name, about]) => <div key={k} className="flex items-start justify-between gap-3"><div className="grid gap-0.5"><Label htmlFor={`view-${k}`}>{name}</Label><p className="text-xs text-muted-foreground">{about}</p></div><Switch id={`view-${k}`} checked={on.includes(k)} onCheckedChange={(v) => set(v ? [...on, k] : on.filter((x) => x !== k))} /></div>)}
      <Button size="sm" variant="ghost" className="justify-self-start" onClick={() => set(null)}>Back to the usual ones</Button></PopoverContent></Popover>;
}

const Frame = ({ title, about, children }: { title: string; about: string; children: React.ReactNode }) => <Card><CardHeader><CardTitle>{title}</CardTitle><CardDescription>{about}</CardDescription></CardHeader><CardContent>{children}</CardContent></Card>;
type Props = { all: All; people: Person[]; trips: Trip[]; chosen: string | null; choose: (id: string | null) => void };

/** Trips stand side by side in their order, not by date: so none hides another, and each has room for its name. */
export function Lines({ all, people, trips, chosen, choose }: Props) {
  const box = useRef<HTMLDivElement>(null), WIDE = 96, HIGH = 46, TOP = 34;
  const row = useMemo(() => new Map(people.map((p, i) => [p.id, i])), [people]);
  const some = useMemo(() => inOrder(trips).map((t) => ({ t, who: people.filter((p) => t.people.includes(p.id)) })).filter((x) => x.who.length > 1), [trips, people]);
  useEffect(() => { if (box.current) box.current.scrollLeft = box.current.scrollWidth; }, [some.length]);
  const y = (id: string) => TOP + 12 + (row.get(id) ?? 0) * HIGH, x = (i: number) => i * WIDE + WIDE / 2 + 12, mid = (w: Person[]) => w.reduce((s, p) => s + y(p.id), 0) / w.length, W = some.length * WIDE + 24, H = TOP + people.length * HIGH + 6;
  const alone = trips.length - some.length;
  if (!some.length) return <Frame title="Life lines" about="A line for each person, meeting on shared trips"><p className="text-sm text-muted-foreground">No trip here that two of these people share.</p></Frame>;
  return (
    <Frame title="Life lines" about={`Lines meet where people were on a trip together, from the oldest to the newest.${alone ? ` ${count(alone, "trip")} with only one of these people ${alone === 1 ? "is" : "are"} not drawn.` : ""}`}>
      <div className="grid grid-cols-[5rem_1fr]">
        <div className="relative" style={{ height: H }}>{people.map((p) => <span key={p.id} className="absolute left-0 flex max-w-full items-center gap-1.5 text-sm font-medium" style={{ top: y(p.id) - 10 }}><i className="size-2.5 shrink-0 rounded-full" style={{ background: colour(all, p.id) }} /><span className="truncate">{short(p)}</span></span>)}</div>
        <div ref={box} className="overflow-x-auto" tabIndex={0} role="group" aria-label="Life lines, from the oldest trip to the newest"><svg width={W} height={H} className="block">
          {some.map(({ t }, i) => (!i || some[i - 1].t.first.slice(0, 4) !== t.first.slice(0, 4)) && <g key={`y${t.id}`} aria-hidden><line x1={i * WIDE + 12} x2={i * WIDE + 12} y1={0} y2={H} className="stroke-border" /><text x={i * WIDE + 17} y={12} className="fill-muted-foreground text-xs">{t.first.slice(0, 4)}</text></g>)}
          {people.map((p) => { let d = `M0 ${y(p.id)}`; some.forEach(({ who }, i) => { const k = who.indexOf(p); if (k < 0) return; const c = x(i), m = mid(who) + (k - (who.length - 1) / 2) * 6, a = y(p.id); d += `L${c - 44} ${a}C${c - 26} ${a} ${c - 30} ${m} ${c - 12} ${m}L${c + 12} ${m}C${c + 30} ${m} ${c + 26} ${a} ${c + 44} ${a}`; }); return <path key={p.id} d={`${d}L${W} ${y(p.id)}`} fill="none" stroke={colour(all, p.id)} strokeWidth={3} strokeLinejoin="round" />; })}
          {some.map(({ t, who }, i) => { const h = who.length * 3 + 8, m = mid(who), on = t.id === chosen; return <g key={t.id} {...press(() => choose(on ? null : t.id))} aria-pressed={on} aria-label={`${t.title}, ${between(t.first, t.last)}, ${list(who.map(short))}`} className="group cursor-pointer outline-none">
            <title>{`${t.title}\n${between(t.first, t.last)}\n${list(who.map(short))}`}</title><rect x={i * WIDE + 14} y={m - h - 18} width={WIDE - 4} height={2 * h + 22} fill="transparent" />
            <rect x={x(i) - 17} y={m - h} width={34} height={2 * h} rx={9} strokeWidth={on ? 2.5 : 1.5} className={on ? "fill-foreground/15 stroke-foreground" : "fill-foreground/5 stroke-muted-foreground group-hover:stroke-foreground group-focus-visible:stroke-ring"} />
            <text x={x(i)} y={m - h - 6} textAnchor="middle" strokeWidth={5} className={`fill-foreground stroke-card text-xs [paint-order:stroke] ${on ? "font-semibold" : ""}`}>{place(t)}</text></g>; })}
        </svg></div>
      </div>
    </Frame>);
}

/** Under the map: one trip after another. The map flies along by itself. */
export function Replay({ trips, chosen, choose, playing, play }: Omit<Props, "all" | "people"> & { playing: boolean; play: (on: boolean) => void }) {
  const [pace, setPace] = useState(1), way = useMemo(() => inOrder(trips).filter((t) => t.stops.length), [trips]), i = way.findIndex((t) => t.id === chosen), now = way[i];
  useEffect(() => { if (!playing) return; const t = setTimeout(() => (i + 1 < way.length ? choose(way[i + 1].id) : play(false)), i < 0 ? 0 : 3200 / pace); return () => clearTimeout(t); }, [playing, i, way, pace, choose, play]);
  if (!way.length) return null;
  return <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border bg-card p-3 text-sm">
    <Button size="sm" onClick={() => { if (!playing && i === way.length - 1) choose(way[0].id); play(!playing); }}>{playing ? <Pause /> : <Play />}{playing ? "Pause" : "Play"}</Button>
    <Slider aria-label="Trip in the order of time" min={0} max={way.length - 1} step={1} value={[Math.max(0, i)]} onValueChange={([n]) => { play(false); choose(way[n].id); }} className="min-w-40 flex-1" />
    <Button size="sm" variant="outline" aria-label={`Speed ${pace}, change`} onClick={() => setPace(pace === 1 ? 2 : pace === 2 ? 0.5 : 1)}>{pace === 0.5 ? "½" : pace}×</Button>
    <p className="w-full truncate text-muted-foreground sm:w-72" aria-live="polite">{now ? <><b className="font-medium text-foreground">{place(now)}</b>, {between(now.first, now.last)}</> : count(way.length, "trip")}</p></div>;
}

const shared = (trips: Trip[], people: Person[]) => people.flatMap((a, i) => people.slice(i + 1).map((b) => ({ a, b, n: trips.filter((t) => t.people.includes(a.id) && t.people.includes(b.id)).length }))).filter((x) => x.n).sort((x, y) => y.n - x.n);

export function Pairs({ all, people, trips, who, setWho }: Omit<Props, "chosen" | "choose"> & { who: string[]; setWho: (w: string[]) => void }) {
  const pairs = shared(trips, people), most = pairs[0]?.n ?? 1, n = people.length, spot = (p: Person): [number, number] => { const a = (2 * Math.PI * people.indexOf(p)) / n; return [220 + 135 * Math.sin(a), 175 - 135 * Math.cos(a)]; };
  return (
    <Frame title="Companions" about="The thicker a line, the more trips two people share. Click a line or a person to see only theirs.">
      <svg viewBox="0 0 440 350" className="mx-auto block w-full max-w-lg" role="group" aria-label="Who is on trips with whom">
        {[...pairs].reverse().map(({ a, b, n: k }) => { const [x1, y1] = spot(a), [x2, y2] = spot(b), on = who.length === 2 && who.includes(a.id) && who.includes(b.id); return <g key={a.id + b.id} {...press(() => setWho(on ? [] : [a.id, b.id]))} aria-pressed={on} aria-label={`${short(a)} and ${short(b)}, ${count(k, "trip")}`} className="group cursor-pointer outline-none"><title>{`${short(a)} and ${short(b)}: ${count(k, "trip")}`}</title>
          <line {...{ x1, y1, x2, y2 }} strokeWidth={1.5 + (12.5 * k) / most} strokeLinecap="round" className={on ? "stroke-foreground" : "stroke-muted-foreground opacity-40 group-hover:opacity-90 group-focus-visible:opacity-90"} /><line {...{ x1, y1, x2, y2 }} strokeWidth={16} stroke="transparent" /></g>; })}
        {people.map((p) => { const [x, y] = spot(p), on = who.includes(p.id), k = trips.filter((t) => t.people.includes(p.id)).length; return <g key={p.id} {...press(() => setWho(on ? who.filter((w) => w !== p.id) : [...who, p.id]))} aria-pressed={on} aria-label={`${p.name}, ${count(k, "trip")}`} className="group cursor-pointer outline-none"><title>{`${p.name}: ${count(k, "trip")}`}</title>
          <circle cx={x} cy={y} r={15} fill={colour(all, p.id)} strokeWidth={3} className={on ? "stroke-foreground" : "stroke-card group-hover:stroke-foreground group-focus-visible:stroke-ring"} /><text x={x} y={y + 30} textAnchor="middle" strokeWidth={4} className="fill-foreground stroke-card text-[13px] font-medium [paint-order:stroke]">{short(p)}</text></g>; })}
      </svg>
      {pairs.length > 0 && <p className="mt-2 text-sm text-muted-foreground">Most often: {pairs.slice(0, 3).map((x) => `${short(x.a)} and ${short(x.b)} (${x.n})`).join(", ")}.</p>}
    </Frame>);
}

export function Places({ people, trips }: Pick<Props, "people" | "trips">) {
  const { rows, most, rest } = useMemo(() => {
    const m = new Map<string, Map<string, Set<number>>>();
    for (const t of trips) for (const s of t.stops) if (s.country) for (const p of people) if (t.people.includes(p.id)) { const c = m.get(s.country) ?? new Map<string, Set<number>>(), d = c.get(p.id) ?? new Set<number>(); for (let x = at(s.first); x <= at(s.last); x += DAY) d.add(x); c.set(p.id, d); m.set(s.country, c); }
    const l = [...m].map(([country, c]) => ({ country, by: people.map((p) => c.get(p.id)?.size ?? 0) })).sort((a, b) => Math.max(...b.by) - Math.max(...a.by));
    return { rows: l.slice(0, 10), rest: l.length - 10, most: Math.max(1, ...l.flatMap((r) => r.by)) };
  }, [people, trips]);
  return (
    <Frame title="People and places" about="Days on trips, by country. A larger dot is more days.">
      <div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr><th className="text-left font-medium"><span className="sr-only">Country</span></th>{people.map((p) => <th key={p.id} scope="col" className="px-1 pb-2 font-medium">{short(p)}</th>)}</tr></thead>
        <tbody>{rows.map((r) => <tr key={r.country} className="border-t"><th scope="row" className="max-w-32 truncate py-1 pr-2 text-left font-normal">{r.country}</th>{r.by.map((n, i) => <td key={people[i].id} className="px-1 py-1 text-center text-xs tabular-nums">{n > 0 && <span className="inline-grid h-10 place-items-center gap-0.5"><i className="block rounded-full bg-chart-1" style={{ width: 4 + 20 * Math.sqrt(n / most), height: 4 + 20 * Math.sqrt(n / most) }} />{num(n)}</span>}</td>)}</tr>)}</tbody></table></div>
      {!rows.length && <p className="text-sm text-muted-foreground">No photo of these trips says in which country it was taken.</p>}{rest > 0 && <p className="mt-2 text-sm text-muted-foreground">And {count(rest, "more country", "more countries")}.</p>}
    </Frame>);
}

export function Weeks({ all, trips, chosen, choose, years }: Omit<Props, "people"> & { years: string[] }) {
  const cells = useMemo(() => years.map((y) => ({ y, w: Array.from({ length: 53 }, (_, i) => { const a = Date.UTC(+y, 0, 1 + 7 * i), b = Math.min(a + 7 * DAY, Date.UTC(+y + 1, 0)); const t = a < b ? trips.filter((x) => at(x.first) < b && at(x.last) + DAY > a) : []; const top = t.length ? t.reduce((p, q) => (q.people.length > p.people.length ? q : p)) : null; return { top, n: top ? top.people.length : 0, more: t.length - 1, a }; }) })), [years, trips]);
  const most = Math.max(2, ...cells.flatMap((c) => c.w.map((x) => x.n))), name = new Map(all.people.map((p) => [p.id, short(p)]));
  return (
    <Frame title="Weeks together" about="One box for each week. The stronger the colour, the more people were there.">
      <div className="grid gap-2 overflow-x-auto">{cells.map(({ y, w }) => <div key={y} className="grid min-w-[26rem] grid-cols-[2.5rem_1fr] items-center gap-2 text-sm"><span className="tabular-nums">{y}</span>
        <div className="grid gap-0.5" style={{ gridTemplateColumns: "repeat(53, minmax(0, 1fr))" }}>{w.map(({ top, n, more, a }, i) => top ? <button key={i} type="button" onClick={() => choose(top.id === chosen ? null : top.id)} aria-pressed={top.id === chosen} aria-label={`Week from ${from(new Date(a).toISOString().slice(0, 10))}: ${top.title}`} title={`${top.title}\n${top.people.map((p) => name.get(p)).join(", ")}${more ? `\nand ${count(more, "more trip")}` : ""}`} className="h-7 rounded-[3px] outline-none hover:ring-2 hover:ring-ring focus-visible:ring-2 focus-visible:ring-ring aria-pressed:ring-2 aria-pressed:ring-foreground" style={{ background: `color-mix(in oklab, var(--chart-1) ${Math.round(35 + (65 * (n - 1)) / (most - 1))}%, var(--card))` }} />
          : <i key={i} className="h-7 rounded-[3px] bg-muted" />)}</div></div>)}</div>
      <p className="mt-3 flex items-center gap-1.5 text-xs text-muted-foreground">1 person{[35, 57, 78, 100].map((c) => <i key={c} className="size-3 rounded-[3px]" style={{ background: `color-mix(in oklab, var(--chart-1) ${c}%, var(--card))` }} />)}{most} people</p>
    </Frame>);
}

export function Facts({ people, trips, choose }: Pick<Props, "people" | "trips" | "choose">) {
  const l = inOrder(trips), best = shared(trips, people)[0], top = (f: (t: Trip) => number) => l.reduce((a, b) => (f(b) > f(a) ? b : a), l[0]);
  if (!l.length) return <Frame title="What stands out" about="Counted from the trips above"><p className="text-sm text-muted-foreground">Nothing for this choice.</p></Frame>;
  const long = top((t) => days(t.first, t.last)), many = top((t) => t.people.length), full = top((t) => t.photos), far = top((t) => t.stops.length), today = new Date(), near = l.filter((t) => { const d = new Date(at(t.first)); d.setUTCFullYear(today.getFullYear()); return t.first.slice(0, 4) < String(today.getFullYear()) && Math.abs(+d - +today) < 10 * DAY; }).at(-1);
  const by = Object.entries(l.reduce<Record<string, number>>((s, t) => ({ ...s, [t.first.slice(0, 4)]: (s[t.first.slice(0, 4)] ?? 0) + 1 }), {})).sort((a, b) => b[1] - a[1])[0];
  const rows: [string, Trip | null, string][] = [["First", l[0], from(l[0].first)], ["Latest", l[l.length - 1], from(l[l.length - 1].first)], ["Longest", long, count(days(long.first, long.last), "day")], ["Most people", many, count(many.people.length, "person", "people")], ["Most photos", full, num(full.photos)], ["Most places", far, count(far.stops.length, "place")], ...(near ? [["Around this time of year", near, from(near.first)] as [string, Trip, string]] : [])];
  return (
    <Frame title="What stands out" about="Counted from the trips above. Click one to see it.">
      <ul className="grid text-sm">{rows.map(([k, t, v]) => <li key={k} className="border-b"><button type="button" onClick={() => t && choose(t.id)} className="grid w-full grid-cols-[8rem_1fr_auto] items-baseline gap-3 py-2 text-left outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50"><span className="text-muted-foreground">{k}</span><span className="truncate font-medium">{t?.title}</span><span className="tabular-nums">{v}</span></button></li>)}</ul>
      <p className="mt-3 text-sm text-muted-foreground">{best && `Most often together: ${short(best.a)} and ${short(best.b)}, ${count(best.n, "trip")}. `}The fullest year was {by[0]}, with {count(by[1], "trip")}.</p>
    </Frame>);
}
