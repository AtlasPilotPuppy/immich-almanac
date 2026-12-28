"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { Fate, Reach, Run } from "@/lib/api";
import { count, list, num, short, usd, when } from "@/lib/format";
import { cn } from "@/lib/utils";

const about = (x: number) => (x < 0.01 ? usd(x) : `about ${usd(x)}`);
const FREE: [Fate, string, string][] = [
  ["repeat", "Repeats", "They look almost like a photo that goes for them"], ["ordinary", "Everyday photos", "Not from a trip or a big moment"],
  ["no_memory", "Not memories", "Screenshots, documents, received pictures and scans"], ["weak", "Not worth sending", "On a trip, but far below the others"], ["people", "Settled by a person", "Rated by hand, or somebody said no to sending them"]];

/** How old a number is, in words that go on by themselves. */
export function Ago({ at }: { at: string }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 15000); return () => clearInterval(t); }, []);
  const n = Math.floor((now - Date.parse(at)) / 60000);
  return <time dateTime={at}>{n < 1 ? "just now" : n < 60 ? `${count(n, "minute")} ago` : when(at)}</time>;
}

/** What became of all photos, so that nobody takes the number of images for what is still to be sent and paid. */
export function Whole({ r, run }: { r: Reach; run?: Run }) {
  const n = (k: Fate) => r.n[k] ?? 0, free = FREE.reduce((a, [k]) => a + n(k), 0), year = r.since.slice(0, 4), later = n("older") + n("rest"), aside = n("misdated") + n("archived"), { score, label, write } = r.todo;
  const todo = [score.n > 0 && `score ${count(score.n, "photo")} (${usd(score.usd)})`, label.n > 0 && `label ${count(label.n, "occasion")} (${usd(label.usd)})`, write.n > 0 && `write ${count(write.n, "text")} (${usd(write.usd)})`].filter((x) => x !== false), doing = run?.state === "sending" && !run.until;
  const parts = [{ name: "Sent to a model", n: n("sent"), dot: "bg-chart-1", say: "Scored: the best frame of each view" }, { name: "Still to send", n: n("to_send"), dot: "bg-chart-4", say: `${about(score.usd)}, one photo of each view` },
    { name: "Done without a model", n: free, dot: "bg-chart-3", say: "Sorted on this server, for free" }, { name: "Held back", n: n("private"), dot: "bg-chart-7", say: "May be private" }, { name: "Not sorted yet", n: later, dot: "bg-muted-foreground/30", say: [n("rest") && `${short(n("rest"))} wait their turn, for free`, n("older") && `${short(n("older"))} from before ${year}`].filter(Boolean).join(", ") }, { name: "Set aside", n: aside, dot: "bg-muted-foreground/60", say: [n("misdated") && `${num(n("misdated"))} with a wrong date, until it is put right`, n("archived") && `${num(n("archived"))} archived in Immich`].filter(Boolean).join(", ") }].filter((x) => x.n > 0);
  return (
    <Card><CardHeader><CardTitle>What happens to {short(r.images)} images</CardTitle><CardDescription className="max-w-prose">Most photos never go to a model, so the number of images says little about the cost. {num(r.sorted)} are sorted, and {n("to_send") ? <><b className="font-medium text-foreground">{num(n("to_send"))} of them {n("to_send") === 1 ? "is" : "are"} still to be sent</b>.</> : "every photo worth sending was sent."} Counted <Ago at={r.at} />.</CardDescription></CardHeader>
      <CardContent className="grid gap-5">
        {todo.length > 0 && <p className="max-w-prose rounded-lg border p-3 text-sm"><b className="font-medium">Still to pay: {about(r.usd)}.</b> <span className="text-muted-foreground">To {list(todo)}. {doing ? `The run above is doing this. It stops at its limit${run.limit !== null ? ` of ${usd(run.limit)}` : ""}.` : "It is part of the next run."} Texts about a trip that still goes on are not in it.</span></p>}
        <div className="flex h-3 gap-0.5 overflow-hidden rounded-full" role="img" aria-label={parts.map((x) => `${x.name}: ${num(x.n)}`).join(", ")}>{parts.map((x) => <span key={x.name} title={`${x.name}: ${num(x.n)}`} className={cn("min-w-1", x.dot)} style={{ flexGrow: x.n }} />)}</div>
        <ul className="grid gap-x-6 gap-y-3 sm:grid-cols-2 xl:grid-cols-3">{parts.map((x) => <li key={x.name} className="grid grid-cols-[auto_1fr] content-start gap-x-2 text-sm"><span aria-hidden className={cn("mt-1.5 size-2.5 rounded-full", x.dot)} /><span>{x.name}</span><b className="col-start-2 text-lg font-semibold tabular-nums">{num(x.n)}</b><span className="col-start-2 text-xs text-muted-foreground">{x.name !== "Held back" ? x.say : <>May be private. <Link href="/held" className="underline underline-offset-4">{num(r.held.trips)} on the days of your trips</Link>{r.held.other > 0 && <>, <Link href="/held?days=all" className="underline underline-offset-4">{num(r.held.other)} on your other days</Link></>}{r.held.others > 0 && <>, {num(r.held.others)} in libraries of others</>}</>}</span></li>)}</ul>
        <details className="group text-sm"><summary className="cursor-pointer text-muted-foreground outline-none hover:text-foreground focus-visible:underline">Why {num(free)} need no model</summary><ul className="mt-2 grid gap-1.5">{FREE.filter(([k]) => n(k)).map(([k, name, say]) => <li key={k} className="flex flex-wrap items-baseline gap-x-2"><b className="w-16 shrink-0 text-right font-medium tabular-nums">{num(n(k))}</b><span>{name}</span><span className="text-xs text-muted-foreground">{say}</span></li>)}</ul></details>
        {n("rest") > 0 && r.rest_usd > 0 && <p className="max-w-prose border-t pt-3 text-sm text-muted-foreground">Sorting the other {num(n("rest"))} is free. What is then worth sending may cost {about(r.rest_usd)} more. That is a guess, from how the sorted ones turned out.</p>}
        {n("older") > 0 && r.older.usd > 0 && <p className="max-w-prose border-t pt-3 text-sm text-muted-foreground">If the {num(n("older"))} from before {year} are like the others, roughly {num(Math.round(r.older.send / 100) * 100)} of them would be sent, for {about(r.older.usd)}. Nothing of that starts by itself.</p>}
      </CardContent></Card>
  );
}
