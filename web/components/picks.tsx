"use client";
import { useCallback, useState } from "react";
import useSWR from "swr";
import { ChevronDown, Loader2, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Loading, Photo } from "@/components/bits";
import { SortBy } from "@/components/sort";
import { Choice, Glance, Legend, Signs, State, Why, type For, type Pic } from "@/components/why";
import { post, tell } from "@/lib/api";
import { count, list, nice, num, usd } from "@/lib/format";
import { useMe, type Trip } from "@/lib/site";
import { cn } from "@/lib/utils";

type Picks = { photos: Pic[]; change: boolean; unscored: number; scoring: number; paused: number };
const inside = (x: Pic) => x.chosen === "album" || x.chosen === "print";
const HEADS: [string, string, string, (x: Pic) => boolean][] = [
  ["album", "In the album", "Everything that goes into the album. Those worth a print are marked.", inside],
  ["print", "Worth a print", "These are in the album too.", (x) => x.chosen === "print"],
  ["near", "Nearly a print", "The next best of each big occasion. Say which of them you would hang on a wall.", (x) => !!x.near && x.chosen !== "print"],
  ["more", "Also good", "Good enough, but the album has its size. Make it larger, or add the ones you want.", (x) => x.chosen === "more"],
  ["out", "Stays out", "Not in the album. In Immich they stay as they are.", (x) => x.chosen === null]];
const SORTS = { best: "Best first", time: "In order of time", moment: "Big moments first", feeling: "Emotion first", quality: "Photo quality first" };
const RANK: Record<string, (x: Pic) => number[]> = { best: (x) => [x.value ?? -1, x.feeling ?? 0], moment: (x) => [x.weight ?? 0, x.value ?? -1], feeling: (x) => [x.feeling ?? -1, x.value ?? -1], quality: (x) => [x.quality ?? -1, x.value ?? -1] };
/** The photos come in order of time, and equal ones stay in it. */
const sorted = (l: Pic[], by: string) => (RANK[by] ? [...l].sort((a, b) => { const x = RANK[by](a), y = RANK[by](b); return y[0] - x[0] || y[1] - x[1]; }) : l);
const FIRST = 60;

/** Which photos of a trip go into its album, and why. */
export function Picks({ trip, changed, again }: { trip: Trip; changed: (chosen: number, prints: number) => void; again: (t: Trip) => void }) {
  const { data: me } = useMe(), { data: p, mutate, error } = useSWR<Picks, Error>(["picks", trip.id, trip.size.wish], () => post<Picks>("picks", { trip: trip.id }), { revalidateOnFocus: false, refreshInterval: (d) => (d?.scoring ? 15000 : 0) });
  const [big, setBig] = useState<string | null>(null), [many, setMany] = useState(FIRST), [busy, setBusy] = useState(false), [tab, setTab] = useState("album"), [by, setBy] = useState("best"), [open, setOpen] = useState<string[]>([]), [judged, setJudged] = useState(0);
  // What was changed here stays in view, with its new state, until another tab is opened: so a wrong click is undone where it was made.
  const [stay, setStay] = useState<string[]>([]);
  // The order stays while somebody goes through the photos, also when a choice takes one out of the tab.
  const [row, setRow] = useState<string[]>([]), go = useCallback((n: number) => setBig((b) => { const i = row.indexOf(b ?? ""); return i < 0 ? b : row[(i + n + row.length) % row.length]; }), [row]);
  if (error) return <p className="text-sm text-warn">{error.message}</p>;
  if (!p || !me) return <Loading />;
  const pick = async (id: string, chosen: For) => { if (!(await tell("pick", { photo: id, chosen }))) return; if (!stay.includes(id)) setStay([...stay, id]); const photos = p.photos.map((x) => (x.id === id ? { ...x, chosen, why: ["You chose it", ...x.why.slice(x.why[0] === "You chose it" ? 1 : 0)] } : x)); await mutate({ ...p, photos }, false); changed(photos.filter(inside).length, photos.filter((x) => x.chosen === "print").length); };
  const score = async (body: object) => { setBusy(true); if (await tell("score", { trip: trip.id, ...body })) await mutate(); setBusy(false); };
  const judge = async (id: string, x: object) => { if (await tell("pick", { photo: id, ...x })) { setJudged(judged + 1); await mutate(); } };
  const anew = async () => { setBusy(true); const r = await tell<{ trip: Trip }>("size", { trip: trip.id, n: trip.size.wish }); if (r) { setJudged(0); await mutate(); again(r.trip); } setBusy(false); };
  const shown = p.photos.find((x) => x.id === big), to = list(me.scoring.to.map(nice));
  return (
    <div className="grid gap-4">
      {p.unscored > 0 && me.scoring.to.length > 0 && <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="min-w-52 flex-1"><b className="font-medium">{count(p.unscored, "photo")} without a score.</b> <span className="text-muted-foreground">So far this server guesses. For a score, a small copy of each goes to {to}, with what was measured, the date, place and occasion{me.scoring.what.endsWith("names") ? ", and first names" : ""}.</span></p><Button variant="outline" disabled={busy} onClick={() => score({ to: me.scoring.to, what: me.scoring.what })}>{busy && <Loader2 className="animate-spin" />}Score them for about {usd(p.unscored * me.scoring.usd)}</Button></div>}
      {p.scoring > 0 && <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="flex-1">{count(p.scoring, "photo")} waiting for a score. The choice follows by itself.</p>{p.change && <Button variant="outline" disabled={busy} onClick={() => score({ stop: true })}>Do not send the rest</Button>}</div>}
      {p.paused > 0 && p.change && <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="flex-1">Somebody you share with stopped the scoring of {count(p.paused, "photo")} of yours, and can start it again.</p><Button variant="outline" disabled={busy} onClick={() => score({ stop: true })}>Only I may start it again</Button></div>}
      {judged > 0 && <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="flex-1">You scored {count(judged, "photo")}. What you chose yourself stays as it is; the rest can be chosen again with your scores.</p><Button variant="outline" disabled={busy} onClick={anew}>{busy ? <Loader2 className="animate-spin" /> : <RefreshCw />}Choose again</Button></div>}
      <Glance photos={p.photos} />
      <Tabs value={tab} onValueChange={(k) => { setTab(k); setStay([]); setMany(FIRST); }}>
        <div className="flex flex-wrap items-center justify-between gap-3"><TabsList className="h-auto flex-wrap">{HEADS.map(([k, name, , is]) => <TabsTrigger key={k} value={k}>{name} <span className="text-muted-foreground tabular-nums">{num(p.photos.filter(is).length)}</span></TabsTrigger>)}</TabsList><SortBy value={by} all={SORTS} set={(k) => { setBy(k); setMany(FIRST); }} /></div>
        {HEADS.map(([k, , note, is]) => { const all = sorted(p.photos.filter((x) => is(x) || (k === tab && stay.includes(x.id))), by); return (
          <TabsContent key={k} value={k} className="grid gap-4 pt-2"><div className="grid gap-2"><p className="text-sm text-muted-foreground">{note}</p>{all.length > 0 && <Legend />}</div>
            {!all.length && <p className="text-sm text-muted-foreground">None.</p>}
            <ul className="grid grid-cols-2 gap-x-3 gap-y-5 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">{all.slice(0, many).map((x) => { const wide = open.includes(x.id); return <li key={x.id} className="grid content-start gap-1.5"><button type="button" onClick={() => { setRow(all.map((y) => y.id)); setBig(x.id); }} className="relative overflow-hidden rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring" aria-label="Open large, with everything known about the choice"><Photo src={`/api/tag/${x.id}.jpg`} alt="" className={cn("block aspect-square w-full object-cover transition-transform hover:scale-[1.02]", x.chosen === null && k !== "out" && "opacity-40")} />
                <State chosen={x.chosen} />{x.value !== null && <span title="Album score, of 10" className="absolute right-2 bottom-2 rounded-md bg-background/90 px-1.5 py-0.5 text-xs font-semibold tabular-nums shadow-sm">{x.value}</span>}</button>
              <button type="button" aria-expanded={wide} aria-label="Why" onClick={() => setOpen(wide ? open.filter((i) => i !== x.id) : [...open, x.id])} className="flex items-center justify-between gap-2 rounded-md text-left outline-none focus-visible:ring-3 focus-visible:ring-ring"><Signs p={x} /><ChevronDown className={cn("size-4 shrink-0 text-muted-foreground transition-transform", wide && "rotate-180")} /></button>
              {wide && <ul className="grid gap-0.5 text-xs text-muted-foreground">{x.why.length ? x.why.map((w) => <li key={w}>{w}</li>) : <li>Nothing stands out</li>}{x.doing && <li>Shows: {x.doing}</li>}</ul>}
              {p.change && <Choice p={x} pick={pick} />}</li>; })}</ul>
            {all.length > many && <Button variant="outline" className="justify-self-center" onClick={() => setMany(many + 120)}>Show more ({num(all.length - many)})</Button>}</TabsContent>); })}
      </Tabs>
      <Why trip={trip.id} p={shown} change={p.change} pick={pick} judge={judge} close={() => setBig(null)} go={go} />
    </div>
  );
}
