"use client";
import dynamic from "next/dynamic";
import Link from "next/link";
import { ArrowRight, CheckCircle2, CircleX } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { Whole } from "@/components/reach";
import { Down, PlanOne, RunCard , Sorting } from "@/components/run";
import { EACH_MINUTE, openRun, useApi, useHome, type Person, type Reach, type Usage } from "@/lib/api";
import { useMe, useWaits } from "@/lib/site";
import { count, list, nice, num, short, usd } from "@/lib/format";

// The charts are a third of all scripts, and the numbers above them are there first.
const Daily = dynamic(() => import("@/components/charts").then((m) => m.Daily), { ssr: false, loading: () => <Skeleton className="h-64" /> });
const Crowd = dynamic(() => import("@/components/crowd").then((m) => m.Crowd), { ssr: false, loading: () => <Skeleton className="h-96" /> });

const Tile = ({ name, value, more }: { name: string; value?: string; more?: string }) => (
  <Card size="sm"><CardHeader><CardDescription>{name}</CardDescription><div className="text-2xl font-semibold">{value ?? <Skeleton className="h-8 w-24" />}</div>{more && <p className="text-xs text-muted-foreground">{more}</p>}</CardHeader></Card>);

export default function Overview() {
  const { data: home } = useHome(), { data: crowd } = useApi<Person[]>("people", EACH_MINUTE), { data: usage } = useApi<Usage>("usage", EACH_MINUTE), { data: reach } = useApi<Reach>("reach", EACH_MINUTE), { data: waits } = useWaits(), { data: me } = useMe();
  if (!home) return <div className="grid gap-4"><Skeleton className="h-40" /><Skeleton className="h-64" /></div>;
  const run = openRun(home), sum = (k: "images" | "kept" | "trips" | "scored") => crowd?.reduce((a, c) => a + c[k], 0), miss = home.needed.filter((p) => !home.services.worker.providers?.includes(p));
  const copied = crowd?.reduce((a, c) => a + c.copied, 0) ?? 0, undated = crowd?.reduce((a, c) => a + c.undated, 0) ?? 0;
  const { trips, sheets } = waits ?? { trips: 0, sheets: 0 };
  const todo = [{ n: home.money.manager ? home.money.requests : 0, say: `${count(home.money.requests, "request")} for credits`, to: "/requests" }, { n: trips, say: `${count(trips, "trip")} to decide on`, to: "/trips" }, { n: sheets, say: `${count(sheets, "contact sheet")} nobody has looked at`, to: "/look" }, { n: me?.suggested ?? 0, say: `${count(me?.suggested ?? 0, "suggestion")} from Immich`, to: "/changes" }].filter((t) => t.n);
  const sorting = home.services.runner.sorting;
  const process = [{ name: "Runner", ok: home.services.runner.ok, say: home.services.runner.ok ? sorting ? <>Sorting photos, <Sorting s={sorting} /></> : "Sorts libraries and plans what a run sends." : <Down home={home} /> },
    { name: "Worker", ok: home.services.worker.ok && !miss.length, say: !home.services.worker.ok ? "It gives no sign, so nothing is sent. Restart it on the server: docker restart almanac-worker" : miss.length ? `It has no key for ${list(miss.map(nice))}.` : `Sends to ${list((home.services.worker.providers ?? []).map(nice))}. Only this process holds the keys.` }];
  return (
    <div className="grid gap-4 md:gap-6">
      {run ? <RunCard run={run} home={home} /> : <Card><CardHeader><CardTitle className="text-lg">No run is open</CardTitle><CardDescription>{home.runs.length ? `Everything you asked for is finished. New photos wait for the next run${home.auto ? ", which starts by itself" : ""}.` : "A run sorts libraries, scores photos, labels occasions and writes titles. You see the price before anything is sent."}</CardDescription><CardAction><PlanOne /></CardAction></CardHeader></Card>}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Tile name="Images" value={crowd && short(sum("images")!)} more={reach ? `${short(reach.sorted)} of them sorted` : crowd && `in ${count(crowd.filter((c) => c.images > 0).length, "library", "libraries")}`} /><Tile name="Trips found" value={crowd && num(sum("trips")!)} more="shared ones count for each person" />
        <Tile name="Photos scored" value={crowd && num(sum("scored")!)} more={reach ? reach.n.to_send ? `${num(reach.n.to_send)} more to send` : "all that are worth sending" : "the best frame of each view"} />{home.money.manager ? <Tile name="Left in the budget" value={usd(home.money.left)} more={`${usd(home.spent)} of ${usd(home.budget)} spent${run?.state === "sending" && run.limit !== null ? `. The run may still use ${usd(Math.max(0, Math.min(run.limit - run.spent, home.money.left)))}` : ""}`} /> : <Tile name="Your credits" value={usd(home.money.left)} more={home.money.trips !== null ? `enough for about ${count(home.money.trips, "trip")}` : `${usd(home.money.given)} given so far`} />}
      </div>
      {reach ? <Whole r={reach} run={run} /> : <Skeleton className="h-56" />}
      <div className="grid gap-4 md:gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2"><CardHeader><CardTitle>Spending</CardTitle><CardDescription>The last 14 days, by step</CardDescription><CardAction><Button asChild variant="ghost" size="sm"><Link href="/costs">Costs<ArrowRight /></Link></Button></CardAction></CardHeader>
          <CardContent>{usage ? <Daily rows={usage.rows} days={14} /> : <Skeleton className="h-64" />}{home.money.manager ? <><Progress value={Math.min(100, (100 * home.spent) / (home.budget || 1))} className="mt-4" aria-label="Spent of the budget" /><p className="mt-2 text-xs text-muted-foreground">{usd(home.spent)} of {usd(home.budget)}. Nothing is sent once the budget is reached.</p></> : <p className="mt-2 text-xs text-muted-foreground">What you started yourself.</p>}</CardContent></Card>
        <div className="grid content-start gap-4 md:gap-6">
          <Card><CardHeader><CardTitle>Waiting for you</CardTitle></CardHeader><CardContent className="grid gap-1">{!waits ? <Skeleton className="h-16" /> : todo.length ? todo.map((t) => <Link key={t.to} href={t.to} className="-mx-2 flex items-center gap-2 rounded-md px-2 py-2 text-sm hover:bg-muted">{t.say}<ArrowRight className="ml-auto size-4 text-muted-foreground" /></Link>) : <p className="text-sm text-muted-foreground">Nothing.</p>}</CardContent></Card>
          <Card><CardHeader><CardTitle>Behind this page</CardTitle></CardHeader><CardContent className="grid gap-3">{process.map((x) => <div key={x.name} className="flex gap-3 text-sm">{x.ok ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-good" /> : <CircleX className="mt-0.5 size-4 shrink-0 text-destructive" />}<div><b className="font-medium">{x.name}</b> {x.ok ? "is running" : "needs attention"}<p className="text-muted-foreground">{x.say}</p></div></div>)}</CardContent></Card>
        </div>
      </div>
      <Card><CardHeader><CardTitle>Images over time</CardTitle><CardDescription>Whose they are, or how far Almanac is with them. By year or month, for everybody or one person.</CardDescription></CardHeader>
        <CardContent>{crowd ? <Crowd crowd={crowd} /> : <Skeleton className="h-52" />}
          {!!copied && <p className="mt-3 max-w-prose text-sm text-muted-foreground">{num(copied)} photos have the wrong date in Immich: the day their file was copied. Here {num(copied - undated)} of them count in the year their name or folder gives; for {num(undated)} nothing tells. None of them is in a trip until the date is right.</p>}</CardContent></Card>
    </div>
  );
}
