"use client";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useState } from "react";
import { Calculator, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { AskFor, Said, useCredits, useMoney } from "@/components/credits";
import { StateBadge } from "@/components/run";
import { tell, useApi, useHome, type Usage } from "@/lib/api";
import { count, model, num, span, usd, when } from "@/lib/format";

// The numbers come first; what draws the charts is a big script of its own.
const Spending = dynamic(() => import("@/components/charts").then((m) => m.Spending), { ssr: false, loading: () => <Skeleton className="h-80" /> });
const Ranked = dynamic(() => import("@/components/charts").then((m) => m.Ranked), { ssr: false, loading: () => <Skeleton className="h-52" /> });
const Columns = dynamic(() => import("@/components/charts").then((m) => m.Columns), { ssr: false, loading: () => <Skeleton className="h-52" /> });
const UsageTable = dynamic(() => import("@/components/charts").then((m) => m.UsageTable), { ssr: false, loading: () => <Skeleton className="h-40" /> });

type Whole = { images: number; per_million_images: number; rows: { step: string; by: string; sends: string; n: number; of: string; each: number; usd: number; per_million_images: number }[] };

export default function Costs() {
  const { data: home } = useHome(), { data: usage } = useApi<Usage>("usage"), { data: m } = useMoney(), credits = useCredits(), [whole, setWhole] = useState<Whole | null>(null), [busy, setBusy] = useState(false);
  if (!home || !usage) return <div className="grid gap-4"><Skeleton className="h-32" /><Skeleton className="h-80" /></div>;
  const boss = home.money.manager, mine = m?.people.find((p) => p.id === home.user), runs = home.runs.filter((r) => r.may);
  const by = new Map<string, { value: number; calls: number }>(); usage.rows.forEach((r) => { const s = by.get(r.model) ?? { value: 0, calls: 0 }; s.value += r.usd; s.calls += r.calls; by.set(r.model, s); });
  const scores = Array.from({ length: 11 }, (_, n) => ({ x: String(n), n: usage.scores[n] ?? 0 })), scored = scores.reduce((a, s) => a + s.n, 0);
  return (
    <div className="grid gap-4 md:gap-6">
      {!boss ? <Card><CardHeader><CardDescription>Your credits</CardDescription><CardTitle className="text-4xl font-semibold">{usd(home.money.left)}</CardTitle><CardAction><AskFor own need={1} what="" trigger="Ask for credits" ask={(note, much) => credits({ do: "ask", usd: much, note })} /></CardAction></CardHeader>
        <CardContent><Progress value={Math.min(100, (100 * (mine?.spent ?? 0)) / (home.money.given || 1))} aria-label="Spent of your credits" /><p className="mt-2 text-sm text-muted-foreground">{usd(mine?.spent ?? 0)} of {usd(home.money.given)} spent.{home.money.trips !== null ? ` What is left is enough for about ${count(home.money.trips, "trip")}.` : ""}{home.money.monthly ? ` ${usd(home.money.monthly)} more every month.` : ""} Only what you start yourself uses them.</p></CardContent></Card>
      : <Card><CardHeader><CardDescription>Spent so far</CardDescription><CardTitle className="text-4xl font-semibold">{usd(home.spent)}</CardTitle><CardAction><Button asChild variant="outline" size="sm"><Link href="/settings">Change the budget</Link></Button></CardAction></CardHeader>
        <CardContent><Progress value={Math.min(100, (100 * home.spent) / (home.budget || 1))} aria-label="Spent of the budget" /><p className="mt-2 text-sm text-muted-foreground">{usd(Math.max(0, home.budget - home.spent))} left of {usd(home.budget)}. {usd(home.month)} in the last 30 days. Nothing is sent once the budget is reached.</p></CardContent></Card>}
      {boss && m && <Card><CardHeader><CardTitle>By person</CardTitle><CardDescription>Who started it. Managers use no credits. <Link href="/people" className="underline underline-offset-4">Give credits</Link></CardDescription></CardHeader><CardContent><Table><TableHeader><TableRow><TableHead>Name</TableHead>{["Given", "Spent", "Left"].map((h) => <TableHead key={h} className="text-right">{h}</TableHead>)}</TableRow></TableHeader>
        <TableBody>{m.people.filter((p) => p.may || p.spent || p.given).map((p) => <TableRow key={p.id}><TableCell className="font-medium">{p.name}</TableCell><TableCell className="text-right tabular-nums">{p.manager ? "Manager" : usd(p.given)}</TableCell><TableCell className="text-right tabular-nums">{usd(p.spent)}</TableCell><TableCell className="text-right tabular-nums">{p.left === null ? "–" : usd(p.left)}</TableCell></TableRow>)}
          {([["By itself, for new photos", m.itself], ["Before there were credits", m.before]] as const).filter(([, n]) => n).map(([name, n]) => <TableRow key={name}><TableCell className="text-muted-foreground">{name}</TableCell><TableCell /><TableCell className="text-right tabular-nums">{usd(n!)}</TableCell><TableCell /></TableRow>)}</TableBody></Table></CardContent></Card>}
      <Card><CardHeader><CardTitle>Spending by day</CardTitle></CardHeader><CardContent><Spending usage={usage} /></CardContent></Card>
      <div className="grid gap-4 md:gap-6 lg:grid-cols-2">
        {by.size > 0 && <Card><CardHeader><CardTitle>By model</CardTitle></CardHeader><CardContent><Ranked label="Spent" data={[...by].map(([m, s]) => ({ name: model(m), value: s.value, more: count(s.calls, "question") })).sort((a, b) => b.value - a.value)} /></CardContent></Card>}
        <Card><CardHeader><CardTitle>How the photos scored</CardTitle><CardDescription>{num(scored)} photos, from 0 to 10</CardDescription></CardHeader><CardContent><Columns label="photos" data={scores} className="h-56" /></CardContent></Card>
      </div>
      <Card><CardHeader><CardTitle>All questions so far</CardTitle></CardHeader><CardContent><UsageTable rows={usage.rows} /></CardContent></Card>
      <Card><CardHeader><CardTitle>What a whole library costs</CardTitle><CardDescription>Worked out from your own libraries and today&apos;s prices, done and not done together.</CardDescription>
        <CardAction>{!whole && <Button variant="outline" disabled={busy} onClick={async () => { setBusy(true); setWhole(await tell<Whole>("costs")); setBusy(false); }}>{busy ? <Loader2 className="animate-spin" /> : <Calculator />}{busy ? "Takes about ten seconds" : "Work it out"}</Button>}</CardAction></CardHeader>
        {whole && <CardContent><Table><TableHeader><TableRow><TableHead>Step</TableHead><TableHead className="text-right">How many</TableHead><TableHead className="text-right">Costs</TableHead><TableHead className="text-right">For a million images</TableHead></TableRow></TableHeader>
          <TableBody>{whole.rows.map((r) => <TableRow key={r.step}><TableCell className="whitespace-normal">{r.step}<small className="block text-muted-foreground">{r.by}: {r.sends}</small></TableCell><TableCell className="text-right tabular-nums">{num(r.n)}</TableCell><TableCell className="text-right tabular-nums">{usd(r.usd)}</TableCell><TableCell className="text-right tabular-nums">{usd(r.per_million_images)}</TableCell></TableRow>)}
            <TableRow className="font-medium"><TableCell>Together</TableCell><TableCell className="text-right tabular-nums">{num(whole.images)} images</TableCell><TableCell className="text-right tabular-nums">{usd(whole.rows.reduce((a, r) => a + r.usd, 0))}</TableCell><TableCell className="text-right tabular-nums">{usd(whole.per_million_images)}</TableCell></TableRow></TableBody></Table></CardContent>}</Card>
      {m && <Said m={m} home={home} />}
      {runs.length > 0 && <Card><CardHeader><CardTitle>Runs</CardTitle></CardHeader><CardContent><Table><TableHeader><TableRow><TableHead>Started</TableHead><TableHead>Period</TableHead><TableHead>State</TableHead><TableHead className="text-right">Spent</TableHead></TableRow></TableHeader><TableBody>{runs.map((r) => <TableRow key={r.id}><TableCell>{when(r.asked_at)}</TableCell><TableCell>{span(r.since, r.until)}</TableCell><TableCell><StateBadge run={r} /></TableCell><TableCell className="text-right tabular-nums">{usd(r.spent)}</TableCell></TableRow>)}</TableBody></Table></CardContent></Card>}
    </div>
  );
}
