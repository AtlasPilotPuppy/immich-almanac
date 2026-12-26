"use client";
import { useState } from "react";
import useSWR from "swr";
import { Loader2, Printer } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Large, Loading, Photo } from "@/components/bits";
import { post, tell } from "@/lib/api";
import { count, list, nice, num, usd } from "@/lib/format";
import { useMe, type Trip } from "@/lib/site";

type For = "print" | "album" | null;
type Picks = { photos: { id: string; chosen: For; why: string[] }[]; change: boolean; unscored: number; scoring: number; paused: number };
const HEADS: [string, For, string, string][] = [["print", "print", "Worth a print", "These are in the album too."], ["album", "album", "In the album", ""], ["out", null, "Stays out", "Not in the album. In Immich they stay as they are."]];
const FIRST = 60;

/** Which photos of a trip go into its album, and why. */
export function Picks({ trip, changed }: { trip: Trip; changed: (chosen: number, prints: number) => void }) {
  const { data: me } = useMe(), { data: p, mutate, error } = useSWR<Picks, Error>(["picks", trip.id], () => post<Picks>("picks", { trip: trip.id }), { revalidateOnFocus: false, refreshInterval: (d) => (d?.scoring ? 15000 : 0) });
  const [big, setBig] = useState<string | null>(null), [many, setMany] = useState(FIRST), [busy, setBusy] = useState(false);
  if (error) return <p className="text-sm text-warn">{error.message}</p>;
  if (!p || !me) return <Loading />;
  const pick = async (id: string, chosen: For) => { if (!(await tell("pick", { photo: id, chosen }))) return; const photos = p.photos.map((x) => (x.id === id ? { ...x, chosen, why: ["You chose it"] } : x)); await mutate({ ...p, photos }, false); changed(photos.filter((x) => x.chosen).length, photos.filter((x) => x.chosen === "print").length); };
  const score = async (body: object) => { setBusy(true); if (await tell("score", { trip: trip.id, ...body })) await mutate(); setBusy(false); };
  const shown = p.photos.find((x) => x.id === big), to = list(me.scoring.to.map(nice));
  return (
    <div className="grid gap-4">
      {p.unscored > 0 && me.scoring.to.length > 0 && <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="min-w-52 flex-1"><b className="font-medium">{count(p.unscored, "photo")} without a score.</b> <span className="text-muted-foreground">So far this server guesses. For a score, a small copy of each goes to {to}, with what was measured, the date, place and occasion{me.scoring.what.endsWith("names") ? ", and first names" : ""}.</span></p><Button variant="outline" disabled={busy} onClick={() => score({ to: me.scoring.to, what: me.scoring.what })}>{busy && <Loader2 className="animate-spin" />}Score them for about {usd(p.unscored * me.scoring.usd)}</Button></div>}
      {p.scoring > 0 && <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="flex-1">{count(p.scoring, "photo")} waiting for a score. The choice follows by itself.</p>{p.change && <Button variant="outline" disabled={busy} onClick={() => score({ stop: true })}>Do not send the rest</Button>}</div>}
      {p.paused > 0 && p.change && <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="flex-1">Somebody you share with stopped the scoring of {count(p.paused, "photo")} of yours, and can start it again.</p><Button variant="outline" disabled={busy} onClick={() => score({ stop: true })}>Only I may start it again</Button></div>}
      <Tabs defaultValue={p.photos.some((x) => x.chosen === "print") ? "print" : "album"} onValueChange={() => setMany(FIRST)}>
        <TabsList>{HEADS.map(([k, v, name]) => <TabsTrigger key={k} value={k}>{name} <span className="text-muted-foreground tabular-nums">{num(p.photos.filter((x) => x.chosen === v).length)}</span></TabsTrigger>)}</TabsList>
        {HEADS.map(([k, v, , note]) => { const all = p.photos.filter((x) => x.chosen === v); return (
          <TabsContent key={k} value={k} className="grid gap-4 pt-2">{note && <p className="text-sm text-muted-foreground">{note}</p>}
            {!all.length && <p className="text-sm text-muted-foreground">None.</p>}
            <ul className="grid grid-cols-2 gap-x-3 gap-y-5 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">{all.slice(0, many).map((x) => <li key={x.id} className="grid content-start gap-1.5"><button type="button" onClick={() => setBig(x.id)} className="overflow-hidden rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring" aria-label="Open large"><Photo src={`/api/tag/${x.id}.jpg`} alt="" className="block aspect-square w-full object-cover transition-transform hover:scale-[1.02]" /></button>
              {p.change && <ToggleGroup type="single" size="sm" variant="outline" value={x.chosen ?? "out"} onValueChange={(n) => n && pick(x.id, n === "out" ? null : (n as For))} aria-label="What it is for" className="w-full"><ToggleGroupItem value="print" className="flex-1" aria-label="Print"><Printer /></ToggleGroupItem><ToggleGroupItem value="album" className="flex-1">Album</ToggleGroupItem><ToggleGroupItem value="out" className="flex-1">Out</ToggleGroupItem></ToggleGroup>}
              <p className="text-xs text-muted-foreground">{x.why.join(", ") || "Nothing stands out"}</p></li>)}</ul>
            {all.length > many && <Button variant="outline" className="justify-self-center" onClick={() => setMany(many + 120)}>Show more ({num(all.length - many)})</Button>}</TabsContent>); })}
      </Tabs>
      <Large src={big && `/api/quality/${big}.jpg`} alt="Photo of this trip" about={shown?.why.join(", ")} close={() => setBig(null)} />
    </div>
  );
}
