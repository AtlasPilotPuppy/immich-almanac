"use client";
import Link from "next/link";
import { useRef, useState } from "react";
import useSWR from "swr";
import { Loader2, PenLine, Plane } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import { Pick } from "@/components/bits";
import { Warn } from "@/components/run";
import { AskFor, Left, Waiting } from "@/components/credits";
import { post, tell, type Purse } from "@/lib/api";
import { count, usd } from "@/lib/format";
import type { Trip } from "@/lib/site";

/** What it means that a trip is not over. */
export const StillGoing = () => (
  <p className="flex items-start gap-2 rounded-lg border p-3 text-sm"><Plane className="mt-0.5 size-4 shrink-0 text-primary" /><span><b className="font-medium">Still travelling.</b> <span className="text-muted-foreground">New photos join this trip until everybody is home, or until there were none for 3 days. Then it gets its title, text and key pictures.</span></span></p>
);

/** The album takes in new photos by itself while the trip goes on. set: before there is an album, only a choice for when it is made. */
export function Follows({ t, on, set, done }: { t: Trip; on: boolean; set?: (on: boolean) => void; done: (t: Partial<Trip>) => void }) {
  const [busy, setBusy] = useState(false);
  const say = async (v: boolean) => { if (set) return set(v); setBusy(true); const r = await tell<{ trip: Trip }>("live", { trip: t.id, on: v }); setBusy(false); if (r) { done(r.trip); toast.success(v ? "New photos are added by themselves now." : "The album stays as it is."); } };
  return (
    <Pick id="live" about={t.open ? `Each look for new photos adds the best ones, without asking again${t.members.length > 1 ? ". Everybody in the album sees them at once" : ""}. When the trip is over, the album is chosen once more as a whole and gets its final title and text.` : "The trip is over. The album is chosen once more as a whole as soon as the words about it are written, and then stays as it is."}
      control={<Switch id="live" checked={on} disabled={busy} onCheckedChange={say} />}>Keep adding photos while you travel</Pick>
  );
}

type Words = { at: string | null; early: boolean; waits: number; asked: { id: number; usd: number } | null; missing?: number; usd?: number; unlabelled?: number } & Partial<Purse>;

/** Captions of one trip, when somebody wants them now instead of with a later run. */
export function Writing({ t, changed }: { t: Trip; changed: () => void }) {
  const asked = useRef(false), { data: w, mutate } = useSWR<Words, Error>(["writing", t.id], () => post<Words>("writing", { trip: t.id }), { revalidateOnFocus: false, refreshInterval: (x) => (x?.waits ? 4000 : x?.asked ? 15000 : 0),
    onSuccess: (x) => { if (asked.current && !x.waits) { asked.current = false; changed(); toast.success("The captions are written."); } } });
  const [q, setQ] = useState<Words | null>(null), [busy, setBusy] = useState(false), waits = w?.waits ?? 0;
  const ask = async (go: boolean) => { setBusy(true); const r = await tell<Words>("writing", { trip: t.id, do: go ? "go" : "price" }); setBusy(false); if (!r) return; if (go) { setQ(null); asked.current = r.waits > 0; void mutate(r, false); } else setQ(r); };
  const please = async (note: string) => { const r = await tell<Words>("writing", { trip: t.id, do: "ask", note }); if (r) { setQ(null); asked.current = false; void mutate(r, false); } return !!r; };
  const over = q !== null && !q.short && (q.usd ?? 0) > (q.left ?? 0);
  return (
    <Card><CardHeader><CardTitle>Captions</CardTitle><CardDescription>{!w ? "\u00a0" : !w.at ? "Nobody has written about this trip yet." : `Last written on ${new Date(w.at).toLocaleDateString(undefined, { day: "numeric", month: "long" })}${w.early ? ", while it was still going on" : ""}.`} They come with a run, or right now if you like.</CardDescription></CardHeader>
      <CardContent className="grid gap-3">
        {waits > 0 ? <p className="flex items-center gap-2 text-sm"><Loader2 className="size-4 animate-spin text-primary" />{count(waits, "text")} on the way.</p>
          : w?.asked ? <Waiting asked={w.asked} back={() => void mutate()} />
          : !q ? <Button className="justify-self-start" variant="outline" disabled={busy || !w} onClick={() => ask(false)}>{busy ? <Loader2 className="animate-spin" /> : <PenLine />}{busy ? "Looking what is missing" : "Write them now"}</Button>
            : !q.missing ? <p className="text-sm">{q.unlabelled ? `${count(q.unlabelled, "occasion")} of this trip ${q.unlabelled === 1 ? "has" : "have"} no labels yet, and nothing can be written before that. ` : "Everything is written already."}{q.unlabelled ? <Link href="/runs" className="underline underline-offset-4">Start a run</Link> : null}</p>
              : <><p className="text-sm"><b className="font-medium">{count(q.missing, "text")}, {(q.usd ?? 0) < 0.01 ? "" : "about "}{usd(q.usd ?? 0)}.</b> <span className="text-muted-foreground"><Left p={{ left: q.left ?? 0 }} />{q.unlabelled ? ` ${count(q.unlabelled, "occasion")} without labels ${q.unlabelled === 1 ? "is" : "are"} left out for now.` : ""}</span></p>
                {t.open && <p className="text-sm text-muted-foreground">The trip is not over, so its title, text and key pictures are written again at the end.</p>}
                {over && <Warn>This is more than what is left in the budget.</Warn>}
                <div className="flex flex-wrap gap-2">{q.short ? <AskFor need={q.need ?? 0} what={`the captions of “${t.title}”`} ask={please} /> : <Button disabled={busy || over} onClick={() => ask(true)}>{busy ? <Loader2 className="animate-spin" /> : <PenLine />}Write {q.missing === 1 ? "it" : "them"} for {usd(q.usd ?? 0)}</Button>}<Button variant="ghost" disabled={busy} onClick={() => setQ(null)}>Not now</Button></div></>}
      </CardContent></Card>
  );
}
