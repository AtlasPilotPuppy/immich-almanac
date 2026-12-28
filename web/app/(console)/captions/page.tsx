"use client";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, Loader2, PenLine, ThumbsDown, ThumbsUp } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { Chip, Intro, Loading, Nothing, Photo, Pick, Suggest } from "@/components/bits";
import { Warn } from "@/components/run";
import { More } from "@/components/more";
import { SortBy } from "@/components/sort";
import { Left } from "@/components/credits";
import { tell, useHome } from "@/lib/api";
import { count, usd } from "@/lib/format";
import { once, usePages } from "@/lib/pages";
import { cn } from "@/lib/utils";

type Text = { voice: string; title: string; text: string; flags: string[]; verdict: "right" | "wrong" | "dull" | null; better: boolean | null };
type Caption = { mine: boolean; id: string; trip: string; part: string; kind: "album" | "photo" | "occasion"; at: string | null; weight: number; picture: boolean; dates: string | null; texts: Text[] };
type View = "several" | Caption["kind"];
/** A page of them. What is about all of them comes with the first page only. */
type Page = { view: View; counts: Record<View, number>; next: number | null; captions: Caption[] };
type Captions = Page & { aside: number; stopped: Record<string, number>; voice: string; picked: Record<string, number>; voices: Record<string, { name: string; about: string; prompt: string; own: boolean }>; trips: { id: string; title: string; people: number; missing: number; usd: number }[] };
const STOPS: Record<string, [string, string, string]> = {
  withdrawn: ["A yes was taken back, or the contact sheet is a new one.", "/look", "Quick look"], "held back": ["A picture in it is held back now.", "/held", "Held back"], settings: ["Your settings tell the writers less than when these were laid out.", "/you", "About you"],
  provider: ["The page had not named this provider when you said yes.", "/look", "Quick look"], redrawn: ["The picture has changed.", "/look", "Quick look"], occasions: ["An occasion it tells about has no text yet. The next run writes that first, and then this.", "/runs", "Runs"] };

function One({ c, put }: { c: Caption; put: (c: Caption) => void }) {
  const mark = async (which: number, x: object) => { const r = await tell<{ caption: Caption }>("caption", { id: c.id, which, ...x }); if (r) put(r.caption); };
  return (
    <Card size="sm"><CardContent className={cn("grid items-start gap-4", c.picture && "md:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]")}>
      {c.picture && <Photo src={`/api/caps/${c.id}.jpg`} alt={c.kind === "photo" ? "The picture this caption is for" : "Contact sheet of the occasion"} className="block w-full rounded-lg" />}
      <div className="grid gap-5">{c.texts.map((t, i) => <div key={i} className={cn("grid gap-2", t.better && "rounded-lg border border-primary p-3")}>
        <p className="text-xs text-muted-foreground">{t.voice}{c.dates ? `, ${c.dates}` : ""}</p>{t.title && <b className="font-medium">{t.title}</b>}{t.text.split(/\n+/).map((x, n) => <p key={n} className="max-w-prose text-[0.95rem] leading-relaxed">{x}</p>)}
        {t.flags.length > 0 && <Warn>Please check: {t.flags.join("; ")}.</Warn>}
        {c.mine && <div className="flex flex-wrap gap-1.5">{c.texts.length > 1 && <Chip on={!!t.better} onClick={() => mark(i, { better: true })}>Use this one</Chip>}{(["right", "wrong", "dull"] as const).map((k) => <Chip key={k} on={t.verdict === k} onClick={() => mark(i, { verdict: t.verdict === k ? null : k })}>{k === "right" ? <><ThumbsUp className="size-3.5" />Right</> : k === "wrong" ? <><ThumbsDown className="size-3.5" />Something is wrong</> : "Dull"}</Chip>)}</div>}</div>)}</div></CardContent></Card>
  );
}

function Writers({ c, again }: { c: Captions; again: () => Promise<unknown> }) {
  const own = c.voices[c.voice]?.own ? c.voices[c.voice] : null, [name, setName] = useState(own?.name ?? ""), [words, setWords] = useState(own?.prompt.trim() ?? ""), [open, setOpen] = useState(false), [busy, setBusy] = useState(false);
  return (
    <Card><CardHeader><CardTitle>Who should write?</CardTitle><CardDescription>This is about style only. The rules about what is true always come first.</CardDescription></CardHeader><CardContent className="grid gap-4">
      <RadioGroup value={c.voice} onValueChange={async (voice) => { if (await tell("voice", { voice })) await again(); }} className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">{Object.entries(c.voices).map(([k, v]) => <Pick key={k} id={`v-${k}`} about={v.own ? "Your own writer." : v.about} control={<RadioGroupItem id={`v-${k}`} value={k} />}>{v.name}</Pick>)}</RadioGroup>
      {!open ? <Button variant="outline" className="justify-self-start" onClick={() => setOpen(true)}><PenLine />{own ? "Change my writer" : "Describe your own writer"}</Button> : <form className="grid gap-3" onSubmit={async (e) => { e.preventDefault(); setBusy(true); const r = await tell("voice", { name, prompt: words }); if (r) await again(); setBusy(false); if (r) setOpen(false); }}>
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">Start from: {Object.entries(c.voices).map(([k, v]) => <Suggest key={k} onClick={() => { setName(v.own ? v.name : `My ${v.name.toLowerCase()}`); setWords(v.prompt.trim()); }}>{v.name}</Suggest>)}</div>
        <div className="grid gap-1.5"><Label htmlFor="w-name">Name</Label><Input id="w-name" value={name} maxLength={40} required onChange={(e) => setName(e.target.value)} className="sm:max-w-sm" /></div>
        <div className="grid gap-1.5"><Label htmlFor="w-words">How they write</Label><Textarea id="w-words" rows={7} value={words} maxLength={1500} required onChange={(e) => setWords(e.target.value)} placeholder="For example: a grandmother writing letters, short sentences, dry humour, always notices the food." /></div>
        <div className="flex gap-2"><Button type="submit" disabled={busy}>{busy && <Loader2 className="animate-spin" />}Save and use</Button><Button type="button" variant="ghost" onClick={() => setOpen(false)}>Close</Button></div></form>}</CardContent></Card>
  );
}

const SORTS: Record<string, [string, string, string]> = { new: ["Date", "Newest first", "Oldest first"], moment: ["Moment", "Big ones first", "Small ones first"], check: ["To check", "Marked first", "Marked last"] };
const VIEWS: Record<View, [string, string]> = { several: ["Compare writers", "The same occasion by different writers. Pick the one you like best for each."], album: ["Albums", "These are filled in under Trips already, where you can change them. Marked wrong, they are not used."], photo: ["Key pictures", ""], occasion: ["Occasions", "The album texts are made from these."] };

export default function Page() {
  const [view, setView] = useState<View | "">(""), [by, setBy] = useState("new"), { pages, error, old, more, mutate } = usePages<Page>("captions", { view, by }), { data: home } = useHome(), [busy, setBusy] = useState("");
  const c = pages?.[0] as Captions | undefined;
  if (!pages || !c) return error ? <Nothing>{error.message}</Nothing> : <Loading tall />;
  // A mark changes this one text; the numbers and what is still to write follow with the next look.
  const put = (n: Caption) => void mutate(pages.map((p) => ({ ...p, captions: p.captions.map((x) => (x.id === n.id ? n : x)) })), false), again = () => mutate();
  const views = (Object.keys(VIEWS) as View[]).filter((k) => c.counts[k]), now = view || c.view, picked = Object.entries(c.picked).filter(([, n]) => n), shown = once(pages.flatMap((p) => p.captions));
  return (
    <div className="grid gap-4 md:gap-6">
      <Intro>What was written about your trips: titles and texts for albums, captions for key pictures, and a few sentences about each occasion. Mark what is wrong, so that it is not used. New texts are written by a run.</Intro>
      {c.aside > 0 && <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="min-w-52 flex-1"><b className="font-medium">{count(c.aside, "earlier text")} {c.aside === 1 ? "is" : "are"} put aside.</b> <span className="text-muted-foreground">Their contact sheets were drawn again since, with other photos, so the texts may no longer fit. The next run that covers these trips writes them again, and its price includes that.</span></p><Button asChild size="sm" variant="outline"><Link href="/runs">Runs<ArrowRight /></Link></Button></div>}
      {Object.entries(c.stopped).map(([k, n]) => { const [why, to, name] = STOPS[k] ?? [k, "/look", "Quick look"]; return <div key={k} className="flex flex-wrap items-center gap-3 rounded-lg border p-3"><Warn>{count(n, "caption")} not written. {why}</Warn><Button asChild size="sm" variant="outline" className="ml-auto"><Link href={to}>{name}<ArrowRight /></Link></Button></div>; })}
      {c.trips.map((t) => <div key={t.id} className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="min-w-52 flex-1"><b className="font-medium">{t.title}</b> <span className="text-muted-foreground">{count(t.missing, "text")} to write, about {usd(t.usd)}.{home && <> <Left p={home.money} /></>}{t.people > 1 && " Everybody who was on this trip sees the new ones."}</span></p><Button size="sm" disabled={!!busy} onClick={async () => { setBusy(t.id); if (await tell("write", { trip: t.id, voice: c.voice })) await again(); setBusy(""); }}>{busy === t.id ? <Loader2 className="animate-spin" /> : <PenLine />}Write them as {c.voices[c.voice]?.name}</Button></div>)}
      <Writers key={c.voice} c={c} again={again} />
      {!views.length ? <Nothing>{c.aside ? "There is no text to show until they are written again." : "Nothing has been written yet."}</Nothing> : <Tabs value={now} onValueChange={(k) => setView(k as View)}><div className="flex flex-wrap items-center justify-between gap-3"><TabsList className="h-auto! flex-wrap">{views.map((k) => <TabsTrigger key={k} value={k}>{VIEWS[k][0]} <span className="text-muted-foreground tabular-nums">{c.counts[k]}</span></TabsTrigger>)}</TabsList><SortBy value={by} all={SORTS} set={setBy} /></div>
        <TabsContent value={now} aria-busy={old} className={cn("grid gap-4 pt-3 transition-opacity", old && "opacity-60")}><div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">{VIEWS[now][1]}{now === "several" && picked.map(([v, n]) => <Badge key={v} variant="outline">{v}: {n}</Badge>)}</div>{shown.map((x) => <One key={x.id} c={x} put={put} />)}<More {...more} /></TabsContent></Tabs>}
    </div>
  );
}
