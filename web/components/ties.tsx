"use client";
import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Grid3x3, Rows2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Photo } from "@/components/bits";
import { between } from "@/components/journeys";
import { count, num } from "@/lib/format";
import { cn } from "@/lib/utils";

export type Friend = { id: string; person: string; owner: string; name: string; user: string | null; photos: number; trips: number };
/** people: who else was there. with: in how many photos of this trip each of them is together with whoever the page is about. */
export type Journey = { id: string; title: string; first: string; last: string; photos: number; took: boolean; picture: string | null; people: string[]; with: Record<string, number> };
export type Chosen = { friend: string | null; trip: string | null };
export type Way = "rows" | "grid";
type Props = { people: Friend[]; trips: Journey[]; you: string; chosen: Chosen; choose: (c: Chosen) => void };

const FEW = 8, ring = "ring-3 ring-primary ring-offset-3 ring-offset-card", there = (t: Journey, who: string) => t.people.includes(who) || (t.with[who] ?? 0) > 0;
const called = (p: Friend, you: string) => (p.user === you ? "You" : p.name.split(" ")[0]), when = (t: Journey) => new Date(`${t.first}T12:00:00Z`).toLocaleDateString("en-GB", { month: "short", year: "numeric", timeZone: "UTC" });

function Cover({ t, className }: { t: Journey; className?: string }) {
  return t.picture ? <Photo src={`/api/spot/${t.picture}.jpg`} alt="" className={cn("block rounded-md object-cover", className)} /> : <span className={cn("grid place-items-center rounded-md bg-muted text-xs text-muted-foreground", className)}>{t.first.slice(0, 4)}</span>;
}

/** One row to move sideways: by finger, by wheel, or with the arrows that show where there is more. at: begins anew when this changes. */
function Strip({ label, at, children }: { label: string; at: string; children: React.ReactNode }) {
  const box = useRef<HTMLUListElement>(null), [more, setMore] = useState([false, false]);
  const look = () => { const e = box.current; if (e) setMore([e.scrollLeft > 4, e.scrollLeft + e.clientWidth < e.scrollWidth - 4]); };
  useEffect(() => { const e = box.current; if (!e) return; const o = new ResizeObserver(look); o.observe(e); return () => o.disconnect(); }, []);
  useEffect(() => { box.current?.scrollTo({ left: 0 }); look(); }, [at]);
  const go = (by: number) => box.current?.scrollBy({ left: by * box.current.clientWidth * 0.8, behavior: "smooth" });
  return (
    <div className="relative min-w-0"><ul ref={box} onScroll={look} aria-label={label} className="-mx-1.5 flex [scrollbar-width:none] gap-3 overflow-x-auto px-1.5 py-2">{children}</ul>
      {more[0] && <Button variant="secondary" size="icon" aria-label={`${label}: back`} onClick={() => go(-1)} className="absolute top-6 left-0 rounded-full shadow-md max-sm:hidden"><ChevronLeft /></Button>}
      {more[1] && <Button variant="secondary" size="icon" aria-label={`${label}: more`} onClick={() => go(1)} className="absolute top-6 right-0 rounded-full shadow-md max-sm:hidden"><ChevronRight /></Button>}</div>);
}

/** Faces above, trips below. Whoever or whatever goes with the choice comes first, the rest is faint. */
function TwoRows({ people, trips, you, chosen, choose }: Props) {
  const trip = trips.find((t) => t.id === chosen.trip), near = (p: Friend) => !trip || there(trip, p.id), on = (t: Journey) => !chosen.friend || there(t, chosen.friend);
  // Together in a photo first, then on the same trip without one, then the rest; each in its usual order.
  const rank = (n: number | undefined, was: boolean) => (n ? 0 : was ? 1 : 2), tell = (n: number | undefined, was: boolean) => (n ? count(n, "photo") : was ? "no photo together" : "not seen there");
  const who = trip ? [...people].sort((a, b) => rank(trip.with[a.id], near(a)) - rank(trip.with[b.id], near(b))) : people, where = chosen.friend ? [...trips].sort((a, b) => rank(a.with[chosen.friend!], on(a)) - rank(b.with[chosen.friend!], on(b))) : trips;
  const item = "grid w-full gap-1.5 rounded-lg text-xs outline-none transition-opacity focus-visible:ring-3 focus-visible:ring-ring";
  return (
    <div className="grid min-w-0 gap-2">
      {who.length > 0 && <Strip label="People" at={chosen.trip ?? ""}>{who.map((p) => { const it = chosen.friend === p.id; return <li key={p.id} className="w-20 shrink-0"><button type="button" aria-pressed={it} onClick={() => choose({ ...chosen, friend: it ? null : p.id })} title={p.user === you ? "You" : p.name} className={cn(item, "justify-items-center text-center", !near(p) && !it && "opacity-40")}>
        <Photo src={`/api/seen/${p.person}.jpg`} alt="" className={cn("my-1 size-14 rounded-full object-cover", it && ring)} /><span className="max-w-full truncate text-sm font-medium">{called(p, you)}</span><span className="-mt-1 text-muted-foreground tabular-nums">{trip ? tell(trip.with[p.id], near(p)) : count(p.photos, "photo")}</span></button></li>; })}</Strip>}
      {where.length > 0 && <Strip label="Trips" at={chosen.friend ?? ""}>{where.map((t) => { const it = chosen.trip === t.id; return <li key={t.id} className="w-34 shrink-0"><button type="button" aria-pressed={it} onClick={() => choose({ ...chosen, trip: it ? null : t.id })} title={t.title} className={cn(item, "text-left", !on(t) && !it && "opacity-40")}>
        <Cover t={t} className={cn("my-1 h-20 w-full", it && ring)} /><span className="line-clamp-2 text-sm leading-tight font-medium">{t.title || between(t.first, t.last)}</span><span className="text-muted-foreground tabular-nums">{t.title && `${when(t)}, `}{chosen.friend ? tell(t.with[chosen.friend], on(t)) : t.photos ? count(t.photos, "photo") : "behind the camera"}</span></button></li>; })}</Strip>}
    </div>);
}

/** People down, trips across, a dot where both are. The bigger it is, the more photos of the two together. */
function Grid({ people, trips, you, chosen, choose }: Props) {
  const [all, setAll] = useState(false), sure = people.findIndex((p) => p.id === chosen.friend), rows = all ? people : people.filter((_, i) => i < FEW || i === sure);
  const most = Math.max(1, ...trips.flatMap((t) => Object.values(t.with))), size = (n: number) => 10 + 24 * Math.sqrt(n / most);
  const lit = (p: string | null, t: string | null) => (!chosen.friend || !p || chosen.friend === p) && (!chosen.trip || !t || chosen.trip === t);
  const head = "rounded-lg outline-none transition-opacity focus-visible:ring-3 focus-visible:ring-ring";
  return (
    <div className="grid min-w-0 gap-3">
      <div className="relative max-h-[34rem] overflow-auto rounded-lg border" tabIndex={0} role="region" aria-label="Who was on which trip"><table className="border-separate border-spacing-0 text-xs">
        <thead><tr><th scope="col" className="sticky top-0 left-0 z-20 border-r border-b bg-card"><span className="sr-only">Person</span></th>{trips.map((t) => <th key={t.id} scope="col" className="sticky top-0 z-10 border-b bg-card p-1.5 align-top font-normal"><button type="button" aria-pressed={chosen.trip === t.id} title={`${t.title || between(t.first, t.last)}, ${between(t.first, t.last)}`} onClick={() => choose({ ...chosen, trip: chosen.trip === t.id ? null : t.id })} className={cn(head, "grid w-20 gap-1 p-1 text-center aria-pressed:bg-primary/15", !lit(null, t.id) && "opacity-45")}>
          <Cover t={t} className="h-11 w-full" /><span className="line-clamp-3 leading-tight font-medium">{t.title || between(t.first, t.last)}</span>{t.title && <span className="text-muted-foreground">{when(t)}</span>}</button></th>)}</tr></thead>
        <tbody>{rows.map((p) => <tr key={p.id}><th scope="row" className="sticky left-0 z-10 border-r border-b bg-card p-1 text-left font-normal"><button type="button" aria-pressed={chosen.friend === p.id} title={`${p.user === you ? "You" : p.name}: ${count(p.photos, "photo")} together`} onClick={() => choose({ ...chosen, friend: chosen.friend === p.id ? null : p.id })} className={cn(head, "flex w-28 items-center gap-2 p-1 aria-pressed:bg-primary/15 sm:w-36", !lit(p.id, null) && "opacity-45")}>
          <Photo src={`/api/seen/${p.person}.jpg`} alt="" className="size-9 shrink-0 rounded-full object-cover" /><span className="truncate text-sm font-medium">{called(p, you)}</span></button></th>
          {trips.map((t) => { const n = t.with[p.id] ?? 0, it = chosen.friend === p.id && chosen.trip === t.id, say = `${called(p, you)}, ${t.title || when(t)}: ${n ? `${count(n, "photo")} together` : "there too, but in no photo together"}`; return <td key={t.id} className="border-b p-0 text-center">
            {there(t, p.id) ? <button type="button" aria-pressed={it} aria-label={say} title={say} onClick={() => choose(it ? { friend: null, trip: null } : { friend: p.id, trip: t.id })} className="group grid h-11 w-full place-items-center outline-none"><span className={cn("block rounded-full transition-opacity group-hover:ring-3 group-hover:ring-primary/40 group-focus-visible:ring-3 group-focus-visible:ring-ring", n ? "bg-chart-1" : "size-2.5 border-2 border-chart-1", !lit(p.id, t.id) && "opacity-25", it && "ring-3 ring-foreground")} style={n ? { width: size(n), height: size(n) } : undefined} /></button>
              : <span aria-hidden className="mx-auto block size-1 rounded-full bg-muted-foreground/40" />}</td>; })}</tr>)}</tbody></table></div>
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground"><p>A bigger dot is more photos together. A small ring: there too, but in no photo together.</p>{people.length > FEW && <Button size="sm" variant="ghost" onClick={() => setAll(!all)}>{all ? "Fewer people" : `${num(people.length - FEW)} more ${people.length - FEW === 1 ? "person" : "people"}`}</Button>}</div>
    </div>);
}

/** Who else is in somebody's photos, and on which trips, in the way each person likes better. What is chosen here, the photos below follow. */
export function Ties({ way, ...x }: Props & { way: Way }) { return way === "grid" && x.people.length > 0 && x.trips.length > 0 ? <Grid {...x} /> : <TwoRows {...x} />; }

export function Ways({ way, set }: { way: Way; set: (w: Way) => void }) {
  return <Tabs value={way} onValueChange={(w) => set(w as Way)}><TabsList aria-label="How to show it"><TabsTrigger value="rows"><Rows2 />Two rows</TabsTrigger><TabsTrigger value="grid"><Grid3x3 />Who was where</TabsTrigger></TabsList></Tabs>;
}
