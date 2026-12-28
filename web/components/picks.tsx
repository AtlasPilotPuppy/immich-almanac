"use client";
import { Fragment, useCallback, useMemo, useState } from "react";
import useSWR from "swr";
import { ChevronDown, Clock, Images, Layers, Loader2, Lock, Mailbox, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Chip, Loading, Photo } from "@/components/bits";
import { inOrder, SortBy } from "@/components/sort";
import { Compare, Moment, others, Reason, REASONS, Strip, type Lost } from "@/components/stack";
import { Choice, Glance, Legend, Score, Signs, State, Why, type For, type Pic } from "@/components/why";
import { Refresh } from "@/components/fresh";
import { Sent } from "@/components/sent";
import { Private, useHeld } from "@/components/private";
import { Blank, saySteps, useQueued, WaitLegend, Waits } from "@/components/queued";
import { Viewer } from "@/components/viewer";
import { toast } from "sonner";
import { AskFor } from "@/components/credits";
import { post, tell, useHome } from "@/lib/api";
import { count, list, nice, num, usd } from "@/lib/format";
import { useMe, type Trip } from "@/lib/site";
import { cn } from "@/lib/utils";

/** Sorting this trip anew: whether it goes on, and how to start it. */
export type Fresh = { on: boolean; go: (quiet?: boolean) => Promise<boolean> };
type Picks = { photos: Pic[]; unseen: number; change: boolean; unscored: number; scoring: number; paused: number };
const inside = (x: Pic) => x.chosen === "album" || x.chosen === "print";
const HEADS: [string, string, string, (x: Pic) => boolean][] = [
  ["album", "In the album", "Everything that goes into the album. Those worth a print are marked.", inside],
  ["print", "Worth a print", "These are in the album too.", (x) => x.chosen === "print"],
  ["near", "Nearly a print", "The next best of each big occasion. Say which of them you would hang on a wall.", (x) => !!x.near && x.chosen !== "print"],
  ["more", "Also good", "Good enough, but the album has its size. Make it larger, or add the ones you want.", (x) => x.chosen === "more"],
  ["out", "Stays out", "Not in the album. In Immich they stay as they are. Where a better one of the same view is in, they lie under it: tap the number to see them.", (x) => x.chosen === null]];
const SORTS: Record<string, [string, string, string]> = { best: ["Overall", "Best first", "Lowest first"], time: ["Date", "Oldest first", "Newest first"], moment: ["Moment", "Big ones first", "Small ones first"], feeling: ["Emotion", "Most first", "Least first"], quality: ["Photo quality", "Best first", "Lowest first"] };
const RANK: Record<string, (x: Pic) => number[]> = { best: (x) => [x.value ?? -1, x.feeling ?? 0], moment: (x) => [x.weight ?? 0, x.value ?? -1], feeling: (x) => [x.feeling ?? -1, x.value ?? -1], quality: (x) => [x.quality ?? -1, x.value ?? -1] };
/** The photos come in order of time, and equal ones stay in it. */
const COMPARE = Object.fromEntries(Object.entries(RANK).map(([k, f]) => [k, (a: Pic, b: Pic) => { const x = f(a), y = f(b); return y[0] - x[0] || y[1] - x[1]; }]));
const sorted = (l: Pic[], by: string) => inOrder(l, by, COMPARE);
const FIRST = 60, BLANKS = 10;

/** Which photos of a trip go into its album, and why. first: a photo opened from the top of the page; from there one goes on through its other pictures and
 * the rest of the album. */
export function Picks({ trip, changed, again, first, shut, open: person, tab, setTab, fresh }: { tab: string; setTab: (k: string) => void; fresh?: Fresh; first: string | null; shut: () => void; open?: (person: string) => void; trip: Trip; changed: (chosen: number, prints: number) => void; again: (t: Trip) => void }) {
  const { data: me } = useMe(), { data: p, mutate, error } = useSWR<Picks, Error>(["picks", trip.id, trip.size.wish], () => post<Picks>("picks", { trip: trip.id }), { revalidateOnFocus: false, refreshInterval: (d) => (d?.scoring ? 15000 : 0) });
  const [own, setOwn] = useState<string | null>(null), [many, setMany] = useState(FIRST), [busy, setBusy] = useState(false), [by, setBy] = useState("best"), [open, setOpen] = useState<string[]>([]), [judged, setJudged] = useState(0);
  // What was changed here stays in view, with its new state, until another tab is opened: so a wrong click is undone where it was made.
  const [stay, setStay] = useState<string[]>([]);
  const { data: home } = useHome(), held = useHeld(trip.id, !!fresh), q = useQueued(trip.id, () => void mutate()), secret = Object.values(held?.piles ?? {}).reduce((a, n) => a + n, 0);
  const [spread, setSpread] = useState<string | null>(null), [versus, setVersus] = useState<{ top: string; n: number } | null>(null), [sheet, setSheet] = useState<string | null>(null), [why, setWhy] = useState<Lost | "">("");
  // The order stays while somebody goes through the photos, also when a choice takes one out of the tab.
  const [row, setRow] = useState<string[]>([]), big = own ?? first, setBig = (x: string | null) => { setOwn(x); if (x === null) { setRow([]); shut(); } };
  const line = useMemo(() => (row.includes(big ?? "") ? row : [...new Set([...trip.cover, ...(p?.photos ?? []).filter(inside).map((x) => x.id), ...(big ? [big] : [])])]), [row, big, trip.cover, p]);
  const go = useCallback((n: number) => setOwn((b) => { const i = line.indexOf(b ?? first ?? ""); return i < 0 ? b : line[(i + n + line.length) % line.length]; }), [line, first]);
  if (error) return <p className="text-sm text-warn">{error.message}</p>;
  if (!p || !me) return <><Loading />{first && <Viewer src={`/api/hero/${trip.id}-${own ?? first}.jpg`} alt="Photo of this trip" go={go} at={`${line.indexOf(own ?? first) + 1} of ${line.length}`} close={() => setBig(null)} side={<Loading />} />}</>;
  const pick = async (id: string, chosen: For) => { if (!(await tell("pick", { photo: id, chosen }))) return; if (!stay.includes(id)) setStay([...stay, id]); const photos = p.photos.map((x) => (x.id === id ? { ...x, chosen, ...(chosen === null && { lost: { why: "you" as const, to: x.lost?.to ?? null } }), why: ["You chose it", ...x.why.slice(x.why[0] === "You chose it" ? 1 : 0)] } : x)); await mutate({ ...p, photos }, false); changed(photos.filter(inside).length, photos.filter((x) => x.chosen === "print").length); };
  const score = async (body: object) => { setBusy(true); const r = await tell("score", { trip: trip.id, ...body }); if (r) await mutate(); setBusy(false); return !!r; };
  const judge = async (id: string, x: object) => { if (await tell("pick", { photo: id, ...x })) { setJudged(judged + 1); await mutate(); } };
  const anew = async () => { setBusy(true); const r = await tell<{ trip: Trip }>("size", { trip: trip.id, n: trip.size.wish }); if (r) { setJudged(0); await mutate(); again(r.trip); } setBusy(false); };
  const cost = p.unscored * me.scoring.usd, price = Math.ceil(Math.max(cost * 1.1, cost + 0.05) * 100) / 100;
  const shown = p.photos.find((x) => x.id === big), to = list(me.scoring.to.map(nice)), at = new Map(p.photos.map((x) => [x.id, x])), under = new Map<string, Pic[]>();
  p.photos.forEach((x) => { if (x.chosen === null && x.lost?.to && at.has(x.lost.to)) under.set(x.lost.to, [...(under.get(x.lost.to) ?? []), x]); });
  const queued = q?.photos ?? {}, waits = (q?.new ?? 0) + p.photos.filter((x) => queued[x.id]).length, heads: typeof HEADS = [...HEADS, ...(waits || tab === "wait" ? [["wait", "Waiting", "What is still to come. It goes on by itself, unless a sign says who is needed.", (x: Pic) => !!queued[x.id]] as (typeof HEADS)[number]] : [])];
  const pair = versus && at.get(versus.top), pile = (x: Pic) => (inside(x) || x.chosen === "more" || x.guest ? others(x, under) : []), beside = (x: Pic) => { const w = x.lost?.to ? at.get(x.lost.to) : undefined; return w && { w, go: () => setVersus({ top: w.id, n: Math.max(0, pile(w).findIndex((o) => o.id === x.id)) }) }; };
  const large = (id: string) => (at.has(id) ? `/api/quality/${id}.jpg` : `/api/hero/${trip.id}-${id}.jpg`);
  const moment = (x: Pic) => (x.occasion && p.photos.filter((y) => y.occasion === x.occasion).length > 1 ? () => setSheet(x.occasion!) : undefined), look = (l: Pic[], id: string) => { setRow(l.map((y) => y.id)); setOwn(id); };
  const swap = async (instead: string) => { setBusy(true); if (await tell("swap", { trip: trip.id, photo: versus!.top, instead })) { const d = await mutate(); if (d) changed(d.photos.filter(inside).length, d.photos.filter((x) => x.chosen === "print").length); setVersus(null); toast.success("Taken instead."); } setBusy(false); };
  // What guests sent, and which of it is in.
  const guests = p.photos.filter((x) => x.guest), waiting = guests.filter((x) => x.guest!.waits).length, takein = async (ids: string[], into: boolean) => { if (!(await tell("takein", { trip: trip.id, photos: ids, into }))) return false; const d = await mutate(); if (d) changed(d.photos.filter(inside).length, d.photos.filter((x) => x.chosen === "print").length); return true; };
  const strip = (x: Pic, close?: () => void) => <Strip top={x} all={pile(x)} compare={(n) => setVersus({ top: x.id, n })} open={(id) => look([x], id)} moment={moment(x)} close={close} />;
  return (
    <div className="grid gap-4">
      {p.unscored > 0 && me.scoring.to.length > 0 && <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="min-w-52 flex-1"><b className="font-medium">{count(p.unscored, "photo")} without a score.</b> <span className="text-muted-foreground">So far this server guesses. For a score, a small copy of each goes to {to}, with what was measured, the date, place and occasion{me.scoring.what.endsWith("names") ? ", and first names" : ""}.</span></p>{home && !home.money.manager && home.money.left < price ? <AskFor need={price} what={`scores for ${count(p.unscored, "photo")} of “${trip.title}”`} ask={(note) => score({ to: me.scoring.to, what: me.scoring.what, ask: true, note })} /> : <Button variant="outline" disabled={busy} onClick={() => score({ to: me.scoring.to, what: me.scoring.what })}>{busy && <Loader2 className="animate-spin" />}Score them for {p.unscored * me.scoring.usd < 0.01 ? "" : "about "}{usd(p.unscored * me.scoring.usd)}</Button>}</div>}
      {p.scoring > 0 && <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="flex-1">{count(p.scoring, "photo")} waiting for a score. The choice follows by itself.</p>{p.change && <Button variant="outline" disabled={busy} onClick={() => score({ stop: true })}>Do not send the rest</Button>}</div>}
      {p.paused > 0 && p.change && <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="flex-1">Somebody you share with stopped the scoring of {count(p.paused, "photo")} of yours, and can start it again.</p><Button variant="outline" disabled={busy} onClick={() => score({ stop: true })}>Only I may start it again</Button></div>}
      {judged > 0 && <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="flex-1">You changed scores, reasons or tags. What you chose yourself stays as it is; the rest can be chosen again with them, for free.</p><Button variant="outline" disabled={busy} onClick={anew}>{busy ? <Loader2 className="animate-spin" /> : <RefreshCw />}Choose again</Button></div>}
      <Glance photos={p.photos} />
      <Tabs value={tab} onValueChange={(k) => { setTab(k); setStay([]); setMany(FIRST); setSpread(null); }}>
        <div className="flex flex-wrap items-center justify-between gap-3"><TabsList className="h-auto! flex-wrap">{heads.map(([k, name, , is]) => <TabsTrigger key={k} value={k}>{k === "wait" && <Clock />}{name} <span className="text-muted-foreground tabular-nums">{num(k === "wait" ? waits : p.photos.filter(is).length)}</span></TabsTrigger>)}{(guests.length > 0 || p.unseen > 0 || tab === "guests") && <TabsTrigger value="guests"><Mailbox />From guests <span className="text-muted-foreground tabular-nums">{num(waiting + p.unseen)}</span></TabsTrigger>}{fresh && <TabsTrigger value="private"><Lock />Private <span className="text-muted-foreground tabular-nums">{num(secret)}</span></TabsTrigger>}</TabsList>{tab !== "private" && <SortBy value={by} all={SORTS} set={(k) => { setBy(k); setMany(FIRST); }} />}</div>
        {fresh && <TabsContent value="private" className="pt-2"><Private trip={trip.id} sent={me.scoring.to.length > 0} fresh={fresh} chosen={async () => new Set((await mutate())?.photos.filter(inside).map((x) => x.id))} /></TabsContent>}
        <TabsContent value="guests" className="pt-2"><Sent photos={sorted(guests, by)} unseen={p.unseen} change={p.change} take={takein} look={look} beside={beside} pile={pile} strip={strip} /></TabsContent>
        {heads.filter(([k]) => k === tab).map(([k, , note, is]) => {
          const every = sorted(p.photos.filter((x) => is(x) || stay.includes(x.id)), by), out = k === "out", some = out && why ? every.filter((x) => x.lost?.why === why) : every;
          // Those with a better one of the same view lie under it, each view once, unless somebody asks for one other reason.
          const tops = out && (!why || why === "better") ? [...new Set(some.flatMap((x) => (x.lost?.to && at.has(x.lost.to) ? [x.lost.to] : [])))].map((id) => at.get(id)!) : [], all = tops.length ? sorted([...tops, ...some.filter((x) => !(x.lost?.to && at.has(x.lost.to)))], by) : some;
          return (
          <TabsContent key={k} value={k} className="grid gap-4 pt-2"><div className="grid gap-2"><p className="text-sm text-muted-foreground">{note}</p>{k === "wait" && q ? <WaitLegend q={q} /> : every.length > 0 && <Legend />}</div>
            {k === "wait" && !!q?.new && <><div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="min-w-52 flex-1"><b className="font-medium">{count(q.new, "photo")} new in Immich.</b> <span className="text-muted-foreground">Sorted by itself {q.every < 60 ? `within ${q.every} minutes` : q.every === 60 ? "within the hour" : `within ${num(q.every / 60)} hours`}. No picture is shown before the check for private ones.</span></p>{fresh && <Refresh on={fresh.on} go={() => void fresh.go()} />}</div>
              <ul className="grid grid-cols-4 gap-3 sm:grid-cols-6 xl:grid-cols-10" aria-hidden>{Array.from({ length: Math.min(BLANKS, q.new) }, (_, i) => <Blank key={i} />)}</ul></>}
            {out && every.length > 0 && <div className="flex flex-wrap gap-1.5" role="group" aria-label="Why they stay out"><Chip on={!why} onClick={() => setWhy("")}>All <span className="text-muted-foreground tabular-nums">{num(every.length)}</span></Chip>{(Object.keys(REASONS) as Lost[]).map((r) => { const n = every.filter((x) => x.lost?.why === r).length, { I, name, say } = REASONS[r]; return n > 0 && <Chip key={r} title={say} on={why === r} onClick={() => { setWhy(why === r ? "" : r); setMany(FIRST); }}><I className="size-3.5" />{name} <span className="text-muted-foreground tabular-nums">{num(n)}</span></Chip>; })}</div>}
            {!some.length && !(k === "wait" && q?.new) && <p className="text-sm text-muted-foreground">None.</p>}
            <ul className="grid grid-flow-row-dense grid-cols-2 gap-x-3 gap-y-5 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">{all.slice(0, many).map((x) => { const wide = open.includes(x.id), more = pile(x).length, vs = beside(x); return <Fragment key={x.id}><li className="grid content-start gap-1.5">
                <div className={cn("relative", more > 0 && "before:absolute before:inset-0 before:translate-x-1.5 before:-translate-y-1.5 before:rounded-lg before:border before:border-border before:bg-muted after:absolute after:inset-0 after:translate-x-[3px] after:-translate-y-[3px] after:rounded-lg after:border after:border-border after:bg-muted")}>
                  <button type="button" onClick={() => (out && more > 0 ? setSpread(spread === x.id ? null : x.id) : look(all, x.id))} className="relative z-1 block w-full overflow-hidden rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring" aria-label="Open large, with everything known about the choice"><Photo src={`/api/tag/${x.id}.jpg`} alt="" className={cn("block aspect-square w-full object-cover transition-transform hover:scale-[1.02]", x.chosen === null && !out && "opacity-40")} /><State chosen={x.chosen} /><Score p={x} /></button><Waits steps={queued[x.id]} className="absolute top-2 right-2 z-2" />
                  {more > 0 && <button type="button" aria-expanded={spread === x.id} title={`${count(more, "other picture")} of the same view`} aria-label={`${count(more, "other picture")} of the same view`} onClick={() => setSpread(spread === x.id ? null : x.id)} className="absolute bottom-2 left-2 z-2 inline-flex items-center gap-1 rounded-md bg-background/90 px-1.5 py-0.5 text-xs font-medium tabular-nums shadow-sm outline-none hover:bg-background focus-visible:ring-3 focus-visible:ring-ring"><Layers className="size-3.5" />+{more}</button>}</div>
              <button type="button" aria-expanded={wide} aria-label="Why" onClick={() => setOpen(wide ? open.filter((i) => i !== x.id) : [...open, x.id])} className="flex items-center justify-between gap-2 rounded-md text-left outline-none focus-visible:ring-3 focus-visible:ring-ring"><Signs p={x} /><ChevronDown className={cn("size-4 shrink-0 text-muted-foreground transition-transform", wide && "rotate-180")} /></button>
              {x.chosen === null && <Reason p={x} winner={vs?.w} compare={vs?.go} />}
              {k === "wait" && queued[x.id] && <p className="text-xs text-muted-foreground">{saySteps(queued[x.id])}</p>}
              {wide && <ul className="grid gap-0.5 text-xs text-muted-foreground">{x.chosen === null && x.lost && <li>{REASONS[x.lost.why].say}</li>}{x.why.length ? x.why.map((w) => <li key={w}>{w}</li>) : <li>Nothing stands out</li>}{x.doing && <li>Shows: {x.doing}</li>}</ul>}
              {p.change && <Choice p={x} pick={pick} />}</li>{spread === x.id && more > 0 && <li className="col-span-full min-w-0">{strip(x, () => setSpread(null))}</li>}</Fragment>; })}</ul>
            {all.length > many && <Button variant="outline" className="justify-self-center" onClick={() => setMany(many + 120)}>Show more ({num(all.length - many)})</Button>}</TabsContent>); })}
      </Tabs>
      {big && <Why trip={trip.id} id={big} p={shown} src={large(big)} at={`${line.indexOf(big) + 1} of ${line.length}`} ahead={[1, -1].map((n) => large(line[(line.indexOf(big) + n + line.length) % line.length]))} open={person} change={p.change} pick={pick} judge={judge} edited={() => setJudged(judged + 1)} close={() => setBig(null)} go={go} more={shown && <div className="grid gap-2">{shown.chosen === null && <Reason p={shown} winner={beside(shown)?.w} compare={beside(shown) && (() => { const vs = beside(shown); setBig(null); vs?.go(); })} />}
        <div className="flex flex-wrap gap-1.5">{pile(shown).length > 0 && <Button size="xs" variant="outline" onClick={() => { setBig(null); setVersus({ top: shown.id, n: 0 }); }}><Layers />Compare with {count(pile(shown).length, "other")}</Button>}{moment(shown) && <Button size="xs" variant="outline" onClick={() => { const f = moment(shown); setBig(null); f?.(); }}><Images />Whole moment</Button>}</div></div>} />}
      {versus && pair && <Compare top={pair} all={pile(pair)} n={versus.n} go={(n) => setVersus({ top: pair.id, n })} close={() => setVersus(null)} change={p.change} busy={busy} swap={swap} pick={async (id, to_) => { await pick(id, to_); setVersus(null); }} />}
      {sheet && <Moment photos={p.photos.filter((x) => x.occasion === sheet)} close={() => setSheet(null)} open={(id) => { const l = p.photos.filter((x) => x.occasion === sheet); setSheet(null); look(l, id); }} />}
    </div>
  );
}
