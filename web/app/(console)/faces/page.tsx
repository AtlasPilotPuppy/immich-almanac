"use client";
import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { Check, CircleAlert, Loader2, Search, Undo2, X } from "lucide-react";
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
import { count, list, num } from "@/lib/format";
import { useMe } from "@/lib/site";

type Piece = { owner: string; person: string; of: string; name: string; photos?: number; sure?: boolean };
type Row = { person: string; owner: string; name: string; photos: number; also: Piece[]; trips: { id: string; title: string; day: string }[]; contact?: string | null; albums?: number; user?: string };
type Company = { people: Row[]; accounts: Row[]; unnamed: Row[]; contacts: Contact[]; same: boolean; asks: Asked[]; open: boolean; asked: string[]; names: { kept: number; gone: number; back: number } };
type Asked = { mine: boolean; by: string; for: string[]; faces: (Piece & { hidden: boolean })[] };
const SEND = [["yes", "Always chosen"], ["ask", "Ask me"], ["no", "Never"]] as const;

const round = "size-14 shrink-0 rounded-full object-cover";

/** Which faces are this person: those joined already, those that look alike, and any other to pick by hand. */
function Same({ x, all, put }: { x: Row; all: Row[]; put: (c: Company) => void }) {
  const face = [x.owner, x.person], key = ["alike", ...face, x.also.length];
  const { data, mutate } = useSWR<{ alike: Piece[] }, Error>(key, () => post<{ alike: Piece[] }>("company", { face }), { revalidateOnFocus: false });
  const [busy, setBusy] = useState(false), [find, setFind] = useState("");
  const say = async (body: object, text: string) => { setBusy(true); const r = await tell<Company>("company", { face, ...body }); setBusy(false); if (r) { put(r); void mutate(); setFind(""); toast.success(wait(r) ?? text); } };
  const typed = find.trim().toLowerCase(), hits = typed ? all.filter((r) => r.person !== x.person && r.name.toLowerCase().includes(typed)).slice(0, 8) : [];
  const line = (p: Piece, buttons: React.ReactNode, below: string) => <li key={`${p.owner}${p.person}`} className="flex items-center gap-3"><Photo src={`/api/seen/${p.person}.jpg`} alt="" className={round} /><span className="grid flex-1"><span className="font-medium">{p.name || "No name"}</span><span className="text-muted-foreground">{below}</span></span>{buttons}</li>;
  return (
    <div className="grid gap-4 border-t pt-4">
      {x.also.length > 0 && <div className="grid gap-2"><p className="font-medium">Held for one person</p><ul className="grid max-h-64 gap-2 overflow-y-auto">{x.also.map((p) => line(p,
        p.person !== x.person && <Button size="sm" variant="ghost" disabled={busy} onClick={() => say({ not: x.also.filter((o) => o.person !== p.person).map((o) => [o.owner, o.person]), face: [p.owner, p.person] }, "Kept apart from now on.")}><X />Somebody else</Button>,
        `${p.of ? `In ${p.of}’s library` : "In another library"}${p.photos ? `, ${count(p.photos, "photo")}` : ""}`))}</ul></div>}
      {!!data?.alike.length && <div className="grid gap-2"><p className="font-medium">Is this the same person?</p><ul className="grid gap-2">{data.alike.map((p) => line(p,
        <span className="flex gap-1"><Button size="sm" variant="outline" disabled={busy} onClick={() => say({ with: [p.owner, p.person] }, "Linked. Both are one person now.")}><Check />Yes</Button><Button size="sm" variant="ghost" disabled={busy} onClick={() => say({ not: [[p.owner, p.person]] }, "Kept apart from now on.")}>No</Button></span>,
        `${p.of ? `In ${p.of}’s library, ` : ""}${p.sure ? "looks very alike" : "looks somewhat alike"}`))}</ul></div>}
      <div className="grid gap-2"><label htmlFor="same" className="font-medium">Link to somebody else</label><Input id="same" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Type the name they have elsewhere" className="sm:max-w-xs" />
        {hits.length > 0 && <ul className="grid max-h-64 gap-2 overflow-y-auto">{hits.map((r) => line({ owner: r.owner, person: r.person, of: "", name: r.name }, <Button size="sm" variant="outline" disabled={busy} onClick={() => say({ with: [r.owner, r.person] }, "Linked. Both are one person now.")}><Check />Same person</Button>, count(r.trips.length, "trip")))}</ul>}
        {typed && !hits.length && <p className="text-muted-foreground">Nobody on your trips has a name like that.</p>}</div>
    </div>);
}

/** What to say when a join waits for somebody. */
const wait = (r: unknown) => { const who = (r as Company).asked; return who?.length ? `${list(who)} ${who.length === 1 ? "is" : "are"} asked first. The faces are joined after a yes.` : null; };

/** Joins that wait: for this person's answer, and what they asked others. */
function Asks({ d, put }: { d: Company; put: (c: Company) => void }) {
  const [busy, setBusy] = useState(false), mine = d.asks.filter((a) => a.mine), theirs = d.asks.filter((a) => !a.mine), pair = (a: Asked) => a.faces.map((f) => [f.owner, f.person]);
  if (!d.asks.length) return null;
  const say = async (body: object, text: string) => { setBusy(true); const r = await tell<Company>("company", body); setBusy(false); if (r) { put(r); toast.success(text); } };
  const row = (a: Asked, about: string, buttons: React.ReactNode) => <li key={pair(a).join()} className="flex flex-wrap items-center gap-3 text-sm">{a.faces.map((f) => <span key={f.person} className="flex items-center gap-2"><Photo src={`/api/seen/${f.person}.jpg`} alt="" className={round} /><span className="grid"><span className="font-medium">{f.hidden ? "A face you cannot see" : f.name || "No name yet"}</span><span className="text-muted-foreground">{f.hidden ? "In another library" : f.of ? `${f.of}’s library` : "Your library"}</span></span></span>)}<span className="min-w-40 flex-1 text-muted-foreground">{about}</span><span className="flex gap-1">{buttons}</span></li>;
  return (
    <Card><CardHeader><CardTitle>{mine.length ? "Are these the same person?" : "Waiting for a yes"}</CardTitle><CardDescription className="max-w-prose">{mine.length ? "Somebody joined a face in your photos with another one. It counts once you agree." : "The faces are joined once whose photos they are agrees."}{d.open && " On this server, faces and their names are visible to everybody a join concerns."}</CardDescription></CardHeader>
      <CardContent className="grid gap-4">
        {mine.length > 0 && <ul className="grid gap-3">{mine.map((a) => row(a, `${a.by} says so.`, <><Button size="sm" disabled={busy} onClick={() => say({ pairs: [pair(a)], yes: true }, "Joined. Both are one person now.")}><Check />Yes</Button><Button size="sm" variant="ghost" disabled={busy} onClick={() => say({ pairs: [pair(a)], yes: false }, "Kept apart from now on.")}><X />No</Button></>))}</ul>}
        {mine.length > 1 && <Button size="sm" variant="outline" className="justify-self-start" disabled={busy} onClick={() => say({ pairs: mine.map(pair), yes: true }, `Joined ${count(mine.length, "face")}.`)}>Yes to all {num(mine.length)}</Button>}
        {theirs.length > 0 && <ul className="grid gap-3">{theirs.map((a) => row(a, a.for.length ? `Waiting for ${list(a.for)}.` : "Waiting for a yes.", <Button size="sm" variant="ghost" disabled={busy} onClick={() => say({ faces: [pair(a)[1]], with: pair(a)[0], undo: true }, "Taken back.")}><Undo2 />Take back</Button>))}</ul>}
      </CardContent></Card>);
}

type Ask = Piece & { faces: (Piece & { like: number })[] };

/** Faces without a name that look like somebody known. The likely ones are ticked; one click joins them. */
function Review({ d, put }: { d: Company; put: (c: Company) => void }) {
  const { data, mutate } = useSWR<{ maybe: Ask[] }, Error>(["maybe", d.people.length, d.unnamed.length, d.names.kept], () => post<{ maybe: Ask[] }>("company", { maybe: true }), { revalidateOnFocus: false, keepPreviousData: true });
  const [off, setOff] = useState<Record<string, boolean>>({}), [busy, setBusy] = useState(""), [all, setAll] = useState(false);
  const on = (f: { person: string; like: number }) => off[f.person] === undefined ? f.like >= 0.55 : !off[f.person];
  if (!data?.maybe.length) return null;
  const say = async (a: Ask, faces: Piece[], more: object, text: string, back?: boolean) => {
    setBusy(a.person); const some = faces.map((f) => [f.owner, f.person]), r = await tell<Company>("company", { faces: some, with: [a.owner, a.person], ...more }); setBusy("");
    if (!r) return; put(r); void mutate();
    toast.success(wait(r) ?? text, back ? { duration: 12000, action: { label: "Undo", onClick: async () => { const u = await tell<Company>("company", { faces: some, with: [a.owner, a.person], undo: true }); if (u) { put(u); void mutate(); toast.success("Taken back."); } } } } : undefined);
  };
  const list = all ? data.maybe : data.maybe.slice(0, 4), n = data.maybe.reduce((s, a) => s + a.faces.length, 0);
  return (
    <Card><CardHeader><CardTitle>These may be the same person</CardTitle><CardDescription className="max-w-prose">{count(n, "face")} without a name {n === 1 ? "looks" : "look"} like somebody you know, but not enough to be joined without asking. The likely ones are ticked. Click a face to tick it or not. In Immich nothing changes.</CardDescription></CardHeader>
      <CardContent className="grid gap-5">{list.map((a) => { const some = a.faces.filter(on); return <section key={a.person} className="grid gap-2 border-b pb-5 last:border-0 last:pb-0" aria-label={a.name}>
        <div className="flex flex-wrap items-center gap-3 text-sm"><Photo src={`/api/seen/${a.person}.jpg`} alt="" className={round} /><span className="grid min-w-32 flex-1"><b className="text-base font-medium">{a.name}</b><span className="text-muted-foreground">{count(a.faces.length, "more face")}</span></span>
          <Button size="sm" disabled={!!busy || !some.length} onClick={() => say(a, some, {}, `Joined ${count(some.length, "face")} with ${a.name}.`, true)}>{busy === a.person ? <Loader2 className="animate-spin" /> : <Check />}Join {num(some.length)} with {a.name.split(" ")[0]}</Button>
          <Button size="sm" variant="ghost" disabled={!!busy} onClick={() => say(a, a.faces, { none: true }, "Kept apart from now on.")}><X />None of them</Button></div>
        <div className="flex max-h-64 flex-wrap gap-2 overflow-y-auto">{a.faces.map((f) => <button key={f.person} type="button" aria-pressed={on(f)} aria-label={`${on(f) ? "Ticked" : "Not ticked"}: a face in ${count(f.photos ?? 0, "photo")}`} onClick={() => setOff({ ...off, [f.person]: on(f) })} className="relative grid w-20 justify-items-center gap-1 rounded-lg p-1 text-xs opacity-60 outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50 aria-pressed:bg-primary/10 aria-pressed:opacity-100">
          <Photo src={`/api/seen/${f.person}.jpg`} alt="" className="size-16 rounded-full object-cover" />{on(f) && <Check className="absolute top-1 right-1 size-5 rounded-full bg-primary p-0.5 text-primary-foreground" />}<span className="text-muted-foreground">{count(f.photos ?? 0, "photo")}</span></button>)}</div></section>; })}
        {data.maybe.length > 4 && <Button size="sm" variant="ghost" className="justify-self-start" onClick={() => setAll(!all)}>{all ? "Fewer" : `${count(data.maybe.length - 4, "more person", "more people")}`}</Button>}</CardContent></Card>);
}

/** One person: where they were, their address, and whether they are offered albums. */
function Person({ x, contacts, done, close, all, put }: { x: Row; contacts: Contact[]; done: () => void; close: () => void; all: Row[]; put: (c: Company) => void }) {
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

export default function FacesPage() {
  const { data: d, mutate } = useSWR<Company, Error>("company", () => post<Company>("company"), { revalidateOnFocus: false }), { data: me } = useMe();
  const [open, setOpen] = useState<string | null>(null), [naming, setNaming] = useState<Row | null>(null), [busy, setBusy] = useState(false), [find, setFind] = useState(""), [sort, setSort] = useState("trips");
  if (!d || !me) return <Loading tall />;
  const typed = find.trim().toLowerCase(), list = d.people.filter((r) => `${r.name} ${r.also.map((a) => a.name).join(" ")}`.toLowerCase().includes(typed) && (sort !== "none" || !r.contact) && (sort !== "joined" || r.also.length > 1));
  if (sort === "name") list.sort((a, b) => a.name.localeCompare(b.name));
  const put = (c: Company) => void mutate(c, false), everybody = [...d.people, ...d.accounts], accounts = d.accounts.filter((r) => `${r.name} ${me.names[r.user ?? ""] ?? ""}`.toLowerCase().includes(typed));
  const x = everybody.find((p) => p.person === open || p.also.some((a) => a.person === open)), again = () => void mutate(), of = (r: Row) => d.contacts.find((c) => c.id === r.contact);
  const note = (r: Row) => { const c = of(r); return sort === "joined" ? count(r.also.length, "face") : !c ? "No address yet" : c.send === "yes" ? "Always chosen" : c.send === "no" ? "Never" : count(r.trips.length, "trip"); };
  const back = async () => { setBusy(true); const r = await tell<Company>("company", { back: true }); setBusy(false); if (r) { void mutate(r, false); toast.success("The names are on their way into Immich."); } };
  const loose = d.contacts.filter((c) => !d.people.some((p) => p.contact === c.id));
  return (
    <div className="grid gap-4 md:gap-6">
      <div className="flex flex-wrap items-center gap-2"><div className="relative w-full sm:w-72"><Search className="absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" /><Input type="search" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find somebody" aria-label="Find somebody" className="pl-9" /></div>
        <ToggleGroup type="single" variant="outline" size="sm" value={sort} onValueChange={(v) => v && setSort(v)} aria-label="Order" className="flex-wrap"><ToggleGroupItem value="trips">Most trips</ToggleGroupItem><ToggleGroupItem value="name">By name</ToggleGroupItem><ToggleGroupItem value="none">Without address</ToggleGroupItem><ToggleGroupItem value="joined">Joined faces</ToggleGroupItem></ToggleGroup></div>
      {(d.names.gone > 0 || d.names.back > 0) && <Card><CardHeader><CardTitle className="flex items-center gap-2"><CircleAlert className="size-4 text-warn" />Names missing in Immich</CardTitle><CardDescription className="max-w-prose">
        {d.names.back > 0 && `${count(d.names.back, "name")} kept here belong to faces that have no name in Immich now. `}{d.names.gone > 0 && `${count(d.names.gone, "named person", "named people")} could not be found again yet. If Immich is still making its people anew, that gets fewer with each look.`}</CardDescription></CardHeader>
        {d.names.back > 0 && <CardContent><Button size="sm" disabled={busy} onClick={back}>{busy ? <Loader2 className="animate-spin" /> : <Undo2 />}Write {count(d.names.back, "name")} into Immich</Button></CardContent>}</Card>}
      <Asks d={d} put={put} />
      <Review d={d} put={put} />
      <Card><CardHeader><CardTitle>People without an account</CardTitle><CardDescription className="max-w-prose">Seen on trips with you. Click somebody to add their mail address and to say whether they get albums. Nothing is sent from here.</CardDescription></CardHeader>
        <CardContent>{list.length ? <div tabIndex={0} role="group" aria-label="People without an account" className="flex max-h-[34rem] flex-wrap gap-2 overflow-y-auto overscroll-contain">{list.map((r) => <FaceButton key={r.person} person={r.person} name={r.name} below={note(r)} on={!!of(r) && of(r)!.send !== "no"} onClick={() => setOpen(r.person)} />)}</div> : <Nothing>{d.people.length ? "Nobody like that here." : "Nobody with a name yet, besides those with an account."}</Nothing>}
          {loose.length > 0 && <p className="mt-4 text-sm text-muted-foreground">Addresses without a face: {loose.map((c) => c.name).join(", ")}.</p>}</CardContent></Card>
      <Card><CardHeader><CardTitle>People with an account</CardTitle><CardDescription className="max-w-prose">{me.everyone.gets === "there" ? "They get the album of each trip they were on by themselves, in their Immich." : "Whether they get albums by themselves is a choice under Settings."}</CardDescription></CardHeader>
        <CardContent className="flex flex-wrap gap-2">{accounts.map((r) => <button type="button" onClick={() => setOpen(r.person)} key={r.person} className="hover:bg-muted rounded-lg grid w-24 content-start justify-items-center gap-1 p-1 text-center text-xs"><Photo src={`/api/seen/${r.person}.jpg`} alt="" className="size-20 rounded-full object-cover" /><span className="font-medium">{r.user === me.user ? "You" : r.name}</span><span className="text-muted-foreground">{count(r.trips.length, "trip")}{r.also.length > 1 && `, ${count(r.also.length, "face")}`}</span></button>)}</CardContent></Card>
      {d.unnamed.length > 0 && <Card><CardHeader><CardTitle>Who are they?</CardTitle><CardDescription className="max-w-prose">On your trips, and without a name in your library. Named, they can get albums too.</CardDescription></CardHeader>
        <CardContent className="flex max-h-[34rem] flex-wrap gap-2 overflow-y-auto overscroll-contain">{d.unnamed.map((r) => <FaceButton key={r.person} person={r.person} name="Who is this?" below={count(r.trips.length, "trip")} onClick={() => setNaming(r)} />)}</CardContent></Card>}
      <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground"><Badge variant="secondary">{num(d.names.kept)}</Badge>named faces are also kept in Almanac’s own database, with their picture, so that no name is lost when Immich makes its people anew.</p>
      <Dialog open={!!x} onOpenChange={(o) => !o && setOpen(null)}>{x && <Person key={x.person} x={x} contacts={d.contacts} done={again} close={() => setOpen(null)} all={everybody} put={put} />}</Dialog>
      <Dialog open={!!naming} onOpenChange={(o) => !o && setNaming(null)}>{naming && <One key={naming.person} x={{ person: naming.person, name: "", called: "", account: null, photos: naming.photos, first: null, state: null, others: [] }} names={me.names} put={again} close={() => setNaming(null)} known={everybody} joined={(c, p) => { put(c as Company); setNaming(null); setOpen(p); }} extra={<Same x={naming} all={everybody} put={(c) => { put(c); setNaming(null); }} />} />}</Dialog>
    </div>);
}
