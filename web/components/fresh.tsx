"use client";
import { useEffect, useRef, useState } from "react";
import { Check, Eye, EyeOff, Loader2, RefreshCw } from "lucide-react";
import useSWR, { useSWRConfig } from "swr";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Judge, type Held } from "@/components/judge";
import { get, post, tell } from "@/lib/api";
import { count, num } from "@/lib/format";
import type { Me, Progress, Trip } from "@/lib/site";

/** Sorts what is in Immich now into this trip, and says what came of it. Free. */
export function useFresh(t: Trip, reload: () => Promise<Trip[] | undefined>) {
  const [on, setOn] = useState(false), here = useRef(true), all = useSWRConfig().mutate;
  useEffect(() => { here.current = true; return () => { here.current = false; }; }, []);
  const go = async () => {
    setOn(true);
    let p = await tell<Progress>("build", { trip: t.id });
    if (!p) return setOn(false);
    while (p.build === "running" && here.current) { await new Promise((r) => setTimeout(r, 2000)); p = await get<Progress>("progress").catch(() => p!); }
    if (!here.current) return;
    if (p.build === "failed") { setOn(false); return void toast.error("The photos could not be sorted. Please try again."); }
    const now = (await reload())?.find((x) => x.id === t.id);
    await all((k) => Array.isArray(k) && k[1] === t.id); // its photos, people and what is held back
    if (!here.current) return;
    setOn(false);
    if (!now) return;
    const more = now.photos - t.photos;
    toast.success(more > 0 ? `${count(more, "new photo")}. ${num(now.chosen)} are picked for the album now.` : "Nothing new for this trip.");
  };
  return { on, go };
}

export const Refresh = ({ on, go }: { on: boolean; go: () => void }) => (
  <Button size="sm" variant="outline" disabled={on} onClick={go}>{on ? <Loader2 className="animate-spin" /> : <RefreshCw />}{on ? "Looking in Immich" : "Look for new photos"}</Button>
);

/** What the privacy check, or a person, keeps out of this trip, shown where somebody misses it. */
export function HeldHere({ t, me, fresh }: { t: Trip; me: Me; fresh: { on: boolean; go: () => Promise<unknown> } }) {
  const { data: h, mutate } = useSWR<Held, Error>(["held", t.id], () => post<Held>("held", { trip: t.id }), { revalidateOnFocus: false });
  const [show, setShow] = useState(false), [said, setSaid] = useState<string[] | null>(null), [busy, setBusy] = useState(false);
  if (!h?.photos.length) return null;
  const n = h.piles.all, kept = h.photos.filter((x) => x.kept).map((x) => x.id), open = h.photos.length - kept.length, on = said ?? kept, fine = h.photos.filter((x) => !on.includes(x.id)).map((x) => x.id), keep = on.filter((i) => !kept.includes(i));
  const save = async () => { setBusy(true); const r = await tell<{ done: number }>("review", { fine, keep }); setBusy(false); if (!r) return; setSaid(null); await mutate(); if (fine.length) await fresh.go(); };
  return (
    <Card id="held" className="scroll-mt-20"><CardHeader><CardTitle className="flex items-center gap-2"><EyeOff className={open ? "size-4 text-warn" : "size-4 text-muted-foreground"} />{count(n, "photo")} from these days {n === 1 ? "is" : "are"} {open ? "held back" : "private"}</CardTitle>
      <CardDescription className="max-w-prose">{open ? "A check on this server thinks they may be private, so they are in no album and are sent nowhere. It is wrong often, above all with children at home. Your word counts." : "You kept them private, so they are in no album and are sent nowhere."}{open > 0 && kept.length > 0 && ` ${num(kept.length)} you kept private yourself.`}</CardDescription></CardHeader>
      <CardContent className="grid gap-4">
        {!show ? <Button className="justify-self-start" variant="outline" onClick={() => setShow(true)}><Eye />Look at {n === 1 ? "it" : "them"}</Button> : <>
          <p className="text-sm text-muted-foreground">Tap the photos that should stay private. What you say of a pile counts for all in it.{n > h.photos.length ? ` These are the first ${num(h.photos.length)}.` : ""}</p>
          <Judge photos={h.photos} on={on} set={setSaid} mark="Stays private" why={false} />
          <div className="flex flex-wrap items-center gap-3"><Button disabled={busy || fresh.on || !(fine.length || keep.length)} onClick={save}>{busy || fresh.on ? <Loader2 className="animate-spin" /> : <Check />}{fine.length ? `${fine.length === 1 ? "This one is" : `These ${num(fine.length)} are`} fine${on.length ? `, ${num(on.length)} private` : ""}` : "Keep them private"}</Button>
            <Button variant="ghost" onClick={() => { setShow(false); setSaid(null); }}>Not now</Button>{fine.length > 0 && me.scoring.to.length > 0 && <span className="min-w-52 flex-1 text-xs text-muted-foreground">They can go into albums then, and small copies to the models with a later run.</span>}</div></>}
      </CardContent></Card>
  );
}
