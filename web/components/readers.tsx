"use client";
import { useState } from "react";
import { Check, Loader2, Mail, Plus } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { Chip, Photo, Suggest } from "@/components/bits";
import { tell } from "@/lib/api";
import { count, list } from "@/lib/format";
import type { Me } from "@/lib/site";

export type Contact = { id: string; name: string; email: string; person: string | null; by: string; send: "yes" | "ask" | "no" };
export type Seen = { name: string; photos: number; owner: string; person: string; contact: string | null };
type Letter = { subject: string; body: string; plain: string; inside: string };
/** How guests may add photos to an album. */
export type Adds = "no" | "look" | "straight";
export type Who = {
  gets: "there" | "ask" | "members"; status: string; upload: boolean; adds: Adds; mail: boolean; mail_to: "guests" | "all"; told: Record<string, string | null>; no: string[]; letter: Letter; seen: Seen[]; contacts: Contact[];
  people: { id: string; name: string; of: boolean; gets: boolean; photos: number; said: boolean | null }[];
  late: { by: string | null; n: number; told: boolean }[];
  guests: { id: string; contact: string | null; name: string; email: string; upload: boolean; made: boolean; mail: boolean; sent: string | null; replaced: string | null; url: string | null; add: string | null; came: number; waits: number; problem: string | null }[];
};

/** Somebody by their face. The picture comes from a trip this person was on. */
export const FaceButton = ({ person, face, name, below, onClick, on }: { person: string; face?: string; name: string; below: string; onClick: () => void; on?: boolean }) => (
  <button type="button" aria-pressed={on} onClick={onClick} className="grid w-24 content-start justify-items-center gap-1 rounded-lg p-1 text-center text-xs outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50 aria-pressed:bg-primary/10">
    <Photo src={face ? `/api/cut/${face}.jpg` : `/api/seen/${person}.jpg`} alt="" className="size-20 rounded-full object-cover" /><span className="line-clamp-2 font-medium">{name}</span><span className="text-muted-foreground">{below}</span>
  </button>);

/** A name and an address, completed from those that are known. */
export function Add({ contacts, start, done, add }: { contacts: Contact[]; start: { name: string; owner: string; person: string } | null; done: () => void; add: (c: Contact) => void }) {
  const [name, setName] = useState(start?.name ?? ""), [email, setEmail] = useState(""), [busy, setBusy] = useState(false), typed = (email || name).trim().toLowerCase();
  const known = contacts.filter((c) => (typed ? `${c.name} ${c.email}`.toLowerCase().includes(typed) : !start)).slice(0, 8);  // those that are known come first: nobody is typed in twice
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
      {known.length > 0 && <div className="flex flex-wrap items-center gap-1.5 text-sm"><span className="text-muted-foreground">Already known:</span>{known.map((c) => <Suggest key={c.id} title={c.email} onClick={() => { add(c); done(); }}>{c.name} · {c.email}</Suggest>)}</div>}
      <p className="text-xs text-muted-foreground">{start ? `Kept with the face of ${start.name}, so Almanac knows the address on the next trip. ` : ""}Everybody who may use this page sees the addresses. They never go to a model.</p>
      <div className="flex gap-2"><Button type="submit" size="sm" disabled={busy || !name.trim() || !email.includes("@")}>{busy ? <Loader2 className="animate-spin" /> : <Check />}Save</Button><Button type="button" size="sm" variant="ghost" onClick={done}>Cancel</Button></div>
    </form>
  );
}

/** Everything that leaves is shown first: to whom, and in what words. */
export function Send({ who, to, me, trip, close, put }: { who: Who; to: Contact[]; me: Me; trip: string; close: () => void; put: (w: Who) => void }) {
  const members = who.people.filter((p) => p.gets), [tell_, setTell] = useState<string[]>(who.mail_to === "all" && who.mail ? members.map((p) => p.id) : []);
  const [upload, set] = useState(who.adds !== "no"), [letter, setLetter] = useState(who.letter), [busy, setBusy] = useState("");
  // The text for guests follows the switch as long as nobody wrote in it.
  const setUpload = (on: boolean) => { set(on); if (letter.body === (on ? who.letter.plain : who.letter.body)) setLetter({ ...letter, body: on ? who.letter.body : who.letter.plain }); }, two = upload && who.adds === "look";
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
      {who.adds !== "no" && to.length > 0 && <Label htmlFor="guest-upload" className="flex items-center gap-3 font-normal"><Switch id="guest-upload" checked={upload} onCheckedChange={setUpload} /><span>They may add their own photos. {who.adds === "look" ? "These wait until somebody on the trip takes them into the album." : "These are in the album at once."} They belong to the library of whoever owns the album.</span></Label>}
      <div className="grid gap-1.5"><Label htmlFor="mail-subject">Subject</Label><Input id="mail-subject" value={letter.subject} onChange={(e) => setLetter({ ...letter, subject: e.target.value })} /></div>
      {to.length > 0 && <div className="grid gap-1.5"><Label htmlFor="mail-body">Text for guests</Label><Textarea id="mail-body" rows={9} value={letter.body} onChange={(e) => setLetter({ ...letter, body: e.target.value })} /><p className="text-xs text-muted-foreground">{"{name}"} becomes each guest&apos;s first name and {"{link}"} their link.{two && <> {"{add}"} is where they add photos.</>}</p>{letter.body.includes("{add}") !== two && <p className="text-xs text-warn">{two ? "The text needs {add} where the link for adding photos goes." : "Please take {add} out of the text: these guests add no photos."}</p>}</div>}
      {tell_.length > 0 && <div className="grid gap-1.5"><Label htmlFor="mail-inside">Text for those with an account</Label><Textarea id="mail-inside" rows={5} value={letter.inside} onChange={(e) => setLetter({ ...letter, inside: e.target.value })} /><p className="text-xs text-muted-foreground">Here {"{link}"} opens the album in Immich, after signing in.</p></div>}
      <DialogFooter className="gap-2">{to.length > 0 && <Button variant="outline" disabled={!!busy} onClick={() => go("link")}>{busy === "link" && <Loader2 className="animate-spin" />}Only make the links</Button>}
        <Button disabled={!!busy || !who.mail || !(to.length + tell_.length) || (to.length > 0 && (!letter.body.includes("{link}") || letter.body.includes("{add}") !== two)) || (tell_.length > 0 && !letter.inside.includes("{link}"))} onClick={() => go("mail")}>{busy === "mail" ? <Loader2 className="animate-spin" /> : <Mail />}Send {count(to.length + tell_.length, "mail")}</Button></DialogFooter>
      {!who.mail && <p className="text-xs text-muted-foreground">No mail account is set up, so copy the links and send them yourself.</p>}
    </DialogContent></Dialog>
  );
}
