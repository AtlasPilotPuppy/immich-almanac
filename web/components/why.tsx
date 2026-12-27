"use client";
import { useEffect, useState } from "react";
import useSWR from "swr";
import { BookImage, CalendarDays, Camera, Check, ChevronLeft, ChevronRight, CircleDashed, EyeOff, Loader2, Mountain, PartyPopper, Plus, Printer, Smile, Users, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Toggle } from "@/components/ui/toggle";
import { Loading, Photo } from "@/components/bits";
import { ScoreSlider } from "@/components/score-slider";
import { post } from "@/lib/api";
import { list } from "@/lib/format";
import { cn } from "@/lib/utils";

export type For = "print" | "album" | "more" | null;
export type Pic = { id: string; chosen: For; why: string[]; marks: string[]; value: number | null; kind?: string; quality?: number; feeling?: number; by?: "you" | "models" | "server"; weight?: number; occasion?: string; doing: string | null; near?: boolean };
type Detail = {
  kind: string | null; quality: number | null; feeling: number | null; by: Pic["by"] | null; craft: number | null; cm: [number, number] | null; value: number | null; weight: number | null; says: string | null; scores: Record<string, number>;
  models: { score?: number; feeling?: number }; expresses: string[]; points: [string, number][]; said: { score?: number; feeling?: number }; occasion: string | null;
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

/** What spoke for a photo, as small signs. */
export function Signs({ p }: { p: Pic }) {
  const by = p.by === "you" ? "by you" : p.by === "models" ? "by the models" : "a guess of this server";
  const signs = [
    p.quality !== undefined && { I: Camera, n: p.quality, of: 10, say: `Photo quality ${Math.round(p.quality)} of 10, ${by}`, dim: p.by === "server" },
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
export const Legend = () => <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">{([[Camera, "photo quality"], [Smile, "what it expresses"], [CalendarDays, "how much the day mattered"], [Users, "who is on it"], [PartyPopper, "celebration"], [Mountain, "what the trip was about"]] as const).map(([I, say]) => <span key={say} className="inline-flex items-center gap-1"><I aria-hidden className="size-3.5" />{say}</span>)}<span>The number on a photo is its album score, all of it together.</span></p>;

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

/** One photo in large, and everything its choice was made from. Arrow keys go on. */
export function Why({ trip, p, change, pick, judge, close, go }: { trip: string; p: Pic | undefined; change: boolean; pick: (id: string, to: For) => void; judge: (id: string, x: object) => Promise<unknown>; close: () => void; go: (by: number) => void }) {
  const { data: d, mutate, error } = useSWR<Detail, Error>(p && ["why", trip, p.id], () => post<Detail>("why", { trip, photo: p!.id }), { revalidateOnFocus: false });
  useEffect(() => {
    if (!p) return;
    const key = (e: KeyboardEvent) => { if ((e.target as HTMLElement).getAttribute("role") === "slider") return; if (e.key === "ArrowRight") go(1); else if (e.key === "ArrowLeft") go(-1); };
    addEventListener("keydown", key); return () => removeEventListener("keydown", key);
  }, [p, go]);
  if (!p) return null;
  return (
    <Dialog open onOpenChange={(o) => !o && close()}><DialogContent className="max-h-[96vh] w-[96vw] max-w-[96vw] gap-4 overflow-y-auto p-3 sm:max-w-6xl md:grid-cols-[minmax(0,1fr)_22rem]">
      <DialogTitle className="sr-only">Photo of this trip</DialogTitle><DialogDescription className="sr-only">The photo in large, and why it was chosen or not</DialogDescription>
      <div className="relative grid place-items-center"><Photo eager src={`/api/quality/${p.id}.jpg`} alt="Photo of this trip" className="max-h-[88vh] w-auto max-w-full rounded-lg object-contain" />
        <Button variant="secondary" size="icon" aria-label="Back" className="absolute top-1/2 left-2 -translate-y-1/2 opacity-80" onClick={() => go(-1)}><ChevronLeft /></Button><Button variant="secondary" size="icon" aria-label="Next" className="absolute top-1/2 right-2 -translate-y-1/2 opacity-80" onClick={() => go(1)}><ChevronRight /></Button></div>
      <div className="grid content-start gap-5 pt-8 pr-2 text-sm md:pt-6">
        <div className="grid gap-2"><p className="font-medium">{p.why[0] ?? "Nothing stands out"}</p>{change && <Choice p={p} pick={pick} />}</div>
        {error ? <p className="text-warn">{error.message}</p> : !d ? <Loading /> : <>
          <Judge key={p.id} d={d} change={change} save={async (x) => { await judge(p.id, x); await mutate(); }} />
          <div className="grid gap-1.5"><div className="flex items-baseline justify-between"><b className="font-medium">Album score</b><span className="tabular-nums"><b className="text-lg font-semibold">{d.value ?? "–"}</b> of 10</span></div>
            <p className="text-xs text-muted-foreground">The photo quality{d.by === "server" ? ", so far only guessed by this server," : ""} and what speaks for it:</p>
            {d.points.length ? <ul className="grid gap-1">{d.points.map(([say, n]) => <li key={say} className="flex justify-between gap-3 text-muted-foreground"><span>{say}</span><span aria-label={`${n} of 2`} className="tracking-widest text-foreground">{"●".repeat(n)}</span></li>)}</ul> : <p className="text-muted-foreground">Nothing beyond the quality.</p>}</div>
          {(d.weight ?? 0) > 0 && <div className="grid gap-1"><div className="flex items-baseline justify-between"><b className="font-medium">The occasion</b><Gauge I={CalendarDays} n={d.weight!} of={3} steps={3} text={how(d.weight!)} say={`Matters ${d.weight!.toFixed(1)} of 3`} /></div>{d.occasion && <p className="leading-relaxed text-muted-foreground">{d.occasion}</p>}</div>}
          {(d.says || Object.keys(d.scores).length > 0) && <div className="grid gap-2"><b className="font-medium">What the models said</b>{d.says && <p className="leading-relaxed text-muted-foreground">{d.says}</p>}{d.expresses.length > 0 && <p className="text-muted-foreground">Expresses: {list(d.expresses).toLowerCase()}.</p>}
            <ul className="grid grid-cols-2 gap-x-4 gap-y-1.5">{Object.entries(d.scores).map(([k, n]) => <li key={k} className="grid gap-0.5 text-xs"><span className="flex justify-between text-muted-foreground"><span>{NAMES[k] ?? k}</span><span className="tabular-nums">{n}</span></span><span className="h-1 overflow-hidden rounded-full bg-muted"><span className="block h-full rounded-full bg-primary" style={{ width: `${n * 10}%` }} /></span></li>)}</ul></div>}
          {d.cm && d.cm[0] > 0 && <p className="text-xs text-muted-foreground">Sharp enough on paper up to {d.cm[0]} × {d.cm[1]} cm.</p>}</>}
      </div></DialogContent></Dialog>
  );
}
