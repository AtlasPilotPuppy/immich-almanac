"use client";
import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { post } from "@/lib/api";
import { count, from } from "@/lib/format";

export type Asked = { people?: string[]; from?: string; to?: string; kind?: string; box?: [number, number, number, number]; faces?: string[]; trip?: string };
type Shot = { id: string; owner: string; day: string };
type Got = { of: number; next: number | null; photos: Shot[] };

/** Photos of a place, person or time, the latest first. Only what whoever looks can open in Immich too. */
export function Shots({ ask, names, note, empty = "No photos here." }: { ask: Asked; names: Record<string, string>; note?: (of: number) => string; empty?: string }) {
  const key = JSON.stringify(ask), [state, setState] = useState<{ key: string; got: Got | null; bad?: string }>({ key: "", got: null }), [open, setOpen] = useState<number | null>(null), [more, setMore] = useState(false);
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
      <p className="mb-2 text-sm text-muted-foreground" aria-live="polite">{got.of ? (note?.(got.of) ?? `${count(got.of, "photo")}, the latest first`) : empty}</p>
      <ul className="grid grid-cols-[repeat(auto-fill,minmax(6.5rem,1fr))] gap-1.5">{shots.map((s, i) => <li key={s.id}><button type="button" onClick={() => setOpen(i)} className="block w-full overflow-hidden rounded-md outline-none focus-visible:ring-3 focus-visible:ring-ring/50" aria-label={`Photo from ${names[s.owner] ?? "somebody"}’s library, ${from(s.day)}`}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={`/api/spot/${s.id}.jpg`} alt="" loading="lazy" className="aspect-square w-full bg-muted object-cover" /></button></li>)}</ul>
      {got.next !== null && <Button variant="outline" size="sm" className="mt-3" disabled={more || !fresh} onClick={async () => { setMore(true); try { const n = await post<Got>("photos", { ...ask, start: got.next }); setState((s) => (s.key === key && s.got ? { key, got: { ...n, photos: [...s.got.photos, ...n.photos] } } : s)); } catch { /* the button stays */ } setMore(false); }}>{more && <Loader2 className="animate-spin" />}Show more</Button>}
      <Dialog open={!!one} onOpenChange={(o) => !o && setOpen(null)}><DialogContent className="sm:max-w-4xl" onKeyDown={(e) => { if (e.key === "ArrowLeft") go(-1); if (e.key === "ArrowRight") go(1); }}>
        <DialogHeader><DialogTitle>{one && from(one.day)}</DialogTitle><DialogDescription>{one && `From ${names[one.owner] ?? "somebody"}’s library`}</DialogDescription></DialogHeader>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {one && <img src={`/api/spotted/${one.id}.jpg`} alt="" className="max-h-[70vh] w-full rounded-md bg-muted object-contain" />}
        <div className="flex justify-between"><Button variant="outline" size="sm" disabled={!open} onClick={() => go(-1)}><ChevronLeft />Newer</Button><Button variant="outline" size="sm" disabled={open === shots.length - 1} onClick={() => go(1)}>Older<ChevronRight /></Button></div>
      </DialogContent></Dialog>
    </div>
  );
}
