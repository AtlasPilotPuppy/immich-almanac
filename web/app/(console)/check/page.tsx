"use client";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, Layers, Loader2, RefreshCw } from "lucide-react";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Intro, Loading, Nothing, Photo } from "@/components/bits";
import { tell, useApi } from "@/lib/api";
import { count, num } from "@/lib/format";
import { useMe, type Health } from "@/lib/site";
import { cn } from "@/lib/utils";

type Stacks = { shots: number; bursts: number; frames: number; on: boolean; with_bursts: boolean; made: number; working: boolean; problem: string | null };
const pct = (x: number | null) => (x === null ? "–" : `${Math.round(x * 100)}%`);
/** A share as a short bar with its number, so that weak years stand out without colour alone. */
const Share = ({ x, low }: { x: number | null; low: number }) => <span className="flex items-center justify-end gap-2"><span className="h-1.5 w-14 overflow-hidden rounded-full bg-muted max-sm:hidden"><span className={cn("block h-full rounded-full", (x ?? 1) < low ? "bg-warn" : "bg-primary")} style={{ width: pct(x ?? 0) }} /></span><span className={cn("w-9 text-right", x !== null && x < low && "font-medium text-warn")}>{pct(x)}</span></span>;

function Repeated() {
  const { data: r, mutate } = useApi<Stacks>("stacks", { refreshInterval: (d) => (d?.working ? 5000 : 0) }), [busy, setBusy] = useState(false);
  if (!r || (!r.shots && !r.bursts)) return null;
  const ask = async (body: object) => { setBusy(true); const n = await tell<Stacks>("stacks", body); if (n) await mutate(n, false); setBusy(false); };
  return (
    <Card><CardHeader><CardTitle>The same picture several times</CardTitle><CardDescription className="max-w-prose">Albums and models get one of each. You can also stack them in Immich: the best one on top, the others behind it. Stacks you made yourself stay as they are, no photo is deleted, and you can undo it here.</CardDescription></CardHeader>
      <CardContent className="grid gap-3 text-sm sm:grid-cols-2">{r.shots > 0 && <p><b className="block text-2xl font-semibold">{num(r.shots)}</b>saved both as RAW and as a finished picture</p>}{r.bursts > 0 && <p><b className="block text-2xl font-semibold">{num(r.bursts)}</b>taken several times, {num(r.frames)} photos in all</p>}{r.on && <p className="text-muted-foreground sm:col-span-2">{num(r.made)} stacked in Immich so far.{r.working && ` Still working.${r.problem ? ` Waiting: ${r.problem}.` : ""}`}</p>}</CardContent>
      <CardFooter className="flex flex-wrap gap-2">{r.bursts > 0 && !r.with_bursts && <Button variant="outline" disabled={busy} onClick={() => ask({ on: true, bursts: true })}><Layers />{r.on ? "Stack repeated pictures too" : "Stack all of them in Immich"}</Button>}{!r.on && r.shots > 0 && <Button variant="outline" disabled={busy} onClick={() => ask({ on: true })}>Only RAW and finished picture</Button>}
        {r.on && <AlertDialog><AlertDialogTrigger asChild><Button variant="outline" disabled={busy}>Take the stacks apart</Button></AlertDialogTrigger><AlertDialogContent><AlertDialogHeader><AlertDialogTitle>Take apart the stacks Almanac made?</AlertDialogTitle><AlertDialogDescription>Stacks you changed since stay. No photo is deleted.</AlertDialogDescription></AlertDialogHeader><AlertDialogFooter><AlertDialogCancel>Keep them</AlertDialogCancel><AlertDialogAction onClick={() => ask({ on: false })}>Take apart</AlertDialogAction></AlertDialogFooter></AlertDialogContent></AlertDialog>}</CardFooter></Card>
  );
}

export default function Check() {
  const { data: me, mutate } = useMe(), [busy, setBusy] = useState(false);
  if (!me) return <Loading tall />;
  const h = me.health, again = <Button variant="outline" size="sm" disabled={busy} onClick={async () => { setBusy(true); const n = await tell<Health>("health"); if (n) await mutate({ ...me, health: n }, false); setBusy(false); }}>{busy ? <Loader2 className="animate-spin" /> : <RefreshCw />}{busy ? "Checking" : "Check again"}</Button>;
  if (!h) return <Nothing><p>Your library was not checked yet.</p>{again}</Nothing>;
  return (
    <div className="grid gap-4 md:gap-6">
      <Intro>How ready your library is. Better places and names give better trips, titles and albums. The check is free, and nothing leaves the server.</Intro>
      <Card><CardHeader><CardTitle>Worth doing first</CardTitle><CardDescription>In Immich, or on your phone.</CardDescription><CardAction>{again}</CardAction></CardHeader><CardContent>{h.advice.length ? <ol className="grid gap-4 md:grid-cols-2">{h.advice.map((a) => <li key={a.what} className="border-l-2 border-primary/40 pl-3 text-sm"><b className="font-medium">{a.what}</b><p className="mt-0.5 text-muted-foreground">{a.do}</p></li>)}</ol> : <p className="text-sm">Nothing important is missing.</p>}</CardContent></Card>
      <Card><CardHeader><CardTitle>Year by year</CardTitle><CardDescription>{count(h.photos, "photo")}. “After filling gaps” borrows the place from a photo taken within half an hour. Received pictures, screens and papers stay out of trips.</CardDescription></CardHeader>
        <CardContent><Table><TableHeader><TableRow><TableHead>Year</TableHead>{["Photos", "With a place", "After filling gaps", "Camera known", "Received", "Screens, papers"].map((x) => <TableHead key={x} className="text-right">{x}</TableHead>)}</TableRow></TableHeader><TableBody>{h.years.map((y) => <TableRow key={y.period}><TableCell className="font-medium">{y.period}</TableCell><TableCell className="text-right tabular-nums">{num(y.photos)}</TableCell><TableCell className="tabular-nums"><Share x={y.place} low={0.3} /></TableCell><TableCell className="tabular-nums"><Share x={y.place_after_filling} low={0.4} /></TableCell><TableCell className="tabular-nums"><Share x={y.camera} low={0.5} /></TableCell><TableCell className="text-right tabular-nums">{num(y.received)}</TableCell><TableCell className="text-right tabular-nums">{num(y.screenshots)}</TableCell></TableRow>)}</TableBody></Table></CardContent></Card>
      <Card><CardHeader><CardTitle>People</CardTitle><CardDescription>You have named {count(h.people.named, "person", "people")}. {pct(h.people.photos_with_a_name)} of your {num(h.people.photos_with_faces)} photos with faces show somebody you named.</CardDescription></CardHeader>
        {h.people.name_next.length > 0 && <CardContent className="grid gap-3"><p className="text-sm">Naming these people in Immich helps most:</p><ul className="flex flex-wrap gap-4">{h.people.name_next.map((x) => <li key={x.person} className="grid w-20 justify-items-center gap-1 text-center text-xs text-muted-foreground"><Photo src={`/api/people/${x.person}.jpg`} alt="Somebody without a name" className="size-20 rounded-full object-cover" />{count(x.photos, "photo")}</li>)}</ul></CardContent>}</Card>
      <Repeated />
      <Button asChild variant="outline" className="justify-self-start"><Link href="/you">About you<ArrowRight /></Link></Button>
    </div>
  );
}
