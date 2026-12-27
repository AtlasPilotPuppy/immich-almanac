"use client";
import { useEffect, useMemo, useState } from "react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Intro, Loading } from "@/components/bits";
import { around, MapView, type Box, type Dot } from "@/components/map";
import { Shots } from "@/components/shots";
import { post } from "@/lib/api";
import { count, num } from "@/lib/format";

type Spots = { points: [number, number, number][]; photos: number; without: number; people: string[]; years: number[]; names: Record<string, string>; map: boolean };

export default function Page() {
  const [all, setAll] = useState<Spots | null>(null), [some, setSome] = useState<Spots | null>(null), [bad, setBad] = useState("");
  const [who, setWho] = useState<string[]>([]), [since, setSince] = useState("first"), [until, setUntil] = useState("last"), [box, setBox] = useState<Box | null>(null);
  const body = useMemo(() => ({ ...(who.length && { people: who }), ...(since !== "first" && { from: `${since}-01-01` }), ...(until !== "last" && { to: `${until}-12-31` }) }), [who, since, until]);
  useEffect(() => {
    let old = false;
    post<Spots>("spots", body).then((s) => { if (old) return; setSome(s); setAll((a) => a ?? s); }, (e: Error) => !old && setBad(e.message));
    return () => { old = true; };
  }, [body]);
  const points = useMemo<Dot[]>(() => (some?.points ?? []).map(([lat, lon, n]) => ({ lat, lon, n })), [some]), start = useMemo(() => (all ? around(all.points.map(([lat, lon]) => ({ lat, lon }))) : null), [all]);
  if (bad) return <p className="text-sm text-destructive">{bad}</p>;
  if (!all || !some) return <Loading tall />;
  const year = (id: string, name: string, value: string, set: (v: string) => void, none: [string, string], ok: (y: number) => boolean) => (
    <div className="grid gap-1.5"><Label htmlFor={id}>{name}</Label><Select value={value} onValueChange={set}><SelectTrigger id={id} className="w-36"><SelectValue /></SelectTrigger><SelectContent><SelectItem value={none[0]}>{none[1]}</SelectItem>{all.years.filter(ok).map((y) => <SelectItem key={y} value={String(y)}>{y}</SelectItem>)}</SelectContent></Select></div>);
  return (
    <div className="grid gap-4 md:gap-6">
      <Intro>Every photo you can open in Immich and whose place is known. Photos held back are not here.{!all.map && " No map service is set, so the points stand on a plain ground."}</Intro>
      <div className="flex flex-wrap items-end gap-4">
        {all.people.length > 1 && <div className="grid gap-1.5"><Label>Photos of</Label><ToggleGroup type="multiple" variant="outline" value={who} onValueChange={setWho} aria-label="Whose photos" className="flex-wrap">{all.people.map((p) => <ToggleGroupItem key={p} value={p}>{(all.names[p] ?? "Somebody").split(" ")[0]}</ToggleGroupItem>)}</ToggleGroup></div>}
        {year("since", "From", since, setSince, ["first", "The beginning"], (y) => until === "last" || y <= +until)}{year("until", "Until", until, setUntil, ["last", "Now"], (y) => since === "first" || y >= +since)}
        <p className="pb-2 text-sm text-muted-foreground" aria-live="polite">{count(some.photos, "photo")} on the map{some.without > 0 && `, ${num(some.without)} more without a place`}</p>
      </div>
      <MapView base={all.map} points={points} join fit={start} view={setBox} className="h-[55vh] min-h-80" />
      <Card><CardHeader><CardTitle>In this view</CardTitle><CardDescription>Move or zoom the map, and the photos follow.</CardDescription></CardHeader><CardContent>{box && <Shots ask={{ ...body, box }} names={all.names} empty="No photos in this part of the map." />}</CardContent></Card>
    </div>
  );
}
