"use client";
import { useState } from "react";
import { ArrowLeft, ArrowRight, Check, Loader2, Plus, Undo2 } from "lucide-react";
import { toast } from "sonner";
import useSWR from "swr";
import { SortBy } from "@/components/sort";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Chip, Intro, Loading, Nothing, Photo, Suggest } from "@/components/bits";
import { ScoreSlider } from "@/components/score-slider";
import { Update } from "@/components/update";
import { post, tell, useApi } from "@/lib/api";
import { count, model, num } from "@/lib/format";
import { useMe, useTrips, type Me } from "@/lib/site";
import type { Quality } from "@/lib/worth";
import { tagIcon } from "@/lib/tag-icons";
import { cn } from "@/lib/utils";

type Said = { kind?: string; score?: number; top?: boolean; keep?: string; focus?: string; light?: string };
type Shot = { id: string; frames: string[]; kind: string | null; guess: Said; said: Said; technical: number | null; print: boolean; top?: string };
type Set_ = { id: string; at: string; towns: string[]; owner: string; change: boolean; tags: { list: string; key: string; by: string[]; on: boolean }[]; closed: string[]; asked: number; typed: boolean; seen: [string, string][]; photos: Shot[] };
type Tags = { sets: Set_[]; found: number; skip: number; page: number; unsure: number; all: number; change: boolean };
const KEEP: Record<string, string> = { best: "one of the best", album: "album", keep: "just keep", out: "left out" };
const LOOKS: Record<string, Record<string, string>> = { focus: { sharp: "sharp", soft: "maybe soft", missed: "out of focus", wanted: "blur suits it" }, light: { good: "good light", dark: "dark", bright: "very bright", mood: "moody light" } };

/** One choice on a line from little to much. The models' choice stands below, also when a person says otherwise. */
function Level({ f, options, name, value, set, models }: { f: string; options: string[]; name: (k: string) => string; value?: string; set?: (k: string) => void; models: string[] }) {
  const at = options.indexOf(value ?? "");
  return (
    <div className="grid max-w-md gap-2 pt-1"><Slider aria-label="How much does it matter?" min={0} max={options.length - 1} step={1} disabled={!set} value={[Math.max(0, at)]} onValueChange={([n]) => set?.(options[n])} className={cn(at < 0 && "opacity-50")} />
      <div className="flex justify-between gap-2">{options.map((k) => { const I = tagIcon(f, k); return <button key={k} type="button" disabled={!set} aria-pressed={k === value} onClick={() => set?.(k)} className={cn("inline-flex items-center gap-1.5 rounded-md px-1 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50", k === value ? "font-medium text-foreground" : "text-muted-foreground")}><I className={cn("size-4", k === value && "text-primary")} />{name(k)}</button>; })}</div>
      <p className="text-xs text-muted-foreground">{at < 0 ? "Nobody has said yet. " : ""}{models.length ? `The models: ${models.join(", ")}` : ""}</p></div>
  );
}

const slug = (t: string) => [...t.trim().toLowerCase()].map((c) => (/[\p{L}\p{N}]/u.test(c) ? c : "_")).join("").replace(/^_+|_+$/g, "");

/** More tags for one row: those of the list, and new ones of one's own, which the models get as possible answers from then on. */
function More({ f, me, label, all, name, pick }: { f: string; me: Me; label: string; all: string[]; name: (k: string) => string; pick: (k: string) => void }) {
  const [open, setOpen] = useState(false), [find, setFind] = useState(""), [group, setGroup] = useState("home"), [busy, setBusy] = useState(false), { mutate } = useMe();
  const word = find.trim().toLowerCase(), hits = all.filter((k) => !word || name(k).toLowerCase().includes(word)), id = slug(find), known = hits.some((k) => name(k).toLowerCase() === word), done = (k: string) => { pick(k); setFind(""); setOpen(false); };
  const add = async () => {
    const g = f === "activity" ? group : `@${f}`, own = me.profile.own; setBusy(true);
    const m = await tell<Me>("profile", { ...me.profile, own: { ...own, [g]: { name: f === "activity" ? me.activities[g].name : null, activities: { ...own[g]?.activities, [id]: find.trim() } } } }); setBusy(false);
    if (m) { await mutate(m, false); toast.success(`“${find.trim()}” is a tag of yours now.`); done(f === "activity" ? `${g}/${id}` : id); }
  };
  return (
    <Popover open={open} onOpenChange={setOpen}><PopoverTrigger asChild><Button size="sm" variant="outline" className="rounded-full border-dashed" aria-label={`Add to ${label}`}><Plus />Add</Button></PopoverTrigger>
      <PopoverContent className="grid w-96 max-w-[90vw] gap-3"><Input autoFocus value={find} onChange={(e) => setFind(e.target.value)} maxLength={60} placeholder="Search, or type something new" aria-label={`Search ${label}`} />
        <div className="flex max-h-56 flex-wrap gap-1.5 overflow-y-auto">{hits.slice(0, 60).map((k) => { const I = tagIcon(f, k); return <Chip key={k} on={false} onClick={() => done(k)}><I className="size-3.5 text-muted-foreground" />{name(k)}</Chip>; })}</div>
        {id && !known && <div className="flex flex-wrap items-center gap-2 border-t pt-3 text-sm">{f === "activity" && <Select value={group} onValueChange={setGroup}><SelectTrigger aria-label="Group" size="sm"><SelectValue /></SelectTrigger><SelectContent>{Object.entries(me.activities).filter(([g]) => g !== "other").map(([g, v]) => <SelectItem key={g} value={g}>{v.name}</SelectItem>)}</SelectContent></Select>}<Button size="sm" disabled={busy} onClick={add}>{busy ? <Loader2 className="animate-spin" /> : <Plus />}Add “{find.trim()}” as my own</Button></div>}</PopoverContent></Popover>
  );
}

function Labels({ s, me, edited }: { s: Set_; me: Me; edited: () => Promise<unknown> }) {
  const lists = ["activity", ...Object.keys(me.facets)], first = Object.fromEntries(lists.map((f) => [f, s.tags.filter((t) => t.list === f && t.on).map((t) => t.key)]));
  const [on, setOn] = useState<Record<string, string[]>>(first), [find, setFind] = useState(""), [busy, setBusy] = useState(false);
  const name = (f: string, k: string) => { if (f === "activity") { const [g, a] = k.split("/"); return (me.activities[g]?.activities[a] ?? (a ?? g).replaceAll("_", " ")).split(":")[0]; } return (me.facets[f]?.options[k] ?? k.replaceAll("_", " ")).split(" | ")[0]; };
  const by = (f: string, k: string) => s.tags.find((t) => t.list === f && t.key === k)?.by ?? [], one = (f: string) => me.facets[f]?.max === 1;
  const flip = (f: string, k: string) => setOn((o) => ({ ...o, [f]: o[f].includes(k) ? o[f].filter((x) => x !== k) : one(f) ? [k] : [...o[f], k] }));
  const key = (x: Record<string, string[]>) => JSON.stringify(lists.map((f) => [...x[f]].sort())), same = key(on) === key(first), word = find.trim().toLowerCase();
  const every = [...Object.entries(me.activities).flatMap(([g, v]) => Object.keys(v.activities).map((a) => ["activity", `${g}/${a}`])), ...Object.entries(me.facets).flatMap(([f, v]) => Object.keys(v.options).map((k) => [f, k]))];
  const hits = word.length < 2 ? [] : every.filter(([f, k]) => !on[f].includes(k) && !s.closed.includes(`${f}:${k}`) && name(f, k).toLowerCase().includes(word)).slice(0, 12);
  const send = async (labels: object | null) => { setBusy(true); if (await tell("tag", { set: s.id, labels })) await edited(); setBusy(false); };
  return (
    <div className="grid gap-3">
      {lists.map((f) => { const keys = [...new Set([...s.tags.filter((t) => t.list === f).map((t) => t.key), ...on[f]])]; return (keys.length > 0 || s.change) && <div key={f} className="grid gap-1.5 sm:grid-cols-[8rem_1fr]"><span className="pt-1 text-sm text-muted-foreground">{f === "activity" ? "Activity" : me.facets[f].name}</span>
        {one(f) ? <Level f={f} options={Object.keys(me.facets[f].options)} name={(k) => name(f, k)} value={on[f][0]} set={s.change ? (k) => setOn((o) => ({ ...o, [f]: [k] })) : undefined} models={s.asked > 0 ? s.tags.filter((t) => t.list === f && t.by.length).map((t) => `${name(f, t.key)} (${t.by.length} of ${s.asked})`) : []} />
          : <div className="flex flex-wrap items-start gap-1.5">{keys.map((k) => { const n = by(f, k).length, I = tagIcon(f, k); return <Chip key={k} on={on[f].includes(k)} disabled={!s.change} title={n ? `Seen by ${by(f, k).map(model).join(", ")}` : "Added by you"} onClick={() => flip(f, k)}><I className="size-3.5 text-muted-foreground" />{name(f, k)}{s.asked > 1 && n > 0 && <span className="text-xs text-muted-foreground">{n}/{s.asked}</span>}</Chip>; })}
            {s.change && <More f={f} me={me} label={f === "activity" ? "Activity" : me.facets[f].name} all={every.filter(([l, k]) => l === f && !keys.includes(k) && !s.closed.includes(`${f}:${k}`)).map(([, k]) => k)} name={(k) => name(f, k)} pick={(k) => setOn((o) => ({ ...o, [f]: [...new Set([...o[f], k])] }))} />}</div>}</div>; })}
      {!s.tags.length && <p className="text-sm text-muted-foreground">{s.typed && !s.asked ? "Somebody said there is nothing to tag here, so no model will be asked. “Back to the models” takes that back." : `No model has looked at this one.${s.change ? " You can add tags yourself." : ""}`}</p>}
      {s.change && <div className="flex flex-wrap items-center gap-2"><Input value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find in all lists" aria-label="Find a tag in all lists" className="w-44" />{hits.map(([f, k]) => <Suggest key={f + k} onClick={() => { flip(f, k); setFind(""); }}>{name(f, k)}</Suggest>)}{word.length > 1 && !hits.length && <span className="text-sm text-muted-foreground">Nothing by that name. The + in a row adds a tag of your own.</span>}
        {(!same || (!s.typed && s.asked > 0)) && <Button size="sm" disabled={busy} onClick={() => send(on)}>{busy ? <Loader2 className="animate-spin" /> : <Check />}{same ? "These are right" : "Save tags"}</Button>}{s.typed && <><Badge variant="secondary"><Check />Checked by a person</Badge><Button size="sm" variant="ghost" disabled={busy} onClick={() => send(null)}><Undo2 />Back to the models</Button></>}</div>}
      {s.seen.length > 0 && <Collapsible><CollapsibleTrigger className="rounded text-sm text-muted-foreground underline-offset-4 outline-none hover:underline focus-visible:ring-3 focus-visible:ring-ring/50">What each model saw</CollapsibleTrigger><CollapsibleContent className="mt-2 grid gap-1.5 text-sm">{s.seen.map(([who, text]) => <p key={who}><b className="font-medium">{model(who)}:</b> {text}</p>)}</CollapsibleContent></Collapsible>}
    </div>
  );
}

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
        <Label htmlFor="unsure" className="font-normal"><Switch id="unsure" checked={unsure} onCheckedChange={(v) => { setUnsure(v); setSkip(0); }} />Only where the models disagree</Label><SortBy value={order} all={{ time: "In order of time", new: "Latest first", moment: "Big moments first" }} set={(k) => { setOrder(k); setSkip(0); }} /></div>
      {error ? <Nothing>{error.message}</Nothing> : !T ? <Loading tall /> : <>
        <p className="text-sm text-muted-foreground">{count(T.found, "occasion")}{T.sets.length > 0 && `, ${T.skip + 1} to ${T.skip + T.sets.length} shown`}. The models disagree on {num(T.unsure)} of {num(T.all)}. “2/3” means two of three models saw it.{T.change ? " Click a photo to correct it." : " Only those who share a library with its owner can change these."}</p>
        {T.sets.map((s) => <Card key={s.id}><CardHeader><CardTitle>{[s.at, s.towns[0], me.names[s.owner]].filter(Boolean).join(" · ")}</CardTitle></CardHeader><CardContent className="grid gap-5"><Labels key={`${s.typed} ${s.tags.length} ${s.tags.filter((t) => t.on).length}`} s={s} me={me} edited={edited} />
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">{s.photos.map((f) => { const x = { ...f.guess, ...f.said }, dim = ["soft", "missed"].includes(x.focus ?? "") || f.said.keep === "out"; return <li key={f.id}><button type="button" disabled={!s.change} onClick={() => setOpen([s.id, f.id])} className="grid w-full gap-1 rounded-lg text-left outline-none focus-visible:ring-3 focus-visible:ring-ring"><Photo src={`/api/tag/${f.id}.jpg`} alt="" className={cn("block aspect-square w-full rounded-lg object-cover", dim && "opacity-60")} /><span className="text-xs text-muted-foreground">{about(f, q)}{Object.keys(f.said).length > 0 && <Check className="ml-1 inline size-3 text-primary" aria-label="You said something" />}</span></button></li>; })}</ul></CardContent></Card>)}
        <div className="flex gap-2"><Button variant="outline" disabled={!T.skip} onClick={() => go(Math.max(0, T.skip - T.page))}><ArrowLeft />Back</Button><Button variant="outline" disabled={T.skip + T.page >= T.found} onClick={() => go(T.skip + T.page)}>Next<ArrowRight /></Button></div></>}
      {shot && T && <Edit f={shot} q={q} close={() => setOpen(null)} put={(f) => { setEdits(edits + 1); void mutate({ ...T, sets: T.sets.map((s) => (s.id === open[0] ? { ...s, photos: s.photos.map((x) => (x.id === f.id ? f : x)) } : s)) }, false); }} />}
    </div>
  );
}
