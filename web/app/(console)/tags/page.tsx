"use client";
import { useState } from "react";
import { ArrowLeft, ArrowRight, Check, Undo2 } from "lucide-react";
import useSWR from "swr";
import { SortBy } from "@/components/sort";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Chip, Intro, Loading, Nothing, Photo } from "@/components/bits";
import { ScoreSlider } from "@/components/score-slider";
import { Labels, LOOKS, type Said, type Shot, type Tags } from "@/components/labels";
import { Update } from "@/components/update";
import { post, tell, useApi } from "@/lib/api";
import { count, num } from "@/lib/format";
import { useMe, useTrips } from "@/lib/site";
import type { Quality } from "@/lib/worth";
import { cn } from "@/lib/utils";

const KEEP: Record<string, string> = { best: "one of the best", album: "album", keep: "just keep", out: "left out" };

const about = (f: Shot, q: Quality) => { const x = { ...f.guess, ...f.said }, k = f.said.kind ?? f.kind; return [k && q.kinds[k]?.name, x.focus && LOOKS.focus[x.focus], x.light && LOOKS.light[x.light], f.said.score !== undefined ? `${f.said.score} of 10` : f.technical !== null ? `craft ${f.technical.toFixed(1)}` : "", f.frames.length > 1 && `${f.frames.length} frames`, f.print && "old print", x.keep && KEEP[x.keep]].filter(Boolean).join(", "); };

function Edit({ f, q, close, put }: { f: Shot; q: Quality; close: () => void; put: (f: Shot) => void }) {
  const said = f.said, now = { ...f.guess, ...said }, top = f.top ?? f.frames[0];
  const send = async (next: Said) => { if (await tell("mark", { photo: f.id, said: Object.keys(next).length ? next : null })) put({ ...f, said: next }); };
  const set = (k: keyof Said, v: unknown, keep = false) => { const next = { ...said, [k]: v } as Said; if (!keep && said[k] === v) delete next[k]; void send(next); };
  return (
    <Dialog open onOpenChange={(o) => !o && close()}><DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-3xl"><DialogHeader><DialogTitle>This photo</DialogTitle><DialogDescription>Your word stands above what the server thinks. It is saved at once.</DialogDescription></DialogHeader>
      <a href={`/api/quality/${f.id}.jpg`} target="_blank" rel="noreferrer" title="Open large"><Photo eager src={`/api/quality/${f.id}.jpg`} alt="The photo" className="max-h-[44vh] w-full rounded-lg bg-neutral-950 object-contain" /></a>
      <div className="grid gap-4">
        <div className="grid gap-1.5"><Label>Your score</Label><ScoreSlider size="lg" label="Your score" value={said.score} text={q.scale[said.score ?? 5]} onChange={(n) => set("score", n, true)} /></div>
        {Object.entries(q.questions).map(([k, v]) => <div key={k} className="grid gap-1.5"><Label>{v.ask}</Label><ToggleGroup type="single" variant="outline" value={(now[k as keyof Said] as string) ?? ""} onValueChange={(x) => set(k as keyof Said, x || said[k as keyof Said])} className="flex-wrap" aria-label={v.ask}>{Object.entries(v.options).map(([o, x]) => <ToggleGroupItem key={o} value={o}>{x}</ToggleGroupItem>)}</ToggleGroup></div>)}
        <div className="grid gap-1.5"><Label>Kind of photo</Label><div className="flex flex-wrap gap-1.5">{Object.entries(q.kinds).map(([k, v]) => <Chip key={k} on={(said.kind ?? f.kind) === k} onClick={() => set("kind", k)}>{v.name}</Chip>)}</div></div>
        {f.frames.length > 1 && <div className="grid gap-1.5"><Label>The same picture, taken {f.frames.length} times</Label><p className="text-xs text-muted-foreground">Albums use the marked one.</p><div className="grid grid-cols-3 gap-2 sm:grid-cols-5">{f.frames.map((a, i) => <button key={a} type="button" aria-pressed={top === a} aria-label={`Use frame ${i + 1}`} onClick={async () => { if (await tell("mark", { photo: a, said: { top: true } })) put({ ...f, top: a }); }} className={cn("overflow-hidden rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring", top === a && "ring-3 ring-primary")}><Photo src={`/api/tag/${a}.jpg`} alt="" className="block aspect-square w-full object-cover" /></button>)}</div></div>}
        {Object.keys(said).length > 0 && <Button variant="outline" className="justify-self-start" onClick={() => send({})}><Undo2 />Clear what I said</Button>}
      </div></DialogContent></Dialog>
  );
}

export default function Page() {
  const { data: me } = useMe(), { data: all } = useTrips(), { data: q } = useApi<Quality>("quality"), [chosen, setChosen] = useState<string | null>(null), [skip, setSkip] = useState(0), [unsure, setUnsure] = useState(false), [order, setOrder] = useState("time"), [edits, setEdits] = useState(0), [open, setOpen] = useState<[string, string] | null>(null);
  const trips = all?.filter((t) => t.status !== "refused") ?? [], trip = trips.find((t) => t.id === chosen) ?? (trips.length ? trips.reduce((a, b) => (b.looked_at > a.looked_at ? b : a)) : null);
  const { data: T, mutate, error } = useSWR<Tags, Error>(trip && ["tags", trip.id, skip, unsure, order], () => post<Tags>("tags", { trip: trip!.id, skip, unsure, order }), { revalidateOnFocus: false, keepPreviousData: false });
  if (!me || !all || !q) return <Loading tall />;
  if (!trip) return <Nothing>There are no trips yet.</Nothing>;
  const edited = () => { setEdits((n) => n + 1); return mutate(); }, go = (n: number) => { setSkip(n); scrollTo(0, 0); }, shot = open && T?.sets.find((s) => s.id === open[0])?.photos.find((f) => f.id === open[1]);
  return (
    <div className="grid gap-4 md:gap-6">
      <Intro>What the models saw on each occasion, and what this server thinks of each photo. Correct whatever is wrong: your word always wins. All of it stays on this server, and nothing here costs money.</Intro>
      <Update due={edits > 0} say="Your corrections are saved. An update uses them for album photos and trip titles. It is free. Captions follow when they are written again." />
      <div className="flex flex-wrap items-center gap-4"><Select value={trip.id} onValueChange={(v) => { setChosen(v); setSkip(0); }}><SelectTrigger aria-label="Trip" className="w-full sm:w-md"><SelectValue /></SelectTrigger><SelectContent>{trips.map((t) => <SelectItem key={t.id} value={t.id}>{trips.some((x) => x.id === t.parent) && "– "}{t.title}{t.looked_at > 0 && ` (${t.looked_at})`}</SelectItem>)}</SelectContent></Select>
        <Label htmlFor="unsure" className="font-normal"><Switch id="unsure" checked={unsure} onCheckedChange={(v) => { setUnsure(v); setSkip(0); }} />Only where the models disagree</Label><SortBy value={order} all={{ time: ["Date", "Oldest first", "Newest first"], moment: ["Moment", "Big ones first", "Small ones first"] }} set={(k) => { setOrder(k); setSkip(0); }} /></div>
      {error ? <Nothing>{error.message}</Nothing> : !T ? <Loading tall /> : <>
        <p className="text-sm text-muted-foreground">{count(T.found, "occasion")}{T.sets.length > 0 && `, ${T.skip + 1} to ${T.skip + T.sets.length} shown`}. The models disagree on {num(T.unsure)} of {num(T.all)}. “2/3” means two of three models saw it.{T.change ? " Click a photo to correct it." : " Only those who share a library with its owner can change these."}</p>
        {T.sets.map((s) => <Card key={s.id}><CardHeader><CardTitle>{[s.at, s.towns[0], me.names[s.owner]].filter(Boolean).join(" · ")}</CardTitle></CardHeader><CardContent className="grid gap-5"><Labels key={`${s.typed} ${s.tags.length} ${s.tags.filter((t) => t.on).length}`} s={s} me={me} edited={edited} />
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">{s.photos.map((f) => { const x = { ...f.guess, ...f.said }, dim = ["soft", "missed"].includes(x.focus ?? "") || f.said.keep === "out"; return <li key={f.id}><button type="button" disabled={!s.change} onClick={() => setOpen([s.id, f.id])} className="grid w-full gap-1 rounded-lg text-left outline-none focus-visible:ring-3 focus-visible:ring-ring"><Photo src={`/api/tag/${f.id}.jpg`} alt="" className={cn("block aspect-square w-full rounded-lg object-cover", dim && "opacity-60")} /><span className="text-xs text-muted-foreground">{about(f, q)}{Object.keys(f.said).length > 0 && <Check className="ml-1 inline size-3 text-primary" aria-label="You said something" />}</span></button></li>; })}</ul></CardContent></Card>)}
        <div className="flex gap-2"><Button variant="outline" disabled={!T.skip} onClick={() => go(Math.max(0, T.skip - T.page))}><ArrowLeft />Back</Button><Button variant="outline" disabled={T.skip + T.page >= T.found} onClick={() => go(T.skip + T.page)}>Next<ArrowRight /></Button></div></>}
      {shot && T && <Edit f={shot} q={q} close={() => setOpen(null)} put={(f) => { setEdits(edits + 1); void mutate({ ...T, sets: T.sets.map((s) => (s.id === open[0] ? { ...s, photos: s.photos.map((x) => (x.id === f.id ? f : x)) } : s)) }, false); }} />}
    </div>
  );
}
