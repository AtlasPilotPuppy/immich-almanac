"use client";
import { useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { Check, Loader2, Pencil, UserPlus, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Photo } from "@/components/bits";
import { useCompany, type Row } from "@/components/company";
import type { Box } from "@/components/viewer";
import { post, tell } from "@/lib/api";
import { count, list } from "@/lib/format";
import { cn } from "@/lib/utils";

export type OnIt = { face: string | null; box: Box["at"] | null; owner: string | null; person: string | null; id: string | null; name: string; you: boolean; hand: boolean; undo: boolean; there: { state: "asked" | "made"; why: string | null; of: string } | null; may: boolean };
type Said = { faces: OnIt[]; alike?: string[] };
/** Who is on this photo. */
export const useOnPhoto = (photo: string | null | undefined) => useSWR<Said, Error>(photo ? ["who", photo] : null, () => post<Said>("who", { photo }), { revalidateOnFocus: false, refreshInterval: (d) => (d?.faces.some((f) => f.there?.state === "asked" && !f.there.why) ? 4000 : 0) });
/** Everything that tells who is where is asked for again. */
export const useWhoChanged = () => { const { mutate } = useSWRConfig(); return () => void mutate((k) => k === "company" || (Array.isArray(k) && ["there", "readers", "who", "person", "with"].includes(k[0] as string))); };

/** Say who somebody is: one of those known here by a click, or a new name, and their address if wanted. */
export function Naming({ body, say = "Who is this?", done, cancel, more }: { body: object; say?: string; done: (r: Said, name: string) => void; cancel: () => void; more?: React.ReactNode }) {
  const { data: all } = useCompany(), [text, setText] = useState(""), [email, setEmail] = useState(""), [busy, setBusy] = useState(false), [other, setOther] = useState(false), typed = text.trim().toLowerCase(), changed = useWhoChanged();
  const rows = [...(all?.accounts ?? []), ...(all?.people ?? [])].sort((a, b) => b.photos - a.photos), hits = (typed ? rows.filter((r) => r.name.toLowerCase().split(/\s+/).some((w) => w.startsWith(typed)) || r.name.toLowerCase().startsWith(typed)) : rows).slice(0, typed ? 6 : 8);
  const twin = typed ? rows.find((r) => r.name.toLowerCase() === typed) : undefined;
  const save = async (r?: Row) => { setBusy(true); const got = await tell<Said>("who", { ...body, ...(r ? { with: [r.owner, r.person] } : { name: text.trim(), ...(other && { other }), ...(email.trim() && { email }) }) }); setBusy(false); if (got) { const name = r?.name ?? text.trim(); toast.success(`${name} is on ${"photo" in body ? "this photo" : "these photos"}.`); changed(); done(got, name); } };
  return (
    <form className="grid gap-3 rounded-lg border p-3 text-sm" onSubmit={(e) => { e.preventDefault(); if (text.trim()) void save(twin && !other ? twin : undefined); }}>
      <div className="grid gap-1.5"><Label htmlFor="naming">{say}</Label><Input id="naming" value={text} autoComplete="off" autoFocus={typeof matchMedia !== "undefined" && matchMedia("(pointer: fine)").matches} maxLength={60} placeholder="Type a name" onChange={(e) => { setText(e.target.value); setOther(false); }} /></div>
      {hits.length > 0 && <div className="flex flex-wrap gap-1.5" role="group" aria-label="Known here">{hits.map((r) => <button key={r.person} type="button" disabled={busy} onClick={() => save(r)} title={`${count(r.photos, "photo")} on your trips`} className="inline-flex min-h-9 items-center gap-1.5 rounded-full border py-0.5 pr-3 pl-0.5 outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50"><Photo src={`/api/seen/${r.person}.jpg`} alt="" className="size-8 rounded-full object-cover" />{r.name}</button>)}</div>}
      {typed && !twin && <div className="grid gap-1.5"><Label htmlFor="naming-mail">Mail address, if you like</Label><Input id="naming-mail" type="email" value={email} autoComplete="off" onChange={(e) => setEmail(e.target.value)} /><p className="text-xs text-muted-foreground">With it you can share the album with them. Nothing is sent now.</p></div>}
      {twin && <label className="flex items-center gap-2 text-muted-foreground"><input type="checkbox" className="size-4 accent-primary" checked={other} onChange={(e) => setOther(e.target.checked)} />Somebody else who is also called {twin.name}</label>}
      {more}
      <div className="flex gap-2"><Button size="sm" disabled={busy || !text.trim() || (!!email.trim() && !email.includes("@"))}>{busy ? <Loader2 className="animate-spin" /> : <Check />}Save</Button><Button type="button" size="sm" variant="ghost" onClick={cancel}>Cancel</Button></div>
    </form>);
}

/** What Immich knows of those somebody named here. */
const inImmich = (faces: OnIt[]) => {
  const by = faces.filter((f) => f.hand && f.name), of = (f: OnIt) => (f.there?.of ? `${f.there.of.split(" ")[0]}’s Immich` : "your Immich"), who = (l: OnIt[]) => list(l.map((f) => f.name)), there = by.filter((f) => f.there?.state === "made"), wait = by.filter((f) => f.there?.state === "asked"), none = by.filter((f) => !f.face);
  return [there.length && `${who(there)}: in ${of(there[0])} too, which recognises them on new photos.`,
    wait.length && (wait[0].there!.why ? `${who(wait)}: not in ${of(wait[0])} yet, as ${wait[0].there!.why.replace(/ yet$/, "")}. It follows by itself once that is changed.` : `${who(wait)}: on the way into ${of(wait[0])}.`),
    none.length && `${who(none)}: no face was found on this photo, so Immich cannot learn them from it. Name them on one where their face shows.`].filter((x): x is string => !!x);
};

/** Who is on the photo, beside it: named, still without a name, and whoever is missing. open: a face leads on. */
export function OnPhoto({ photo, trip, open, asked, ask }: { photo: string; trip?: string; open?: (person: string) => void; asked: string | null; ask: (face: string | null) => void }) {
  const { data: d, mutate } = useOnPhoto(photo), [alike, setAlike] = useState<{ faces: string[]; who: OnIt } | null>(null), [busy, setBusy] = useState(false), changed = useWhoChanged();
  if (!d) return null;
  const named = d.faces.filter((f) => f.name), bare = d.faces.filter((f) => !f.name), one = d.faces.find((f) => f.face === asked), told = inImmich(d.faces);
  const off = async (f: OnIt) => { setBusy(true); const r = await tell<Said>("who", { photo, remove: [f.owner, f.person] }); setBusy(false); if (r) { void mutate(r, false); changed(); toast.success(`${f.name} is taken off this photo.`); } };
  const both = async () => { setBusy(true); const r = await tell<Said>("who", { trip, faces: alike!.faces, with: [alike!.who.owner, alike!.who.person] }); setBusy(false); if (r) { setAlike(null); changed(); toast.success("Saved."); } };
  return (
    <div className="grid gap-2.5 text-sm"><div className="flex items-center justify-between gap-2"><b className="font-medium">Who is on it</b>{asked === null && <Button size="xs" variant="outline" onClick={() => ask("new")}><UserPlus />Add somebody</Button>}</div>
      {d.faces.length > 0 ? <ul className="flex flex-wrap gap-1.5">{named.map((f) => <li key={f.person} className="inline-flex min-h-9 items-center rounded-full border"><button type="button" disabled={!open} onClick={() => open?.(f.person!)} className="inline-flex items-center gap-1.5 rounded-full py-0.5 pr-3 pl-0.5 outline-none enabled:hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50">
          <Photo src={f.face ? `/api/cut/${f.face}.jpg` : `/api/seen/${f.person}.jpg`} alt="" className="size-8 rounded-full object-cover" />{f.you ? "You" : f.name}</button>{f.undo && <button type="button" disabled={busy} aria-label={`${f.name} is not on it`} title="Not on it" onClick={() => off(f)} className="mr-1 grid size-7 place-items-center rounded-full text-muted-foreground outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50"><X className="size-3.5" /></button>}{f.there?.state === "made" && f.may && <button type="button" aria-pressed={asked === f.face} aria-label={`This is not ${f.name}`} title="It is somebody else" onClick={() => ask(asked === f.face ? null : f.face)} className="mr-1 grid size-7 place-items-center rounded-full text-muted-foreground outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50"><Pencil className="size-3.5" /></button>}</li>)}
        {bare.map((f) => <li key={f.face}><button type="button" aria-pressed={asked === f.face} onClick={() => ask(asked === f.face ? null : f.face)} className="inline-flex min-h-9 items-center gap-1.5 rounded-full border border-dashed py-0.5 pr-3 pl-0.5 outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50 aria-pressed:border-solid aria-pressed:border-primary"><Photo src={`/api/cut/${f.face}.jpg`} alt="" className="size-8 rounded-full object-cover" />Who is this?</button></li>)}</ul>
        : <p className="text-muted-foreground">No face was found on this photo.</p>}
      {told.map((t) => <p key={t} className="text-xs text-muted-foreground">{t}</p>)}
      {asked !== null && (one && !one.may ? <p className="text-muted-foreground">Only whose library this is can name this face.</p> : <><div className={cn(!one && "hidden")}>{one && <Photo src={`/api/cut/${one.face}.jpg`} alt="The face in large" className="aspect-square w-full max-w-56 rounded-lg object-cover" />}</div>
        <Naming key={asked} body={{ photo, trip, ...(one && { faces: [one.face] }) }} say={one ? (one.name ? `Not ${one.name}? Who is it?` : "Who is this?") : "Who else is on it?"} cancel={() => ask(null)} done={(r, name) => { ask(null); void mutate({ faces: r.faces }, false); const who = r.faces.find((f) => f.face === one?.face && f.name) ?? r.faces.find((f) => f.name === name); if (r.alike?.length && who) setAlike({ faces: r.alike, who }); }} /></>)}
      {alike && <div className="grid gap-2 rounded-lg border p-3"><p className="font-medium">Also {alike.who.name}?</p><ul className="flex flex-wrap gap-1.5">{alike.faces.map((f) => <li key={f}><button type="button" title="Not them: take this one out" aria-label="Not them: take this one out" onClick={() => { const l = alike.faces.filter((x) => x !== f); setAlike(l.length ? { ...alike, faces: l } : null); }} className="relative block rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring"><Photo src={`/api/cut/${f}.jpg`} alt="" className="size-16 rounded-lg object-cover" /><X className="absolute top-0.5 right-0.5 size-4 rounded-full bg-black/65 p-0.5 text-white" /></button></li>)}</ul>
        <p className="text-xs text-muted-foreground">Faces without a name on other photos of this trip that look alike. Click one that is somebody else.</p><div className="flex gap-2"><Button size="sm" disabled={busy} onClick={both}>{busy ? <Loader2 className="animate-spin" /> : <Check />}Yes, {alike.faces.length > 1 ? `all ${alike.faces.length}` : "also them"}</Button><Button size="sm" variant="ghost" onClick={() => setAlike(null)}>No</Button></div></div>}
    </div>);
}

/** The faces as boxes for the viewer; one without a name asks who it is. */
export const boxes = (d: Said | undefined, ask: (face: string) => void, open?: (person: string) => void): Box[] => (d?.faces ?? []).filter((f) => f.box).map((f) => ({ key: f.face!, at: f.box!, name: f.you ? "You" : f.name, onClick: f.name ? open && (() => open(f.person!)) : () => ask(f.face!) }));

