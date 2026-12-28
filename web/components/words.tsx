"use client";
import { useState } from "react";
import useSWR from "swr";
import { BookImage, Check, ExternalLink, History, Loader2, Pencil, Plus, Undo2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Chip } from "@/components/bits";
import { useImmich } from "@/components/immich";
import { post, tell } from "@/lib/api";
import { cn } from "@/lib/utils";
import { num } from "@/lib/format";
import type { Trip } from "@/lib/site";

export type Words = { name: string; text: string };
type Before = { title: string; description: string; by: string | null; until: string };
type Album = { album: string; name: string; photos: number; of: number; linked: boolean; itself: boolean; open: boolean };

/** The name and text as typed, with every step back. Typing in one box is one step; a click that changes them is one of its own. */
export function useWords(start: Words) {
  const [now, setNow] = useState(start), [past, setPast] = useState<(Words & { how: string })[]>([]);
  const change = (next: Partial<Words>, how: string) => { if (how.startsWith("click") || past.at(-1)?.how !== how) setPast([...past, { ...now, how }]); setNow({ ...now, ...next }); };
  const undo = () => { const last = past.at(-1); if (last) { setNow({ name: last.name, text: last.text }); setPast(past.slice(0, -1)); } };
  return { ...now, change, undo, can: past.length > 0, reset: (w: Words) => { setNow(w); setPast([]); } };
}

/** Back one step, back to what is saved, or to what it was called before that. */
export function Back({ trip, words, saved, names }: { trip: string; words: ReturnType<typeof useWords>; saved: Words; names: Record<string, string> }) {
  const [open, setOpen] = useState(false), { data } = useSWR<{ words: Before[] }, Error>(["words", trip, saved.name, saved.text], () => post<{ words: Before[] }>("words", { trip }), { revalidateOnFocus: false }), all = data?.words ?? [];
  const changed = words.name !== saved.name || words.text !== saved.text;
  if (!words.can && !changed && !all.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {words.can && <Button size="sm" variant="outline" onClick={words.undo}><Undo2 />Undo</Button>}
      {changed && <Button size="sm" variant="ghost" onClick={() => words.change(saved, "click saved")}>Back to the saved words</Button>}
      {all.length > 0 && <Popover open={open} onOpenChange={setOpen}><PopoverTrigger asChild><Button size="sm" variant="ghost"><History />Earlier words</Button></PopoverTrigger>
        <PopoverContent className="max-h-96 w-96 max-w-[90vw] overflow-y-auto"><ul className="grid gap-1">{all.map((w, i) => <li key={i}><button type="button" className="grid w-full gap-0.5 rounded-lg p-2 text-left text-sm outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50" onClick={() => { words.change({ name: w.title, text: w.description }, "click earlier"); setOpen(false); toast.success("Put back in the boxes. Save to keep it."); }}>
          <b className="font-medium">{w.title}</b><span className="line-clamp-2 text-muted-foreground">{w.description || "No text"}</span><span className="text-xs text-muted-foreground">{w.by ? `By ${names[w.by] ?? "somebody"}` : "By Almanac"}, until {new Date(w.until).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</span></button></li>)}</ul></PopoverContent></Popover>}
      {changed && <span className="text-xs text-muted-foreground">Not saved yet</span>}
    </div>
  );
}

/** Albums people made themselves, as a part of what is known of the trip. Never the name of it by a click. */
export function Linked({ trip }: { trip: string }) {
  const { data, mutate } = useSWR<{ albums: Album[] }, Error>(["albums", trip], () => post<{ albums: Album[] }>("albums", { trip }), { revalidateOnFocus: false }), [busy, setBusy] = useState(""), [more, setMore] = useState(false), immich = useImmich();
  if (!data?.albums.length) return null;
  const set = async (a: Album, linked: boolean) => { setBusy(a.album); const r = await tell<{ albums: Album[] }>("albums", { trip, album: a.album, linked }); setBusy(""); if (r) { void mutate(r, false); toast.success(linked ? `“${a.name}” is linked. The next run writes with it in mind.` : `“${a.name}” is not linked any more.`, { action: { label: "Undo", onClick: () => void set(a, !linked) } }); } };
  const likely = data.albums.filter((a) => a.linked || (a.photos >= 5 && a.photos >= 0.2 * a.of)), shown = more ? data.albums : likely;
  return (
    <div className="grid gap-1.5"><span className="text-sm font-medium">Albums from this trip</span>
      <div className="flex flex-wrap gap-1.5">{shown.map((a) => <span key={a.album} className="inline-flex max-w-full items-center"><button type="button" aria-pressed={a.linked} disabled={!!busy} title={`${num(a.photos)} of its ${num(a.of)} photos are from this trip`} onClick={() => set(a, !a.linked)} className={cn("inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-60", a.linked ? "border-primary bg-primary/10" : "border-dashed text-muted-foreground hover:text-foreground")}>{busy === a.album ? <Loader2 className="size-3.5 animate-spin" /> : a.linked ? <Check className="size-3.5" /> : <Plus className="size-3.5" />}<BookImage className="size-3.5" />{a.name}<span className="text-xs text-muted-foreground tabular-nums">{num(a.photos)}</span></button>{a.open && immich.album(a.album) && <Button asChild size="icon" variant="ghost" className="size-8 text-muted-foreground"><a href={immich.album(a.album)!} target="_blank" rel="noreferrer" aria-label={`Open “${a.name}” in Immich`} title="Open in Immich"><ExternalLink className="size-3.5" /></a></Button>}</span>)}
        {data.albums.length > shown.length && <Button size="sm" variant="ghost" onClick={() => setMore(true)}>{num(data.albums.length - shown.length)} more</Button>}</div>
      <p className="text-xs text-muted-foreground">Linked albums tell the writers what the photos in them were about, by the name you gave them. Those that clearly belong here are linked by themselves. Click to link or unlink; your album in Immich stays as it is.</p></div>
  );
}

type Day = { day: string; name: string | null; ideas: string[] };

/** What a day was, from somebody who was there. It stands above the calendar and above what the models saw. */
export function DayName({ trip }: { trip: string }) {
  const { data: d, mutate } = useSWR<Day, Error>(["day", trip], () => post<Day>("day", { trip }), { revalidateOnFocus: false }), [own, setOwn] = useState(""), [busy, setBusy] = useState(false);
  if (!d) return null;
  const say = async (name: string | null) => { const was = d.name; setBusy(true); const r = await tell<Day>("day", { trip, name }); setBusy(false); if (r) { void mutate(r, false); setOwn(""); toast.success(name ? `Noted: this day was ${name}. The next run writes the texts anew with it.` : "Taken back.", { action: { label: "Undo", onClick: () => void say(was) } }); } };
  return (
    <div className="grid gap-1.5"><Label htmlFor={`day-${trip}`}>What was this day?</Label>
      <div className="flex flex-wrap items-center gap-1.5">{[...new Set([...(d.name ? [d.name] : []), ...d.ideas])].map((x) => <Chip key={x} on={x === d.name} onClick={() => !busy && say(x === d.name ? null : x)}>{x}</Chip>)}
        <form className="flex gap-1.5" onSubmit={(e) => { e.preventDefault(); if (own.trim()) void say(own.trim()); }}><Input id={`day-${trip}`} value={own} onChange={(e) => setOwn(e.target.value)} maxLength={60} placeholder="In your words" className="h-8 w-44" /><Button size="sm" variant="outline" disabled={busy || !own.trim()}>{busy ? <Loader2 className="animate-spin" /> : <Check />}Set</Button></form></div>
      <p className="text-xs text-muted-foreground">Your word counts more than the calendar and the models.</p></div>
  );
}

/** Another name for a part or a day, without leaving the list. */
export function Rename({ t, put }: { t: Pick<Trip, "id" | "title" | "description" | "kind">; put: (t: Partial<Trip>) => void }) {
  const [open, setOpen] = useState(false), [name, setName] = useState(t.title), [busy, setBusy] = useState(false);
  const save = async (title: string, back?: string) => { setBusy(true); const r = await tell<{ trip: Trip }>("trip", { id: t.id, action: "save", title, description: t.description }); setBusy(false); if (r) { put(r.trip); setOpen(false); toast.success("Saved.", back ? { action: { label: "Undo", onClick: () => void save(back) } } : undefined); } };
  return (
    <Popover open={open} onOpenChange={(o) => { setOpen(o); if (o) setName(t.title); }}><PopoverTrigger asChild><Button size="icon" variant="ghost" aria-label={`Change ${t.title}`}><Pencil /></Button></PopoverTrigger>
      <PopoverContent align="end" className="grid w-96 max-w-[90vw] gap-4"><form className="grid gap-1.5" onSubmit={(e) => { e.preventDefault(); if (name.trim() && name !== t.title) void save(name, t.title); }}><Label htmlFor={`name-${t.id}`}>Name</Label><div className="flex gap-1.5"><Input id={`name-${t.id}`} value={name} maxLength={200} onChange={(e) => setName(e.target.value)} /><Button size="sm" className="h-8" disabled={busy || !name.trim() || name === t.title}>{busy ? <Loader2 className="animate-spin" /> : <Check />}Save</Button></div></form>
        {t.kind === "day" && <DayName trip={t.id} />}</PopoverContent></Popover>
  );
}
