"use client";
import { useState } from "react";
import Link from "next/link";
import useSWR, { mutate as again } from "swr";
import { BookImage, Check, Heart, ImageMinus, ImagePlus, Loader2, MessageCircle, Pencil, Printer, Star, Undo2, X, type LucideIcon } from "lucide-react";
import { toast } from "sonner";
import { Intro, Loading, Nothing, Photo } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Viewer } from "@/components/viewer";
import { post, tell } from "@/lib/api";
import { count } from "@/lib/format";
import { useMe } from "@/lib/site";

type What = "album" | "title" | "description" | "stars" | "like" | "print" | "words" | "liked" | "comment";
type One = { id: number; trip: string; photo: string | null; what: What; now: string | number | boolean; was: string | null; by: string | null; you: boolean; state: "open" | "taken" | "ignored" | "undone"; itself: boolean; answered: string | null; at: string };
type Heard = { open: One[]; done: One[]; titles: Record<string, string>; takes: boolean };

const ICON: Record<What, LucideIcon> = { album: ImageMinus, title: Pencil, description: Pencil, stars: Star, like: Heart, print: Printer, words: Pencil, liked: Heart, comment: MessageCircle };
const quote = (x: One) => `“${x.now}”`;
/** [what they did, what a yes does here, what came of it] */
const SAYS: Record<What, (x: One) => [string, string, string]> = {
  album: (x) => (x.now ? ["put this photo into the album", "Keep it in", "It is in the album here too."] : ["took this photo out of the album", "Leave it out", "It is left out here too, also of prints."]),
  title: (x) => [`named the album ${quote(x)}`, "Use this name", "The trip has this name here too."],
  description: (x) => [x.now ? `wrote as the text of the album: ${quote(x)}` : "emptied the text of the album", "Use this text", "The trip has this text here too."],
  stars: (x) => [`gave this photo ${count(Number(x.now), "star")}`, "Use as its score", "This is now its score."],
  like: () => ["made this photo a favourite", "Put it into the album", "It is chosen for the album."],
  print: (x) => (x.now ? ["marked this photo as a print", "Make it a print", "It is a print here too."] : ["took the print tag off this photo", "No print", "It is in the album, but no print."]),
  words: (x) => [`wrote about this photo: ${quote(x)}`, "Use these words", "These words stand before all others."],
  liked: () => ["liked this photo in the album", "Make it a print", "It is a print now."],
  comment: (x) => [`commented: ${quote(x)}`, "", ""],
};

function Row({ x, title, put, look }: { x: One; title: string; put: (h: Heard) => void; look: (id: string) => void }) {
  const [busy, setBusy] = useState(""), [did, yes, came] = SAYS[x.what](x), Icon = x.what === "album" && x.now ? ImagePlus : ICON[x.what];
  const say = async (what: string, told: string) => { setBusy(what); const r = await tell<Heard>("heard", { id: x.id, do: what }); setBusy(""); if (r) { put(r); void again("state"); void again("trips"); toast.success(told); } };
  const wait = (k: string, I: LucideIcon) => (busy === k ? <Loader2 className="animate-spin" /> : <I />), open = x.state === "open";
  return (
    <li className="flex gap-3 border-t py-3 first:border-t-0 first:pt-0 last:pb-0">
      {x.photo ? <button type="button" onClick={() => look(x.photo!)} aria-label="Open large" className="size-20 shrink-0 self-start overflow-hidden rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring sm:size-24"><Photo src={`/api/spot/${x.photo}.jpg`} alt="" className="block size-full object-cover" /></button>
        : <span className="grid size-20 shrink-0 place-items-center self-start rounded-lg bg-muted text-muted-foreground sm:size-24"><BookImage className="size-6" /></span>}
      <div className="grid min-w-0 flex-1 content-start gap-1.5 text-sm">
        <p className="wrap-anywhere whitespace-pre-line"><Icon aria-hidden className="mr-1.5 inline size-4 -translate-y-px text-muted-foreground" /><b className="font-medium">{x.you ? "You" : (x.by ?? "Somebody who may change the album")}</b> {did}</p>
        <p className="text-xs text-muted-foreground"><Link href={`/trips?id=${x.trip}`} className="underline underline-offset-4">{title}</Link>, noticed {new Date(x.at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</p>
        {open ? <div className="flex flex-wrap gap-2 pt-1">{yes && <Button size="sm" disabled={!!busy} onClick={() => say("take", came)}>{wait("take", Check)}{yes}</Button>}<Button size="sm" variant={yes ? "ghost" : "outline"} disabled={!!busy} onClick={() => say("ignore", "Nothing changes here.")}>{wait("ignore", X)}{yes ? "Ignore" : "Seen"}</Button></div>
          : <div className="flex flex-wrap items-center gap-2"><p className="text-muted-foreground">{x.state === "taken" ? `${came}${x.itself ? "" : ` ${x.answered ?? "Somebody"} said so.`}` : x.state === "undone" ? `Taken back by ${x.answered ?? "somebody"}. In Immich it stays as it is.` : "Ignored."}</p>
            {x.state === "taken" && <Button size="sm" variant="outline" disabled={!!busy} onClick={() => say("undo", "Here it is as before.")}>{wait("undo", Undo2)}Undo</Button>}{x.state !== "taken" && yes && <Button size="sm" variant="ghost" disabled={!!busy} onClick={() => say("take", came)}>{wait("take", Check)}{yes}</Button>}</div>}
      </div>
    </li>
  );
}

export default function Changes() {
  const { data: h, error, mutate } = useSWR<Heard, Error>("heard", () => post<Heard>("heard")), { data: me } = useMe(), [big, setBig] = useState<string | null>(null);
  if (error) return <Nothing>{error.message}</Nothing>;
  if (!h || !me) return <Loading />;
  const rows = (l: One[]) => <ul>{l.map((x) => <Row key={x.id} x={x} title={h.titles[x.trip] ?? "A trip"} put={(n) => void mutate(n, false)} look={setBig} />)}</ul>;
  const line = [...h.open, ...h.done].flatMap((x) => (x.photo ? [x.photo] : [])).filter((x, i, l) => l.indexOf(x) === i), at = big ? line.indexOf(big) : -1;
  return (
    <div className="grid gap-4 md:gap-6">
      <Intro>What people change in Immich about the albums made here: photos they take out or put in, stars, favourites, captions, names and prints. {h.takes ? "All of it counts here at once." : "What the owner of an album or photo does counts here at once. What others do waits for a yes."} Everything can be undone here, and nothing in Immich changes by it.</Intro>
      <Card><CardHeader><CardTitle>Suggestions</CardTitle><CardDescription>Immich does not tell who changed an album that several people may change.</CardDescription></CardHeader><CardContent>{h.open.length ? rows(h.open) : <p className="text-sm text-muted-foreground">Nothing waits for you.</p>}</CardContent></Card>
      {h.done.length > 0 && <Card><CardHeader><CardTitle>What came of the others</CardTitle></CardHeader><CardContent>{rows(h.done)}</CardContent></Card>}
      {big && <Viewer src={`/api/spotted/${big}.jpg`} alt="The photo in large" go={line.length > 1 ? (n) => setBig(line[(at + n + line.length) % line.length]) : undefined} at={line.length > 1 ? `${at + 1} of ${line.length}` : undefined} close={() => setBig(null)} />}
    </div>
  );
}
