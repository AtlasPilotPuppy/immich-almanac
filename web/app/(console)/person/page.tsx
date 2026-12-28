"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import useSWR from "swr";
import { ArrowLeft, ArrowRight, ExternalLink, Mail, MailPlus, MapPin, Pencil, UsersRound, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Loading, Nothing, Photo } from "@/components/bits";
import { Person as Edit, useCompany } from "@/components/company";
import { between } from "@/components/journeys";
import { around, MapView, type Dot } from "@/components/map";
import { Shots, type Asked } from "@/components/shots";
import { Memories, Rename, TripList, usePerson, type Told } from "@/components/somebody";
import { Ties, Ways, type Chosen, type Friend, type Way } from "@/components/ties";
import { Viewer } from "@/components/viewer";
import { post, tell } from "@/lib/api";
import { count, from, num } from "@/lib/format";
import { useMe, type Me } from "@/lib/site";

const NONE: Dot[] = [];
function Where({ p, ask }: { p: Told; ask: Asked }) {
  const { data: dots = NONE } = useSWR<Dot[], Error>(["spots", JSON.stringify(ask)], async () => (await post<{ points: [number, number, number][] }>("spots", ask)).points.map(([lat, lon, n]) => ({ lat, lon, n })), { revalidateOnFocus: false, keepPreviousData: true });
  const fit = useMemo(() => around(dots), [dots]);
  if (!p.places.length) return null;
  return (
    <Card><CardHeader><CardTitle>Where</CardTitle><CardDescription>From photos that say where they were taken</CardDescription></CardHeader><CardContent className="grid gap-4 lg:grid-cols-[1fr_16rem]">
      <MapView base={p.map} points={dots} fit={fit} join className="h-80" />
      <ol className="grid content-start gap-2 text-sm">{p.places.map((x) => <li key={x.name + x.country} className="flex gap-2"><MapPin className="mt-0.5 size-4 shrink-0 text-chart-2" /><span><span className="font-medium">{x.name || x.country}</span>{x.name && <span className="text-muted-foreground">, {x.country}</span>}<span className="block text-xs text-muted-foreground">{count(x.days, "day")}, {count(x.photos, "photo")}</span></span></li>)}</ol></CardContent></Card>);
}

function About({ p, me, again }: { p: Told; me: Me; again: () => void }) {
  const [chosen, choose] = useState<Chosen>({ friend: null, trip: null }), [year, setYear] = useState("all"), [big, setBig] = useState<string | null>(null), [edit, setEdit] = useState(false), [rename, setRename] = useState(false);
  const { data: whole, mutate } = useCompany(), first = p.you ? "you" : p.name.split(" ")[0] || "this person", friend = p.people.find((x) => x.id === chosen.friend), trip = p.trips.find((t) => t.id === chosen.trip), mail = p.contacts.find((c) => c.id === p.contact)?.email;
  const you = p.people.find((x) => x.user === me.user), called = (x: Friend) => (x.user === me.user ? "you" : x.name.split(" ")[0]);
  const ask = useMemo<Asked>(() => ({ faces: [p.id, ...(chosen.friend ? [chosen.friend] : [])], ...(chosen.trip && { trip: chosen.trip }), ...(year !== "all" && { from: `${year}-01-01`, to: `${year}-12-31` }) }), [p.id, chosen, year]);
  const { mutate: renew } = useMe(), show = async (ties: Way) => { void renew({ ...me, ties }, false); if (!(await tell("views", { ties }))) void renew(); };
  const best = p.best.findIndex((b) => b.id === big);
  const row = { ...p, user: p.user ?? undefined, photos: p.count, trips: p.trips.map((t) => ({ id: t.id, title: t.title, day: t.first })) };
  return (
    <div className="grid gap-4 md:gap-6">
      <Button asChild variant="ghost" size="sm" className="justify-self-start"><Link href="/faces"><ArrowLeft />Faces</Link></Button>
      <div className="flex flex-wrap items-center gap-5"><Photo eager src={`/api/seen/${p.person}.jpg`} alt="" className="size-24 rounded-full object-cover" />
        <div className="grid min-w-56 flex-1 gap-1"><h2 className="text-2xl font-semibold">{p.name || "Somebody without a name"}{p.you && <span className="font-normal text-muted-foreground"> (you)</span>}</h2>
          <p className="max-w-prose text-sm text-muted-foreground">{count(p.count, "photo")} you can open{p.first && p.last ? `, from ${from(p.first)} to ${from(p.last)}` : ""}. {count(p.trips.length, "trip")}{p.you ? "" : " with you"}.{p.together ? ` You are both in ${num(p.together)}.` : ""}</p></div>
        <div className="flex flex-wrap gap-2">{p.hand && (rename ? <Rename p={p} done={() => setRename(false)} /> : <Button variant="outline" size="sm" onClick={() => setRename(true)}><Pencil />Rename</Button>)}{!p.you && <Button variant="outline" size="sm" onClick={() => setEdit(true)}>{p.user ? <UsersRound /> : mail ? <Mail /> : <MailPlus />}{p.user ? "Joined faces" : mail ? "Address and faces" : "Add an address"}</Button>}
          {p.immich && <Button asChild variant="outline" size="sm"><a href={p.immich} target="_blank" rel="noreferrer"><ExternalLink />In Immich</a></Button>}</div></div>
      {(p.people.length > 0 || p.trips.length > 0) && <Card><CardHeader className="max-sm:has-data-[slot=card-action]:grid-cols-1"><CardTitle>{p.you ? "You and everybody" : `${p.name.split(" ")[0] || "They"} and everybody`}</CardTitle><CardDescription className="max-w-prose">Who else is in photos with {first}, and on which trips. Choose somebody, a trip, or one of each, and the photos below follow.</CardDescription>{p.people.length > 0 && p.trips.length > 0 && <CardAction className="max-sm:col-start-1 max-sm:row-span-1 max-sm:row-start-3 max-sm:mt-2 max-sm:justify-self-start"><Ways way={me.ties} set={show} /></CardAction>}</CardHeader>
        <CardContent className="grid gap-3"><Ties way={me.ties} people={p.people} trips={p.trips} you={me.user} chosen={chosen} choose={choose} />
          {(friend || trip) && <div className="flex flex-wrap items-center gap-2 rounded-lg border p-3 text-sm" aria-live="polite"><p className="min-w-52 flex-1">{friend && <><b className="font-medium">{friend.user === me.user ? "You" : friend.name}</b>: {count(friend.photos, "photo")} and {count(friend.trips, "trip")} with {first}. </>}{trip && <><b className="font-medium">{trip.title || "A trip"}</b>, {between(trip.first, trip.last)}{trip.took && !p.you ? `. ${p.name.split(" ")[0]} also took photos there` : ""}.</>}</p>
            {friend && <Button asChild size="sm" variant="outline"><Link href={`/person?id=${friend.id}`}>{friend.user === me.user ? "Your page" : `${friend.name.split(" ")[0]}’s page`}<ArrowRight /></Link></Button>}{trip && <Button asChild size="sm" variant="outline"><Link href={`/trips?id=${trip.id}`}>Open the trip<ArrowRight /></Link></Button>}<Button size="sm" variant="ghost" onClick={() => choose({ friend: null, trip: null })}><X />Show all</Button></div>}</CardContent></Card>}
      <Card><CardHeader><CardTitle>Photos of {p.you ? "you" : p.name || "this person"}{friend && ` with ${called(friend)}`}</CardTitle>{trip && <CardDescription>{trip.title || between(trip.first, trip.last)}</CardDescription>}</CardHeader><CardContent className="grid gap-4">
        <div className="flex flex-wrap items-center gap-2">{you && <Button size="sm" variant="outline" aria-pressed={chosen.friend === you.id} className="aria-pressed:border-primary aria-pressed:bg-primary/10" onClick={() => choose({ ...chosen, friend: chosen.friend === you.id ? null : you.id })}>With you</Button>}
          <Select value={year} onValueChange={setYear}><SelectTrigger className="w-44" aria-label="Year"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="all">All years</SelectItem>{Object.entries(p.years).reverse().map(([y, n]) => <SelectItem key={y} value={y}>{y} <span className="text-muted-foreground">{num(n)}</span></SelectItem>)}</SelectContent></Select></div>
        <Shots ask={ask} names={me.names} faces empty="No photo with all of that." /></CardContent></Card>
      {p.best.length > 0 && <Card><CardHeader><CardTitle>The best ones</CardTitle><CardDescription>By quality and by what they express, two of a day at most</CardDescription></CardHeader><CardContent><ul className="grid grid-cols-3 gap-2 sm:grid-cols-4 lg:grid-cols-6">{p.best.map((b) => <li key={b.id}><button type="button" onClick={() => setBig(b.id)} aria-label={`Photo from ${from(b.day)}, open large`} className="block w-full overflow-hidden rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring"><Photo src={`/api/spot/${b.id}.jpg`} alt="" className="block aspect-square w-full object-cover" /></button></li>)}</ul></CardContent></Card>}
      {p.written.length > 0 && <Card><CardHeader><CardTitle>Memories</CardTitle><CardDescription>What was written about occasions with {first} in the photos</CardDescription></CardHeader><CardContent><Memories p={p} open={setBig} /></CardContent></Card>}
      <Where p={p} ask={ask} />
      {p.trips.length > 0 && <Card><CardHeader><CardTitle>{p.you ? "Your trips" : "Trips together"}</CardTitle></CardHeader><CardContent><TripList p={p} /></CardContent></Card>}
      {!p.count && !p.trips.length && <Nothing>No photo of this person that you can open.</Nothing>}
      {big && <Viewer src={`/api/spotted/${big}.jpg`} alt={`Photo of ${p.name || "this person"}`} go={best > -1 ? (n) => setBig(p.best[(best + n + p.best.length) % p.best.length].id) : undefined} at={best > -1 ? `${best + 1} of ${p.best.length}` : undefined} close={() => setBig(null)} />}
      <Dialog open={edit} onOpenChange={setEdit}>{edit && <Edit x={row} contacts={p.contacts} done={() => { again(); void mutate(); }} close={() => setEdit(false)} all={whole ? [...whole.people, ...whole.accounts] : []} put={(c) => { if (c) void mutate(c, false); again(); }} />}</Dialog>
    </div>);
}

function PersonPage() {
  const id = useSearchParams().get("id"), { data: me } = useMe(), { data: p, error, mutate } = usePerson(id);
  if (error || !id) return <Nothing>{error?.message ?? "Choose somebody under Faces."}<Button asChild size="sm" variant="outline"><Link href="/faces">Faces</Link></Button></Nothing>;
  if (!p || !me) return <Loading tall />;
  return <About key={p.id} p={p} me={me} again={() => void mutate()} />;
}

export default function Page() { return <Suspense fallback={<Loading tall />}><PersonPage /></Suspense>; }
