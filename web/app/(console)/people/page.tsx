"use client";
import { useState } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { tell, useApi, useHome, type Home, type Person } from "@/lib/api";
import { from, list, num } from "@/lib/format";

export default function People() {
  const { data: home, mutate } = useHome(), { data: crowd } = useApi<Person[]>("people"), [busy, setBusy] = useState("");
  if (!home || !crowd) return <div className="grid gap-4"><Skeleton className="h-96" /></div>;
  const a = home.access, name = (i: string) => crowd.find((c) => c.id === i)?.name ?? "Somebody who has left";
  const allow = async (c: Person, yes: boolean) => { setBusy(c.id); const h = await tell<Home>("access", { user: c.id, yes }); if (h) { await mutate(h, false); toast.success(yes ? `${c.name} can sign in now.` : `${c.name} is signed out and has no access.`); } setBusy(""); };
  return (
    <div className="grid gap-4 md:gap-6">
      <Card><CardHeader><CardTitle>Libraries</CardTitle><CardDescription>How far each one is. You see numbers here, never pictures of others.</CardDescription></CardHeader>
        <CardContent><Table><TableHeader><TableRow><TableHead>Name</TableHead>{["Images", "Kept", "Trips", "Scored", "Labelled"].map((h) => <TableHead key={h} className="text-right">{h}</TableHead>)}<TableHead>Sorted</TableHead><TableHead>Cloud</TableHead></TableRow></TableHeader>
          <TableBody>{crowd.map((c) => <TableRow key={c.id}><TableCell className="font-medium">{c.name}</TableCell>{[c.images, c.kept, c.trips, c.scored, c.labelled].map((n, i) => <TableCell key={i} className="text-right tabular-nums">{num(n)}</TableCell>)}<TableCell>{c.sorted ? `Since ${from(c.since ?? home.recent)}` : "Not yet"}</TableCell><TableCell><Badge variant={c.cloud ? "secondary" : "outline"}>{c.cloud ? "Yes" : "No"}{c.said ? "" : ", by default"}</Badge></TableCell></TableRow>)}</TableBody></Table>
          <p className="mt-3 text-xs text-muted-foreground">Kept: what is left once received pictures, papers, private ones and repeated frames are out. Labelled: occasions.</p></CardContent></Card>
      {a && <Card><CardHeader><CardTitle>Who may use this page</CardTitle><CardDescription className="max-w-prose">They sign in the way they sign in to Immich. Everybody here can do the same: start runs that cost money, change the settings, and see these numbers. Photos stay as they are in Immich: each person sees only what they can open there.</CardDescription></CardHeader>
        <CardContent>{a.first === home.user ? <ul className="grid gap-x-10 sm:grid-cols-2">{crowd.filter((c) => c.id !== a.first).map((c) => <li key={c.id} className="flex items-center justify-between gap-4 border-b py-3 text-sm"><label htmlFor={`may-${c.id}`}>{c.name}</label><Switch id={`may-${c.id}`} checked={a.allowed.includes(c.id)} disabled={busy === c.id} onCheckedChange={(v) => allow(c, v)} /></li>)}</ul> : <p className="text-sm">{list(a.allowed.map(name))}. {name(a.first)} can let others in.</p>}</CardContent></Card>}
    </div>
  );
}
