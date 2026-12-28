"use client";
import { useState } from "react";
import useSWR from "swr";
import { BookImage, CalendarDays, Camera, Check, CircleDashed, EyeOff, Loader2, Mountain, PartyPopper, Pencil, Plus, Printer, Smile, Undo2, Users, X, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Toggle } from "@/components/ui/toggle";
import { Chip, Loading, Suggest } from "@/components/bits";
import { Labels, type Tags } from "@/components/labels";
import { boxes, OnPhoto, useOnPhoto } from "@/components/on-photo";
import { ScoreSlider } from "@/components/score-slider";
import { Viewer } from "@/components/viewer";
import { post, useApi } from "@/lib/api";
import { count, list } from "@/lib/format";
import { useMe } from "@/lib/site";
import { tagIcon } from "@/lib/tag-icons";
import type { Kinds } from "@/lib/worth";
import { cn } from "@/lib/utils";

export type For = "print" | "album" | "more" | null;
export type Pic = { id: string; chosen: For; why: string[]; marks: string[]; value: number | null; kind?: string; quality?: number; feeling?: number; by?: "you" | "models" | "like" | "server"; lost?: { why: "better" | "line" | "paper" | "you" | "again" | "guest"; to: string | null }; guest?: { name: string; waits: boolean; good: boolean }; frames?: string[]; weight?: number; occasion?: string; doing: string | null; near?: boolean };
type Detail = {
  kind: string | null; quality: number | null; feeling: number | null; by: Pic["by"] | null; craft: number | null; cm: [number, number] | null; value: number | null; weight: number | null; says: string | null; scores: Record<string, number>;
  models: { score?: number; feeling?: number }; expresses: string[]; felt: number; reasons: { key: string; says: string; points: number; on: boolean; you: boolean }[]; weighed: boolean; said: { score?: number; feeling?: number }; occasion: string | null;
};
const PEOPLE = ["group", "family", "friends", "together"], FEASTS = ["celebration", "birthday", "day"], BIG = 1.3;
export const big = (p: Pic) => (p.weight ?? 0) >= BIG;

/** Bars that grow, like the signal on a phone: how much of something, at one glance. */
export function Bars({ n, of, steps = 5, className }: { n: number; of: number; steps?: number; className?: string }) {
  const full = n > 0 ? Math.max(1, Math.round((n / of) * steps)) : 0, w = steps * 3 - 1;
  return <svg aria-hidden width={w} height="12" viewBox={`0 0 ${w} 12`} className={cn("shrink-0", className)}>{Array.from({ length: steps }, (_, i) => { const h = 4 + (8 * i) / (steps - 1); return <rect key={i} x={i * 3} y={12 - h} width="2" height={h} rx="0.75" className={i < full ? "fill-current" : "fill-muted-foreground/25"} />; })}</svg>;
}

/** An icon, how much of it, and what it means on hover. */
export const Gauge = ({ I, n, of, steps, text, say, dim }: { I: LucideIcon; n: number; of: number; steps?: number; text?: string; say: string; dim?: boolean }) => <span title={say} className={cn("inline-flex items-center gap-1 text-xs text-foreground tabular-nums", dim && "opacity-60")}><I aria-hidden className="size-3.5 shrink-0 text-muted-foreground" /><Bars n={n} of={of} steps={steps} />{text}<span className="sr-only">{say}</span></span>;

const HOW = ["", "an ordinary day", "a good day", "one of the days that mattered"], how = (w: number) => HOW[Math.max(1, Math.min(3, Math.round(w)))];

/** No model and no person looked at this very photo: its numbers are a guess, or taken from one that looks the same. */
export const guessed = (p: Pic) => p.by === "server" || p.by === "like";
export const Score = ({ p }: { p: Pic }) => (p.value === null ? null : <span title={guessed(p) ? `Album score, of 10. Not scored itself: ${p.by === "like" ? "taken from a photo that looks the same" : "a guess of this server"}` : "Album score, of 10"} className={cn("absolute right-2 bottom-2 rounded-md bg-background/90 px-1.5 py-0.5 text-xs font-semibold tabular-nums shadow-sm", guessed(p) && "font-normal text-muted-foreground")}>{guessed(p) && "~"}{p.value}</span>);

/** What spoke for a photo, as small signs. */
export function Signs({ p }: { p: Pic }) {
  const by = p.by === "you" ? "by you" : p.by === "models" ? "by the models" : p.by === "like" ? "taken from a photo that looks the same" : "a guess of this server";
  const signs = [
    p.quality !== undefined && { I: Camera, n: p.quality, of: 10, say: `Photo quality ${Math.round(p.quality)} of 10, ${by}`, dim: guessed(p) },
    p.feeling !== undefined && { I: Smile, n: p.feeling, of: 10, say: `What it expresses: ${p.feeling} of 10` },
    (p.weight ?? 0) > 0 && { I: CalendarDays, n: p.weight!, of: 3, steps: 3, say: `The occasion: ${how(p.weight!)}` },
    p.marks.some((m) => PEOPLE.includes(m)) && { I: Users, say: "The people on it" },
    p.marks.some((m) => FEASTS.includes(m)) && { I: PartyPopper, say: "A celebration or special day" },
    p.doing && { I: Mountain, say: `Shows what the trip was about: ${p.doing}` },
  ].filter((x) => !!x);
  return <span className="flex flex-wrap items-center gap-x-2 gap-y-1">{signs.map((x) => (x.n !== undefined ? <Gauge key={x.say} I={x.I} n={x.n} of={x.of} steps={x.steps} say={x.say} dim={x.dim} /> : <span key={x.say} title={x.say} className="inline-flex text-muted-foreground"><x.I aria-hidden className="size-3.5" /><span className="sr-only">{x.say}</span></span>))}</span>;
}

/** A whole trip or day in one line of signs. */
export function Glance({ photos }: { photos: Pic[] }) {
  const l = photos.filter((x) => x.chosen === "album" || x.chosen === "print"), mean = (v: (number | undefined)[]) => { const k = v.filter((x) => x !== undefined); return k.length ? k.reduce((a, x) => a + x, 0) / k.length : null; };
  if (!l.length) return null;
  const q = mean(l.map((x) => x.quality)), f = mean(l.map((x) => x.feeling)), w = Math.max(...l.map((x) => x.weight ?? 0)), n = (is: (x: Pic) => boolean) => l.filter(is).length, share = (k: number) => `${Math.round((100 * k) / l.length)}%`;
  const people = n((x) => x.marks.some((m) => PEOPLE.includes(m))), feast = n((x) => x.marks.some((m) => FEASTS.includes(m))), did = n((x) => !!x.doing), prints = n((x) => x.chosen === "print");
  const all = [w > 0 && { I: CalendarDays, n: w, of: 3, steps: 3, text: how(w), say: `The biggest occasion matters ${w.toFixed(1)} of 3` }, q !== null && { I: Camera, n: q, of: 10, text: q.toFixed(1), say: "Photo quality of the album on average, of 10" }, f !== null && { I: Smile, n: f, of: 10, text: f.toFixed(1), say: "What the album expresses on average, of 10" },
    people > 0 && { I: Users, n: people, of: l.length, text: share(people), say: `${people} of ${l.length} show the people` }, feast > 0 && { I: PartyPopper, n: feast, of: l.length, text: share(feast), say: `${feast} of ${l.length} show a celebration` }, did > 0 && { I: Mountain, n: did, of: l.length, text: share(did), say: `${did} of ${l.length} show what the trip was about` },
    prints > 0 && { I: Printer, n: prints, of: l.length, text: String(prints), say: `${prints} worth a print` }].filter((x) => !!x);
  return <div aria-label="The album at a glance" className="flex flex-wrap gap-x-5 gap-y-2 rounded-lg bg-muted/50 px-3 py-2">{all.map((x) => <Gauge key={x.say} {...x} />)}</div>;
}

/** What the small signs mean. */
export const Legend = () => <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">{([[Camera, "photo quality"], [Smile, "what it expresses"], [CalendarDays, "how much the day mattered"], [Users, "who is on it"], [PartyPopper, "celebration"], [Mountain, "what the trip was about"]] as const).map(([I, say]) => <span key={say} className="inline-flex items-center gap-1"><I aria-hidden className="size-3.5" />{say}</span>)}<span>The number on a photo is its album score, all of it together. With ~ it was not scored itself.</span></p>;

const NAMES: Record<string, string> = { sharpness: "Sharpness", exposure: "Exposure", light: "Light", colour: "Colour", composition: "Composition", subject: "Subject", background: "Background", moment: "Moment", story: "Story", originality: "Originality" };

function Judge({ d, save, change }: { d: Detail; save: (x: { score?: number; feeling?: number }) => Promise<unknown>; change: boolean }) {
  const [score, setScore] = useState(d.said.score), [feeling, setFeeling] = useState(d.said.feeling), [busy, setBusy] = useState(false), due = score !== d.said.score || feeling !== d.said.feeling;
  const guess = d.models.score === undefined && d.by === "server" && d.quality !== null ? Math.round(d.quality) : undefined;
  return (
    <div className="grid gap-3">
      {([["Photo quality", "How well it is taken", score, setScore, d.models.score, guess], ["What it expresses", "How much it will mean in ten years", feeling, setFeeling, d.models.feeling, undefined]] as const).map(([name, about, v, set, them, own]) => (
        <div key={name}><div className="flex items-baseline justify-between gap-3 text-sm"><span className="font-medium">{name}</span><span className="text-xs text-muted-foreground">{v !== undefined ? `You: ${v}` : them !== undefined ? `Models: ${them}` : own !== undefined ? `This server guesses ${own}` : "No score yet"}</span></div>
          {change ? <ScoreSlider label={`${name}: ${about}`} value={v} server={them ?? own} onChange={set} /> : null}</div>))}
      {due && <Button size="sm" className="justify-self-start" disabled={busy} onClick={async () => { setBusy(true); await save({ ...(score === undefined ? {} : { score }), ...(feeling === undefined ? {} : { feeling }) }); setBusy(false); }}>{busy && <Loader2 className="animate-spin" />}Save my scores</Button>}
    </div>
  );
}

/** Print and album are two things: a print is in the album too. */
/** On the picture itself: where it goes. */
export function State({ chosen }: { chosen: Pic["chosen"] }) {
  const [text, Icon, look] = chosen === "print" ? (["Print and album", Printer, "bg-primary text-primary-foreground"] as const) : chosen === "album" ? (["Album", BookImage, "bg-primary text-primary-foreground"] as const) : chosen === "more" ? (["Not in yet", CircleDashed, "bg-background/90"] as const) : (["Left out", EyeOff, "bg-background/90 text-warn"] as const);
  return <span className={`absolute top-2 left-2 inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium shadow-sm ${look}`}><Icon className="size-3.5" />{text}</span>;
}

export function Choice({ p, pick }: { p: Pic; pick: (id: string, to: For) => void }) {
  const inside = p.chosen === "album" || p.chosen === "print";
  // Chosen: filled, with a tick. Not chosen: an empty outline with a plus. Never told apart by colour alone.
  const look = "flex-1 text-muted-foreground data-[state=on]:border-primary data-[state=on]:bg-primary data-[state=on]:text-primary-foreground data-[state=on]:hover:bg-primary/85";
  return <div className="flex gap-1.5"><Toggle variant="outline" size="sm" className={look} pressed={p.chosen === "print"} title={p.chosen === "print" ? "A print. Click: only in the album" : "Click: a print too"} onPressedChange={(on) => pick(p.id, on ? "print" : "album")} aria-label="Print">{p.chosen === "print" ? <Check /> : <Plus />}Print</Toggle><Toggle variant="outline" size="sm" className={look} pressed={inside} title={inside ? "In the album. Click: leave it out" : "Left out. Click: into the album"} onPressedChange={(on) => pick(p.id, on ? "album" : null)} aria-label="In the album">{inside ? <Check /> : <Plus />}Album</Toggle></div>;
}

type Say = (x: object) => Promise<unknown>;

/** What speaks for a photo. Each reason can be taken away or added; a person's word stays, whatever is worked out later. */
function Reasons({ d, change, say }: { d: Detail; change: boolean; say: Say }) {
  const [more, setMore] = useState(false), [busy, setBusy] = useState<string | null>(null);
  const set = async (key: string, to: boolean | null) => { setBusy(key); await say({ reasons: { [key]: to } }); setBusy(null); };
  const here = d.reasons.filter((r) => r.on || r.you), rest = d.reasons.filter((r) => !r.on && !r.you), dots = (n: number) => <span aria-label={`${n} of 2`} className="tracking-widest text-foreground">{"●".repeat(n)}</span>;
  return (
    <div className="grid gap-2">
      {d.felt || here.length ? <ul className="grid gap-0.5">{d.felt > 0 && <li className="flex min-h-7 items-center justify-between gap-3 text-muted-foreground"><span>What it expresses</span>{dots(d.felt)}</li>}
        {here.map((r) => <li key={r.key} className="flex min-h-7 items-center gap-2 text-muted-foreground"><span className={cn("flex-1", !r.on && "line-through opacity-60")}>{r.says}{r.you && <span className="ml-1.5 inline-block rounded bg-primary/15 px-1 text-xs text-foreground no-underline">you</span>}</span>{r.on && dots(r.points)}
          {change && <button type="button" disabled={busy !== null} onClick={() => set(r.key, r.you ? null : false)} aria-label={r.you ? `${r.says}: take back what I said` : `${r.says}: does not hold`} title={r.you ? "Take back what I said" : "Does not hold"} className="grid size-7 shrink-0 place-items-center rounded-full outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50">{busy === r.key ? <Loader2 className="size-3.5 animate-spin" /> : r.you ? <Undo2 className="size-3.5" /> : <X className="size-3.5" />}</button>}</li>)}</ul> : <p className="text-muted-foreground">Nothing beyond the quality.</p>}
      {change && rest.length > 0 && (more ? <div className="flex flex-wrap gap-1.5" role="group" aria-label="Add a reason">{rest.map((r) => <Suggest key={r.key} onClick={() => void set(r.key, true)}>{r.says}</Suggest>)}</div> : <Button size="xs" variant="outline" className="justify-self-start" onClick={() => setMore(true)}><Plus />Add a reason</Button>)}
    </div>);
}

/** How much the day mattered, for all photos of the occasion. */
function Weight({ d, say }: { d: Detail; say: Say }) {
  const [busy, setBusy] = useState(false), at = Math.min(3, Math.max(1, Math.round(d.weight ?? 0))), set = async (weight: number | null) => { setBusy(true); await say({ weight }); setBusy(false); };
  return (
    <div className="grid gap-1"><div className="flex gap-1.5" role="group" aria-label="How much did it matter?">{["Ordinary", "Good", "Big day"].map((name, i) => <Toggle key={name} variant="outline" size="sm" disabled={busy} pressed={d.weighed && at === i + 1} title={HOW[i + 1]} onPressedChange={(on) => set(on ? i + 1 : null)} className="flex-1 text-muted-foreground data-[state=on]:border-primary data-[state=on]:bg-primary data-[state=on]:text-primary-foreground">{name}</Toggle>)}</div>
      <p className="text-xs text-muted-foreground">{d.weighed ? "Said by a person, for all photos of it. Click it again to take that back." : "Worked out from what was written about it. If that is wrong, set it here for all its photos."}</p></div>);
}

/** The tags of this photo and of its occasion, to correct right here. */
function TagsHere({ trip, photo, d, change, say, edited }: { trip: string; photo: string; d: Detail; change: boolean; say: Say; edited: () => Promise<unknown> }) {
  const { data: me } = useMe(), { data: q } = useApi<Kinds>("kinds"), { data: T, mutate, error } = useSWR<Tags, Error>(["tags-of", trip, photo], () => post<Tags>("tags", { trip, photo }), { revalidateOnFocus: false }), [open, setOpen] = useState(false);
  const s = T?.sets[0], shot = s?.photos.find((x) => x.frames.includes(photo));
  if (error || !me || !q || !T) return error ? null : <Loading />;
  const set = async (v: string) => { await say({ kind: shot?.said.kind === v ? null : v }); await mutate(); };
  const name = (f: string, k: string) => { if (f === "activity") { const [g, a] = k.split("/"); return (me.activities[g]?.activities[a] ?? (a ?? g).replaceAll("_", " ")).split(":")[0]; } return (me.facets[f]?.options[k] ?? k.replaceAll("_", " ")).split(" | ")[0]; };
  const tags = s?.tags.filter((t) => t.on) ?? [], looks = [d.kind && q.kinds[d.kind]?.name].filter((x): x is string => !!x), pill = "inline-flex min-h-7 items-center gap-1 rounded-full bg-muted px-2.5 text-xs";
  if (!change && !tags.length && !looks.length) return null;
  return (
    <div className="grid gap-2"><div className="flex items-center justify-between gap-2"><b className="font-medium">Tags</b>{change && <Button size="xs" variant="outline" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? <Check /> : <Pencil />}{open ? "Done" : "Change"}</Button>}</div>
      {!open ? <div className="flex flex-wrap gap-1.5">{looks.map((x) => <span key={x} className={pill}><Camera className="size-3 text-muted-foreground" />{x}</span>)}{tags.map((t) => { const I = tagIcon(t.list, t.key); return <span key={t.list + t.key} className={pill}><I className="size-3 text-muted-foreground" />{name(t.list, t.key)}</span>; })}{!looks.length && !tags.length && <span className="text-muted-foreground">None yet.</span>}</div>
        : <div className="grid gap-4 rounded-lg border p-3"><p className="text-xs font-medium text-muted-foreground">This photo, saved at once</p>
          <div className="grid gap-1.5"><span>Kind of photo</span><div className="flex flex-wrap gap-1.5">{Object.entries(q.kinds).map(([k, v]) => <Chip key={k} on={d.kind === k} onClick={() => void set(k)}>{v.name}</Chip>)}</div></div>
          {s && <><p className="border-t pt-3 text-xs font-medium text-muted-foreground">The whole occasion{s.photos.length > 1 && `, ${count(s.photos.length, "photo")}`}</p>{s.change ? <Labels key={`${s.typed} ${s.tags.length} ${tags.length}`} s={s} me={me} narrow edited={async () => { await mutate(); await edited(); }} /> : <p className="text-muted-foreground">Only those who share a library with its owner can change these.</p>}</>}</div>}
    </div>);
}

/** One photo in large, and everything its choice was made from. src: where it is, for a photo of the trip that is not to choose from. */
export function Why({ trip, id, src, p, change, pick, judge, edited, close, go, at, ahead, open, more }: { more?: React.ReactNode; trip: string; id: string; src: string; p: Pic | undefined; change: boolean; pick: (id: string, to: For) => void; judge: (id: string, x: object) => Promise<unknown>; edited: () => void; close: () => void; go: (by: number) => void; at?: string; ahead?: string[]; open?: (person: string) => void }) {
  const { data: d, mutate, error } = useSWR<Detail, Error>(p && ["why", trip, p.id], () => post<Detail>("why", { trip, photo: p!.id }), { revalidateOnFocus: false });
  const { data: on } = useOnPhoto(id), [ask, setAsk] = useState<[string, string] | null>(null), asked = ask?.[0] === id ? ask[1] : null, asks = (f: string | null) => setAsk(f === null ? null : [id, f]);
  const say = async (x: object) => { await judge(p!.id, x); await mutate(); };
  return (
    <Viewer src={src} alt="Photo of this trip" go={go} at={at} ahead={ahead} close={close} boxes={boxes(on, asks, open)} side={<>
        {p && <div className="grid gap-2"><p className="pr-8 font-medium">{p.chosen === null ? "Left out" : (p.why[0] ?? "Nothing stands out")}</p>{more}{change && <Choice p={p} pick={pick} />}</div>}
        <OnPhoto key={id} photo={id} trip={trip} asked={asked} ask={asks} open={open} />
        {p && (error ? <p className="text-warn">{error.message}</p> : !d ? <Loading /> : <>
          <Judge key={p.id} d={d} change={change} save={say} />
          <div className="grid gap-1.5"><div className="flex items-baseline justify-between"><b className="font-medium">Album score</b><span className="tabular-nums"><b className="text-lg font-semibold">{d.value ?? "–"}</b> of 10</span></div>
            <p className="text-xs text-muted-foreground">The photo quality{d.by === "server" ? ", so far only guessed by this server," : ""} and what speaks for it:</p>
            <Reasons key={p.id} d={d} change={change} say={say} /></div>
          {(change || (d.weight ?? 0) > 0) && <div className="grid gap-2"><div className="flex items-baseline justify-between gap-2"><b className="font-medium">The occasion</b>{(d.weight ?? 0) > 0 && <Gauge I={CalendarDays} n={d.weight!} of={3} steps={3} text={how(d.weight!)} say={`Matters ${d.weight!.toFixed(1)} of 3`} />}</div>{change && <Weight d={d} say={say} />}{d.occasion && <p className="leading-relaxed text-muted-foreground">{d.occasion}</p>}</div>}
          <TagsHere key={`tags ${p.id}`} trip={trip} photo={p.id} d={d} change={change} say={say} edited={async () => { edited(); await mutate(); }} />
          {(d.says || Object.keys(d.scores).length > 0) && <div className="grid gap-2"><b className="font-medium">What the models said</b>{d.says && <p className="leading-relaxed text-muted-foreground">{d.says}</p>}{d.expresses.length > 0 && <p className="text-muted-foreground">Expresses: {list(d.expresses).toLowerCase()}.</p>}
            <ul className="grid grid-cols-2 gap-x-4 gap-y-1.5">{Object.entries(d.scores).map(([k, n]) => <li key={k} className="grid gap-0.5 text-xs"><span className="flex justify-between text-muted-foreground"><span>{NAMES[k] ?? k}</span><span className="tabular-nums">{n}</span></span><span className="h-1 overflow-hidden rounded-full bg-muted"><span className="block h-full rounded-full bg-primary" style={{ width: `${n * 10}%` }} /></span></li>)}</ul></div>}
          {d.cm && d.cm[0] > 0 && <p className="text-xs text-muted-foreground">Sharp enough on paper up to {d.cm[0]} × {d.cm[1]} cm.</p>}</>)}</>} />
  );
}
