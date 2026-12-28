"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, ChevronDown, CircleHelp, Loader2, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Pick } from "@/components/bits";
import { PriceTable, RunCard, StateBadge } from "@/components/run";
import { Left } from "@/components/credits";
import { openRuns, post, tell, useApi, useHome, type Home, type Person, type Price, type Step } from "@/lib/api";
import { RUN } from "@/lib/explain";
import { always, count, from, inside, num, span, STEP, usd, when } from "@/lib/format";

const ABOUT: Record<Step, string> = { score: "Quality and feeling of the best frame of each view. It decides what goes into an album.", label: "What was done and seen, from one contact sheet for each occasion.", write: "Needs labels. The best writer works on special trips only." };

function How() {
  return (
    <Collapsible><Card size="sm"><CardHeader><CollapsibleTrigger className="flex w-full items-center gap-2 text-left outline-none focus-visible:underline [&[data-state=open]>svg:last-child]:rotate-180"><CircleHelp className="size-4 text-muted-foreground" /><CardTitle className="text-sm">What does a run do?</CardTitle><ChevronDown className="ml-auto size-4 transition-transform" /></CollapsibleTrigger></CardHeader>
      <CollapsibleContent><CardContent><ol className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">{RUN.map(([name, say], i) => <li key={name} className="text-sm"><b className="flex items-center gap-2 font-medium"><span className="grid size-6 place-items-center rounded-full bg-primary/10 text-xs text-primary">{i + 1}</span>{name}</b><p className="mt-1.5 text-muted-foreground">{say}</p></li>)}</ol></CardContent></CollapsibleContent></Card></Collapsible>
  );
}

function Planner({ home, crowd }: { home: Home; crowd: Person[] }) {
  const { mutate } = useHome(), who = (a: string, b: string | null) => crowd.filter((c) => c.cloud && home.choose.includes(c.id) && inside(c.years, a, b)).map((c) => c.id);
  const [period, setPeriod] = useState("recent"), [since, setSince] = useState(home.recent), [until, setUntil] = useState<string | null>(null);
  const [people, setPeople] = useState(() => who(home.recent, null)), [steps, setSteps] = useState<Step[]>(home.scoring ? ["score", "label", "write"] : ["label", "write"]), [look, setLook] = useState(home.look_first);
  const [price, setPrice] = useState<{ of: string; is: Price | string } | null>(null), [busy, setBusy] = useState(false);
  const scope = JSON.stringify({ since, until, people, steps, look, way: "now" }), whole = people.length > 0 && steps.length > 0 && !!since;
  useEffect(() => {
    if (!whole) return;
    let off = false;
    const t = setTimeout(() => post<Price>("price", JSON.parse(scope)).then((is) => { if (!off) setPrice({ of: scope, is }); }, (e: Error) => { if (!off) setPrice({ of: scope, is: e.message }); }), 350);
    return () => { off = true; clearTimeout(t); };
  }, [scope, whole]);
  const choose = (p: string) => { setPeriod(p); const [a, b] = p === "recent" ? [home.recent, null] : p === "old" ? ["1970-01-01", home.recent] : [since, until]; setSince(a); setUntil(b); setPeople(who(a, b)); };
  const flip = <T,>(l: T[], x: T, on: boolean) => (on ? [...l, x] : l.filter((y) => y !== x));
  const others = people.filter((i) => i !== home.user && !crowd.find((c) => c.id === home.user)?.partners.includes(i)).length, is = price?.of === scope ? price.is : null;
  const some = crowd.filter((c) => c.images > 0 && home.choose.includes(c.id));
  return (
    <div className="grid items-start gap-4 md:gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
      <div className="grid gap-4 md:gap-6">
        <Card><CardHeader><CardTitle>Which photos?</CardTitle><CardDescription>A trip belongs to the day it began. {always(home.recent) ? "To begin with recent years only, choose a date in the" : "Where the first choice begins is up to you, in the"} <Link href="/settings" className="underline underline-offset-4">settings</Link>.</CardDescription></CardHeader><CardContent className="grid gap-3">
          <ToggleGroup type="single" variant="outline" value={period} onValueChange={(v) => v && choose(v)} aria-label="Period" className="flex-wrap"><ToggleGroupItem value="recent">{span(home.recent, null)}</ToggleGroupItem>{!always(home.recent) && <ToggleGroupItem value="old">Before {from(home.recent)}</ToggleGroupItem>}<ToggleGroupItem value="own">Other dates</ToggleGroupItem></ToggleGroup>
          {period === "own" && <div className="flex flex-wrap gap-4"><div className="grid gap-1.5"><Label htmlFor="since">From</Label><Input id="since" type="date" value={since} onChange={(e) => setSince(e.target.value)} /></div><div className="grid gap-1.5"><Label htmlFor="until">Up to</Label><Input id="until" type="date" value={until ?? ""} onChange={(e) => setUntil(e.target.value || null)} /></div></div>}</CardContent></Card>
        <Card><CardHeader><CardTitle>Whose?</CardTitle><CardDescription>{people.length} of {count(some.length, "person", "people")}</CardDescription></CardHeader><CardContent className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
          {some.map((c) => { const n = inside(c.years, since, until); return <Pick key={c.id} id={`p-${c.id}`} about={!c.cloud ? "Said no to the cloud" : !n ? "No images in this period" : `${count(n, "image")}${c.sorted && c.since && c.since <= since ? "" : ", not sorted yet"}`} control={<Checkbox id={`p-${c.id}`} checked={people.includes(c.id)} disabled={!c.cloud || !n} onCheckedChange={(v) => setPeople(flip(people, c.id, v === true))} />}>{c.name}</Pick>; })}</CardContent></Card>
        <Card><CardHeader><CardTitle>What should happen?</CardTitle></CardHeader><CardContent className="grid gap-2 sm:grid-cols-3">
          {(["score", "label", "write"] as Step[]).map((s) => <Pick key={s} id={`s-${s}`} about={s === "score" && !home.scoring ? "Switched off in the settings" : ABOUT[s]} control={<Checkbox id={`s-${s}`} checked={steps.includes(s)} disabled={s === "score" && !home.scoring} onCheckedChange={(v) => setSteps((["score", "label", "write"] as Step[]).filter((x) => (x === s ? v === true : steps.includes(x))))} />}>{STEP[s]}</Pick>)}</CardContent></Card>
        <Card><CardHeader><CardTitle>Who looks first?</CardTitle><CardDescription>A contact sheet shows up to 12 small photos of one occasion.</CardDescription></CardHeader><CardContent><RadioGroup value={look ? "me" : "nobody"} onValueChange={(v) => setLook(v === "me")} className="grid gap-2 sm:grid-cols-2">
          <Pick id="look-nobody" about="Contact sheets go at once. What the privacy filter holds back never goes, but it can miss something." control={<RadioGroupItem id="look-nobody" value="nobody" />}>Nobody</Pick>
          <Pick id="look-me" about={`You can only look at photos you can open in Immich.${others ? ` ${count(others, "person", "people")} chosen here do not share theirs with you. Their sheets wait until they sign in and look themselves: you can let them in under People.` : ""}`} control={<RadioGroupItem id="look-me" value="me" />}>A person looks at each contact sheet</Pick></RadioGroup></CardContent></Card>
      </div>
      <Card className="lg:sticky lg:top-20"><CardHeader><CardTitle>What it costs</CardTitle><CardDescription>{span(since || home.recent, until)} · {count(people.length, "person", "people")}</CardDescription></CardHeader>
        <CardContent className="grid gap-3">{!whole ? <p className="text-sm text-warn">{people.length ? "Choose at least one step." : "Choose at least one person."}</p> : is === null ? <><Skeleton className="h-8" /><Skeleton className="h-8" /><Skeleton className="h-8" /></> : typeof is === "string" ? <p className="text-sm text-destructive">{is}</p> : !is.rows.length ? <p className="text-sm">There is nothing left to do for these people and this period.</p> : <><PriceTable price={is} />
          <p className="text-xs text-muted-foreground">{is.unsorted ? `A first estimate: ${num(is.unsorted)} of these ${num(is.images)} images are in libraries that are not sorted yet.` : `${num(is.images)} images, ${count(is.trips, "trip")}. Sorting looks for photos that are alike first, so the exact price is a little lower.`} <Left p={home.money} /> Sending by tomorrow is not built yet; its price is shown to compare. Open a line to see what it does.</p></>}</CardContent>
        <CardFooter className="grid gap-2"><Button size="lg" disabled={!whole || busy} onClick={async () => { setBusy(true); const h = await tell<Home>("run", { do: "new", scope: JSON.parse(scope) }); setBusy(false); if (h) { await mutate(h, false); scrollTo(0, 0); } }}>{busy && <Loader2 className="animate-spin" />}Sort and show the exact price<ArrowRight /></Button><p className="text-center text-xs text-muted-foreground">Free. Nothing is sent yet.</p></CardFooter></Card>
    </div>
  );
}

function More({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  return open ? children : <Button variant="outline" className="justify-self-start" onClick={() => setOpen(true)}><Plus />Plan another run</Button>;
}

export default function Runs() {
  const { data: home } = useHome(), { data: crowd } = useApi<Person[]>("people"), runs = openRuns(home);
  if (!home || !crowd) return <div className="grid gap-4"><Skeleton className="h-32" /><Skeleton className="h-80" /></div>;
  const old = home.runs.filter((r) => r.may && !runs.includes(r)), early = runs.some((r) => r.by === home.user && ["sorting", "ready", "asked"].includes(r.state)), others = home.runs.filter((r) => !r.may);
  return (
    <div className="grid gap-4 md:gap-6">
      <How />
      {others.length > 0 && <p className="text-sm text-muted-foreground">{others.some((r) => r.state === "sending") ? "Somebody else’s run is being sent now. " : ""}{others.some((r) => r.state === "line") ? `${count(others.filter((r) => r.state === "line").length, "run")} of others in line. ` : ""}Yours waits for its turn and then starts by itself.</p>}
      {runs.map((r) => <RunCard key={r.id} run={r} home={home} />)}
      {!early && (runs.length ? <More><Planner home={home} crowd={crowd} /></More> : <Planner home={home} crowd={crowd} />)}
      {old.length > 0 && <Card><CardHeader><CardTitle>Earlier runs</CardTitle></CardHeader><CardContent><Table><TableHeader><TableRow><TableHead>Started</TableHead><TableHead>Period</TableHead><TableHead>How it ended</TableHead>{["People", "Done", "Failed", "Spent"].map((h) => <TableHead key={h} className="text-right">{h}</TableHead>)}</TableRow></TableHeader>
        <TableBody>{old.map((r) => <TableRow key={r.id}><TableCell>{when(r.asked_at)}</TableCell><TableCell>{span(r.since, r.until)}</TableCell><TableCell><StateBadge run={r} /> {r.problem}</TableCell>{[num(r.people.length), num(r.steps.reduce((a, s) => a + s.done, 0)), num(r.steps.reduce((a, s) => a + s.failed, 0)), usd(r.spent)].map((v, i) => <TableCell key={i} className="text-right tabular-nums">{v}</TableCell>)}</TableRow>)}</TableBody></Table></CardContent></Card>}
    </div>
  );
}
