"use client";
import { useState } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Pools } from "@/components/credits";
import { tell, useApi, useHome, type Home, type Person } from "@/lib/api";
import { from, list, num } from "@/lib/format";
import { useMe, type Me } from "@/lib/site";

export default function People() {
  const { data: home, mutate } = useHome(), { data: me, mutate: mine } = useMe(), { data: crowd } = useApi<Person[]>("people"), [busy, setBusy] = useState("");
  if (!home || !crowd) return <div className="grid gap-4"><Skeleton className="h-96" /></div>;
  const a = home.access, name = (i: string) => crowd.find((c) => c.id === i)?.name ?? "Somebody who has left";
  const allow = async (c: Person, yes: boolean) => { setBusy(c.id); const h = await tell<Home>("access", { user: c.id, yes }); if (h) { await mutate(h, false); toast.success(yes ? `${c.name} can sign in now.` : `${c.name} is signed out and has no access.`); } setBusy(""); };
  const add = async (c: Person, on: boolean) => { setBusy(`add${c.id}`); const m = await tell<Me>("adding", { user: c.id, on }); if (m) { await mine(m, false); toast.success(on ? `${c.name}’s photos of trips with others are added from the next look on.` : `${c.name}’s photos are out of the trips of others.`); } setBusy(""); };
  return (
    <div className="grid gap-4 md:gap-6">
      <Card><CardHeader><CardTitle>Libraries</CardTitle><CardDescription>How far each one is. You see numbers here, never pictures of others.</CardDescription></CardHeader>
        <CardContent><Table><TableHeader><TableRow><TableHead>Name</TableHead>{["Images", "Kept", "Trips", "Scored", "Labelled"].map((h) => <TableHead key={h} className="text-right">{h}</TableHead>)}<TableHead>Sorted</TableHead><TableHead>Cloud</TableHead></TableRow></TableHeader>
          <TableBody>{crowd.map((c) => <TableRow key={c.id}><TableCell className="font-medium">{c.name}</TableCell>{[c.images, c.kept, c.trips, c.scored, c.labelled].map((n, i) => <TableCell key={i} className="text-right tabular-nums">{num(n)}</TableCell>)}<TableCell>{c.sorted ? `Since ${from(c.since ?? home.recent)}` : "Not yet"}</TableCell><TableCell><Badge variant={c.cloud ? "secondary" : "outline"}>{c.cloud ? "Yes" : "No"}{c.said ? "" : ", by default"}</Badge></TableCell></TableRow>)}</TableBody></Table>
          <p className="mt-3 text-xs text-muted-foreground">Kept: what is left once received pictures, papers, private ones and repeated frames are out. Labelled: occasions.</p></CardContent></Card>
      <Pools home={home} />
      {a && <Card><CardHeader><CardTitle>Who may use this page</CardTitle><CardDescription className="max-w-prose">They sign in the way they sign in to Immich. Looking, choosing, rating and naming are free for everybody here; what a model does is paid with credits. Photos stay as they are in Immich: each person sees only what they can open there.</CardDescription></CardHeader>
        <CardContent>{a.first === home.user ? <ul className="grid gap-x-10 sm:grid-cols-2">{crowd.filter((c) => c.id !== a.first).map((c) => <li key={c.id} className="flex items-center justify-between gap-4 border-b py-3 text-sm"><label htmlFor={`may-${c.id}`}>{c.name}</label><Switch id={`may-${c.id}`} checked={a.allowed.includes(c.id)} disabled={busy === c.id} onCheckedChange={(v) => allow(c, v)} /></li>)}</ul> : <p className="text-sm">{list(a.allowed.map(name))}. {name(a.first)} can let others in.</p>}</CardContent></Card>}
      {me && <Card><CardHeader><CardTitle>Whose trip photos are added by themselves</CardTitle><CardDescription className="max-w-prose">When they were on a trip with others, their photos of it count for everybody who was there, and go into the shared album of the trip, added with their own Immich key. Never photos held back as private. Each person can change this for themselves under About you, and their own choice wins.</CardDescription></CardHeader>
        <CardContent className="grid gap-3">{me.admin ? <ul className="grid gap-x-10 sm:grid-cols-2">{crowd.map((c) => { const on = me.adding.includes(c.id), chosen = me.everyone.auto_add.includes(c.id); return <li key={c.id} className="flex items-center justify-between gap-4 border-b py-3 text-sm"><label htmlFor={`add-${c.id}`}>{c.name}{on !== chosen && <span className="block text-xs text-muted-foreground">{on ? "Said yes themselves" : "Said no themselves"}</span>}</label><Switch id={`add-${c.id}`} checked={on} disabled={busy === `add${c.id}` || on !== chosen} onCheckedChange={(v) => add(c, v)} /></li>; })}</ul> : <p className="text-sm">{me.adding.length ? list(me.adding.map(name)) : "Nobody"}. An admin of Immich can change this, and everybody for themselves.</p>}</CardContent></Card>}
    </div>
  );
}
