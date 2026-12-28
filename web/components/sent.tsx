"use client";
import { type ReactNode, useState } from "react";
import { BookImage, Check, Layers, Loader2, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Chip, Photo } from "@/components/bits";
import { Reason, type Other } from "@/components/stack";
import { Score, Signs, State, type Pic } from "@/components/why";
import { count, num } from "@/lib/format";
import { cn } from "@/lib/utils";

type Pile = "new" | "in" | "out";
const PILES: Record<Pile, [string, (x: Pic) => boolean]> = { new: ["To look at", (x) => x.guest!.waits], in: ["In the album", (x) => !x.guest!.waits && (x.chosen === "album" || x.chosen === "print")], out: ["Left out", (x) => !x.guest!.waits && x.chosen !== "album" && x.chosen !== "print"] };
const PAGE = 60;

/** What guests sent: who sent it, and whether it goes into the album. A view of which the album has a picture already is not among "all good ones". */
export function Sent({ photos, unseen, change, take, look, beside, pile, strip }: { photos: Pic[]; unseen: number; change: boolean; take: (ids: string[], into: boolean) => Promise<boolean>; look: (l: Pic[], id: string) => void; beside: (x: Pic) => { w: Pic; go: () => void } | undefined; pile: (x: Pic) => Other[]; strip: (x: Pic, close: () => void) => ReactNode }) {
  const [on, setOn] = useState<Pile>("new"), [from, setFrom] = useState<string | null>(null), [busy, setBusy] = useState(""), [stay, setStay] = useState<string[]>([]), [spread, setSpread] = useState<string | null>(null), [many, setMany] = useState(PAGE);
  const names = [...new Set(photos.map((x) => x.guest!.name))].sort(), theirs = photos.filter((x) => !from || x.guest!.name === from);
  // What was decided just now stays where it was, so that a wrong tap is put right there.
  const all = theirs.filter((x) => PILES[on][1](x) || stay.includes(x.id)), good = theirs.filter((x) => x.guest!.waits && x.guest!.good && !x.lost?.to);
  const turn = (to: Pile) => { setOn(to); setStay([]); setMany(PAGE); setSpread(null); };
  const put = async (ids: string[], into: boolean, what: string) => {
    setBusy(what);
    if (await take(ids, into)) { setStay((s) => [...new Set([...s, ...ids])]); if (ids.length > 1) toast.success(`${count(ids.length, "photo")} went into the album.`); }
    setBusy("");
  };
  return (
    <div className="grid gap-4">
      <p className="max-w-prose text-sm text-muted-foreground">Guests sent these. They wait here, and in an album of their own in Immich, until somebody on the trip takes them in. They are in the library of whoever owns the album.</p>
      <div className="flex flex-wrap items-center gap-1.5">
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Which ones">{(Object.keys(PILES) as Pile[]).map((k) => <Chip key={k} on={on === k} onClick={() => turn(k)}>{PILES[k][0]} <span className="text-muted-foreground tabular-nums">{num(theirs.filter(PILES[k][1]).length)}</span></Chip>)}</div>
        {names.length > 1 && <div className="flex flex-wrap gap-1.5 sm:border-l sm:pl-2" role="group" aria-label="Who sent them">{names.map((n) => <Chip key={n} on={from === n} onClick={() => setFrom(from === n ? null : n)}>{n}</Chip>)}</div>}
        {change && on === "new" && good.length > 0 && <Button size="sm" className="ml-auto" disabled={!!busy} title="Good enough for the album, and no picture of the same view is in it yet" onClick={() => put(good.map((x) => x.id), true, "all")}>{busy === "all" ? <Loader2 className="animate-spin" /> : <BookImage />}Add {good.length === 1 ? "the good one" : `all ${num(good.length)} good ones`}</Button>}</div>
      {unseen > 0 && <p className="text-sm text-muted-foreground">{count(unseen, "more photo")} from guests {unseen === 1 ? "is" : "are"} not shown here: not sorted yet, held back as private, a screenshot or a paper, or not from these days.</p>}
      {!all.length && <p className="text-sm text-muted-foreground">{on === "new" ? "Nothing waits for a look." : "None."}</p>}
      <ul className="grid grid-flow-row-dense grid-cols-2 gap-x-3 gap-y-5 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">{all.slice(0, many).map((x) => { const more = pile(x).length, vs = beside(x), is = PILES.in[1](x), out = PILES.out[1](x), wide = spread === x.id; return [
        <li key={x.id} className="grid content-start gap-1.5">
          <div className="relative"><button type="button" onClick={() => look(all, x.id)} aria-label={`Open large. Sent by ${x.guest!.name}`} className="relative block w-full overflow-hidden rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring"><Photo src={`/api/tag/${x.id}.jpg`} alt="" className={cn("block aspect-square w-full object-cover", out && "opacity-40")} /><State chosen={x.chosen} /><Score p={x} /></button>
            {more > 0 && <button type="button" aria-expanded={wide} aria-label={`${count(more, "other picture")} of the same view`} title={`${count(more, "other picture")} of the same view`} onClick={() => setSpread(wide ? null : x.id)} className="absolute bottom-2 left-2 z-2 inline-flex min-h-8 items-center gap-1 rounded-md bg-background/90 px-2 text-xs font-medium tabular-nums shadow-sm outline-none hover:bg-background focus-visible:ring-3 focus-visible:ring-ring"><Layers className="size-3.5" />+{more}</button>}</div>
          <p className="truncate text-xs text-muted-foreground">From {x.guest!.name}</p><Signs p={x} />
          {vs && x.guest!.waits && <Reason p={{ ...x, lost: { why: "better", to: vs.w.id } }} winner={vs.w} compare={vs.go} />}
          {change && <div className="flex flex-wrap gap-1.5"><Button size="sm" className="grow" variant={is ? "default" : "outline"} aria-pressed={is} disabled={!!busy || is} onClick={() => put([x.id], true, x.id)}>{busy === x.id ? <Loader2 className="animate-spin" /> : is ? <Check /> : <BookImage />}{is ? "Added" : "Add"}</Button><Button size="sm" className="grow" variant={out ? "secondary" : "ghost"} aria-pressed={out} disabled={!!busy || out} onClick={() => put([x.id], false, x.id)}><X />{out ? "Left out" : "Leave out"}</Button></div>}
        </li>, wide && <li key={`${x.id}-more`} className="col-span-full min-w-0">{strip(x, () => setSpread(null))}</li>]; })}</ul>
      {all.length > many && <Button variant="outline" className="justify-self-center" onClick={() => setMany(many + PAGE)}>Show more ({num(all.length - many)})</Button>}
    </div>
  );
}
