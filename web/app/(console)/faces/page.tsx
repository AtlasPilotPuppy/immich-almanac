"use client";
import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { CircleAlert, Loader2, Undo2 } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Loading, Nothing, Photo } from "@/components/bits";
import { One } from "@/components/faces";
import { Add, FaceButton, type Contact } from "@/components/readers";
import { post, tell } from "@/lib/api";
import { count, num } from "@/lib/format";
import { useMe } from "@/lib/site";

type Row = { person: string; owner: string; name: string; photos: number; trips: { id: string; title: string; day: string }[]; contact?: string | null; albums?: number; user?: string };
type Company = { people: Row[]; accounts: Row[]; unnamed: Row[]; contacts: Contact[]; same: boolean; names: { kept: number; gone: number; back: number } };
const SEND = [["yes", "Always chosen"], ["ask", "Ask me"], ["no", "Never"]] as const;

/** One person: where they were, their address, and whether they are offered albums. */
function Person({ x, contacts, done, close }: { x: Row; contacts: Contact[]; done: () => void; close: () => void }) {
  const c = contacts.find((k) => k.id === x.contact), [change, setChange] = useState(false), [busy, setBusy] = useState(false);
  const say = async (body: object, text: string) => { setBusy(true); const r = await tell("contact", body); setBusy(false); if (r) { done(); toast.success(text); } };
  return (
    <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-xl">
      <DialogHeader><div className="flex items-center gap-4"><Photo src={`/api/seen/${x.person}.jpg`} alt="" className="size-20 rounded-full object-cover" /><div className="grid gap-1"><DialogTitle>{x.name}</DialogTitle><DialogDescription>{count(x.photos, "photo")} on {count(x.trips.length, "trip")} with you</DialogDescription></div></div></DialogHeader>
      <div className="grid gap-5 text-sm">
        {c && !change ? <div className="grid gap-3">
          <p className="flex flex-wrap items-center gap-2"><span className="flex-1">{c.email}</span><Button size="sm" variant="outline" onClick={() => setChange(true)}>Change</Button><Button size="sm" variant="ghost" disabled={busy} onClick={() => say({ forget: c.id }, "The address is deleted, and links made for it end.")}>Delete</Button></p>
          <div className="grid gap-1.5"><p className="font-medium">Send them albums of trips they were on?</p><ToggleGroup type="single" variant="outline" size="sm" value={c.send} onValueChange={(send) => send && void say({ id: c.id, send }, "Saved.")} aria-label={`Send albums to ${x.name}`} className="justify-start">{SEND.map(([k, n]) => <ToggleGroupItem key={k} value={k} className="px-3">{n}</ToggleGroupItem>)}</ToggleGroup>
            <p className="text-muted-foreground">{{ yes: "On each trip they were on, they are chosen already. You still see the mail and press Send.", ask: "They are shown on each trip they were on, and you choose.", no: "They are not suggested on any trip." }[c.send]}</p></div>
        </div> : <Change x={x} c={c} contacts={contacts} done={() => { setChange(false); done(); }} cancel={() => (c ? setChange(false) : close())} />}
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

export default function FacesPage() {
  const { data: d, mutate } = useSWR<Company, Error>("company", () => post<Company>("company"), { revalidateOnFocus: false }), { data: me } = useMe();
  const [open, setOpen] = useState<string | null>(null), [naming, setNaming] = useState<Row | null>(null), [busy, setBusy] = useState(false);
  if (!d || !me) return <Loading tall />;
  const x = d.people.find((p) => p.person === open), again = () => void mutate(), of = (r: Row) => d.contacts.find((c) => c.id === r.contact);
  const note = (r: Row) => { const c = of(r); return !c ? "No address yet" : c.send === "yes" ? "Always chosen" : c.send === "no" ? "Never" : count(r.trips.length, "trip"); };
  const back = async () => { setBusy(true); const r = await tell<Company>("company", { back: true }); setBusy(false); if (r) { void mutate(r, false); toast.success("The names are on their way into Immich."); } };
  const loose = d.contacts.filter((c) => !d.people.some((p) => p.contact === c.id));
  return (
    <div className="grid gap-4 md:gap-6">
      {(d.names.gone > 0 || d.names.back > 0) && <Card><CardHeader><CardTitle className="flex items-center gap-2"><CircleAlert className="size-4 text-warn" />Names missing in Immich</CardTitle><CardDescription className="max-w-prose">
        {d.names.back > 0 && `${count(d.names.back, "name")} kept here belong to faces that have no name in Immich now. `}{d.names.gone > 0 && `${count(d.names.gone, "named person", "named people")} could not be found again yet. If Immich is still making its people anew, that gets fewer with each look.`}</CardDescription></CardHeader>
        {d.names.back > 0 && <CardContent><Button size="sm" disabled={busy} onClick={back}>{busy ? <Loader2 className="animate-spin" /> : <Undo2 />}Write {count(d.names.back, "name")} into Immich</Button></CardContent>}</Card>}
      <Card><CardHeader><CardTitle>People without an account</CardTitle><CardDescription className="max-w-prose">Seen on trips with you. Click somebody to add their mail address and to say whether they get albums. Nothing is sent from here.</CardDescription></CardHeader>
        <CardContent>{d.people.length ? <div className="flex flex-wrap gap-2">{d.people.map((r) => <FaceButton key={r.person} person={r.person} name={r.name} below={note(r)} on={!!of(r) && of(r)!.send !== "no"} onClick={() => setOpen(r.person)} />)}</div> : <Nothing>Nobody with a name yet, besides those with an account.</Nothing>}
          {loose.length > 0 && <p className="mt-4 text-sm text-muted-foreground">Addresses without a face: {loose.map((c) => c.name).join(", ")}.</p>}</CardContent></Card>
      <Card><CardHeader><CardTitle>People with an account</CardTitle><CardDescription className="max-w-prose">{me.everyone.gets === "there" ? "They get the album of each trip they were on by themselves, in their Immich." : "Whether they get albums by themselves is a choice under Settings."}</CardDescription></CardHeader>
        <CardContent className="flex flex-wrap gap-2">{d.accounts.map((r) => <div key={r.person} className="grid w-24 content-start justify-items-center gap-1 p-1 text-center text-xs"><Photo src={`/api/seen/${r.person}.jpg`} alt="" className="size-20 rounded-full object-cover" /><span className="font-medium">{r.user === me.user ? "You" : r.name}</span><span className="text-muted-foreground">{count(r.trips.length, "trip")}</span></div>)}</CardContent></Card>
      {d.unnamed.length > 0 && <Card><CardHeader><CardTitle>Who are they?</CardTitle><CardDescription className="max-w-prose">On your trips, and without a name in your library. Named, they can get albums too.</CardDescription></CardHeader>
        <CardContent className="flex flex-wrap gap-2">{d.unnamed.map((r) => <FaceButton key={r.person} person={r.person} name="Who is this?" below={count(r.trips.length, "trip")} onClick={() => setNaming(r)} />)}</CardContent></Card>}
      <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground"><Badge variant="secondary">{num(d.names.kept)}</Badge>named faces are also kept in Almanac’s own database, with their picture, so that no name is lost when Immich makes its people anew.</p>
      <Dialog open={!!x} onOpenChange={(o) => !o && setOpen(null)}>{x && <Person key={x.person} x={x} contacts={d.contacts} done={again} close={() => setOpen(null)} />}</Dialog>
      <Dialog open={!!naming} onOpenChange={(o) => !o && setNaming(null)}>{naming && <One key={naming.person} x={{ person: naming.person, name: "", called: "", account: null, photos: naming.photos, first: null, state: null, others: [] }} names={me.names} put={again} close={() => setNaming(null)} />}</Dialog>
    </div>);
}
