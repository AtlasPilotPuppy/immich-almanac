"use client";
import { useEffect, useState } from "react";
import { Image as Picture, Loader2, ScanFace } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { boxes, OnPhoto, useOnPhoto } from "@/components/on-photo";
import { Viewer } from "@/components/viewer";
import { post } from "@/lib/api";
import { count, from } from "@/lib/format";

export type Asked = { people?: string[]; from?: string; to?: string; kind?: string; box?: [number, number, number, number]; faces?: string[]; trip?: string };
type Shot = { id: string; owner: string; day: string; face?: string | null };
type Got = { of: number; next: number | null; photos: Shot[] };

/** Photos of a place, person or time, the latest first. Only what whoever looks can open in Immich too. faces: of one person, whose face can fill the tiles. */
export function Shots({ ask, names, note, faces = false, trip, empty = "No photos here." }: { ask: Asked; names: Record<string, string>; note?: (of: number) => string; faces?: boolean; trip?: string; empty?: string }) {
  const key = JSON.stringify({ ...ask, ...(faces && { look: true }) }), [near, setNear] = useState(false), [state, setState] = useState<{ key: string; got: Got | null; bad?: string }>({ key: "", got: null }), [open, setOpen] = useState<number | null>(null), [more, setMore] = useState(false);
  useEffect(() => {
    let old = false;
    const wait = setTimeout(() => post<Got>("photos", JSON.parse(key)).then((got) => !old && setState({ key, got }), (e: Error) => !old && setState({ key, got: null, bad: e.message })), 250);
    return () => { old = true; clearTimeout(wait); };
  }, [key]);
  const { got, bad } = state, fresh = state.key === key, shots = got?.photos ?? [], one = open === null ? undefined : shots[open];
  const go = (d: number) => setOpen((i) => (i === null ? i : Math.min(shots.length - 1, Math.max(0, i + d))));
  if (bad) return <p className="text-sm text-destructive">{bad}</p>;
  if (!got) return <div className="grid grid-cols-3 gap-1.5 sm:grid-cols-6">{Array.from({ length: 12 }, (_, i) => <Skeleton key={i} className="aspect-square" />)}</div>;
  return (
    <div className={fresh ? "" : "opacity-60 transition-opacity"} aria-busy={!fresh}>
      <div className="mb-2 flex min-h-8 items-center justify-between gap-3"><p className="text-sm text-muted-foreground" aria-live="polite">{got.of ? (note?.(got.of) ?? `${count(got.of, "photo")}, the latest first`) : empty}</p>{faces && shots.some((s) => s.face) && <Button size="sm" variant="outline" aria-pressed={near} onClick={() => setNear(!near)}>{near ? <Picture /> : <ScanFace />}{near ? "Whole photos" : "Only the faces"}</Button>}</div>
      <ul className="grid grid-cols-[repeat(auto-fill,minmax(6.5rem,1fr))] gap-1.5">{shots.map((s, i) => <li key={s.id}><button type="button" onClick={() => setOpen(i)} className="block w-full overflow-hidden rounded-md outline-none focus-visible:ring-3 focus-visible:ring-ring/50" aria-label={`Photo from ${names[s.owner] ?? "somebody"}’s library, ${from(s.day)}`}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={near && s.face ? `/api/cut/${s.face}.jpg` : `/api/spot/${s.id}.jpg`} alt="" loading="lazy" className="aspect-square w-full bg-muted object-cover" /></button></li>)}</ul>
      {got.next !== null && <Button variant="outline" size="sm" className="mt-3" disabled={more || !fresh} onClick={async () => { setMore(true); try { const n = await post<Got>("photos", { ...JSON.parse(key), start: got.next }); setState((s) => (s.key === key && s.got ? { key, got: { ...n, photos: [...s.got.photos, ...n.photos] } } : s)); } catch { /* the button stays */ } setMore(false); }}>{more && <Loader2 className="animate-spin" />}Show more</Button>}
      {one && <Large shot={one} names={names} trip={trip} go={shots.length > 1 ? go : undefined} at={`${open! + 1} of ${got.of}`} ahead={[shots[open! + 1], shots[open! - 1]].filter(Boolean).map((x) => `/api/spotted/${x.id}.jpg`)} close={() => setOpen(null)} />}
    </div>
  );
}

function Large({ shot, names, trip, go, at, ahead, close }: { shot: Shot; names: Record<string, string>; trip?: string; go?: (by: number) => void; at: string; ahead: string[]; close: () => void }) {
  const { data: on } = useOnPhoto(shot.id), [ask, setAsk] = useState<[string, string] | null>(null), asks = (f: string | null) => setAsk(f === null ? null : [shot.id, f]);
  return <Viewer src={`/api/spotted/${shot.id}.jpg`} alt={`Photo from ${from(shot.day)}`} go={go} at={at} ahead={ahead} close={close} boxes={boxes(on, asks)} side={<><div className="pr-8"><p className="font-medium">{from(shot.day)}</p><p className="text-muted-foreground">From {names[shot.owner] ?? "somebody"}’s library</p></div><OnPhoto key={shot.id} photo={shot.id} trip={trip} asked={ask?.[0] === shot.id ? ask[1] : null} ask={asks} /></>} />;
}
