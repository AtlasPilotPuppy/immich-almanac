"use client";
import Link from "next/link";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { Fate, Reach } from "@/lib/api";
import { num, short, usd } from "@/lib/format";
import { cn } from "@/lib/utils";

const about = (x: number) => (x < 0.01 ? usd(x) : `about ${usd(x)}`);
const FREE: [Fate, string, string][] = [
  ["repeat", "Repeats", "A better frame of the same view stands for them"], ["ordinary", "Everyday photos", "Not from a trip or a big moment"], ["misdated", "Wrong date", "They wait until the date is right"],
  ["no_memory", "Not memories", "Screenshots, documents, received pictures and scans"], ["weak", "Not worth sending", "On a trip, but far below the others"]];

/** What became of all photos, so that nobody takes the number of images for what is still to be sent and paid. */
export function Whole({ r }: { r: Reach }) {
  const n = (k: Fate) => r.n[k] ?? 0, free = FREE.reduce((a, [k]) => a + n(k), 0), year = r.since.slice(0, 4), later = n("older") + n("rest");
  const parts = [{ name: "Sent to a model", n: n("sent"), dot: "bg-chart-1", say: "Scored: the best frame of each view" }, { name: "Still to send", n: n("to_send"), dot: "bg-chart-4", say: `${about(r.usd)}, with labels and captions` },
    { name: "Done without a model", n: free, dot: "bg-good", say: "Sorted on this server, for free" }, { name: "Held back", n: n("private"), dot: "bg-warn", say: "May be private" }, { name: "Not sorted yet", n: later, dot: "bg-muted-foreground/30", say: `Nearly all from before ${year}` }].filter((x) => x.n > 0);
  return (
    <Card><CardHeader><CardTitle>What happens to {short(r.images)} images</CardTitle><CardDescription className="max-w-prose">Most photos never go to a model, so the number of images says little about the cost. {num(r.sorted)} are sorted, and {n("to_send") ? <><b className="font-medium text-foreground">{num(n("to_send"))} of them are still to be sent, for {about(r.usd)}</b>.</> : "nothing of them is left to send."}</CardDescription></CardHeader>
      <CardContent className="grid gap-5">
        <div className="flex h-3 gap-0.5 overflow-hidden rounded-full" role="img" aria-label={parts.map((x) => `${x.name}: ${num(x.n)}`).join(", ")}>{parts.map((x) => <span key={x.name} title={`${x.name}: ${num(x.n)}`} className={cn("min-w-1", x.dot)} style={{ flexGrow: x.n }} />)}</div>
        <ul className="grid gap-x-6 gap-y-3 sm:grid-cols-2 xl:grid-cols-5">{parts.map((x) => <li key={x.name} className="grid grid-cols-[auto_1fr] content-start gap-x-2 text-sm"><span aria-hidden className={cn("mt-1.5 size-2.5 rounded-full", x.dot)} /><span>{x.name}</span><b className="col-start-2 text-lg font-semibold tabular-nums">{num(x.n)}</b><span className="col-start-2 text-xs text-muted-foreground">{x.say}{x.name === "Held back" && <> (<Link href="/held" className="underline underline-offset-4">look</Link>)</>}</span></li>)}</ul>
        <details className="group text-sm"><summary className="cursor-pointer text-muted-foreground outline-none hover:text-foreground focus-visible:underline">Why {num(free)} need no model</summary><ul className="mt-2 grid gap-1.5">{FREE.filter(([k]) => n(k)).map(([k, name, say]) => <li key={k} className="flex flex-wrap items-baseline gap-x-2"><b className="w-16 shrink-0 text-right font-medium tabular-nums">{num(n(k))}</b><span>{name}</span><span className="text-xs text-muted-foreground">{say}</span></li>)}</ul></details>
        {n("older") > 0 && r.older.usd > 0 && <p className="max-w-prose border-t pt-3 text-sm text-muted-foreground">If the {num(n("older"))} from before {year} are like the others, roughly {num(Math.round(r.older.send / 100) * 100)} of them would be sent, for {about(r.older.usd)}. Nothing of that starts by itself.</p>}
      </CardContent></Card>
  );
}
