"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Check, ChevronDown, Minus, Plus, SkipForward, Sparkles, ZoomIn } from "lucide-react";
import { toast } from "sonner";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { ScoreSlider } from "@/components/score-slider";
import { tell, useApi } from "@/lib/api";
import { count, list, nice } from "@/lib/format";
import { cn } from "@/lib/utils";
import { album, begun, details, purpose, reasons, whole, type Quality, type Said, type Task } from "@/lib/worth";

const PARTS = { craft: "Craft", light: "Light", picture: "Composition", meaning: "Meaning" };
const src = (id: string) => `/api/quality/${id}.jpg`;

function Chip({ on, onClick, tone, children, disabled }: { on: boolean; onClick: () => void; tone?: "plus" | "minus"; children: React.ReactNode; disabled?: boolean }) {
  const Icon = tone === "plus" ? Plus : Minus;
  return <button type="button" aria-pressed={on} disabled={disabled} onClick={onClick} className={cn("inline-flex items-center gap-1 rounded-full border px-3 py-1 text-sm transition-colors outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50", on && "border-primary bg-primary/10 text-foreground hover:bg-primary/15")}>{tone && <Icon className={cn("size-3", on ? "" : "text-muted-foreground")} />}{children}</button>;
}

function Photo({ id }: { id: string }) {
  const [big, setBig] = useState(false), box = useRef<HTMLDivElement>(null), to = useRef([0.5, 0.5]);
  useEffect(() => { const b = box.current; if (big && b) { b.scrollLeft = to.current[0] * b.scrollWidth - b.clientWidth / 2; b.scrollTop = to.current[1] * b.scrollHeight - b.clientHeight / 2; } }, [big]);
  return (
    <div className="group relative overflow-hidden rounded-xl bg-neutral-950">
      <div ref={box} className={cn("grid", big ? "h-[min(70vh,46rem)] overflow-auto max-lg:h-[52vh]" : "place-items-center overflow-hidden")}>
        {/* eslint-disable-next-line @next/next/no-img-element -- comes from this person's own library, through the server */}
        <img src={src(id)} alt="The photo to judge" onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); to.current = [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height]; setBig(!big); }} className={big ? "max-w-none cursor-zoom-out" : "max-h-[min(74vh,50rem)] w-full cursor-zoom-in object-contain max-lg:max-h-[52vh]"} />
      </div>
      {!big && <span className="pointer-events-none absolute right-3 bottom-3 flex items-center gap-1 rounded-full bg-black/60 px-2.5 py-1 text-xs text-white opacity-0 transition-opacity group-hover:opacity-100"><ZoomIn className="size-3.5" />Click for full size</span>}
    </div>
  );
}

function Judge({ q, t, tell: save }: { q: Quality; t: Task; tell: (answer: Said, first: Said | null) => void }) {
  const [first] = useState<Said | null>(() => (t.draft && !t.answer ? begun(q, t) : null)), [s, setS] = useState<Said>(() => begun(q, t)), [wide, setWide] = useState<string[]>([]);
  // What it is good for follows the scores, unless a person chose it.
  const rate = useCallback((more: Partial<Said>) => setS((old) => { const next = { ...old, ...more }; return first && old.keep === purpose(q, old, t) ? { ...next, keep: purpose(q, next, t) } : next; }), [first, q, t]);
  const same = first !== null && JSON.stringify(s) === JSON.stringify(first), ready = whole(q, s), done = useCallback(() => { if (whole(q, s)) save(structuredClone(s), first); }, [q, s, first, save]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || (e.target as HTMLElement).closest("input,textarea,[role=dialog],[role=alertdialog]")) return;
      const k = e.key.toLowerCase();
      if (k === "n") done(); else if (/^[0-9]$/.test(k) || k === "t") rate({ score: k === "t" ? 10 : +k });
    };
    addEventListener("keydown", key); return () => removeEventListener("keydown", key);
  }, [done, rate]);
  const flip = (l: string[] | undefined, k: string) => (l?.includes(k) ? l.filter((x) => x !== k) : [...(l ?? []), k]);
  const mark = (d: string, m: string) => setS((o) => { const l = flip(o.marks?.[d], m), marks = { ...o.marks, [d]: l }; if (!l.length) delete marks[d]; return { ...o, marks }; });
  const express = (k: string) => { const l = k === "nothing" ? (s.expresses?.includes(k) ? [] : [k]) : flip(s.expresses?.filter((x) => x !== "nothing"), k), next: Said = { ...s, expresses: l }; if (!l.length) delete next.expresses; setS(next); };
  const both = album(q, s, t), why = [...reasons(q, s, t).map((k) => q.worth.reasons[k].says), ...((s.feeling ?? 0) >= q.worth.feeling.at(-1)![0] ? ["What it expresses"] : [])], mean = details(q, s);
  const moved = (now: number | undefined, was: number | undefined) => was !== undefined && now !== was && <Badge variant="outline" className="font-normal">You changed it from {was}</Badge>;
  const act = <Button size="lg" disabled={!ready} onClick={done}>{same ? "Agree, next" : "Save and next"}<Check /></Button>;
  return (
    <div className="grid items-start gap-4 md:gap-6 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
      <div className="grid gap-3 lg:sticky lg:top-20"><Photo id={t.photos[0]} />{t.file.length > 0 ? <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">{t.file.map((x) => <li key={x}>{x}</li>)}</ul> : <p className="text-xs text-muted-foreground">The file says nothing about camera or exposure.</p>}</div>
      <div className="grid gap-4">
        <Card><CardHeader><CardTitle>Quality</CardTitle><CardDescription>Compared with every photo you know: most good family photos are a 5 or 6.</CardDescription></CardHeader>
          <CardContent className="grid gap-4">
            <div className="flex items-end gap-3"><span className="text-5xl font-semibold tracking-tight">{s.score ?? "–"}</span><p className="pb-1 text-sm text-muted-foreground">{s.score === undefined ? "0 is junk, 5 a fine memory, 8 worth a large print, 10 prize level." : q.scale[s.score]}</p></div>
            <ScoreSlider size="lg" label="Quality" value={s.score} server={first?.score} text={q.scale[s.score ?? 5]} onChange={(score) => rate({ score })} />{moved(s.score, first?.score)}
            {t.draft?.why && <p className="flex gap-2 rounded-lg bg-muted p-3 text-sm"><Sparkles className="mt-0.5 size-4 shrink-0 text-muted-foreground" /><span>{t.draft.why}</span></p>}</CardContent></Card>
        {s.score !== undefined && <Card><CardHeader><CardTitle>{q.feeling.name}</CardTitle><CardDescription>{q.feeling.ask}</CardDescription></CardHeader>
          <CardContent className="grid gap-4"><ScoreSlider size="lg" label={q.feeling.name} value={s.feeling} server={first?.feeling} text={q.feeling.scale[s.feeling ?? 5]} onChange={(feeling) => rate({ feeling })} />
            <p className="text-sm text-muted-foreground">{s.feeling === undefined ? "0 says nothing, 5 is pleasant, 8 one shows to the others." : `${s.feeling}: ${q.feeling.scale[s.feeling]}`}</p>{moved(s.feeling, first?.feeling)}
            <div className="flex flex-wrap gap-1.5">{Object.entries(q.feeling.options).map(([k, x]) => <Chip key={k} on={!!s.expresses?.includes(k)} onClick={() => express(k)}>{x.name}</Chip>)}</div></CardContent></Card>}
        <Card><CardHeader><CardTitle>What is it good for?</CardTitle>{s.score !== undefined && <CardDescription>Album score {both} of 10: quality {s.score}{both > s.score ? `, and ${both - s.score} more for: ${why.join(", ").toLowerCase()}` : ""}.</CardDescription>}</CardHeader>
          <CardContent className="grid gap-4">{Object.entries(q.questions).map(([k, v]) => <ToggleGroup key={k} type="single" variant="outline" value={(s[k as keyof Said] as string) ?? ""} onValueChange={(x) => x && setS({ ...s, [k]: x })} aria-label={v.ask} className="flex-wrap">{Object.entries(v.options).map(([o, x]) => <ToggleGroupItem key={o} value={o}>{x}</ToggleGroupItem>)}</ToggleGroup>)}
            <div className="flex flex-wrap items-center gap-3"><span className="max-lg:hidden">{act}</span><span className="text-xs text-muted-foreground max-lg:hidden">{ready ? "Keys: 0 to 9, T for ten, N for next." : "Score it and say what it is good for."}</span></div></CardContent></Card>
        <Collapsible defaultOpen={!!t.draft}><Card><CardHeader><CollapsibleTrigger className="flex w-full items-center gap-2 text-left outline-none focus-visible:underline [&[data-state=open]>svg]:rotate-180"><CardTitle>Why?</CardTitle><span className="text-sm text-muted-foreground">Optional. It teaches the server.</span><ChevronDown className="ml-auto size-4 transition-transform" /></CollapsibleTrigger></CardHeader>
          <CollapsibleContent><CardContent className="grid gap-4">
            <div><p className="mb-2 text-sm font-medium">What kind of photo is it?</p><div className="flex flex-wrap gap-1.5">{Object.entries(q.kinds).map(([k, v]) => <Chip key={k} on={s.kind === k} onClick={() => setS({ ...s, kind: k })}>{v.name}</Chip>)}</div><p className="mt-2 text-xs text-muted-foreground">Good means here: {q.kinds[s.kind].good}</p></div>
            {mean !== null && s.score !== undefined && <p className={cn("text-sm text-muted-foreground", Math.abs(mean - s.score) >= 2 && "text-warn")}>The details come to {mean.toFixed(1)}, the score is {s.score}.{Math.abs(mean - s.score) >= 2 && " Is something missing below, or would you change the score?"}</p>}
            <Tabs defaultValue="craft"><TabsList className="w-full">{Object.entries(PARTS).map(([k, n]) => <TabsTrigger key={k} value={k}>{n}</TabsTrigger>)}</TabsList>
              {Object.keys(PARTS).map((part) => <TabsContent key={part} value={part} className="grid gap-6 pt-3">{Object.entries(q.dimensions).filter(([, d]) => d.part === part).map(([k, d]) => { const all = !t.draft || wide.includes(k), on = s.marks?.[k] ?? []; return (
                <div key={k}><div className="flex items-baseline justify-between gap-2"><b className="text-sm font-medium">{d.name}</b><span className="text-lg font-semibold tabular-nums">{s.scores?.[k] ?? "–"}</span></div>
                  <ScoreSlider label={d.name} value={s.scores?.[k]} server={first?.scores?.[k]} onChange={(n) => setS((o) => ({ ...o, scores: { ...o.scores, [k]: n } }))} />
                  <div className="mt-1 flex justify-between gap-6 text-xs text-muted-foreground"><span>{d.low}</span><span className="text-right">{d.high}</span></div>
                  {t.measured[k]?.length > 0 && <p className="mt-1 text-xs text-muted-foreground">Measured: {t.measured[k].join(". ")}.</p>}
                  <div className="mt-2 flex flex-wrap gap-1.5">{([["plus", d.strengths], ["minus", d.faults]] as const).flatMap(([tone, set]) => Object.entries(set).filter(([m]) => all || on.includes(m)).map(([m, x]) => <Chip key={m} tone={tone} on={on.includes(m)} onClick={() => mark(k, m)}>{x}</Chip>))}
                    {t.draft && <Button variant="ghost" size="sm" aria-expanded={all} aria-label={`Reasons for ${d.name}`} onClick={() => setWide(flip(wide, k))}>{all ? "Fewer" : "Reasons"}</Button>}</div></div>); })}</TabsContent>)}</Tabs></CardContent></CollapsibleContent></Card></Collapsible>
        <div className="sticky bottom-0 z-10 -mx-4 flex items-center gap-3 border-t bg-background/90 px-4 py-3 backdrop-blur lg:hidden"><b className="text-2xl font-semibold">{s.score ?? "–"}</b><span className="text-xs text-muted-foreground">{ready ? q.questions.keep?.options[s.keep ?? ""] : "Not whole yet"}</span><span className="ml-auto">{act}</span></div>
      </div>
    </div>
  );
}

function Best({ t, tell: save }: { t: Task; tell: (answer: Said, first: Said | null) => void }) {
  const [on, setOn] = useState<number[]>(() => (t.answer?.best ?? t.draft?.best ?? [])), say = (best: number[]) => save({ best: [...best].sort((a, b) => a - b) } as Said, null);
  return (
    <Card><CardHeader><CardTitle>Which of these would you keep?</CardTitle><CardDescription>{t.draft && "The server chose the sharpest one. "}Choose the best one, or more than one if they are equally good.</CardDescription></CardHeader>
      <CardContent className="grid gap-4"><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{t.photos.map((a, i) => <figure key={a} className="grid gap-1"><button type="button" aria-pressed={on.includes(i)} aria-label={`Frame ${i + 1}`} onClick={() => setOn(on.includes(i) ? on.filter((x) => x !== i) : [...on, i])} className={cn("relative overflow-hidden rounded-xl bg-neutral-950 ring-offset-2 ring-offset-card outline-none focus-visible:ring-3 focus-visible:ring-ring", on.includes(i) && "ring-3 ring-primary")}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={src(a)} alt="" className="h-72 w-full object-contain" />{on.includes(i) && <span className="absolute top-2 right-2 grid size-7 place-items-center rounded-full bg-primary text-primary-foreground"><Check className="size-4" /></span>}</button><figcaption className="text-xs text-muted-foreground">{i + 1} · <a className="underline underline-offset-2" href={src(a)} target="_blank" rel="noreferrer">Large</a></figcaption></figure>)}</div>
        <div className="flex flex-wrap gap-2"><Button disabled={!on.length} onClick={() => say(on)}>Save<Check /></Button><Button variant="outline" onClick={() => say(t.photos.map((_, i) => i))}>All the same</Button><Button variant="outline" onClick={() => say([])}>None is worth keeping</Button></div></CardContent></Card>
  );
}

export default function Rate() {
  const { data: q, mutate } = useApi<Quality>("quality", { refreshInterval: (d) => (d?.tasks.some((t) => t.allowed && t.open && !t.answer) ? 6000 : 0) }), [chosen, setAt] = useState<number | null>(null);
  const next = q ? q.tasks.findIndex((t) => !t.answer) : -1, at = chosen ?? Math.max(0, next), t = q?.tasks[at], after = q?.tasks[at + 1]?.photos[0];
  useEffect(() => { if (after) new Image().src = src(after); }, [after]);
  const save = useCallback(async (answer: Said, first: Said | null) => {
    if (!q || !t) return;
    const r = await tell<{ shift: Record<string, number> }>("quality", { id: t.id, answer, ...(first?.scores ? { shown: { score: first.score, ...(first.feeling === undefined ? {} : { feeling: first.feeling }), ...first.scores }, moved: q.shift } : {}) });
    if (!r) return;
    const tasks = q.tasks.map((x) => (x.id === t.id ? { ...x, answer } : x)), later = tasks.findIndex((x, i) => i > at && !x.answer);
    await mutate({ ...q, shift: r.shift, tasks }, false); setAt(later >= 0 ? later : Math.min(at + 1, tasks.length - 1)); scrollTo(0, 0);
    if (tasks.every((x) => x.answer)) toast.success("That was the last one. Thank you!");
  }, [q, t, at, mutate]);
  if (!q) return <div className="grid gap-4 lg:grid-cols-2"><Skeleton className="h-[60vh]" /><Skeleton className="h-[60vh]" /></div>;
  if (!t) return <Card><CardHeader><CardTitle>No photos are laid out yet</CardTitle><CardDescription>On the server: almanac quality --user, with your name.</CardDescription></CardHeader></Card>;
  const n = q.tasks.length, done = q.tasks.filter((x) => x.answer).length, being = q.tasks.filter((x) => x.allowed && x.open && !x.answer).length, open = q.critics.length ? q.tasks.filter((x) => x.photos.length === 1 && x.open && !x.answer && !x.allowed) : [], to = list(q.critics.map(nice));
  return (
    <div className="grid gap-4 md:gap-6">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="outline" size="icon" aria-label="Back" disabled={at === 0} onClick={() => setAt(at - 1)}><ArrowLeft /></Button><Button variant="outline" size="icon" aria-label="Next" disabled={at >= n - 1} onClick={() => setAt(at + 1)}><ArrowRight /></Button><Button variant="ghost" onClick={() => save({ skip: true } as Said, null)}><SkipForward />Skip</Button>
        <div className="flex min-w-48 flex-1 items-center gap-3"><Progress value={(100 * done) / n} aria-label="Photos judged" /><span className="text-sm whitespace-nowrap text-muted-foreground tabular-nums">{done} of {n}</span></div>
        {being > 0 && <Badge variant="secondary">{count(being, "photo")} being judged</Badge>}
        {open.length > 0 && <AlertDialog><AlertDialogTrigger asChild><Button variant="outline"><Sparkles />Let the models fill in {count(open.length, "photo")}</Button></AlertDialogTrigger><AlertDialogContent><AlertDialogHeader><AlertDialogTitle>Send {count(open.length, "photo")} to {to}?</AlertDialogTitle><AlertDialogDescription>Two small models fill in the scores, so that you only correct them. They get a small copy of each photo, what was measured, and the occasion: month, weekday and time of day, the holiday if there was one, what the tagger here guesses, and the place, as exactly as &quot;About you&quot; allows. {q.names ? "Also the first names of the people recognised, if everybody whose photo it is agreed." : "No names of people."} It is paid from the budget.</AlertDialogDescription></AlertDialogHeader>
          <AlertDialogFooter><AlertDialogCancel>Not now</AlertDialogCancel><AlertDialogAction onClick={async () => { if (await tell("drafts", { to: q.critics, what: q.what, tasks: open.map((x) => x.id) })) await mutate(); }}>Send them</AlertDialogAction></AlertDialogFooter></AlertDialogContent></AlertDialog>}
      </div>
      {t.photos.length > 1 ? <Best key={t.id} t={t} tell={save} /> : <Judge key={`${t.id} ${t.draft && !t.answer ? "filled" : ""}`} q={q} t={t} tell={save} />}
    </div>
  );
}
