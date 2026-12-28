"use client";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, Loader2, Send } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Bar, Intro, Loading, Nothing, Tile } from "@/components/bits";
import { Warn } from "@/components/run";
import { Left } from "@/components/credits";
import { tell, useHome } from "@/lib/api";
import { count, list, nice, num, usd } from "@/lib/format";
import { root, useMe, useSheets, useTitles, waiting, type Sheet } from "@/lib/site";

export default function Look() {
  const { data: me } = useMe(), { data: all } = useTitles(), { data: sheets, mutate } = useSheets(), { data: home } = useHome();
  const [chosen, setChosen] = useState<string | null>(null), [hold, setHold] = useState<string[]>([]), [busy, setBusy] = useState(false);
  if (!me || !all || !sheets || !home) return <Loading tall />;
  const wait = waiting(sheets), of = (id: string | null) => all.find((t) => t.id === id);
  if (!wait.length) return <Nothing><p>No contact sheet is waiting for you.</p><Button asChild variant="outline"><Link href="/trips">Trips<ArrowRight /></Link></Button></Nothing>;
  // One whole trip at a time, its parts together, so that a yes covers only what is on the screen.
  const trips = new Map<string, number>(); wait.forEach((s) => { const k = root(all, s.trip); trips.set(k, (trips.get(k) ?? 0) + 1); });
  const now = chosen && (chosen === "all" || trips.has(chosen === "none" ? "" : chosen)) ? chosen : [...trips.keys()][0] || "none", left = now === "all" ? wait : wait.filter((s) => (root(all, s.trip) || "none") === now);
  const parts = new Map<string, Sheet[]>(); left.forEach((s) => parts.set(s.trip ?? "", [...(parts.get(s.trip ?? "") ?? []), s]));
  const stay = left.filter((s) => hold.includes(s.id)), go = left.filter((s) => !hold.includes(s.id)), flip = (ids: string[], on: boolean) => setHold(on ? [...new Set([...hold, ...ids])] : hold.filter((x) => !ids.includes(x)));
  const send = async () => { setBusy(true); const r = await tell<{ queued: number }>("look", { to: me.providers, allow: Object.fromEntries(go.map((s) => [s.id, s.sha])), refuse: stay.map((s) => s.id) }); if (r) { setHold([]); setChosen(null); await mutate(); scrollTo(0, 0); toast.success(`${count(go.length, "contact sheet")} allowed.`); } setBusy(false); };
  const say = (s: Sheet) => [me.names[s.owner], s.at, s.towns[0]].filter(Boolean).join(" · ");
  return (
    <div className="grid gap-4 md:gap-6">
      <Intro>Each picture below is a contact sheet: up to 12 small photos of one occasion, exactly as it would be sent. Received pictures, screenshots, documents, photos of a screen and what looks private are left out already, but the filter can miss something. Click every sheet that should stay here.</Intro>
      <p className="max-w-prose text-sm text-muted-foreground">They go to {list(me.providers.map(nice))}, with the date, the place and your own tag names. For captions, the same pictures and a few single ones are sent with the time, light, weather, {me.signs_level === "all" ? "words on signs" : "harmless words on signs"} and {me.names_level === "names" ? "first names of the people recognised" : "people as P1 and P2, without names"}. You choose this under <Link href="/you" className="underline underline-offset-4">About you</Link>.</p>
      {me.alerts.length > 0 && !me.profile.done && <Warn>You have not told Almanac about yourself yet. Doing that <Link href="/you" className="underline underline-offset-4">first</Link> gives better answers for the same money.</Warn>}
      <div className="flex flex-wrap items-center gap-3"><Select value={now} onValueChange={(v) => { setChosen(v); setHold([]); }}><SelectTrigger aria-label="Trip" className="w-full sm:w-md"><SelectValue /></SelectTrigger><SelectContent>{[...trips].map(([k, n]) => <SelectItem key={k} value={k || "none"}>{of(k)?.title ?? "Other occasions"} ({n})</SelectItem>)}{trips.size > 1 && <SelectItem value="all">All of them ({wait.length})</SelectItem>}</SelectContent></Select><span className="text-sm text-muted-foreground">Your yes covers only what is shown here.</span></div>
      {[...parts].map(([k, l]) => { const t = of(k), every = l.every((s) => hold.includes(s.id)); return (
        <Card key={k}><CardHeader><CardTitle>{t?.title ?? "Other occasions"}</CardTitle><CardDescription>{count(l.length, "occasion")} {l.length === 1 ? "waits" : "wait"} for you{t?.looked_at ? `. ${num(t.looked_at)} of this trip ${t.looked_at === 1 ? "was" : "were"} looked at before` : ""}.</CardDescription><CardAction><Button variant="outline" size="sm" onClick={() => flip(l.map((s) => s.id), !every)}>{every ? "Allow these again" : "Keep all of these here"}</Button></CardAction></CardHeader>
          <CardContent className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{l.map((s) => <Tile key={s.id} src={`/api/sheets/${s.id}.jpg?${s.sha.slice(0, 8)}`} alt={`Contact sheet: ${say(s)}`} on={hold.includes(s.id)} mark="Stays here" note={say(s)} onClick={() => flip([s.id], !hold.includes(s.id))} />)}</CardContent></Card>); })}
      <Bar><Button disabled={busy} onClick={send}>{busy ? <Loader2 className="animate-spin" /> : <Send />}{go.length ? `Allow ${count(go.length, "sheet")}` : `Keep ${count(stay.length, "sheet")} here`}{go.length > 0 && stay.length > 0 && `, keep ${num(stay.length)} here`}</Button>
        {go.length > 0 && <span className="text-sm text-muted-foreground">To label them costs {usd(go.length * me.routes[me.route].usd)}. <Left p={home.money} /></span>}</Bar>
    </div>
  );
}
