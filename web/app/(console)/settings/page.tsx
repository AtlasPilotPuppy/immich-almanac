"use client";
import Link from "next/link";
import { useState } from "react";
import { Check, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Columns } from "@/components/charts";
import { Intro, Loading, Pick } from "@/components/bits";
import { Warn } from "@/components/run";
import { tell, useApi, useHome, type Home, type Person } from "@/lib/api";
import { always, from, inside, list, nice, num, usd } from "@/lib/format";
import { useMe, type Everyone, type Me } from "@/lib/site";

const ALL = "1900-01-01", today = () => new Date().toISOString().slice(0, 10);
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

function Save({ off, busy, onClick }: { off: boolean; busy: boolean; onClick: () => void }) { return <Button disabled={off || busy} onClick={onClick}>{busy ? <Loader2 className="animate-spin" /> : <Check />}Save</Button>; }

function Start({ home, crowd, put }: { home: Home; crowd?: Person[]; put: (h: Home) => void }) {
  const [day, setDay] = useState(home.recent), [busy, setBusy] = useState(false), all = always(day), ok = /^\d{4}-\d\d-\d\d$/.test(day) && day <= today();
  const years = new Map<string, number>(); crowd?.forEach((c) => Object.entries(c.years).forEach(([y, n]) => years.set(y, (years.get(y) ?? 0) + n)));
  const l = [...years].sort(), first = Number(l.find(([, n]) => n > 500)?.[0] ?? 0), last = Number(l.at(-1)?.[0] ?? 0), n = ok ? crowd?.reduce((a, c) => a + inside(c.years, day, null), 0) : undefined, whole = crowd?.reduce((a, c) => a + c.images, 0);
  return (
    <Card><CardHeader><CardTitle>Start with photos from</CardTitle><CardDescription className="max-w-prose">Only a line to begin at, so that the first runs stay small. Photos from this day on are sorted and offered for runs first. Older ones can be done at any time, in a run of their own.</CardDescription></CardHeader>
      <CardContent className="grid gap-4"><div className="flex flex-wrap items-center gap-3"><ToggleGroup type="single" variant="outline" value={all ? "all" : "day"} onValueChange={(v) => v && setDay(v === "all" ? ALL : always(home.recent) ? `${new Date().getFullYear() - 4}-01-01` : home.recent)} aria-label="Where to begin"><ToggleGroupItem value="day">A day</ToggleGroupItem><ToggleGroupItem value="all">Everything</ToggleGroupItem></ToggleGroup>
        {!all && <Input type="date" aria-label="First day" value={day} max={today()} onChange={(e) => setDay(e.target.value)} className="w-44" />}{n !== undefined && whole !== undefined && <span className="text-sm text-muted-foreground">About {num(n)} of {num(whole)} images</span>}</div>
        {crowd && last > 0 && <Columns label="images" className="h-36" strong={(y) => ok && y >= day.slice(0, 4)} data={Array.from({ length: Math.max(0, last - first + 1) }, (_, i) => ({ x: String(first + i), n: years.get(String(first + i)) ?? 0 }))} />}
        {ok && day < home.recent && <p className="text-sm text-muted-foreground">The older photos are sorted next, which is free and may take a while.{home.auto && " Work by itself then reaches back to this day too, within its limit for a month."}</p>}
        {ok && day > home.recent && <p className="text-sm text-muted-foreground">Trips before {from(day)} that were found already stay.</p>}</CardContent>
      <CardFooter><Save off={!ok || day === home.recent} busy={busy} onClick={async () => { setBusy(true); const h = await tell<Home>("start", { start: day }); setBusy(false); if (h) { put(h); toast.success(always(day) ? "All photos count from now on." : `It starts with ${from(day)} now.`); } }} /></CardFooter></Card>
  );
}

function Money({ home, put }: { home: Home; put: (h: Home) => void }) {
  const [budget, setBudget] = useState(String(home.budget)), [auto, setAuto] = useState(home.auto), [busy, setBusy] = useState(false), to = list(home.to.map(nice));
  const field = (id: string, value: string, set: (v: string) => void) => <div className="relative w-32"><span className="absolute top-1/2 left-3 -translate-y-1/2 text-sm text-muted-foreground">$</span><Input id={id} type="number" min={0} step={0.01} value={value} onChange={(e) => set(e.target.value)} className="pl-6 tabular-nums" /></div>;
  return (
    <Card><CardHeader><CardTitle>Money</CardTitle><CardDescription>{usd(home.spent)} spent so far. Nothing is sent once the budget is reached.</CardDescription></CardHeader>
      <CardContent className="grid gap-4"><div className="grid gap-1.5"><Label htmlFor="budget">Budget for everything together</Label>{field("budget", budget, setBudget)}</div>
        {+budget < home.spent && <Warn>This is less than what is spent already, so nothing more would be sent.</Warn>}
        <Pick id="auto" about="Off: only runs you start cost anything. On: when enough new photos have come together, a run starts by itself and scores, labels and describes them." control={<Switch id="auto" checked={!!auto} onCheckedChange={(v) => setAuto(v ? { usd: 5, to: home.to, unseen: !home.look_first, since: home.recent } : null)} />}>Work on new photos by itself</Pick>
        {auto && <div className="grid gap-4 border-l-2 pl-4"><div className="grid gap-1.5"><Label htmlFor="monthly">At most in 30 days</Label>{field("monthly", String(auto.usd), (v) => setAuto({ ...auto, usd: +v }))}</div>
          <Pick id="unseen" about={`They go to ${to} at once. Otherwise each one waits under Quick look.`} control={<Switch id="unseen" checked={auto.unseen} onCheckedChange={(unseen) => setAuto({ ...auto, unseen })} />}>Contact sheets go without anybody looking first</Pick></div>}</CardContent>
      <CardFooter><Save off={budget === "" || (+budget === home.budget && same(auto, home.auto))} busy={busy} onClick={async () => { setBusy(true); const h = await tell<Home>("spending", { budget: +budget, auto: auto && { ...auto, to: home.to } }); setBusy(false); if (h) { put(h); toast.success("Saved."); } }} /></CardFooter></Card>
  );
}

function Choose<T extends number | null>({ id, name, about, value, all, say, set }: { id: string; name: string; about: string; value: T; all: T[]; say: (n: T) => string; set: (n: T) => void }) {
  return <div className="grid items-center gap-2 sm:grid-cols-[1fr_16rem]"><div><Label htmlFor={id}>{name}</Label><p className="mt-1 max-w-prose text-xs text-muted-foreground">{about}</p></div><Select value={JSON.stringify(value)} onValueChange={(v) => set(JSON.parse(v))}><SelectTrigger id={id} className="w-full"><SelectValue /></SelectTrigger><SelectContent>{all.map((n) => <SelectItem key={String(n)} value={JSON.stringify(n)}>{say(n)}</SelectItem>)}</SelectContent></Select></div>;
}

function Defaults({ me, put }: { me: Me; put: (m: Me) => void }) {
  const [e, setE] = useState<Everyone>(me.everyone), [busy, setBusy] = useState(false), c = e.choices, set = (x: Partial<Everyone>) => setE({ ...e, ...x }), s = me.scoring, to = list(s.to.map(nice));
  return (
    <Card><CardHeader><CardTitle>Defaults for everybody</CardTitle><CardDescription>What a person chose under <Link href="/you" className="underline underline-offset-4">About you</Link> stands above these. A no to the cloud always holds.</CardDescription></CardHeader>
      <CardContent className="grid gap-5">
        <div className="grid gap-2"><Pick id="everybody" about="Otherwise only for people who have been through About you. Sorting is free, and nothing leaves the server." control={<Switch id="everybody" checked={e.everybody} onCheckedChange={(everybody) => set({ everybody })} />}>Sort every library</Pick>
          <Pick id="cloud" about="Otherwise nothing of a person is sent before they say yes themselves." control={<Switch id="cloud" checked={e.cloud} onCheckedChange={(cloud) => set({ cloud })} />}>The cloud is allowed unless a person says no</Pick>
          {s.to.length > 0 && <Pick id="score" about={`One small copy of the best photo of each view goes to ${to}, with what was measured, the date, place and occasion. About ${usd(s.usd * 1000)} for 1,000 photos. Photos held back are never sent.`} control={<Switch id="score" checked={!!e.score} onCheckedChange={(v) => set({ score: v ? { to: s.to, what: s.what } : null })} />}>Score the trip photos of everybody</Pick>}</div>
        <Choose id="hours" name="Look for new photos" about="How often the server compares with Immich. This is free." value={e.every_hours} all={c.hours} say={(n) => `Every ${n} hours`} set={(every_hours) => set({ every_hours })} />
        {s.to.length > 0 && <><Choose id="least" name="Send new photos" about="Many at once cost less each, because the question stays the same and is only paid in full once. Counted over everybody." value={e.least} all={c.least} say={(n) => (n === null ? `Once it pays off (${s.least} photos)` : n === 1 ? "As soon as there are any" : `Once there are ${n}`)} set={(least) => set({ least })} />
          <Choose id="longest" name="But wait no longer than" about="After this time a small number goes too." value={e.longest} all={c.longest} say={(n) => `${n} days`} set={(longest) => set({ longest })} /></>}
        <Choose id="keys" name="Key pictures of a trip" about="Each gets a caption of its own, on special trips by the best and dearest writer. You can also set the number for one trip, on its page." value={e.keys} all={c.keys} say={(n) => ({ 0: "None", 0.5: "Half as many", 1: "As many as it is special", 1.5: "Half as many again", 2: "Twice as many" })[n] ?? String(n)} set={(keys) => set({ keys })} /></CardContent>
      <CardFooter><Save off={same(e, me.everyone)} busy={busy} onClick={async () => { setBusy(true); const m = await tell<Me>("everyone", e); setBusy(false); if (m) { put(m); toast.success("Saved."); } }} /></CardFooter></Card>
  );
}

export default function Page() {
  const { data: home, mutate } = useHome(), { data: me, mutate: mine } = useMe(), { data: crowd } = useApi<Person[]>("people");
  if (!home || !me) return <Loading tall />;
  const put = (h: Home) => void mutate(h, false);
  return (
    <div className="grid gap-4 md:gap-6">
      <Intro>These settings count for everybody on this server. What concerns only you is under About you.</Intro>
      <Start key={home.recent} home={home} crowd={crowd} put={put} />
      <Money key={JSON.stringify([home.budget, home.auto])} home={home} put={put} />
      <Defaults key={JSON.stringify(me.everyone)} me={me} put={(m) => { void mine(m, false); void mutate(); }} />
    </div>
  );
}
