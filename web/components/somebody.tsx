"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import useSWR from "swr";
import { ArrowRight, Check, ChevronLeft, ChevronRight, ExternalLink, Loader2, Mail, MailPlus, Pencil, UsersRound } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Loading, Photo } from "@/components/bits";
import type { Friend, Journey } from "@/components/ties";
import type { Loose, Piece } from "@/components/company";
import { Gallery, type Look } from "@/components/gallery";
import { between } from "@/components/journeys";
import { Naming, useWhoChanged } from "@/components/on-photo";
import type { Contact } from "@/components/readers";
import { Shots } from "@/components/shots";
import { PHONE, Viewer } from "@/components/viewer";
import { post, tell } from "@/lib/api";
import { count, from, num } from "@/lib/format";
import { cn } from "@/lib/utils";

export type Told = {
  id: string; person: string; owner: string; name: string; user: string | null; you: boolean; also: Piece[]; contact: string | null; contacts: Contact[]; immich: string | null; map: boolean; hand: [string, string] | null;
  count: number; together: number | null; first: string | null; last: string | null; years: Record<string, number>; trips: Journey[]; people: Friend[];
  places: { name: string; country: string; photos: number; days: number }[]; best: { id: string; owner: string; day: string }[];
  written: { id: string; trip: string; at: string | null; title: string; text: string; photo: string }[];
};
export const usePerson = (id: string | null) => useSWR<Told, Error>(id && ["person", id], () => post<Told>("person", { id }), { revalidateOnFocus: false });

/** What was written about occasions with somebody in the photos. */
export function Memories({ p, open }: { p: Told; open: (photo: string) => void }) {
  return <div className="grid gap-6 md:grid-cols-2">{p.written.map((w) => <article key={w.id} className="grid grid-cols-[6rem_1fr] items-start gap-4 sm:grid-cols-[7rem_1fr]"><button type="button" onClick={() => open(w.photo)} aria-label="Open large" className="overflow-hidden rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring"><Photo src={`/api/spot/${w.photo}.jpg`} alt="" className="block aspect-square w-full object-cover" /></button>
    <div className="grid gap-1 text-sm">{w.at && <p className="text-xs text-muted-foreground">{from(w.at.slice(0, 10))}</p>}{w.title && <h3 className="font-medium">{w.title}</h3>}<p className="line-clamp-5 leading-relaxed">{w.text}</p><Link href={`/trips?id=${w.trip}`} className="inline-flex items-center gap-1 py-1 text-xs underline underline-offset-4">The trip<ArrowRight className="size-3" /></Link></div></article>)}</div>;
}

/** The trips somebody was on. */
export const TripList = ({ p, here }: { p: Told; here?: string }) => (
  <ul className="grid gap-3 sm:grid-cols-2">{p.trips.map((t) => <li key={t.id}><Link href={`/trips?id=${t.id}`} aria-current={t.id === here || undefined} className="flex items-center gap-3 rounded-lg border p-2 text-sm outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring aria-current:border-primary">{t.picture ? <Photo src={`/api/spot/${t.picture}.jpg`} alt="" className="size-14 shrink-0 rounded-md object-cover" /> : <span className="size-14 shrink-0 rounded-md bg-muted" />}<span className="grid"><span className="line-clamp-2 font-medium">{t.title || between(t.first, t.last)}</span><span className="text-xs text-muted-foreground">{t.title && `${between(t.first, t.last)}, `}{t.photos ? `in ${count(t.photos, "photo")}` : "behind the camera"}</span></span></Link></li>)}</ul>);

/** Another name for somebody only Almanac knows. */
export function Rename({ p, done }: { p: Told; done: () => void }) {
  const [text, setText] = useState(p.name), [busy, setBusy] = useState(false), changed = useWhoChanged();
  return <form className="flex flex-wrap gap-2" onSubmit={async (e) => { e.preventDefault(); setBusy(true); const r = await tell("who", { rename: p.hand, name: text }); setBusy(false); if (r) { changed(); done(); toast.success("Saved."); } }}><Input value={text} onChange={(e) => setText(e.target.value)} maxLength={60} aria-label="Name" className="w-48" /><Button size="sm" disabled={busy || !text.trim() || text.trim() === p.name}>{busy ? <Loader2 className="animate-spin" /> : <Check />}Save</Button><Button type="button" size="sm" variant="ghost" onClick={done}>Cancel</Button></form>;
}

/** Somebody, over the page one is on: their photos here and elsewhere, the trips, and what was written. */
export function Somebody({ id, trip, here, names, go, close, edit }: { id: string; trip?: string; here?: number; names: Record<string, string>; go?: (by: number) => void; close: () => void; edit?: () => void }) {
  const { data: p, error } = usePerson(id), [tab, setTab] = useState(trip ? "here" : "all"), [big, setBig] = useState<string | null>(null), [rename, setRename] = useState(false);
  const first = p?.you ? "you" : p?.name.split(" ")[0], mail = p?.contacts.find((c) => c.id === p.contact), whole = useMemo(() => ({ faces: [id] }), [id]), some = useMemo(() => ({ faces: [id], trip }), [id, trip]);
  return (
    <Dialog open onOpenChange={(o) => !o && close()}><DialogContent className={cn("flex max-h-[92dvh] flex-col gap-4 overflow-y-auto sm:h-[86dvh] sm:max-w-3xl sm:p-6", PHONE)}>
      <DialogHeader><div className="flex items-start gap-4 pr-10"><Photo eager src={`/api/seen/${p?.person ?? id}.jpg`} alt="" className="size-20 shrink-0 rounded-full object-cover sm:size-28" />
        <div className="grid min-w-0 gap-2"><div className="grid gap-1"><DialogTitle className="text-xl leading-tight">{p ? (p.you ? "You" : p.name || "Somebody without a name") : "One moment"}</DialogTitle><DialogDescription>{p ? <>{here ? `${count(here, "photo")} on this trip, ` : ""}{num(p.count)} in all{p.first && p.last ? (p.first.slice(0, 10) === p.last.slice(0, 10) ? `, on ${from(p.first)}` : `, from ${from(p.first)} to ${from(p.last)}`) : ""}. {p.together ? `You are both in ${num(p.together)}.` : ""}</> : "Looking for their photos"}</DialogDescription></div>
          {p && (rename ? <Rename p={p} done={() => setRename(false)} /> : <div className="flex flex-wrap gap-2"><Button asChild size="sm"><Link href={`/person?id=${p.id}`}>Whole page<ArrowRight /></Link></Button>
            {!p.you && edit && <Button size="sm" variant="outline" onClick={edit}>{p.user ? <UsersRound /> : mail ? <Mail /> : <MailPlus />}{p.user ? "Joined faces" : mail ? "Address and faces" : "Add an address"}</Button>}
            {p.hand && <Button size="sm" variant="outline" onClick={() => setRename(true)}><Pencil />Rename</Button>}
            {p.immich && <Button asChild size="sm" variant="outline"><a href={p.immich} target="_blank" rel="noreferrer"><ExternalLink />In Immich</a></Button>}</div>)}</div></div></DialogHeader>
      {error ? <p className="text-sm text-warn">{error.message}</p> : !p ? <Loading /> : <Tabs value={tab} onValueChange={setTab} className="min-w-0 gap-4">
        <TabsList className="h-auto max-w-full justify-start overflow-x-auto">{trip && <TabsTrigger value="here">This trip</TabsTrigger>}<TabsTrigger value="all">All photos</TabsTrigger>{p.trips.length > 0 && <TabsTrigger value="trips">Trips <span className="text-muted-foreground tabular-nums">{p.trips.length}</span></TabsTrigger>}{p.written.length > 0 && <TabsTrigger value="said">Memories <span className="text-muted-foreground tabular-nums">{p.written.length}</span></TabsTrigger>}</TabsList>
        {trip && <TabsContent value="here"><Shots ask={some} names={names} faces trip={trip} empty={`No photo of ${first} on this trip that you can open.`} /></TabsContent>}
        <TabsContent value="all"><Shots ask={whole} names={names} faces trip={trip} /></TabsContent>
        <TabsContent value="trips"><TripList p={p} here={trip} /></TabsContent>
        <TabsContent value="said"><Memories p={p} open={setBig} /></TabsContent></Tabs>}
      {go && <div className="sticky -bottom-4 -mx-4 mt-auto -mb-4 flex justify-between border-t bg-popover px-4 py-2 sm:-bottom-6 sm:-mx-6 sm:-mb-6 sm:px-6"><Button variant="ghost" onClick={() => go(-1)}><ChevronLeft />Back</Button><Button variant="ghost" onClick={() => go(1)}>Next person<ChevronRight /></Button></div>}
      {big && <Viewer src={`/api/spotted/${big}.jpg`} alt="The photo in large" close={() => setBig(null)} />}
    </DialogContent></Dialog>);
}

/** A face of which Immich made no person: who it is, with their address. Each photo of the set can be taken out first. */
export function Nobody({ x, trip, close }: { x: Loose; trip: string; close: () => void }) {
  const [looks, setLooks] = useState<Look[]>(x.faces.map((face, i) => ({ face, photo: x.on[i] }))), [no, setNo] = useState(false), [busy, setBusy] = useState(false), changed = useWhoChanged(), faces = looks.map((l) => l.face);
  const yes = async () => { setBusy(true); const r = await tell("who", { trip, faces, with: [x.like!.owner, x.like!.person] }); setBusy(false); if (r) { changed(); toast.success(`Saved. This is ${x.like!.name}.`); close(); } };
  return (
    <DialogContent className={cn("max-h-[92dvh] overflow-y-auto sm:max-w-2xl", PHONE)}>
      <DialogHeader className="pr-10"><DialogTitle>Who is this?</DialogTitle><DialogDescription>{count(x.photos, "photo")}{x.of ? ` by ${x.of.split(" ")[0]}` : ""}. Too few for Immich to tell who it is by itself. With a name they become a person there, and it recognises them on new photos.</DialogDescription></DialogHeader>
      <Gallery looks={looks} drop={(l) => setLooks(looks.filter((k) => k !== l))} />
      {!x.may ? <p className="text-sm text-muted-foreground">Only {x.of ? x.of.split(" ")[0] : "whose photos these are"} can say who this is.</p> : x.like && !no ? <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><Photo src={`/api/seen/${x.like.person}.jpg`} alt="" className="size-14 rounded-full object-cover" /><p className="min-w-40 flex-1 font-medium">Is it {x.like.name}?</p><div className="flex gap-2"><Button size="sm" disabled={busy} onClick={yes}>{busy ? <Loader2 className="animate-spin" /> : <Check />}Yes</Button><Button size="sm" variant="ghost" onClick={() => setNo(true)}>No</Button></div></div>
        : <Naming body={{ trip, faces }} say="Name" done={close} cancel={close} />}
    </DialogContent>);
}
