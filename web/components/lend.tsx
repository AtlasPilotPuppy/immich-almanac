"use client";
import { useState } from "react";
import useSWR from "swr";
import { ImagePlus, Loader2, Undo2 } from "lucide-react";
import { toast } from "sonner";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { post, tell } from "@/lib/api";
import { count, list } from "@/lib/format";
import type { Me, Trip } from "@/lib/site";

type Lend = { may: boolean; old: boolean; offers: { owner: string; n: number }[]; lent: { id: string; owner: string; n: number; made: boolean; here: boolean; key: boolean }[] };

/** Photos that somebody else took while they were with the people of this trip, and did not share. */
export function Lend({ trip, me, changed }: { trip: Trip; me: Me; changed: () => void }) {
  const { data: d, mutate } = useSWR<Lend, Error>(["lend", trip.id], () => post<Lend>("lend", { trip: trip.id }), { revalidateOnFocus: false }), [busy, setBusy] = useState("");
  if (!d || (!d.offers.length && !d.lent.length)) return null;
  const name = (o: string) => me.names[o] ?? "Somebody", with_ = list(trip.members.map((m) => (m === me.user ? "you" : me.names[m])));
  const act = async (key: string, body: object, said: string) => { setBusy(key); if (await tell("lend", body)) { toast.success(said); await mutate(); changed(); } setBusy(""); };
  return (
    <Card><CardHeader><CardTitle>Photos others took with you</CardTitle><CardDescription>Taken at the same time and place, but not shared with everybody on this trip. Photos that look private are not counted and never used.</CardDescription></CardHeader>
      <CardContent className="grid gap-3 text-sm">
        {d.lent.map((x) => <div key={x.id} className="flex flex-wrap items-center gap-3 rounded-lg border p-3"><p className="min-w-52 flex-1"><b className="font-medium">{count(x.n, "photo")} by {name(x.owner)}</b> <span className="text-muted-foreground">{x.made ? "are in a shared album in Immich." : x.here ? "count here, because you were on this trip together. There is no album of them in Immich." : `are used here. ${!d.old && x.key ? `The shared album is on its way into ${name(x.owner)}’s Immich.` : d.old ? "The yes is given. The shared album is made as soon as the worker is restarted: the one that runs is an older version." : `The yes is given. The shared album waits for ${name(x.owner)}’s Immich key.`}`}</span></p>
          {x.here && d.may && <Button size="sm" disabled={!!busy} onClick={() => act(x.owner, { trip: trip.id, owner: x.owner }, `The album is made in ${name(x.owner)}’s Immich.`)}>{busy === x.owner ? <Loader2 className="animate-spin" /> : <ImagePlus />}Make a shared album</Button>}
          <Button size="sm" variant="outline" disabled={!!busy} onClick={() => act(x.id, { trip: trip.id, back: x.id }, "Taken back.")}>{busy === x.id ? <Loader2 className="animate-spin" /> : <Undo2 />}Take back</Button></div>)}
        {d.offers.map((x) => <div key={x.owner} className="flex flex-wrap items-center gap-3 rounded-lg border p-3"><p className="min-w-52 flex-1"><b className="font-medium">{name(x.owner)} took {count(x.n, "photo")} with you.</b>{!d.may && <span className="text-muted-foreground"> Ask {name(x.owner)} to put them into an album in Immich that is shared with {with_}. They come in with the next update.</span>}</p>
          {d.may && <AlertDialog><AlertDialogTrigger asChild><Button size="sm" disabled={!!busy}>{busy === x.owner ? <Loader2 className="animate-spin" /> : <ImagePlus />}Use them</Button></AlertDialogTrigger>
            <AlertDialogContent><AlertDialogHeader><AlertDialogTitle>Use {count(x.n, "photo")} by {name(x.owner)}?</AlertDialogTitle><AlertDialogDescription>You say yes for {name(x.owner)}. Almanac makes an album with them in {name(x.owner)}’s Immich and shares it with {with_}. You can take it back here at any time.</AlertDialogDescription></AlertDialogHeader>
              <AlertDialogFooter><AlertDialogCancel>Cancel</AlertDialogCancel><AlertDialogAction onClick={() => act(x.owner, { trip: trip.id, owner: x.owner }, "They are part of the trip now.")}>Use them</AlertDialogAction></AlertDialogFooter></AlertDialogContent></AlertDialog>}</div>)}
      </CardContent></Card>
  );
}
