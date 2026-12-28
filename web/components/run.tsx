"use client";
import Link from "next/link";
import { Fragment, useState } from "react";
import { ArrowUpToLine, CheckCircle2, ChevronDown, CircleDashed, Loader2, Pause, Play, RotateCcw, ScanEye, Square, TriangleAlert } from "lucide-react";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Table, TableBody, TableCell, TableFooter, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { AskFor, Waiting } from "@/components/credits";
import { tell, useHome, type Home, type Price, type Run } from "@/lib/api";
import { EXPLAIN, LATER } from "@/lib/explain";
import { STEPS } from "@/lib/steps";
import { cn } from "@/lib/utils";
import { count, list, model, nice, num, span, STEP, usd } from "@/lib/format";

export const STATES: Record<Run["state"], string> = { sorting: "Sorting", ready: "Waiting for your yes", asked: "Waiting for approval", line: "In line", sending: "Running", look: "Waiting for a look", paused: "Paused", done: "Finished", stopped: "Stopped" };
export const Warn = ({ children }: { children: React.ReactNode }) => <p className="flex gap-2 text-sm text-warn"><TriangleAlert className="mt-0.5 size-4 shrink-0" /><span>{children}</span></p>;

export function PriceTable({ price }: { price: Price }) {
  const later = price.rows.some((r) => r.later < r.usd), [open, setOpen] = useState(""), wide = later ? 3 : 2;
  const flip = (k: string) => setOpen(open === k ? "" : k), more = (k: string) => cn("ml-1 inline size-3.5 text-muted-foreground transition-transform", open === k && "rotate-180");
  return (
    <Table>
      <TableHeader><TableRow><TableHead>What</TableHead><TableHead className="text-right">Now</TableHead>{later && <TableHead className="text-right"><button type="button" aria-expanded={open === "later"} onClick={() => flip("later")} className="rounded underline-offset-4 outline-none hover:underline focus-visible:ring-3 focus-visible:ring-ring/50">By tomorrow<ChevronDown className={more("later")} /></button></TableHead>}</TableRow></TableHeader>
      <TableBody>{open === "later" && <TableRow className="hover:bg-transparent"><TableCell colSpan={wide} className="bg-muted/40 text-sm whitespace-normal">{LATER}</TableCell></TableRow>}{price.rows.map((r) => (<Fragment key={r.key}>
        <TableRow className={cn(open === r.key && "border-b-0")}><TableCell className="whitespace-normal"><span className="flex items-start gap-2"><i className="mt-1.5 size-2.5 shrink-0 rounded-[2px]" style={{ background: STEPS[r.step].color }} /><span><button type="button" aria-expanded={open === r.key} onClick={() => flip(r.key)} className="rounded text-left font-medium underline-offset-4 outline-none hover:underline focus-visible:ring-3 focus-visible:ring-ring/50">{r.what.split(" ").slice(0, -1).join(" ")} <span className="whitespace-nowrap">{r.what.split(" ").at(-1)}<ChevronDown className={more(r.key)} /></span></button><small className="block text-muted-foreground"><span className="tabular-nums">{num(r.n)}</span> {r.of}, by {model(r.by)}</small></span></span></TableCell>
          <TableCell className="text-right tabular-nums">{usd(r.usd)}</TableCell>{later && <TableCell className="text-right text-muted-foreground tabular-nums">{usd(r.later)}</TableCell>}</TableRow>
        {open === r.key && <TableRow className="hover:bg-transparent"><TableCell colSpan={wide} className="bg-muted/40 whitespace-normal"><dl className="grid gap-2 text-sm [&_dt]:text-xs [&_dt]:text-muted-foreground"><div><dt>What you get</dt><dd>{EXPLAIN[r.key].gets}</dd></div><div><dt>What is sent</dt><dd>{EXPLAIN[r.key].sends}</dd></div><div><dt>Who does it</dt><dd>{EXPLAIN[r.key].why}</dd></div></dl></TableCell></TableRow>}</Fragment>))}</TableBody>
      <TableFooter><TableRow><TableCell>Together</TableCell><TableCell className="text-right tabular-nums">{usd(price.usd)}</TableCell>{later && <TableCell className="text-right tabular-nums">{usd(price.later)}</TableCell>}</TableRow></TableFooter>
    </Table>
  );
}

function Limit({ start, action, go, icon, later }: { start: number; action: string; go: (limit: number, at?: string) => Promise<unknown>; icon?: React.ReactNode; later?: boolean }) {
  const [at, setAt] = useState<string | null>(null), when = at ? new Date(at) : null;
  const tonight = () => { const d = new Date(); d.setDate(d.getDate() + (d.getHours() >= 1 ? 1 : 0)); d.setHours(1, 0, 0, 0); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };
  const [limit, setLimit] = useState(start.toFixed(2)), [busy, setBusy] = useState(false);
  return (
    <form className="flex flex-wrap items-center gap-2" onSubmit={async (e) => { e.preventDefault(); setBusy(true); await go(+limit, when?.toISOString()); setBusy(false); }}>
      <Label htmlFor="limit" className="text-sm font-normal">Never spend more than</Label>
      <div className="relative"><span className="absolute top-1/2 left-3 -translate-y-1/2 text-sm text-muted-foreground">$</span><Input id="limit" type="number" min={0.1} step={0.01} value={limit} onChange={(e) => setLimit(e.target.value)} className="w-28 pl-6 tabular-nums" /></div>
      {at !== null && <><Label htmlFor="at" className="text-sm font-normal">and start on</Label><Input id="at" type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} className="w-auto tabular-nums" /></>}
      <Button type="submit" disabled={busy || !(+limit > 0) || at === ""}>{busy ? <Loader2 className="animate-spin" /> : icon}{at !== null ? "Start then" : action}</Button>
      {later && <Button type="button" variant="ghost" onClick={() => setAt(at === null ? tonight() : null)}>{at === null ? "Start later" : "Start now instead"}</Button>}
    </form>
  );
}

const DOES = { runner: "It plans and lays out what is sent.", worker: "It sends to the models and makes the albums." };
/** Which program is quiet, since when, and what to do. */
export function Down({ home }: { home: Home }) {
  return (["runner", "worker"] as const).filter((s) => !home.services[s].ok).map((s) => { const ago = home.services[s].ago; return (
    <Warn key={s}><b className="font-medium">The {s} has given no sign {ago === null ? "yet" : `for ${ago < 120 ? count(ago, "second") : ago < 7200 ? count(Math.round(ago / 60), "minute") : count(Math.round(ago / 3600), "hour")}`}.</b> {DOES[s]} Until it is back this waits, and nothing is lost. If this stays, restart it on the server: <code className="rounded bg-muted px-1 text-foreground">docker restart almanac-{s}</code></Warn>); });
}

export const Sorting = ({ s }: { s: NonNullable<Home["services"]["runner"]["sorting"]> }) => <>part {num(Math.min(s.n + 1, s.of))} of {num(s.of)}{s.photos ? `, ${num(s.photo)} of ${num(s.photos)} photos measured` : ""}. Free, and nothing leaves the server.</>;

export function RunCard({ run: r, home }: { run: Run; home: Home }) {
  const { mutate } = useHome(), left = home.money.left, early = r.state === "sorting" || r.state === "ready" || r.state === "asked", mine = r.by === home.user, boss = home.money.manager;
  const act = async (body: object) => { const h = await tell<Home>("run", { id: r.id, ...body }); if (h) await mutate(h, false); };
  const more = Math.max((r.limit ?? 1) * (r.problem?.includes("limit") ? 1.5 : 1), r.spent + 0.05);
  const down = !home.services.runner.ok || !home.services.worker.ok;
  const stop = early ? <Button variant="outline" onClick={() => act({ do: "stop" })}>Cancel</Button> : (
    <AlertDialog><AlertDialogTrigger asChild><Button variant="outline"><Square />Stop</Button></AlertDialogTrigger>
      <AlertDialogContent><AlertDialogHeader><AlertDialogTitle>Stop this run?</AlertDialogTitle><AlertDialogDescription>What is done stays. The rest is not sent, and you can start a new run for it later.</AlertDialogDescription></AlertDialogHeader>
        <AlertDialogFooter><AlertDialogCancel>Keep it going</AlertDialogCancel><AlertDialogAction onClick={() => act({ do: "stop" })}>Stop</AlertDialogAction></AlertDialogFooter></AlertDialogContent></AlertDialog>);
  const q = r.price, need = Math.ceil(Math.max((q?.usd ?? 0) * 1.1, (q?.usd ?? 0) + 0.05) * 100) / 100, please = async (note: string, limit: number) => { const h = await tell<Home>("run", { id: r.id, do: "ask", limit, to: q?.to ?? [], note }); if (h) await mutate(h, false); return !!h; };
  const tally = (step: string, of: string) => q?.rows.filter((x) => x.step === step && x.of === of).reduce((a, x) => a + x.n, 0) ?? 0;
  const photos = tally("score", "photos"), sheets = tally("label", "contact sheets"), what = [photos && `${num(photos)} single photos`, sheets && `${num(sheets)} contact sheets`].filter(Boolean) as string[];
  return (
    <Card>
      <CardHeader><CardTitle className="flex items-center gap-2 text-lg">{r.still ? <TriangleAlert className="size-4 text-warn" /> : (r.state === "sending" || r.state === "sorting") && <Loader2 className="size-4 animate-spin text-primary" />}{r.still ? "Standing still" : STATES[r.state]}</CardTitle>
        <CardDescription>{span(r.since, r.until)} · {count(r.people.length, "person", "people")}{!r.by ? " · started by itself" : mine ? "" : ` · started by ${r.who ?? "somebody"}`}</CardDescription>
        {r.limit !== null && <CardAction className="text-right"><div className="text-2xl font-semibold tabular-nums">{usd(r.spent)}</div><div className="text-xs text-muted-foreground">of at most {usd(r.limit)}</div></CardAction>}</CardHeader>
      <CardContent className="grid gap-4">
        {r.still && <div role="status" className="grid gap-1 rounded-lg border border-warn/40 bg-warn/10 p-3 text-sm"><b className="font-medium">Nothing has moved since {new Date(r.still.since).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" })}</b>
          <p>{count(r.still.waiting, "step")} {r.still.waiting === 1 ? "waits" : "wait"}{r.still.why ? `: ${r.still.why}` : ""}. Waiting costs nothing, and what is done is kept.</p>
          <p className="text-muted-foreground">{down ? "Start the runner and the worker, and it goes on." : "If this does not pass, stop the run: the next one does what is left."} No other run is sent by itself until then.</p></div>}
        {(r.state === "sending" || r.state === "line") && home.services.runner.sorting && <p className="text-sm text-muted-foreground">New and older photos are being sorted meanwhile: <Sorting s={home.services.runner.sorting} /></p>}
        {r.state === "sorting" && <><Progress value={(100 * (r.sorted ?? 0)) / (r.to_sort || 1)} aria-label="Libraries sorted" />
          <p>{r.to_sort ? `${r.sorted ?? 0} of ${count(r.to_sort, "library", "libraries")} done${r.sorting ? `. Now: ${r.sorting}` : ""}. A large library takes some minutes.` : "Looking for what has changed…"}</p>
          <p className="text-sm text-muted-foreground">Free. Nothing leaves the server. Afterwards you see the exact price, and nothing is sent before you say so.</p></>}
        {r.state === "ready" && r.starts_at && <p className="rounded-lg border p-3 text-sm"><b className="font-medium">Starts by itself on {new Date(r.starts_at).toLocaleString(undefined, { weekday: "long", hour: "2-digit", minute: "2-digit", day: "numeric", month: "long" })}</b><span className="text-muted-foreground">, for at most {usd(r.limit ?? 0)}. The runner and the worker must be on then.</span></p>}
        {r.state === "line" && <p className="text-sm">{r.place ? `${count(r.place, "run")} ${r.place === 1 ? "goes" : "go"} first.` : "It is next."} <span className="text-muted-foreground">One run is sent at a time. {r.by ? "This one starts by itself." : "Runs that start by themselves let those of people go first."}</span></p>}
        {r.state === "look" && <p className="text-sm text-muted-foreground">It goes on when somebody has looked at the contact sheets. Other runs are sent meanwhile.</p>}
        {r.declined !== null && <Warn>A manager said no to the last request{r.declined ? `: “${r.declined}”` : ""}.</Warn>}
        {r.state === "ready" && r.problem && <Warn>{r.problem}.</Warn>}
        {(r.state === "ready" || r.state === "asked") && q && (q.rows.length ? <><PriceTable price={q} />
          <p className="max-w-prose text-sm">{count(q.trips, "trip")}. {what.length ? `${list(what)} go, as small copies, to ${list(q.to.map(nice))}` : `Texts and small copies go to ${list(q.to.map(nice))}`}, with date, place and what was measured.{home.names && r.steps.some((s) => s.step === "write") && " The writers also get the first names of people Immich recognised, unless somebody chose otherwise."} Photos held back as private, screenshots and documents are never sent.</p>
          {r.look ? <p className="text-sm text-muted-foreground">Each contact sheet waits until a person has looked at it under Quick look.</p> : <Warn>Contact sheets go without anybody looking at them first.</Warn>}
          {(q.under_way ?? 0) > 0 && r.steps.some((s) => s.step === "write") && <p className="text-sm text-muted-foreground">{count(q.under_way ?? 0, "trip")} {q.under_way === 1 ? "is" : "are"} still going on. Titles, texts and key pictures of {q.under_way === 1 ? "it" : "them"} are written when everybody is home.</p>}
          {(q.lost ?? 0) > 0 && <p className="text-sm text-muted-foreground">{count(q.lost ?? 0, "photo")} of this period {q.lost === 1 ? "is" : "are"} left out: Immich lists {q.lost === 1 ? "it" : "them"}, but the picture file is gone. They come back by themselves once Immich has made the previews again.</p>}
          {boss && mine && q.usd > left && <Warn>This costs more than the {usd(left)} left in the budget. The run would pause there. You can raise the budget in the settings.</Warn>}
          {boss && mine && q.usd <= left && q.usd > left - (home.money.aside ?? 0) && <Warn>{usd(home.money.aside ?? 0)} of the {usd(left)} left in the budget was given to others. With this run there is not enough for all of it.</Warn>}
          {!boss && r.state === "ready" && need > left && <Warn>You have {usd(left)} of credits. For this run a manager has to say yes.</Warn>}</> : <p>There is nothing left to do for these people and this period.</p>)}
        {!early && <div className="grid gap-4">{r.steps.map((s) => { const n = s.done + s.failed, full = s.laid && n >= s.of, a = full ? null : s.ahead, minutes = a?.minutes ?? s.minutes; return (
          <div key={s.step}><div className="mb-1.5 flex items-center gap-2 text-sm">{full ? <CheckCircle2 className="size-4 text-good" /> : s.laid ? <Loader2 className={`size-4 text-primary ${r.state === "sending" && !r.still ? "animate-spin" : ""}`} /> : <CircleDashed className="size-4 text-muted-foreground" />}<b className="font-medium">{STEP[s.step]}</b>
            <span className="text-muted-foreground">{a && a.n > 0 ? `${a.of > a.n ? `${num(a.of - a.n)} of about ${num(a.of)}` : `Not started yet, about ${count(a.n, "text")}`}${minutes ? `, about ${count(minutes, "minute")} left` : ""}, for about ${usd(a.usd)} more` : !s.laid ? "Not started yet" : s.of ? `${num(n)} of ${num(s.of)}${minutes ? `, about ${count(Math.max(1, minutes), "minute")} left` : ""}` : "Nothing to do"}</span><span className="ml-auto tabular-nums">{s.usd ? usd(s.usd) : ""}</span></div>
            <Progress value={a && a.of ? (100 * (a.of - a.n)) / a.of : s.laid ? (s.of ? (100 * n) / s.of : 100) : 0} aria-label={STEP[s.step]} />
            {s.failed > 0 && <div className="mt-2 flex items-center gap-2"><Warn>{num(s.failed)} failed.</Warn><Button size="sm" variant="outline" onClick={() => act({ do: "retry" })}><RotateCcw />Try them again</Button></div>}</div>); })}</div>}
        {r.to_look > 0 && <div className="flex flex-wrap items-center gap-2 rounded-lg border p-3"><Warn>{count(r.to_look, "contact sheet")} wait until somebody has looked.</Warn><Button size="sm" asChild className="ml-auto"><Link href="/look"><ScanEye />Quick look</Link></Button><Button size="sm" variant="outline" onClick={() => act({ do: "go on" })}>Go on without them</Button></div>}
        {r.skipped.length > 0 && <div className="grid gap-1 rounded-lg border p-3"><Warn>{count(r.skipped.length, "trip")} could not be prepared and {r.skipped.length > 1 ? "were" : "was"} passed over. The next run tries again.</Warn>
          <ul className="ml-6 grid gap-1 text-sm text-muted-foreground">{r.skipped.map((t) => <li key={t.trip}><b className="font-medium text-foreground">{t.title}</b>: {t.why}</li>)}</ul></div>}
        {r.state === "paused" && (r.problem ? <Warn>Paused because {r.problem}.{r.error && !/limit|credits|budget/.test(r.problem) ? ` Last problem: ${r.error}.` : ""}{/limit|credits|budget/.test(r.problem) ? "" : " Nothing is lost: “Go on” tries again from there."}</Warn> : <p className="text-sm text-muted-foreground">Paused by a person. Nothing is sent.</p>)}
        {r.state === "sending" && !r.still && r.error && <p className="text-sm text-muted-foreground">Some wait a moment: {/checked once more/.test(r.error) ? "who may see these photos is checked once more first. This happens by itself" : r.error}.</p>}
        {r.asked && <Waiting asked={r.asked} back={() => void mutate()} />}
        {down && <Down home={home} />}
      </CardContent>
      <CardFooter className="flex flex-wrap gap-2">
        {r.state === "ready" && q && q.rows.length > 0 && !boss && need > left && <AskFor need={need} what="this run" ask={(note) => please(note, need)} />}
        {r.state === "ready" && q && q.rows.length > 0 && (boss || need <= left) && <Limit start={Math.min(Math.max(need, Math.ceil(q.usd * 12) / 10), Math.floor(left * 100) / 100)} action="Start sending" icon={<Play />} later go={(limit, at) => act({ do: "go", limit, to: q.to, ...(at ? { at } : {}) })} />}
        {r.state === "paused" && !boss && !r.asked && (r.problem?.includes("credits") || more - r.spent > left) && <AskFor need={Math.max(0.05, Math.ceil((more - r.spent) * 100) / 100)} what="the rest of this run" ask={(note) => please(note, Math.ceil(more * 100) / 100)} />}
        {r.state === "paused" && !r.asked && (boss || (!r.problem?.includes("credits") && more - r.spent <= left)) && <Limit start={more} action="Go on" icon={<Play />} go={(limit) => act({ do: "resume", limit })} />}
        {["sending", "line", "look"].includes(r.state) && <Button variant="outline" onClick={() => act({ do: "pause" })}><Pause />Pause</Button>}
        {boss && r.state === "line" && !!r.place && <Button variant="outline" onClick={() => act({ do: "front" })}><ArrowUpToLine />Let it go first</Button>}
        {stop}
      </CardFooter>
    </Card>
  );
}

export const StateBadge = ({ run }: { run: Run }) => <Badge variant={run.state === "done" ? "secondary" : "outline"}>{STATES[run.state]}</Badge>;
export const PlanOne = () => <Button asChild><Link href="/runs"><Play />Plan a run</Link></Button>;
