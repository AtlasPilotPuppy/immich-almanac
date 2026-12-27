"use client";
import { useState } from "react";
import useSWR from "swr";
import { Check, CircleAlert, Copy, Link2Off, Loader2, Mail, MailCheck, Plus, UserPlus, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { Chip, Photo, Suggest } from "@/components/bits";
import { post, tell } from "@/lib/api";
import { count, list, when } from "@/lib/format";
import type { Me, Trip } from "@/lib/site";

export type Contact = { id: string; name: string; email: string; person: string | null; by: string; send: "yes" | "ask" | "no" };
type Seen = { name: string; photos: number; owner: string; person: string; contact: string | null };
type Letter = { subject: string; body: string; inside: string };
type Who = {
  gets: "there" | "ask" | "members"; status: string; upload: boolean; mail: boolean; mail_to: "guests" | "all"; told: Record<string, string | null>; no: string[]; letter: Letter; seen: Seen[]; contacts: Contact[];
  people: { id: string; name: string; of: boolean; gets: boolean; photos: number; said: boolean | null }[];
  late: { by: string | null; n: number; told: boolean }[];
  guests: { id: string; contact: string | null; name: string; email: string; upload: boolean; made: boolean; mail: boolean; sent: string | null; url: string | null; problem: string | null }[];
};

/** Somebody by their face. The picture comes from a trip this person was on. */
export const FaceButton = ({ person, name, below, onClick, on }: { person: string; name: string; below: string; onClick: () => void; on?: boolean }) => (
  <button type="button" aria-pressed={on} onClick={onClick} className="grid w-24 content-start justify-items-center gap-1 rounded-lg p-1 text-center text-xs outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50 aria-pressed:bg-primary/10">
    <Photo src={`/api/seen/${person}.jpg`} alt="" className="size-20 rounded-full object-cover" /><span className="line-clamp-2 font-medium">{name}</span><span className="text-muted-foreground">{below}</span>
  </button>);

/** A name and an address, completed from those that are known. */
export function Add({ contacts, start, done, add }: { contacts: Contact[]; start: { name: string; owner: string; person: string } | null; done: () => void; add: (c: Contact) => void }) {
  const [name, setName] = useState(start?.name ?? ""), [email, setEmail] = useState(""), [busy, setBusy] = useState(false), typed = (email || name).trim().toLowerCase();
  const known = typed ? contacts.filter((c) => `${c.name} ${c.email}`.toLowerCase().includes(typed)).slice(0, 6) : [];
  const save = async () => {
    setBusy(true);
    const r = await tell<{ contacts: Contact[] }>("contact", { name, email, ...(start && { owner: start.owner, person: start.person }) });
    setBusy(false);
    const c = r?.contacts.find((x) => x.email.toLowerCase() === email.trim().toLowerCase());
    if (c) { add(c); done(); }
  };
  return (
    <form className="grid gap-3 rounded-lg border p-3" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <div className="grid gap-3 sm:grid-cols-2"><div className="grid gap-1.5"><Label htmlFor="guest-name">Name</Label><Input id="guest-name" value={name} autoComplete="off" autoFocus={!start} maxLength={80} onChange={(e) => setName(e.target.value)} /></div>
        <div className="grid gap-1.5"><Label htmlFor="guest-email">Mail address</Label><Input id="guest-email" type="email" value={email} autoComplete="off" autoFocus={!!start} onChange={(e) => setEmail(e.target.value)} /></div></div>
      {known.length > 0 && <div className="flex flex-wrap items-center gap-1.5 text-sm"><span className="text-muted-foreground">Known:</span>{known.map((c) => <Suggest key={c.id} title={c.email} onClick={() => { add(c); done(); }}>{c.name} · {c.email}</Suggest>)}</div>}
      <p className="text-xs text-muted-foreground">{start ? `Kept with the face of ${start.name}, so Almanac knows the address on the next trip. ` : ""}Everybody who may use this page sees the addresses. They never go to a model.</p>
      <div className="flex gap-2"><Button type="submit" size="sm" disabled={busy || !name.trim() || !email.includes("@")}>{busy ? <Loader2 className="animate-spin" /> : <Check />}Save</Button><Button type="button" size="sm" variant="ghost" onClick={done}>Cancel</Button></div>
    </form>
  );
}

/** Everything that leaves is shown first: to whom, and in what words. */
function Send({ who, to, me, trip, close, put }: { who: Who; to: Contact[]; me: Me; trip: string; close: () => void; put: (w: Who) => void }) {
  const members = who.people.filter((p) => p.gets), [tell_, setTell] = useState<string[]>(who.mail_to === "all" && who.mail ? members.map((p) => p.id) : []);
  const [upload, setUpload] = useState(who.upload), [letter, setLetter] = useState(who.letter), [busy, setBusy] = useState("");
  const go = async (how: "mail" | "link") => {
    setBusy(how);
    const r = await tell<Who>("guests", { trip, contacts: to.map((c) => c.id), upload, letter: how === "mail" ? letter : null, tell: how === "mail" ? tell_ : [] });
    setBusy("");
    if (r) { put(r); close(); toast.success(how === "mail" ? "The mails go out as soon as the links are made." : "The links are being made. You can copy them here in a moment."); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && close()}><DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-xl"><DialogHeader><DialogTitle>{to.length ? `Share with ${list(to.map((c) => c.name))}` : "Tell everybody about the album"}</DialogTitle><DialogDescription>{to.length ? "Each guest gets a link of their own. Whoever has a link can see the whole album without signing in, until you end it." : "A mail to those who have the album in their Immich."}</DialogDescription></DialogHeader>
      {to.length > 0 && <ul className="grid gap-1 rounded-lg bg-muted/60 p-3 text-sm">{to.map((c) => <li key={c.id}><b className="font-medium">{c.name}</b> <span className="text-muted-foreground">{c.email}</span></li>)}</ul>}
      <div className="grid gap-2 text-sm"><p><b className="font-medium">A mail also to those who have the album in Immich</b> <span className="text-muted-foreground">at the address of their account</span></p><div className="flex flex-wrap gap-1.5">{members.map((p) => { const on = tell_.includes(p.id); return <Chip key={p.id} on={on} disabled={!who.mail} onClick={() => setTell(on ? tell_.filter((x) => x !== p.id) : [...tell_, p.id])}>{on ? <Check className="size-3.5" /> : <Plus className="size-3.5" />}{p.id === me.user ? "You" : p.name}</Chip>; })}</div></div>
      {who.upload && to.length > 0 && <Label htmlFor="guest-upload" className="flex items-center gap-3 font-normal"><Switch id="guest-upload" checked={upload} onCheckedChange={setUpload} />They may add their own photos. These go into the library of whoever owns the album.</Label>}
      <div className="grid gap-1.5"><Label htmlFor="mail-subject">Subject</Label><Input id="mail-subject" value={letter.subject} onChange={(e) => setLetter({ ...letter, subject: e.target.value })} /></div>
      {to.length > 0 && <div className="grid gap-1.5"><Label htmlFor="mail-body">Text for guests</Label><Textarea id="mail-body" rows={9} value={letter.body} onChange={(e) => setLetter({ ...letter, body: e.target.value })} /><p className="text-xs text-muted-foreground">{"{name}"} becomes each guest&apos;s first name and {"{link}"} their link.</p></div>}
      {tell_.length > 0 && <div className="grid gap-1.5"><Label htmlFor="mail-inside">Text for those with an account</Label><Textarea id="mail-inside" rows={5} value={letter.inside} onChange={(e) => setLetter({ ...letter, inside: e.target.value })} /><p className="text-xs text-muted-foreground">Here {"{link}"} opens the album in Immich, after signing in.</p></div>}
      <DialogFooter className="gap-2">{to.length > 0 && <Button variant="outline" disabled={!!busy} onClick={() => go("link")}>{busy === "link" && <Loader2 className="animate-spin" />}Only make the links</Button>}
        <Button disabled={!!busy || !who.mail || !(to.length + tell_.length) || (to.length > 0 && !letter.body.includes("{link}")) || (tell_.length > 0 && !letter.inside.includes("{link}"))} onClick={() => go("mail")}>{busy === "mail" ? <Loader2 className="animate-spin" /> : <Mail />}Send {count(to.length + tell_.length, "mail")}</Button></DialogFooter>
      {!who.mail && <p className="text-xs text-muted-foreground">No mail account is set up, so copy the links and send them yourself.</p>}
    </DialogContent></Dialog>
  );
}

const GETS = { there: "Everybody with an account who was there gets it, also if it is in Immich already.", ask: "Click who was there and should get it too.", members: "The people whose trip it is get it. Click others to add them." };

/** Who gets the album of this trip: accounts here, and guests by a link. */
export function Readers({ trip, me }: { trip: Trip; me: Me }) {
  const { data: who, mutate } = useSWR<Who, Error>(["readers", trip.id, trip.status], () => post<Who>("readers", { trip: trip.id }), { revalidateOnFocus: false, refreshInterval: (w) => (w?.guests.some((g) => !g.made || (g.mail && !g.sent)) ? 4000 : 0) });
  const [busy, setBusy] = useState(""), [adding, setAdding] = useState<Seen | "new" | null>(null), [picked, setTo] = useState<Contact[] | null>(null), [sending, setSending] = useState(false);
  if (!who) return null;
  const put = (w: Who) => void mutate(w, false), has = new Set(who.guests.map((g) => g.contact)), made = who.status === "approved" || who.status === "published";
  const toggle = async (p: Who["people"][number]) => { setBusy(p.id); const r = await tell<Who>("readers", { trip: trip.id, user: p.id, yes: !p.gets }); if (r) put(r); setBusy(""); };
  const end = async (id: string) => { setBusy(id); const r = await tell<Who>("guests", { trip: trip.id, end: id }); if (r) { put(r); toast.success("The link has ended."); } setBusy(""); };
  const later = async (what: "tell" | "mine") => { setBusy(what); const r = await tell<Who>("readers", { trip: trip.id, late: what }); if (r) put(r); setBusy(""); };
  // Whom somebody chose for every trip is chosen here already. Nothing goes out before Send is pressed.
  const to = picked ?? who.contacts.filter((c) => c.send === "yes" && !has.has(c.id) && who.seen.some((s) => s.contact === c.id));
  const pick = (c: Contact) => { void mutate(); if (!has.has(c.id)) setTo(to.some((x) => x.id === c.id) ? to : [...to, c]); };
  const never = new Set(who.contacts.filter((c) => c.send === "no").map((c) => c.id)), strangers = who.seen.filter((s) => !(s.contact && (has.has(s.contact) || never.has(s.contact) || to.some((c) => c.id === s.contact))));
  return (
    <Card><CardHeader><CardTitle>Who gets the album</CardTitle><CardDescription>{GETS[who.gets]}</CardDescription></CardHeader>
      <CardContent className="grid gap-5 text-sm">
        {who.no.length > 0 && <p className="flex gap-2 rounded-lg border border-warn/50 p-3"><CircleAlert className="mt-0.5 size-4 shrink-0 text-warn" />{list(who.no)} said no to sharing photos of trips and has photos in this one, so nobody else is added.</p>}
        <div className="flex flex-wrap gap-1.5">{who.people.map((p) => <Chip key={p.id} on={p.gets} disabled={p.of || !!busy} title={p.of ? "One of the people whose trip it is" : p.photos ? `${count(p.photos, "photo")} of or by ${p.name} on this trip` : undefined} onClick={() => toggle(p)}>
          {busy === p.id ? <Loader2 className="size-3.5 animate-spin" /> : p.gets ? <Check className="size-3.5" /> : <Plus className="size-3.5" />}{p.id === me.user ? "You" : p.name}{!p.of && p.photos > 0 && <span className="text-muted-foreground">was there</span>}</Chip>)}</div>
        {who.late.length > 0 && <div className="grid gap-2 rounded-lg border p-3"><p><b className="font-medium">Added to the album later:</b> {list(who.late.map((l) => `${count(l.n, "photo")} by ${l.by ?? "guests"}`))}.</p>
          <p className="text-muted-foreground">{who.late.every((l) => l.told) ? "The next run also labels these and writes about them. It shows the price first." : "The best of each view is scored, and picked for the album and for print like all others. The texts stay as they are."}</p>
          <div className="flex flex-wrap gap-2">{who.late.some((l) => !l.told) && <Button size="sm" variant="outline" disabled={!!busy} onClick={() => later("tell")}>Write about them too</Button>}
            {who.late.some((l) => !l.by) && <Button size="sm" variant="ghost" disabled={!!busy} onClick={() => later("mine")}>No guest took these, I did</Button>}</div></div>}
        <div className="grid gap-3 border-t pt-4"><div><p className="font-medium">Guests without an account</p><p className="text-muted-foreground">They open the album with a link, by mail or as you pass it on.</p></div>
          {who.guests.map((g) => <div key={g.id} className="flex flex-wrap items-center gap-2 rounded-lg border p-3"><div className="min-w-48 flex-1"><p className="font-medium">{g.name} <span className="font-normal text-muted-foreground">{g.email}</span></p>
            <p className="flex items-center gap-1.5 text-muted-foreground">{g.sent ? <><MailCheck className="size-3.5" />Sent {when(g.sent)}</> : g.problem ? <><CircleAlert className="size-3.5 text-warn" />Waits: {g.problem}</> : !g.made ? <><Loader2 className="size-3.5 animate-spin" />The link is being made</> : g.mail ? <><Loader2 className="size-3.5 animate-spin" />The mail goes out</> : "The link is ready to pass on"}{g.upload && " · may add photos"}</p></div>
            {g.url && <Button size="sm" variant="outline" onClick={async () => { await navigator.clipboard.writeText(g.url!); toast.success(`Copied the link for ${g.name}.`); }}><Copy />Copy link</Button>}
            <Button size="sm" variant="ghost" disabled={!!busy} onClick={() => end(g.id)}>{busy === g.id ? <Loader2 className="animate-spin" /> : <Link2Off />}End</Button></div>)}
          {strangers.length > 0 && <div className="grid gap-2"><p className="text-muted-foreground">Seen on this trip. Click somebody to share with them:</p><div className="flex flex-wrap gap-2">{strangers.map((s) => { const c = who.contacts.find((x) => x.id === s.contact); return <FaceButton key={s.person} person={s.person} name={s.name} below={c ? count(s.photos, "photo") : "No address yet"} onClick={() => (c ? pick(c) : setAdding(s))} />; })}</div></div>}
          {adding ? <Add key={adding === "new" ? "new" : adding.person} contacts={who.contacts} start={adding === "new" ? null : adding} done={() => setAdding(null)} add={pick} />
            : <div className="flex flex-wrap items-center gap-2">{to.map((c) => <span key={c.id} className="inline-flex items-center gap-1 rounded-full bg-muted px-3 py-1">{c.name}<button type="button" aria-label={`Without ${c.name}`} onClick={() => setTo(to.filter((x) => x.id !== c.id))}><X className="size-3.5" /></button></span>)}
              <Button size="sm" variant="outline" onClick={() => setAdding("new")}><UserPlus />Add a guest</Button>
              {to.length > 0 && <Button size="sm" disabled={!made || who.no.length > 0} onClick={() => setSending(true)}><Mail />Share with {count(to.length, "guest")}</Button>}
              {to.length === 0 && who.mail && made && <Button size="sm" variant="outline" onClick={() => setSending(true)}><Mail />Tell everybody in the album</Button>}</div>}
          {!made && to.length > 0 && <p className="text-muted-foreground">Make the album first. Then the links can be made.</p>}
        </div>
      </CardContent>
      {sending && <Send who={who} to={to} me={me} trip={trip.id} close={() => setSending(false)} put={(w) => { put(w); setTo(null); }} />}
    </Card>
  );
}
