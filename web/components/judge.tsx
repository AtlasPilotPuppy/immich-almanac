"use client";
import { useState } from "react";
import { Layers, Lock, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tile } from "@/components/bits";
import { count } from "@/lib/format";
import { cn } from "@/lib/utils";

/** kept: somebody said it is private. fine: a second check found something ordinary. under: another photo here that shows the same. */
export type HeldPhoto = { id: string; why: string | null; kept: boolean; fine: boolean; under: string | null };
export type Held = { piles: Record<string, number>; pile: string | null; photos: HeldPhoto[] };

/** Photos to say yes or no to. Those that look the same lie under the first one: a tap counts for all of them, and the number spreads them out. */
export function Judge({ photos, on, set, mark, why = true }: { photos: HeldPhoto[]; on: string[]; set: (on: string[]) => void; mark: string; why?: boolean }) {
  const [spread, setSpread] = useState<string | null>(null), pile = (x: HeldPhoto) => [x, ...photos.filter((y) => y.under === x.id)];
  const turn = (some: HeldPhoto[]) => { const ids = some.map((x) => x.id), all = ids.every((i) => on.includes(i)); set(all ? on.filter((i) => !ids.includes(i)) : [...new Set([...on, ...ids])]); };
  const tile = (x: HeldPhoto, all: HeldPhoto[]) => { const n = all.filter((y) => on.includes(y.id)).length; return <Tile src={`/api/held/${x.id}.jpg`} alt={`Held back${x.why ? `, looks like: ${x.why}` : ""}`} on={n > 0} mark={n < all.length ? `${mark}: ${n} of ${all.length}` : mark} note={(why && x.why) || undefined} className="aspect-square" onClick={() => turn(all)} />; };
  return (
    <ul className="grid grid-flow-row-dense grid-cols-3 gap-3 md:grid-cols-4 md:gap-4 xl:grid-cols-6">{photos.filter((x) => !x.under).map((x) => { const all = pile(x), more = all.length - 1, wide = spread === x.id; return [
      <li key={x.id} className={cn("relative", more > 0 && "pt-1.5 pr-1.5")}>
        {more > 0 && <><span aria-hidden className="absolute top-0 right-0 aspect-square w-[calc(100%-0.375rem)] rounded-xl border bg-muted" /><span aria-hidden className="absolute top-[3px] right-[3px] aspect-square w-[calc(100%-0.375rem)] rounded-xl border bg-muted" /></>}
        <div className="relative grid">{tile(x, all)}{x.kept && <span className="absolute top-2 left-2 inline-flex items-center gap-1 rounded-md bg-background/90 px-1.5 py-0.5 text-xs font-medium shadow-sm"><Lock className="size-3" />Private</span>}</div>
        {more > 0 && <button type="button" aria-expanded={wide} aria-label={`${count(more, "other photo")} like it`} onClick={() => setSpread(wide ? null : x.id)} className="absolute bottom-7 left-1 inline-flex min-h-8 items-center gap-1 rounded-md bg-background/90 px-2 text-xs font-medium tabular-nums shadow-sm outline-none hover:bg-background focus-visible:ring-3 focus-visible:ring-ring"><Layers className="size-3.5" />+{more}</button>}</li>,
      wide && more > 0 && <li key={`${x.id}+`} className="col-span-full min-w-0"><div className="grid gap-2 rounded-xl border bg-muted/30 p-3"><div className="flex items-center gap-2 text-sm"><p className="flex-1"><b className="font-medium">{count(all.length, "photo")} that look the same.</b> <span className="text-muted-foreground">Tap one to decide for it alone.</span></p><Button size="icon-sm" variant="ghost" aria-label="Close" onClick={() => setSpread(null)}><X /></Button></div>
        <ul className="flex gap-3 overflow-x-auto p-1">{all.map((y) => <li key={y.id} className="w-32 shrink-0">{tile(y, [y])}</li>)}</ul></div></li>]; })}</ul>
  );
}
