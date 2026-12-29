"use client";
import { useState } from "react";
import useSWR from "swr";
import { Check, CircleAlert, Copy, ImagePlus, Link2Off, Loader2, Mail, MailCheck, MailPlus, Plus, UserPlus, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Chip, Photo } from "@/components/bits";
import { Person, Unknown, type Loose, useCompany, type Company, type Row } from "@/components/company";
import { Nobody, Somebody } from "@/components/somebody";
import { Add, FaceButton, Send, type Adds, type Contact, type Who } from "@/components/readers";
import { post, tell } from "@/lib/api";
import { count, list, num, when } from "@/lib/format";
import type { Me, Trip } from "@/lib/site";
import { cn } from "@/lib/utils";

const FEW = 14;
const GETS = { there: "Everybody with an account who was there gets the album, also if it is in Immich already.", ask: "Click who was there and should get the album too.", members: "The people whose trip it is get the album. Click others to add them." };
const ADDS: Record<Adds, [string, string]> = { no: ["No", "Guests only look."], look: ["After a look", "What they send waits under “From guests” until somebody on the trip takes it in."], straight: ["Straight in", "What they send is in the album at once."] };
type Face = { person: string; owner: string; name: string; photos: number; user?: string; contact?: string | null; row?: Row };

/** Everybody recognised on one trip, and in the same place who gets its album: people with an account by a click, all others as guests with a link of
 * their own. A face opens the page about them; one without a name can be named here, with an address. */
export function There({ trip, me, show, setShow, sent }: { trip: Trip; me: Me; show: string | null; setShow: (person: string | null) => void; sent: () => void }) {
  const { data: d, error, mutate } = useSWR<Company, Error>(["there", trip.id], () => post<Company>("company", { trip: trip.id }), { revalidateOnFocus: false });
  const { data: who, mutate: mutateWho } = useSWR<Who, Error>(["readers", trip.id, trip.status], () => post<Who>("readers", { trip: trip.id }), { revalidateOnFocus: false, refreshInterval: (w) => (w?.guests.some((g) => !g.made || (g.mail && !g.sent)) ? 4000 : 0) });
  const [open, setOpen] = useState<string | null>(null), [naming, setNaming] = useState<Row | null>(null), [bare, setBare] = useState<Loose | null>(null), [all, setAll] = useState(false), [gone, setGone] = useState<string[]>([]), { data: whole, mutate: again } = useCompany();
  const [busy, setBusy] = useState(""), [adding, setAdding] = useState<Face | "new" | null>(null), [picked, setTo] = useState<Contact[] | null>(null), [sending, setSending] = useState(false);
  if (error) return null;
  if (!d || !who) return <Card><CardContent className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" />Looking who is in these photos</CardContent></Card>;

  const rows = [...d.accounts, ...d.people].sort((a, b) => b.photos - a.photos), everybody = whole ? [...whole.people, ...whole.accounts] : rows, x = everybody.find((p) => p.person === open || p.also.some((a) => a.person === open)) ?? rows.find((p) => p.person === open);
  const held = new Set(rows.flatMap((r) => [r.person, ...r.also.map((a) => a.person)])), names = new Set(rows.map((r) => r.name.toLowerCase()));
  // Some are only on photos of the others that this person cannot open: they were there all the same.
  const known: Face[] = [...rows.map((r) => ({ ...r, contact: r.contact ?? who.seen.find((s) => s.person === r.person)?.contact, row: r })), ...who.seen.filter((s) => !held.has(s.person) && !names.has(s.name.toLowerCase()))];
  const unnamed = d.unnamed.filter((r) => !gone.includes(r.person)), contacts = who.contacts, strange = unnamed.length + d.loose.length, faces = all ? unnamed : unnamed.slice(0, FEW), loose = all ? d.loose : d.loose.slice(0, Math.max(0, FEW - unnamed.length)), rest = who.people.filter((p) => !known.some((r) => r.user === p.id)), made = who.status === "approved" || who.status === "published";
  const has = new Set(who.guests.map((g) => g.contact)), guest = (r: Face) => contacts.find((c) => c.id === r.contact), link = (r: Face) => who.guests.find((g) => g.contact && g.contact === r.contact);

  const changed = () => { void mutate(); void mutateWho(); void again(); }, put = (c: Company | null) => { void (c ? again(c, false) : again()); void mutate(); void mutateWho(); }, set = (w: Who) => void mutateWho(w, false);
  const toggle = async (p: Who["people"][number]) => { setBusy(p.id); const r = await tell<Who>("readers", { trip: trip.id, user: p.id, yes: !p.gets }); if (r) set(r); setBusy(""); };
  const end = async (id: string) => { setBusy(id); const r = await tell<Who>("guests", { trip: trip.id, end: id }); if (r) { set(r); toast.success("The link has ended."); } setBusy(""); };
  const adds = async (body: { adds: Adds } | { link: string; upload: boolean }) => { setBusy("link" in body ? `add${body.link}` : "adds"); const r = await tell<Who>("guests", { trip: trip.id, ...body }); if (r) { set(r); toast.success("Saved. The links that are out keep their address."); } setBusy(""); };
  const copy = async (url: string, what: string) => { await navigator.clipboard.writeText(url); toast.success(what); };
  const later = async (what: "tell" | "mine") => { setBusy(what); const r = await tell<Who>("readers", { trip: trip.id, late: what }); if (r) set(r); setBusy(""); };
  // Whom somebody chose for every trip is chosen here already. Nothing goes out before Send is pressed.
  const to = picked ?? contacts.filter((c) => c.send === "yes" && !has.has(c.id) && known.some((r) => r.contact === c.id));
  const pick = (c: Contact) => { changed(); if (!has.has(c.id)) setTo(to.some((k) => k.id === c.id) ? to : [...to, c]); }, drop = (id: string) => setTo(to.filter((k) => k.id !== id));
  const invite = (r: Face) => { const c = guest(r); if (!c) setAdding(r); else if (to.some((k) => k.id === c.id)) drop(c.id); else pick(c); };

  // Whoever is looked at, and the next one in the row.
  const line = known.filter((r) => r.row), at = line.findIndex((r) => r.person === show || r.user === show || r.row!.also.some((a) => a.person === show)), step = (by: number) => { const r = line[(Math.max(at, 0) + by + line.length) % line.length]; setShow(r.person); };
  const access = (r: Face) => {
    if (r.user) {
      const p = who.people.find((k) => k.id === r.user);
      return p && (p.of ? <span className="inline-flex h-6 items-center gap-1 text-muted-foreground" title="One of the people whose trip it is"><Check className="size-3.5" />{made ? "Has" : "Gets"} the album</span>
        : <Button size="xs" className="max-sm:h-9" variant={p.gets ? "secondary" : "outline"} disabled={!!busy} aria-pressed={p.gets} title={p.gets ? "Gets the album. Click to take it back" : "Give them the album in Immich"} onClick={() => toggle(p)}>{busy === p.id ? <Loader2 className="animate-spin" /> : p.gets ? <Check /> : <Plus />}{p.gets ? `${made ? "Has" : "Gets"} the album` : "Give album"}</Button>);
    }
    const c = guest(r), g = link(r), on = !!c && to.some((k) => k.id === c.id);
    return <span className="flex items-center gap-1">
      {g ? <span className="grid size-7 place-items-center text-good" title={g.sent ? `Guest. The link was sent ${when(g.sent)}` : "Guest. See the link below"}><MailCheck className="size-4" /><span className="sr-only">Guest already</span></span>
        : <Button size="icon-sm" className="max-sm:size-10" variant={on ? "default" : "outline"} aria-pressed={on} aria-label={on ? `${r.name} is chosen as a guest` : `Give ${r.name} a guest account`} title={on ? "Chosen as a guest. Click to take back" : c ? "Give a guest account: a link of their own to this album" : "Give a guest account. Their mail address is asked first"} onClick={() => invite(r)}>{on ? <Check /> : <UserPlus />}</Button>}
      <Button size="icon-sm" className="max-sm:size-10" variant="ghost" title={c ? `${c.email}. Click to change it` : "Add a mail address"} aria-label={c ? `Address of ${r.name}` : `Add an address for ${r.name}`} onClick={() => (r.row ? setOpen(r.person) : setAdding(r))}>{c ? <Mail /> : <MailPlus className="text-muted-foreground" />}</Button></span>;
  };

  return (
    <Card><CardHeader><CardTitle>Who is in it, and who gets the album</CardTitle><CardDescription className="max-w-prose">{GETS[who.gets]} All others can have a guest account: a link of their own, without signing in. Choose a face to see their photos, trips and memories.</CardDescription></CardHeader>
      <CardContent className="grid gap-5 text-sm">
        {who.no.length > 0 && <p className="flex gap-2 rounded-lg border border-warn/50 p-3"><CircleAlert className="mt-0.5 size-4 shrink-0 text-warn" />{list(who.no)} said no to sharing photos of trips and has photos in this one, so nobody else is added.</p>}
        {known.length > 0 && <ul className="grid grid-cols-3 gap-x-2 gap-y-4 sm:flex sm:flex-wrap">{known.map((r) => { const face = <><Photo src={`/api/seen/${r.person}.jpg`} alt="" className={cn("size-20 rounded-full object-cover", (r.user ? who.people.some((p) => p.id === r.user && p.gets) : !!link(r)) && "ring-2 ring-primary ring-offset-2 ring-offset-card")} /><span className="line-clamp-2 font-medium">{r.user === me.user ? "You" : r.name}</span><span className="text-muted-foreground">{count(r.photos, "photo")}</span></>; return <li key={r.person} className="grid content-start justify-items-center gap-1.5 text-center text-xs sm:w-28">
          {r.row ? <button type="button" onClick={() => setShow(r.person)} className="grid w-full justify-items-center gap-1 rounded-lg p-1 outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50">{face}</button> : <span className="grid w-full justify-items-center gap-1 p-1">{face}</span>}{access(r)}</li>; })}</ul>}
        {adding ? <Add key={adding === "new" ? "new" : adding.person} contacts={contacts.filter((c) => !has.has(c.id))} start={adding === "new" ? null : adding} done={() => setAdding(null)} add={pick} />
          : <div className="flex flex-wrap items-center gap-2">{to.map((c) => <span key={c.id} className="inline-flex items-center gap-1 rounded-full bg-muted px-3 py-1">{c.name}<button type="button" aria-label={`Without ${c.name}`} onClick={() => drop(c.id)}><X className="size-3.5" /></button></span>)}
            {to.length > 0 && <Button size="sm" disabled={!made || who.no.length > 0} onClick={() => setSending(true)}><Mail />Share with {count(to.length, "guest")}</Button>}
            <Button size="sm" variant="outline" onClick={() => setAdding("new")}><UserPlus />A guest who is not in the photos</Button>
            {to.length === 0 && who.mail && made && <Button size="sm" variant="outline" onClick={() => setSending(true)}><Mail />Tell everybody in the album</Button>}
            {!made && to.length > 0 && <p className="w-full text-muted-foreground">Make the album first. Then the links can be made.</p>}</div>}
        {who.upload && <section className="grid gap-2 border-t pt-4" aria-label="Photos of guests"><h3 className="font-medium">May guests add photos?</h3><ToggleGroup type="single" variant="outline" value={who.adds} disabled={!!busy} onValueChange={(v) => v && adds({ adds: v as Adds })} className="flex-wrap">{(Object.keys(ADDS) as Adds[]).map((k) => <ToggleGroupItem key={k} value={k}>{ADDS[k][0]}</ToggleGroupItem>)}</ToggleGroup><p className="text-muted-foreground">{ADDS[who.adds][1]} For this album, and at any time.{who.adds !== "no" && " Each guest can be switched off alone below."}</p></section>}
        {who.guests.length > 0 && <section className="grid gap-2 border-t pt-4" aria-label="Guests"><h3 className="font-medium">Guests of this album</h3>{who.guests.map((g) => <div key={g.id} className="flex flex-wrap items-center gap-2 rounded-lg border p-3"><div className="min-w-48 flex-1"><p className="font-medium">{g.name} <span className="font-normal text-muted-foreground">{g.email}</span></p>
          <p className="flex items-center gap-1.5 text-muted-foreground">{g.sent ? <><MailCheck className="size-3.5" />Sent {when(g.sent)}</> : g.problem ? <><CircleAlert className="size-3.5 text-warn" />Waits: {g.problem}</> : !g.made ? <><Loader2 className="size-3.5 animate-spin" />The link is being made</> : g.mail ? <><Loader2 className="size-3.5 animate-spin" />The mail goes out</> : g.replaced ? <><CircleAlert className="size-3.5 text-warn" />Their old link was deleted {when(g.replaced)}, because Immich would not close it for uploads. Please send them this new one.</> : "The link is ready to pass on"}</p>
          {g.came > 0 && <button type="button" onClick={sent} className="text-left underline underline-offset-4">{count(g.came, "photo")} sent{g.waits ? `, ${num(g.waits)} to look at` : ""}</button>}
          {g.sent && g.problem && <p className="flex items-center gap-1.5 text-warn"><CircleAlert className="size-3.5" />Waits: {g.problem}</p>}</div>
          {who.adds !== "no" && <Label htmlFor={`add-${g.id}`} className="flex items-center gap-2 font-normal"><Switch id={`add-${g.id}`} checked={g.upload} disabled={!!busy} onCheckedChange={(upload) => adds({ link: g.id, upload })} />May add photos</Label>}
          {g.url && <Button size="sm" variant="outline" onClick={() => copy(g.url!, `Copied the link for ${g.name}.`)}><Copy />Copy link</Button>}
          {g.add && <Button size="sm" variant="outline" title="Where this guest adds photos" onClick={() => copy(g.add!, `Copied the link where ${g.name} adds photos.`)}><ImagePlus />Copy link to add</Button>}
          <Button size="sm" variant="ghost" disabled={!!busy} onClick={() => end(g.id)}>{busy === g.id ? <Loader2 className="animate-spin" /> : <Link2Off />}End</Button></div>)}</section>}
        {rest.length > 0 && <section className="grid gap-2 border-t pt-4" aria-label="Others with an account"><h3 className="font-medium">Others with an account</h3><div className="flex flex-wrap gap-1.5">{rest.map((p) => <Chip key={p.id} on={p.gets} disabled={p.of || !!busy} title={p.of ? "One of the people whose trip it is" : p.photos ? `${count(p.photos, "photo")} of or by ${p.name} on this trip` : undefined} onClick={() => toggle(p)}>
          {busy === p.id ? <Loader2 className="size-3.5 animate-spin" /> : p.gets ? <Check className="size-3.5" /> : <Plus className="size-3.5" />}{p.id === me.user ? "You" : p.name}{!p.of && p.photos > 0 && <span className="text-muted-foreground">was there</span>}</Chip>)}</div></section>}
        {who.late.length > 0 && <div className="grid gap-2 rounded-lg border p-3"><p><b className="font-medium">Added to the album later:</b> {list(who.late.map((l) => `${count(l.n, "photo")} by ${l.by ?? "guests"}`))}.</p>
          <p className="text-muted-foreground">{who.late.every((l) => l.told) ? "The next run also labels these and writes about them. It shows the price first." : "The best of each view is scored, and picked for the album and for print like all others. The texts stay as they are."}</p>
          <div className="flex flex-wrap gap-2">{who.late.some((l) => !l.told) && <Button size="sm" variant="outline" disabled={!!busy} onClick={() => later("tell")}>Write about them too</Button>}
            {who.late.some((l) => !l.by) && <Button size="sm" variant="ghost" disabled={!!busy} onClick={() => later("mine")}>No guest took these, I did</Button>}</div></div>}
        {strange > 0 && <section className="grid gap-2 border-t pt-4" aria-label="Without a name"><div><h3 className="font-medium">Who are they?</h3><p className="text-muted-foreground">{count(strange, "face")} without a name on this trip. Choose one to see it large with their other photos, and to say who it is. With a mail address you can share the album with them. Somebody who is missing here can be added on any photo, under “Who is on it”.</p></div>
          <div className="grid grid-cols-3 justify-items-center gap-2 sm:flex sm:flex-wrap">{faces.map((r) => <FaceButton key={r.person} person={r.person} name="Who is this?" below={`${count(r.photos, "photo")}${r.of ? `, by ${r.of.split(" ")[0]}` : ""}`} onClick={() => setNaming(r)} />)}{loose.map((x) => <FaceButton key={x.face} face={x.face} person={x.face} name={x.like ? `${x.like.name}?` : "Who is this?"} below={`${count(x.photos, "photo")}${x.of ? `, by ${x.of.split(" ")[0]}` : ""}`} onClick={() => setBare(x)} />)}</div>
          {strange > FEW && <Button size="sm" variant="ghost" className="justify-self-start" onClick={() => setAll(!all)}>{all ? "Fewer" : `${num(strange - FEW)} more`}</Button>}</section>}
      </CardContent>
      {show && <Somebody key={show} id={show} trip={trip.id} here={at >= 0 ? line[at].photos : undefined} names={me.names} go={line.length > 1 && at >= 0 ? step : undefined} close={() => setShow(null)} edit={() => { const p = at >= 0 ? line[at].person : show; setShow(null); setOpen(p); }} />}
      <Dialog open={!!bare} onOpenChange={(o) => !o && setBare(null)}>{bare && <Nobody key={bare.face} x={bare} trip={trip.id} close={() => setBare(null)} />}</Dialog>
      {sending && <Send who={who} to={to} me={me} trip={trip.id} close={() => setSending(false)} put={(w) => { set(w); setTo(null); }} />}
      <Dialog open={!!x} onOpenChange={(o) => !o && setOpen(null)}>{x && <Person key={x.person} x={x} contacts={contacts} done={changed} close={() => setOpen(null)} all={everybody} put={put} />}</Dialog>
      <Dialog open={!!naming} onOpenChange={(o) => !o && setNaming(null)}>{naming && <Unknown key={naming.person} x={naming} all={everybody} contacts={contacts} put={put} sent={(p, there) => setGone((g) => there ? g.filter((q) => q !== p) : [...g, p])} close={() => setNaming(null)} />}</Dialog>
    </Card>);
}
