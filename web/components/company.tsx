"use client";
import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { ArrowRight, Check, Loader2, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Photo } from "@/components/bits";
import { Gallery } from "@/components/gallery";
import { PHONE } from "@/components/viewer";
import { Add, type Contact } from "@/components/readers";
import { later, post, tell } from "@/lib/api";
import { count, list } from "@/lib/format";
import { cn } from "@/lib/utils";

export type Piece = { owner: string; person: string; of: string; name: string; photos?: number; sure?: boolean };
export type Row = { person: string; owner: string; name: string; photos: number; also: Piece[]; trips: { id: string; title: string; day: string }[]; contact?: string | null; albums?: number; user?: string; of?: string; may?: boolean };
export type Company = { people: Row[]; accounts: Row[]; unnamed: Row[]; loose: Loose[]; contacts: Contact[]; same: boolean; asks: Asked[]; open: boolean; asked: string[]; names: { kept: number; gone: number; back: number } };
/** Faces of which Immich made no person, those alike together. on: the photo of each. */
export type Loose = { face: string; faces: string[]; on: string[]; photos: number; of: string; may: boolean; like: { owner: string; person: string; name: string } | null };
/** What the page now holds; null: something did not work, so ask again. */
export type Put = (c: Company | null) => void;
export type Asked = { mine: boolean; by: string; for: string[]; faces: (Piece & { hidden: boolean })[] };
/** Everybody recognised on this person's trips. */
export const useCompany = () => useSWR<Company, Error>("company", () => post<Company>("company"), { revalidateOnFocus: false });
/** The page about somebody: by their account, or by a face of theirs. */
export const about = (x: { person: string; user?: string | null }) => `/person?id=${x.user ?? x.person}`;
const SEND = [["yes", "Always chosen"], ["ask", "Ask me"], ["no", "Never"]] as const;

export const round = "size-14 shrink-0 rounded-full object-cover";

/** Which faces are this person: those joined already, those that look alike, and any other to pick by hand. */
export function Same({ x, all, put }: { x: Row; all: Row[]; put: Put }) {
  const face = [x.owner, x.person], key = ["alike", ...face, x.also.length];
  const { data, mutate } = useSWR<{ alike: Piece[] }, Error>(key, () => post<{ alike: Piece[] }>("company", { face }), { revalidateOnFocus: false });
  const [busy, setBusy] = useState(false), [find, setFind] = useState("");
  const say = async (body: object, text: string) => { setBusy(true); const r = await tell<Company>("company", { face, ...body }); setBusy(false); if (r) { put(r); void mutate(); setFind(""); toast.success(wait(r) ?? text); } };
  // A face that was answered is gone at once, and the next one can be answered while this one is saved.
  const [gone, setGone] = useState<string[]>([]), alike = (data?.alike ?? []).filter((p) => !gone.includes(p.person));
  const quick = (p: Piece, body: object, text: string) => { setGone((g) => [...g, p.person]); later<Company>("company", { face, ...body }, (r, last) => { if (r) toast.success(wait(r) ?? text); else setGone((g) => g.filter((q) => q !== p.person)); if (last) { put(r); void mutate(); } }); };
  const typed = find.trim().toLowerCase(), hits = typed ? all.filter((r) => r.person !== x.person && r.name.toLowerCase().includes(typed)).slice(0, 8) : [];
  const line = (p: Piece, buttons: React.ReactNode, below: string) => <li key={`${p.owner}${p.person}`} className="flex items-center gap-3"><Photo src={`/api/seen/${p.person}.jpg`} alt="" className={round} /><span className="grid flex-1"><span className="font-medium">{p.name || "No name"}</span><span className="text-muted-foreground">{below}</span></span>{buttons}</li>;
  return (
    <div className="grid gap-4 border-t pt-4">
      {x.also.length > 0 && <div className="grid gap-2"><p className="font-medium">Held for one person</p><ul className="grid max-h-64 gap-2 overflow-y-auto">{x.also.map((p) => line(p,
        p.person !== x.person && <Button size="sm" variant="ghost" disabled={busy} onClick={() => say({ not: x.also.filter((o) => o.person !== p.person).map((o) => [o.owner, o.person]), face: [p.owner, p.person] }, "Kept apart from now on.")}><X />Somebody else</Button>,
        `${p.of ? `In ${p.of}’s library` : "In another library"}${p.photos ? `, ${count(p.photos, "photo")}` : ""}`))}</ul></div>}
      {alike.length > 0 && <div className="grid gap-2"><p className="font-medium">Is this the same person?</p><ul className="grid gap-2">{alike.map((p) => line(p,
        <span className="flex gap-1"><Button size="sm" variant="outline" onClick={() => quick(p, { with: [p.owner, p.person] }, "Linked. Both are one person now.")}><Check />Yes</Button><Button size="sm" variant="ghost" onClick={() => quick(p, { not: [[p.owner, p.person]] }, "Kept apart from now on.")}>No</Button></span>,
        `${p.of ? `In ${p.of}’s library, ` : ""}${p.sure ? "looks very alike" : "looks somewhat alike"}`))}</ul></div>}
      <div className="grid gap-2"><label htmlFor="same" className="font-medium">Link to somebody else</label><Input id="same" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Type the name they have elsewhere" className="sm:max-w-xs" />
        {hits.length > 0 && <ul className="grid max-h-64 gap-2 overflow-y-auto">{hits.map((r) => line({ owner: r.owner, person: r.person, of: "", name: r.name }, <Button size="sm" variant="outline" disabled={busy} onClick={() => say({ with: [r.owner, r.person] }, "Linked. Both are one person now.")}><Check />Same person</Button>, count(r.trips.length, "trip")))}</ul>}
        {typed && !hits.length && <p className="text-muted-foreground">Nobody on your trips has a name like that.</p>}</div>
    </div>);
}

/** What to say when a join waits for somebody. */
export const wait = (r: unknown) => { const who = (r as Company).asked; return who?.length ? `${list(who)} ${who.length === 1 ? "is" : "are"} asked first. The faces are joined after a yes.` : null; };

/** One person: where they were, their address, and whether they are offered albums. */
export function Person({ x, contacts, done, close, all, put }: { x: Row; contacts: Contact[]; done: () => void; close: () => void; all: Row[]; put: Put }) {
  const c = contacts.find((k) => k.id === x.contact), [change, setChange] = useState(false), [busy, setBusy] = useState(false);
  const say = async (body: object, text: string) => { setBusy(true); const r = await tell("contact", body); setBusy(false); if (r) { done(); toast.success(text); } };
  return (
    <DialogContent className={cn("max-h-[92dvh] overflow-y-auto sm:max-w-xl", PHONE)}>
      <DialogHeader><div className="flex items-center gap-4"><Photo src={`/api/seen/${x.person}.jpg`} alt="" className="size-20 rounded-full object-cover" /><div className="grid gap-1"><DialogTitle>{x.name}</DialogTitle><DialogDescription>{count(x.photos, "photo")} on {count(x.trips.length, "trip")} with you</DialogDescription><Link href={about(x)} className="inline-flex items-center gap-1 text-sm underline underline-offset-4">Photos, trips and people<ArrowRight className="size-3.5" /></Link></div></div></DialogHeader>
      <div className="grid gap-5 text-sm">
        {!x.user && (c && !change ? <div className="grid gap-3">
          <p className="flex flex-wrap items-center gap-2"><span className="flex-1">{c.email}</span><Button size="sm" variant="outline" onClick={() => setChange(true)}>Change</Button><Button size="sm" variant="ghost" disabled={busy} onClick={() => say({ forget: c.id }, "The address is deleted, and links made for it end.")}>Delete</Button></p>
          <div className="grid gap-1.5"><p className="font-medium">Send them albums of trips they were on?</p><ToggleGroup type="single" variant="outline" size="sm" value={c.send} onValueChange={(send) => send && void say({ id: c.id, send }, "Saved.")} aria-label={`Send albums to ${x.name}`} className="justify-start">{SEND.map(([k, n]) => <ToggleGroupItem key={k} value={k} className="px-3">{n}</ToggleGroupItem>)}</ToggleGroup>
            <p className="text-muted-foreground">{{ yes: "On each trip they were on, they are chosen already. You still see the mail and press Send.", ask: "They are shown on each trip they were on, and you choose.", no: "They are not suggested on any trip." }[c.send]}</p></div>
        </div> : <Change x={x} c={c} contacts={contacts} done={() => { setChange(false); done(); }} cancel={() => (c ? setChange(false) : close())} />)}
        <Same x={x} all={all} put={put} />
        <div className="grid gap-1.5 border-t pt-4"><p className="font-medium">Trips</p><ul className="grid gap-1">{x.trips.map((t) => <li key={t.id} className="flex gap-3"><span className="w-24 shrink-0 text-muted-foreground tabular-nums">{new Date(`${t.day}T12:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}</span><Link href={`/trips?id=${t.id}`} className="underline-offset-4 hover:underline">{t.title || "A trip without a title yet"}</Link></li>)}</ul></div>
      </div>
    </DialogContent>);
}

function Change({ x, c, contacts, done, cancel }: { x: Row; c?: Contact; contacts: Contact[]; done: () => void; cancel: () => void }) {
  const [email, setEmail] = useState(c?.email ?? ""), [busy, setBusy] = useState(false);
  if (!c) return <Add contacts={contacts} start={x} add={() => undefined} done={done} />;
  return <form className="flex flex-wrap gap-2" onSubmit={async (e) => { e.preventDefault(); setBusy(true); const r = await tell("contact", { id: c.id, name: c.name, email, owner: x.owner, person: x.person }); setBusy(false); if (r) done(); }}>
    <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} aria-label="Mail address" className="sm:max-w-xs" /><Button size="sm" disabled={busy || !email.includes("@")}>{busy && <Loader2 className="animate-spin" />}Save</Button><Button type="button" size="sm" variant="ghost" onClick={cancel}>Cancel</Button></form>;
}

/** A face without a name: who it is, and where they get albums, in one go. */
export function Unknown({ x, all, contacts, put, sent, close }: { x: Row; all: Row[]; contacts: Contact[]; put: Put; sent: (person: string, there: boolean) => void; close: () => void }) {
  const { data } = useSWR<{ photos: { id: string; face: string | null }[] }, Error>(["with", x.person], () => post<{ photos: { id: string; face: string | null }[] }>("photos", { faces: [x.person], look: true }), { revalidateOnFocus: false });
  const [text, setText] = useState(""), [email, setEmail] = useState(""), [other, setOther] = useState(false), typed = text.trim().toLowerCase();
  const twin = typed ? all.find((r) => r.person !== x.person && r.name.toLowerCase() === typed) : undefined, joins = twin && !other, has = joins && (twin.user ? "account" : contacts.find((c) => c.id === twin.contact)?.email);
  // The face is gone from the list at once, and comes back if it did not work.
  const save = () => {
    sent(x.person, false); close();
    later<Company>("company", { face: [x.owner, x.person], name: text, ...(email.trim() && !has && { email }), ...(twin && { with: [twin.owner, twin.person], other }) }, (r, last) => {
      if (r) toast.success(wait(r) ?? (joins ? `Joined with ${twin.name}. Both are one person now.` : `Saved. This is ${text.trim()} from now on.`)); else sent(x.person, true);
      if (last) put(r);
    });
  };
  return (
    <DialogContent className={cn("max-h-[92dvh] overflow-y-auto sm:max-w-2xl", PHONE)}>
      <DialogHeader><div className="flex items-center gap-4"><div className="grid gap-1 pr-10"><DialogTitle>Who is this?</DialogTitle><DialogDescription>{x.of ? `Recognised in ${x.of}’s library` : "Recognised in your library"}{data ? `, ${count(data.photos.length, "photo")}${data.photos.length >= 120 ? " or more" : ""}` : ""}</DialogDescription></div></div></DialogHeader>
      <Gallery looks={data?.photos.map((p) => ({ photo: p.id, face: p.face }))} />
      {x.may === false ? <p className="text-sm text-muted-foreground">Only {x.of} can give this face a name: faces in that library are not named by others.</p> : <form className="grid gap-3 text-sm" onSubmit={(e) => { e.preventDefault(); if (text.trim()) save(); }}>
        <div className="grid gap-3 sm:grid-cols-2"><div className="grid gap-1.5"><Label htmlFor="who-name">Name</Label><Input id="who-name" value={text} autoComplete="off" maxLength={60} list="who-known" onChange={(e) => { setText(e.target.value); setOther(false); }} /><datalist id="who-known">{[...new Set(all.map((r) => r.name))].map((n) => <option key={n} value={n} />)}</datalist></div>
          {!has && <div className="grid gap-1.5"><Label htmlFor="who-mail">Mail address, if you like</Label><Input id="who-mail" type="email" value={email} autoComplete="off" onChange={(e) => setEmail(e.target.value)} /></div>}</div>
        {twin && <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3"><Photo src={`/api/seen/${twin.person}.jpg`} alt="" className={round} /><label htmlFor="who-twin" className="min-w-48 flex-1"><span className="font-medium">The same person as this {twin.name}</span><span className="block text-muted-foreground">On {count(twin.trips.length, "trip")} with you{has === "account" ? ", and with an account here" : has ? `, reached at ${has}` : ""}. Switch it off if this is somebody else with the same name.</span></label><Switch id="who-twin" checked={!other} onCheckedChange={(v) => setOther(!v)} /></div>}
        <p className="text-xs text-muted-foreground">{x.of ? `The name also goes into ${x.of}’s Immich if they let others join faces and have not named this face. It gives nobody an album by itself.` : "The name is also written into your Immich, if your key may change names there."} With an address, you can send them albums of trips they were on. Nothing is sent now.</p>
        <div className="flex gap-2"><Button size="sm" disabled={!text.trim() || (!!email.trim() && !email.includes("@"))}><Check />{joins ? "Save and join" : "Save"}</Button><Button type="button" size="sm" variant="ghost" onClick={close}>Not now</Button></div></form>}
      <Same x={x} all={all} put={put} />
    </DialogContent>);
}
