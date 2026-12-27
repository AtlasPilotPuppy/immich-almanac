"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { Photo } from "@/components/bits";
import { between } from "@/components/journeys";
import { count } from "@/lib/format";
import { cn } from "@/lib/utils";

export type Friend = { id: string; person: string; owner: string; name: string; user: string | null; photos: number; trips: number };
export type Journey = { id: string; title: string; first: string; last: string; photos: number; took: boolean; picture: string | null; people: string[] };
type Chosen = { friend: string | null; trip: string | null };

const HIGH = 540, first = (n: string) => n.split(" ")[0];
/** Side by side over the whole width, on a bow above or below the middle. */
const bow = (i: number, n: number, wide: number, up: boolean): [number, number] => { const rx = Math.min(wide / 2 - 40, 480), x = n < 2 ? 0 : -0.92 + (1.84 * i) / (n - 1); return [wide / 2 + x * rx, HIGH / 2 + (up ? -1 : 1) * (70 + 140 * Math.sqrt(1 - x * x)) + (up ? 0 : 6)]; };

/** One person in the middle, above them who else is in their photos, below them the trips. The thicker a line, the more photos. What is chosen here,
    the photos below follow. */
export function Bonds({ face, name, people, trips, you, chosen, choose }: { face: string; name: string; people: Friend[]; trips: Journey[]; you: string; chosen: Chosen; choose: (c: Chosen) => void }) {
  const box = useRef<HTMLDivElement>(null), [wide, setWide] = useState(0);
  useEffect(() => { const el = box.current; if (!el) return; const o = new ResizeObserver(([e]) => setWide(e.contentRect.width)); o.observe(el); return () => o.disconnect(); }, []);
  const room = wide ? Math.max(3, Math.min(9, Math.floor((Math.min(wide, 1040) - 80) / 88) + 1)) : 0;
  const above = useMemo(() => { const l = people.slice(0, room), sure = people.find((p) => p.id === chosen.friend) ?? people.find((p) => p.user === you); return sure && !l.includes(sure) ? [...l.slice(0, -1), sure] : l; }, [people, room, chosen.friend, you]);
  const below = useMemo(() => { const l = [...trips].sort((a, b) => b.photos - a.photos).slice(0, room), sure = trips.find((t) => t.id === chosen.trip); return (sure && !l.includes(sure) ? [...l.slice(0, -1), sure] : l).sort((a, b) => a.first.localeCompare(b.first)); }, [trips, room, chosen.trip]);
  const spot = new Map([...above.map((p, i) => [p.id, bow(i, above.length, wide, true)] as const), ...below.map((t, i) => [t.id, bow(i, below.length, wide, false)] as const)]);
  const trip = trips.find((t) => t.id === chosen.trip), most = Math.max(1, ...above.map((p) => p.photos)), full = Math.max(1, ...below.map((t) => t.photos)), cx = wide / 2, cy = HIGH / 2;
  const near = (p: Friend) => (!chosen.friend || chosen.friend === p.id) && (!trip || trip.people.includes(p.id)), on = (t: Journey) => (!trip || trip.id === t.id) && (!chosen.friend || t.people.includes(chosen.friend));
  const line = (id: string, share: number, lit: boolean, faint: boolean) => { const [x, y] = spot.get(id)!; return <line key={id} x1={cx} y1={cy} x2={x} y2={y} strokeWidth={1.5 + 8 * Math.sqrt(share)} strokeLinecap="round" className={cn("transition-opacity", lit ? "stroke-chart-1" : "stroke-muted-foreground", faint ? "opacity-10" : lit ? "opacity-80" : "opacity-35")} />; };
  const node = "absolute grid -translate-x-1/2 -translate-y-1/2 justify-items-center gap-1 rounded-lg p-1 text-center text-xs outline-none transition-opacity focus-visible:ring-3 focus-visible:ring-ring/50";
  return (
    <div ref={box} className="relative w-full overflow-hidden" style={{ height: HIGH }}>
      {wide > 0 && <>
        <svg width={wide} height={HIGH} className="absolute inset-0" aria-hidden>
          {above.map((p) => line(p.id, p.photos / most, chosen.friend === p.id || (!!trip && trip.people.includes(p.id)), !near(p)))}
          {below.map((t) => line(t.id, t.photos / full, chosen.trip === t.id || (!!chosen.friend && t.people.includes(chosen.friend)), !on(t)))}
        </svg>
        <div role="group" aria-label={`Who is in photos with ${name}`}>{above.map((p) => { const [x, y] = spot.get(p.id)!, it = chosen.friend === p.id, say = p.user === you ? "You" : first(p.name); return (
          <button key={p.id} type="button" aria-pressed={it} title={`${p.user === you ? "You" : p.name}: ${count(p.photos, "photo")} together`} onClick={() => choose({ ...chosen, friend: it ? null : p.id })} className={cn(node, "w-20", !near(p) && "opacity-40")} style={{ left: x, top: y }}>
            <Photo src={`/api/seen/${p.person}.jpg`} alt="" className={cn("size-14 rounded-full object-cover ring-2 ring-card", it && "ring-4 ring-chart-1")} /><span className="max-w-full truncate rounded bg-card/85 px-1 font-medium">{say}</span><span className="rounded bg-card/85 px-1 text-muted-foreground tabular-nums">{count(p.photos, "photo")}</span></button>); })}</div>
        <span className="absolute grid -translate-x-1/2 -translate-y-1/2 justify-items-center" style={{ left: cx, top: cy }}><Photo eager src={face} alt="" className="size-24 rounded-full object-cover ring-4 ring-card" /></span>
        <div role="group" aria-label={`Trips with ${name}`}>{below.map((t) => { const [x, y] = spot.get(t.id)!, it = chosen.trip === t.id; return (
          <button key={t.id} type="button" aria-pressed={it} title={t.title || between(t.first, t.last)} onClick={() => choose({ ...chosen, trip: it ? null : t.id })} className={cn(node, "w-22", !on(t) && "opacity-40")} style={{ left: x, top: y }}>
            {t.picture ? <Photo src={`/api/spot/${t.picture}.jpg`} alt="" className={cn("h-12 w-18 rounded-md object-cover ring-2 ring-card", it && "ring-4 ring-chart-1")} /> : <span className={cn("grid h-12 w-18 place-items-center rounded-md bg-muted text-muted-foreground ring-2 ring-card", it && "ring-4 ring-chart-1")}>{t.first.slice(0, 4)}</span>}
            <span className="line-clamp-2 max-w-full rounded bg-card/85 px-1 leading-tight font-medium">{t.title || between(t.first, t.last)}</span></button>); })}</div>
      </>}
    </div>);
}
