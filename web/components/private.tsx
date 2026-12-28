"use client";
import { useState } from "react";
import { BookImage, Check, Eye, EyeOff, Layers, Loader2, Lock, type LucideIcon } from "lucide-react";
import useSWR, { useSWRConfig } from "swr";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Toggle } from "@/components/ui/toggle";
import { Chip, Loading, Photo } from "@/components/bits";
import type { Held, HeldPhoto } from "@/components/judge";
import type { Fresh } from "@/components/picks";
import { SortBy } from "@/components/sort";
import { post, tell } from "@/lib/api";
import { count, num } from "@/lib/format";
import { cn } from "@/lib/utils";

const KEPT = "Kept private", PAGE = 120;
type Word = "into" | "fine" | "keep";
const SAY: Record<Word, { I: LucideIcon; name: string; title: string }> = {
  into: { I: BookImage, name: "Add to album", title: "Not private, and into this album" },
  fine: { I: Check, name: "Not private", title: "Not private. It goes into the album only if it is good enough" },
  keep: { I: Lock, name: "Keep private", title: "Stays private: in no album, and sent nowhere" }};
const ask = (trip: string, pile: string | null, order: string, skip: number) => ["held", trip, pile, order, skip] as const;
const load = ([, trip, pile, order, skip]: ReturnType<typeof ask>) => post<Held>("held", { trip, pile, order, skip });
export const useHeld = (trip: string, on: boolean) => useSWR(on ? ask(trip, null, "time", 0) : null, load, { revalidateOnFocus: false }).data;

function reason(x: HeldPhoto) {
  if (x.kept) return "You kept it private";
  if (!x.why || x.why === "Not checked yet") return "Not checked yet: Immich has not looked at it so far";
  return `Looks like: ${x.why.toLowerCase()}${x.fine ? ", but probably fine" : ""}`;
}

/** What the privacy check, or a person, keeps out of a trip: why, and a way in. Blurred until tapped, for somebody may look over a shoulder.
 * Nothing is said to the server before Save. chosen: the photos that are in the album after sorting. */
export function Private({ trip, sent, fresh, chosen }: { trip: string; sent: boolean; fresh: Fresh; chosen: () => Promise<Set<string>> }) {
  const [pile, setPile] = useState<string | null>(null), [order, setOrder] = useState("time"), [skip, setSkip] = useState(0), all = useSWRConfig().mutate;
  const total = useHeld(trip, true), { data: h, error } = useSWR(ask(trip, pile, order, skip), load, { revalidateOnFocus: false });
  const [seen, setSeen] = useState<string[]>([]), [clear, setClear] = useState(false), [spread, setSpread] = useState<string[]>([]), [said, setSaid] = useState<Record<string, Word>>({}), [busy, setBusy] = useState(false);
  if (error) return <p className="text-sm text-warn">{(error as Error).message}</p>;
  if (!h || !total) return <Loading />;
  const piles = Object.entries(total.piles), n = piles.reduce((a, [, x]) => a + x, 0), here = pile ? total.piles[pile] ?? 0 : n;
  if (!n) return <p className="text-sm text-muted-foreground">Nothing from these days is held back.</p>;
  const turn = (to: { pile?: string | null; order?: string; skip?: number }) => { if (to.pile !== undefined) setPile(to.pile); if (to.order) setOrder(to.order); setSkip(to.skip ?? 0); };
  const under = (x: HeldPhoto) => h.photos.filter((y) => y.under === x.id), shown = h.photos.filter((x) => !x.under || spread.includes(x.under));
  // For a pile: one picture of a view is enough for the album, so the first goes in and the others only stop being private.
  const say = (x: HeldPhoto, word: Word) => {
    const rest = x.under || spread.includes(x.id) ? [] : under(x), next = { ...said }, off = said[x.id] === word;
    for (const y of [x, ...rest]) { if (off) delete next[y.id]; else next[y.id] = word === "into" && y !== x ? "fine" : word; }
    setSaid(next);
  };
  const of = (word: Word) => Object.keys(said).filter((k) => said[k] === word), into = of("into"), fine = of("fine"), keep = of("keep");
  const save = async () => {
    setBusy(true);
    const r = await tell<{ done: number; into: number }>("review", { trip, into, fine, keep });
    if (r) {
      setSaid({}); setSkip(0);
      // Those that stay private need no sorting; the others are in the trip only after it.
      const sorted = into.length + fine.length ? await fresh.go(true) : true, now = into.length && sorted ? await chosen() : null, there = now ? into.filter((x) => now.has(x)).length : 0;
      await all((k) => Array.isArray(k) && k[0] === "held" && k[1] === trip);
      if (!sorted) toast.info("Your answers are saved. The photos come into the trip when it is sorted the next time.");
      else if (into.length && there < into.length) toast.warning(`${there ? `${count(there, "photo")} went` : "Nothing went"} into the album. ${num(into.length - there)} did not: not part of this trip, or not yours to choose.`);
      else toast.success(into.length ? `${count(there, "photo")} went into the album.` : "Saved.");
    }
    setBusy(false);
  };
  const words = [into.length && `${num(into.length)} into the album`, fine.length && `${num(fine.length)} not private`, keep.length && `${num(keep.length)} ${keep.length === 1 ? "stays" : "stay"} private`].filter(Boolean).join(", ");
  return (
    <div className="grid gap-4">
      <p className="max-w-prose text-sm text-muted-foreground">A check on this server thinks these may be private, or you said so. They are in no album and are sent nowhere. The check is wrong often, above all with children at home. Your word counts.</p>
      <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Why they are held back">
        <Chip on={!pile} onClick={() => turn({ pile: null })}>All <span className="text-muted-foreground tabular-nums">{num(n)}</span></Chip>
        {piles.map(([k, x]) => <Chip key={k} on={pile === k} onClick={() => turn({ pile: pile === k ? null : k })}>{k === KEPT && <Lock className="size-3" />}{k} <span className="text-muted-foreground tabular-nums">{num(x)}</span></Chip>)}
        <span className="ml-auto flex flex-wrap items-center gap-1.5"><Button size="sm" variant="outline" aria-pressed={clear} onClick={() => { setClear(!clear); setSeen([]); }}>{clear ? <EyeOff /> : <Eye />}{clear ? "Blur them" : "Show them all"}</Button>
          <SortBy value={order} all={{ time: ["Date", "Oldest first", "Newest first"], likely: ["Likely mistakes", "Most likely first", "Least likely first"] }} set={(k) => turn({ order: k })} /></span></div>
      <ul className="grid grid-cols-2 gap-x-3 gap-y-5 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">{shown.map((x) => { const more = under(x).length, open = clear || seen.includes(x.id), wide = spread.includes(x.id), why = reason(x); return (
        <li key={x.id} className="grid content-start gap-1.5">
          <div className={cn("relative rounded-lg", said[x.id] && "ring-3 ring-primary ring-offset-2 ring-offset-background", said[x.id] === "keep" && "ring-warn")}>
            <button type="button" aria-pressed={open} aria-label={`${open ? "Blur" : "Show"} this photo. ${why}`} disabled={clear} onClick={() => setSeen(open ? seen.filter((i) => i !== x.id) : [...seen, x.id])} className="relative block w-full overflow-hidden rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring">
              <Photo src={`/api/held/${x.id}.jpg`} alt="" className={cn("block aspect-square w-full object-cover transition-[filter,transform]", !open && "scale-110 blur-2xl")} />
              {!open && <span className="absolute inset-0 grid place-items-center"><span className="inline-flex items-center gap-1.5 rounded-full bg-background/90 px-3 py-1 text-xs font-medium shadow-sm"><Eye className="size-3.5" />Show</span></span>}</button>
            {more > 0 && <button type="button" aria-expanded={wide} aria-label={`${count(more, "other photo")} like it: ${wide ? "put them together" : "decide for each"}`} title={wide ? "Put them together" : "Decide for each"} onClick={() => setSpread(wide ? spread.filter((i) => i !== x.id) : [...spread, x.id])} className="absolute bottom-2 left-2 inline-flex min-h-8 items-center gap-1 rounded-md bg-background/90 px-2 text-xs font-medium tabular-nums shadow-sm outline-none hover:bg-background focus-visible:ring-3 focus-visible:ring-ring"><Layers className="size-3.5" />+{more}</button>}</div>
          <p className="flex items-start gap-1.5 text-xs text-muted-foreground"><Lock aria-hidden className="mt-px size-3.5 shrink-0" />{why}</p>
          <div className="flex flex-wrap gap-1.5">{(["into", "fine", ...(x.kept ? [] : ["keep"])] as Word[]).map((w) => { const { I, name, title } = SAY[w]; return <Toggle key={w} variant="outline" size="sm" title={title} pressed={said[x.id] === w} disabled={busy} onPressedChange={() => say(x, w)} className={cn("grow text-muted-foreground data-[state=on]:border-primary data-[state=on]:bg-primary data-[state=on]:text-primary-foreground", w === "into" && "basis-full")}>{said[x.id] === w ? <Check /> : <I />}{name}</Toggle>; })}</div>
        </li>); })}</ul>
      {here > PAGE && <div className="flex flex-wrap items-center justify-center gap-2 text-sm"><Button variant="outline" size="sm" disabled={!skip} onClick={() => turn({ skip: Math.max(0, skip - PAGE) })}>Back</Button><span className="text-muted-foreground tabular-nums">{num(skip + 1)} to {num(Math.min(here, skip + PAGE))} of {num(here)}</span><Button variant="outline" size="sm" disabled={skip + PAGE >= here} onClick={() => turn({ skip: skip + PAGE })}>Next</Button></div>}
      {(words || busy) && <div className="sticky bottom-0 z-10 -mx-2 flex flex-wrap items-center gap-3 border-t bg-background/95 px-2 py-3 backdrop-blur" aria-live="polite">
        <Button disabled={busy || fresh.on} onClick={save}>{busy || fresh.on ? <Loader2 className="animate-spin" /> : <Check />}{busy ? "Sorting them in" : "Save"}</Button>
        <span className="min-w-40 flex-1 text-sm">{words}{sent && into.length + fine.length > 0 && <span className="block text-xs text-muted-foreground">Small copies of what is not private may go to the models with a later run.</span>}</span>
        <Button variant="ghost" disabled={busy} onClick={() => setSaid({})}>Forget it</Button></div>}
    </div>
  );
}
