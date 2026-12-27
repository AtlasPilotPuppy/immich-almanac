"use client";
import { useState } from "react";
import { CircleAlert, CircleCheck, DatabaseBackup, KeyRound, Loader2, RotateCcw, Timer, UserRound, Wallet } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Intro, Loading } from "@/components/bits";
import { tell, useApi, useHome } from "@/lib/api";
import { list, num, when } from "@/lib/format";

type Group = { kind: string; what: string; state: "waiting" | "running" | "failed"; needs: "nothing" | "time" | "key" | "money" | "person" | "look"; say: string; n: number; since: string; who: string[]; error: string | null; again: boolean };
type Queue = { groups: Group[]; backup: { hours: number; ok: boolean; size?: string; kept?: number } | null };
const ICON = { nothing: Loader2, time: Timer, key: KeyRound, money: Wallet, person: UserRound, look: CircleAlert };
const PARTS = [["failed", "Did not work"], ["waiting", "Waiting"], ["running", "Being worked on"]] as const;

function Backup({ b }: { b: Queue["backup"] }) {
  const old = !!b && b.hours > 26, bad = !b || !b.ok || old;
  return (
    <Card><CardHeader><CardTitle className="flex items-center gap-2"><DatabaseBackup className="size-4" />Backup of Almanac&apos;s database</CardTitle>
      <CardDescription>{!b ? "No nightly backup has been made yet. It is part of Almanac's own database." : !b.ok ? "The last one failed. Its log says why: docker logs almanac-backup-1" : `${b.hours < 1 ? "Less than an hour" : `${Math.round(b.hours)} hours`} old, ${b.size}, and restored once to see that it can be.${b.kept ? ` The last ${b.kept} are kept.` : ""}`}</CardDescription>
      <CardAction><Badge variant={bad ? "outline" : "secondary"}>{bad ? <><CircleAlert />{b ? "Look at it" : "None yet"}</> : <><CircleCheck />Fine</>}</Badge></CardAction></CardHeader></Card>
  );
}

export default function Page() {
  const { data: q, mutate } = useApi<Queue>("queue", { refreshInterval: 5000 }), { data: home } = useHome(), [busy, setBusy] = useState("");
  if (!q || !home) return <Loading tall />;
  const again = async (g: Group) => { setBusy(g.kind + g.say); const r = await tell<Queue>("again", { kind: g.kind, state: g.state }); if (r) await mutate(r, false); setBusy(""); };
  const off = (["runner", "worker"] as const).filter((s) => !home.services[s].ok);
  return (
    <div className="grid gap-4 md:gap-6">
      <Intro>Everything Almanac still has to do. It is kept in the database, so nothing is lost when the server restarts: whatever was in the middle of something is taken up again.</Intro>
      {off.length > 0 && <Card className="border-warn/50"><CardHeader><CardTitle className="flex items-center gap-2"><CircleAlert className="size-4 text-warn" />{off.length > 1 ? "Two programs are not running" : `The ${off[0]} is not running`}</CardTitle><CardDescription>{off.includes("runner") ? "The runner sorts photos and looks for changes. " : ""}{off.includes("worker") ? "The worker asks the models and makes albums. " : ""}Until then this waits, and nothing is lost.</CardDescription></CardHeader></Card>}
      {!q.groups.length && <Card><CardContent className="grid place-items-center gap-3 py-10 text-center text-sm text-muted-foreground"><CircleCheck className="size-6" />Nothing is waiting and nothing failed.</CardContent></Card>}
      {PARTS.map(([state, title]) => { const groups = q.groups.filter((g) => g.state === state); return groups.length > 0 && (
        <Card key={state}><CardHeader><CardTitle>{title}</CardTitle></CardHeader><CardContent><ul className="grid gap-3">{groups.map((g) => { const Icon = ICON[g.needs]; return (
          <li key={g.kind + g.say} className="flex flex-wrap items-start gap-3 rounded-lg border p-3"><Icon className={`mt-0.5 size-4 shrink-0 ${state === "running" ? "animate-spin" : ""} ${g.needs === "look" ? "text-warn" : "text-muted-foreground"}`} />
            <div className="min-w-0 flex-1 basis-60"><p className="font-medium">{g.what} <span className="font-normal text-muted-foreground tabular-nums">{num(g.n)}</span></p>
              <p className="text-sm text-muted-foreground">{g.say}{g.who.length > 0 && ` For ${list(g.who)}.`}{state !== "running" && ` Since ${when(g.since)}.`}</p>
              {g.error && <p className="mt-1 font-mono text-xs break-words text-muted-foreground">{g.error}</p>}
              {state === "failed" && !g.again && <p className="mt-1 text-xs text-muted-foreground">Its run has ended. The next one takes this up again and shows the price first.</p>}</div>
            {g.again && <Button variant="outline" size="sm" disabled={!!busy} onClick={() => again(g)}>{busy === g.kind + g.say ? <Loader2 className="animate-spin" /> : <RotateCcw />}{state === "failed" ? "Try again" : "Try now"}</Button>}</li>); })}</ul></CardContent></Card>); })}
      <Backup b={q.backup} />
    </div>
  );
}
