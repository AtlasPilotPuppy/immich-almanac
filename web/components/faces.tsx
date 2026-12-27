"use client";
import { useState } from "react";
import useSWR from "swr";
import { Check, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Photo, Suggest } from "@/components/bits";
import { post, tell } from "@/lib/api";
import { count, list, num } from "@/lib/format";
import { month } from "@/components/month";
import { type Face, type Faces, useFaces, useMe } from "@/lib/site";

const Round = ({ x, onClick }: { x: Face; onClick: () => void }) => (
  <button type="button" onClick={onClick} className="group grid w-24 content-start justify-items-center gap-1 rounded-lg p-1 text-center text-xs outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50">
    <Photo src={`/api/face/${x.person}.jpg`} alt="" className="size-20 rounded-full object-cover" />
    <span className="line-clamp-2 font-medium">{x.name || (x.called ? `${x.called}?` : "Who is this?")}</span>
    <span className="text-muted-foreground">{count(x.photos, "photo")}</span>
  </button>);

type Known = { owner: string; person: string; name: string; photos: number };

/** known: whoever has a name already. A name that one of them has asks whether it is the same person, and joins them. joined: called with what the page now holds. */
export function One({ x, names, put, close, extra, known = [], joined }: { x: Face; names: Record<string, string>; put: (f: Faces) => void; close: () => void; extra?: React.ReactNode; known?: Known[]; joined?: (all: unknown, person: string) => void }) {
  const { data: me } = useMe(), [other, setOther] = useState(false);
  const { data } = useSWR<{ photos: string[] }, Error>(["face", x.person], () => post<{ photos: string[] }>("faces", { person: x.person, photos: true }), { revalidateOnFocus: false });
  const [text, setText] = useState(x.name), [busy, setBusy] = useState(false), ideas = [...new Set([x.called, ...x.others.map((o) => o.name)])].filter((n) => n && n !== text);
  const say = async (body: object, done: string, stay = false) => { setBusy(true); const f = await tell<Faces>("faces", { person: x.person, ...body }); setBusy(false); if (f) { put(f); toast.success(done); if (!stay) close(); } };
  const typed = text.trim().toLowerCase(), twin = joined && typed ? known.find((k) => k.person !== x.person && k.name.toLowerCase() === typed) : undefined;
  const save = async () => {
    if (!twin || !me) return say({ name: text }, "Saved. Trips and captions use it from the next run on.");
    setBusy(true); const r = await tell<unknown>("company", { face: [me.user, x.person], with: [twin.owner, twin.person], name: text, other }); setBusy(false);
    if (r) { const who = (r as { asked?: string[] }).asked; toast.success(who?.length ? `Saved. ${list(who)} ${who.length === 1 ? "is" : "are"} asked whether both are one person.` : other ? "Saved, as somebody else with the same name." : `Joined with ${twin.name}. Both are one person now.`); joined!(r, other ? x.person : twin.person); }
  };
  return (
    <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-3xl">
      <DialogHeader><DialogTitle>{x.name || "Who is this?"}</DialogTitle><DialogDescription>{count(x.photos, "photo")} of yours{x.first && `, the first from ${month(x.first)}`}. Some of them, from the oldest to the newest:</DialogDescription></DialogHeader>
      <div className="grid grid-cols-4 gap-1.5 sm:grid-cols-6">{data ? data.photos.map((p) => <Photo key={p} src={`/api/mine/${p}.jpg`} alt="A photo of this person" className="aspect-square w-full rounded-md object-cover" />) : <Loader2 className="col-span-full mx-auto my-8 animate-spin text-muted-foreground" aria-label="Loading" />}</div>
      <form className="grid gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim()) void save(); }}>
        <div className="flex flex-wrap gap-2"><Input value={text} onChange={(e) => setText(e.target.value)} maxLength={60} aria-label="Name" placeholder="Name" className="sm:max-w-xs" /><Button disabled={busy || !text.trim() || text.trim() === x.name}>{busy ? <Loader2 className="animate-spin" /> : <Check />}{twin && !other ? "Save and join" : "Save"}</Button></div>
        {twin && <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><Photo src={`/api/seen/${twin.person}.jpg`} alt="" className="size-14 rounded-full object-cover" /><label htmlFor="twin" className="min-w-48 flex-1"><span className="font-medium">The same person as this {twin.name}</span><span className="block text-muted-foreground">Seen in {count(twin.photos, "photo")} of your trips. Switch it off if this is somebody else with the same name.</span></label><Switch id="twin" checked={!other} onCheckedChange={(v) => setOther(!v)} /></div>}
        {ideas.length > 0 && <div className="flex flex-wrap items-center gap-1.5 text-sm"><span className="text-muted-foreground">Others say:</span>{ideas.map((n) => <Suggest key={n} onClick={() => setText(n)}>{n}</Suggest>)}</div>}
        <p className="text-xs text-muted-foreground">{x.state === "here" ? "This name is only in Almanac: your Immich key may not change names (it needs person.update)." : x.state === "asked" ? "This name is on its way into Immich." : "The name is also written into Immich, if your key may change names there."}</p>
      </form>
      {x.others.length > 0 && <ul className="grid gap-2 border-t pt-3 text-sm">{x.others.map((o) => <li key={o.person} className="flex flex-wrap items-center gap-2"><span className="flex-1">The same person is <b className="font-medium">{o.name}</b> in {names[o.user] ?? "somebody"}’s library.</span><Button size="sm" variant="ghost" disabled={busy} onClick={() => say({ not: o.person }, "Kept apart from now on.")}>Not the same</Button></li>)}</ul>}
      {extra}
    </DialogContent>
  );
}

/** Everybody recognised in this person's photos: name them here, with their pictures in view. */
export function People({ share }: { share: string }) {
  const { data: f, mutate } = useFaces(), { data: me } = useMe(), [open, setOpen] = useState<Face | null>(null), [all, setAll] = useState(false);
  if (!f || !me) return null;
  const apart = f.named.filter((x) => x.called && x.called !== x.name), shown = all ? f.named : f.named.slice(0, 16);
  return (
    <Card><CardHeader><CardTitle>People</CardTitle><CardDescription className="max-w-prose">You have named {count(f.named.length, "person", "people")}. {share} {f.same ? "The same person is recognised across everybody’s libraries, whatever each of you calls them." : "Whether the same person in several libraries counts as one is a choice under Settings."}</CardDescription></CardHeader>
      <CardContent className="grid gap-5">
        {f.unnamed.length > 0 && <section className="grid gap-2"><h3 className="text-sm font-medium">Naming these helps most</h3><div className="flex flex-wrap gap-2">{f.unnamed.slice(0, 24).map((x) => <Round key={x.person} x={x} onClick={() => setOpen(x)} />)}</div></section>}
        {f.named.length > 0 && <section className="grid gap-2"><h3 className="text-sm font-medium">Named{apart.length > 0 && <span className="font-normal text-muted-foreground"> · {num(apart.length)} go by another name in titles, because others call them so</span>}</h3><div className="flex flex-wrap gap-2">{shown.map((x) => <Round key={x.person} x={x} onClick={() => setOpen(x)} />)}</div>{f.named.length > shown.length && <Button size="sm" variant="ghost" className="justify-self-start" onClick={() => setAll(true)}>{num(f.named.length - shown.length)} more</Button>}</section>}
      </CardContent>
      <Dialog open={!!open} onOpenChange={(o) => !o && setOpen(null)}>{open && <One key={open.person} x={open} names={me.names} put={(n) => void mutate(n, false)} close={() => setOpen(null)} />}</Dialog>
    </Card>
  );
}
