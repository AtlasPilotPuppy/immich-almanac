"use client";
import { useState } from "react";
import useSWR from "swr";
import { Check, CircleAlert, Loader2, Search, Undo2, X } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Loading, Nothing, Photo } from "@/components/bits";
import { Person, round, Unknown, useCompany, wait, type Asked, type Company, type Piece, type Put, type Row } from "@/components/company";
import { FaceButton } from "@/components/readers";
import { later, post, tell, useWaiting } from "@/lib/api";
import { count, list, num } from "@/lib/format";
import { useMe } from "@/lib/site";

/** Joins that wait: for this person's answer, and what they asked others. */
function Asks({ d, put }: { d: Company; put: Put }) {
  const pair = (a: Asked) => a.faces.map((f) => [f.owner, f.person]), key = (a: Asked) => pair(a).join(), [gone, setGone] = useState<string[]>([]);
  const asks = d.asks.filter((a) => !gone.includes(key(a))), mine = asks.filter((a) => a.mine), theirs = asks.filter((a) => !a.mine);
  if (!asks.length) return null;
  const say = (some: Asked[], body: object, text: string) => {
    const keys = some.map(key), back = () => setGone((g) => g.filter((k) => !keys.includes(k)));
    setGone((g) => [...g, ...keys]);
    later<Company>("company", body, (r, last) => { if (!r) back(); else toast.success(text); if (last) { put(r); setGone([]); } });
  };
  const row = (a: Asked, about: string, buttons: React.ReactNode) => <li key={pair(a).join()} className="flex flex-wrap items-center gap-3 text-sm">{a.faces.map((f) => <span key={f.person} className="flex items-center gap-2"><Photo src={`/api/seen/${f.person}.jpg`} alt="" className={round} /><span className="grid"><span className="font-medium">{f.hidden ? "A face you cannot see" : f.name || "No name yet"}</span><span className="text-muted-foreground">{f.hidden ? "In another library" : f.of ? `${f.of}’s library` : "Your library"}</span></span></span>)}<span className="min-w-40 flex-1 text-muted-foreground">{about}</span><span className="flex gap-1">{buttons}</span></li>;
  return (
    <Card><CardHeader><CardTitle>{mine.length ? "Are these the same person?" : "Waiting for a yes"}</CardTitle><CardDescription className="max-w-prose">{mine.length ? "Somebody joined a face in your photos with another one. It counts once you agree." : "The faces are joined once whose photos they are agrees."}{d.open && " On this server, faces and their names are visible to everybody a join concerns."}</CardDescription></CardHeader>
      <CardContent className="grid gap-4">
        {mine.length > 0 && <ul className="grid gap-3">{mine.map((a) => row(a, `${a.by} says so.`, <><Button size="sm" onClick={() => say([a], { pairs: [pair(a)], yes: true }, "Joined. Both are one person now.")}><Check />Yes</Button><Button size="sm" variant="ghost" onClick={() => say([a], { pairs: [pair(a)], yes: false }, "Kept apart from now on.")}><X />No</Button></>))}</ul>}
        {mine.length > 1 && <Button size="sm" variant="outline" className="justify-self-start" onClick={() => say(mine, { pairs: mine.map(pair), yes: true }, `Joined ${count(mine.length, "face")}.`)}>Yes to all {num(mine.length)}</Button>}
        {theirs.length > 0 && <ul className="grid gap-3">{theirs.map((a) => row(a, a.for.length ? `Waiting for ${list(a.for)}.` : "Waiting for a yes.", <Button size="sm" variant="ghost" onClick={() => say([a], { faces: [pair(a)[1]], with: pair(a)[0], undo: true }, "Taken back.")}><Undo2 />Take back</Button>))}</ul>}
      </CardContent></Card>);
}

type Ask = Piece & { faces: (Piece & { like: number })[] };

/** Faces without a name that look like somebody known. The likely ones are ticked; one click joins them. */
function Review({ d, put }: { d: Company; put: Put }) {
  const { data, mutate } = useSWR<{ maybe: Ask[] }, Error>(["maybe", d.people.length, d.unnamed.length, d.names.kept], () => post<{ maybe: Ask[] }>("company", { maybe: true }), { revalidateOnFocus: false, keepPreviousData: true });
  const [off, setOff] = useState<Record<string, boolean>>({}), [gone, setGone] = useState<string[]>([]), [all, setAll] = useState(false), saving = useWaiting();
  const on = (f: { person: string; like: number }) => off[f.person] === undefined ? f.like >= 0.55 : !off[f.person];
  // Answered faces are gone at once; the server hears of them in the background.
  const maybe = (data?.maybe ?? []).map((a) => ({ ...a, faces: a.faces.filter((f) => !gone.includes(f.person)) })).filter((a) => a.faces.length);
  if (!maybe.length && !saving) return null;
  const say = (a: Ask, faces: Piece[], more: object, text: string, undo?: boolean) => {
    const some = faces.map((f) => [f.owner, f.person]), ids = faces.map((f) => f.person), show = () => setGone((g) => g.filter((p) => !ids.includes(p)));
    const send = (body: object, done: (r: Company) => void, failed: () => void) => later<Company>("company", { faces: some, with: [a.owner, a.person], ...body }, (r, last) => { if (last) { put(r); void mutate(); } if (r) done(r); else failed(); });
    setGone((g) => [...g, ...ids]);
    send(more, (r) => toast.success(wait(r) ?? text, undo ? { duration: 12000, action: { label: "Undo", onClick: () => { show(); send({ undo: true }, () => toast.success("Taken back."), () => setGone((g) => [...g, ...ids])); } } } : undefined), show);
  };
  const list = all ? maybe : maybe.slice(0, 4), n = maybe.reduce((s, a) => s + a.faces.length, 0);
  return (
    <Card><CardHeader><CardTitle className="flex items-center gap-2">These may be the same person{saving > 0 && <span role="status" className="flex items-center gap-1 text-sm font-normal text-muted-foreground"><Loader2 className="size-4 animate-spin" />Saving</span>}</CardTitle><CardDescription className="max-w-prose">{!n ? "That was the last one." : <>{count(n, "face")} without a name {n === 1 ? "looks" : "look"} like somebody you know, but not enough to be joined without asking. The likely ones are ticked. Click a face to tick it or not. In Immich nothing changes.</>}</CardDescription></CardHeader>
      <CardContent className="grid gap-5">{list.map((a) => { const some = a.faces.filter(on); return <section key={a.person} className="grid gap-2 border-b pb-5 last:border-0 last:pb-0" aria-label={a.name}>
        <div className="flex flex-wrap items-center gap-3 text-sm"><Photo src={`/api/seen/${a.person}.jpg`} alt="" className={round} /><span className="grid min-w-32 flex-1"><b className="text-base font-medium">{a.name}</b><span className="text-muted-foreground">{count(a.faces.length, "more face")}</span></span>
          <Button size="sm" disabled={!some.length} onClick={() => say(a, some, {}, `Joined ${count(some.length, "face")} with ${a.name}.`, true)}><Check />Join {num(some.length)} with {a.name.split(" ")[0]}</Button>
          <Button size="sm" variant="ghost" onClick={() => say(a, a.faces, { none: true }, "Kept apart from now on.")}><X />None of them</Button></div>
        <div className="flex max-h-64 flex-wrap gap-2 overflow-y-auto">{a.faces.map((f) => <button key={f.person} type="button" aria-pressed={on(f)} aria-label={`${on(f) ? "Ticked" : "Not ticked"}: a face in ${count(f.photos ?? 0, "photo")}`} onClick={() => setOff({ ...off, [f.person]: on(f) })} className="relative grid w-20 justify-items-center gap-1 rounded-lg p-1 text-xs opacity-60 outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50 aria-pressed:bg-primary/10 aria-pressed:opacity-100">
          <Photo src={`/api/seen/${f.person}.jpg`} alt="" className="size-16 rounded-full object-cover" />{on(f) && <Check className="absolute top-1 right-1 size-5 rounded-full bg-primary p-0.5 text-primary-foreground" />}<span className="text-muted-foreground">{count(f.photos ?? 0, "photo")}</span></button>)}</div></section>; })}
        {maybe.length > 4 && <Button size="sm" variant="ghost" className="justify-self-start" onClick={() => setAll(!all)}>{all ? "Fewer" : `${count(maybe.length - 4, "more person", "more people")}`}</Button>}</CardContent></Card>);
}

export default function FacesPage() {
  const { data: d, mutate } = useCompany(), { data: me } = useMe();
  const [gone, setGone] = useState<string[]>([]), [open, setOpen] = useState<string | null>(null), [naming, setNaming] = useState<Row | null>(null), [busy, setBusy] = useState(false), [find, setFind] = useState(""), [sort, setSort] = useState("trips");
  if (!d || !me) return <Loading tall />;
  const typed = find.trim().toLowerCase(), list = d.people.filter((r) => `${r.name} ${r.also.map((a) => a.name).join(" ")}`.toLowerCase().includes(typed) && (sort !== "none" || !r.contact) && (sort !== "joined" || r.also.length > 1));
  if (sort === "name") list.sort((a, b) => a.name.localeCompare(b.name));
  const put: Put = (c) => void (c ? mutate(c, false) : mutate()), unnamed = d.unnamed.filter((r) => !gone.includes(r.person)), everybody = [...d.people, ...d.accounts], accounts = d.accounts.filter((r) => `${r.name} ${me.names[r.user ?? ""] ?? ""}`.toLowerCase().includes(typed));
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
      {unnamed.length > 0 && <Card><CardHeader><CardTitle>Who are they?</CardTitle><CardDescription className="max-w-prose">On your trips, and without a name yet. Give them one, and an address if they should get albums.</CardDescription></CardHeader>
        <CardContent className="flex max-h-[34rem] flex-wrap gap-2 overflow-y-auto overscroll-contain">{unnamed.map((r) => <FaceButton key={r.person} person={r.person} name="Who is this?" below={`${count(r.trips.length, "trip")}${r.of ? `, by ${r.of.split(" ")[0]}` : ""}`} onClick={() => setNaming(r)} />)}</CardContent></Card>}
      <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground"><Badge variant="secondary">{num(d.names.kept)}</Badge>named faces are also kept in Almanac’s own database, with their picture, so that no name is lost when Immich makes its people anew.</p>
      <Dialog open={!!x} onOpenChange={(o) => !o && setOpen(null)}>{x && <Person key={x.person} x={x} contacts={d.contacts} done={again} close={() => setOpen(null)} all={everybody} put={put} />}</Dialog>
      <Dialog open={!!naming} onOpenChange={(o) => !o && setNaming(null)}>{naming && <Unknown key={naming.person} x={naming} all={everybody} contacts={d.contacts} put={put} sent={(p, there) => setGone((g) => there ? g.filter((q) => q !== p) : [...g, p])} close={() => setNaming(null)} />}</Dialog>
    </div>);
}
