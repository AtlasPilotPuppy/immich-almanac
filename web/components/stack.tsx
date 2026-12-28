"use client";
import { useEffect } from "react";
import { ArrowLeftRight, Check, ChevronLeft, ChevronRight, CopyPlus, Equal, FileText, Images, Layers, Mailbox, RefreshCw, TrendingDown, UserX, X, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Photo } from "@/components/bits";
import { Score, Signs, State, type For, type Pic } from "@/components/why";
import { count } from "@/lib/format";
import { cn } from "@/lib/utils";

export type Lost = NonNullable<Pic["lost"]>["why"];
/** Why a photo stays out: a sign, a word for the filter, and what it means. */
export const REASONS: Record<Lost, { I: LucideIcon; name: string; say: string }> = {
  better: { I: Layers, name: "Better one chosen", say: "Good enough, but a better one of the same view is in" },
  line: { I: TrendingDown, name: "Below the line", say: "Its album score is too low" },
  paper: { I: FileText, name: "Sign or paper", say: "A sign or a paper, and no special photo of one" },
  you: { I: UserX, name: "Left out by hand", say: "Somebody on the trip left it out" },
  guest: { I: Mailbox, name: "From a guest", say: "A guest sent it, and nobody took it in yet" },
  again: { I: RefreshCw, name: "Could go in now", say: "Nothing speaks against it since a score or a choice was changed. Choose again, or take it in" }};

/** Another picture of what a chosen photo shows: a photo of its own, or a frame of the very same shot, which nobody scored. */
export type Other = { id: string; pic?: Pic };
export const others = (p: Pic, by: Map<string, Pic[]>): Other[] => [...(by.get(p.id) ?? []).map((x) => ({ id: x.id, pic: x })), ...(p.frames ?? []).map((id) => ({ id }))];

export function Reason({ p, winner, compare }: { p: Pic; winner?: Pic; compare?: () => void }) {
  if (!p.lost) return null;
  const { I, name, say } = REASONS[p.lost.why];
  return <div className="flex items-center gap-2 text-xs"><span title={say} className="inline-flex flex-1 items-center gap-1.5 text-muted-foreground"><I aria-hidden className="size-3.5 shrink-0" />{name}</span>
    {winner && compare && <button type="button" onClick={compare} title="Compare with the one that is in" aria-label="Compare with the one that is in" className="shrink-0 overflow-hidden rounded-md ring-2 ring-primary outline-none focus-visible:ring-3 focus-visible:ring-ring"><Photo src={`/api/tag/${winner.id}.jpg`} alt="" className="block size-8 object-cover" /></button>}</div>;
}

/** The chosen photo first, then the others of the same view: everything side by side, as on a contact sheet. */
export function Strip({ top, all, compare, open, moment, close }: { top: Pic; all: Other[]; compare: (n: number) => void; open: (id: string) => void; moment?: () => void; close?: () => void }) {
  return (
    <div className="grid gap-2 rounded-xl border bg-muted/30 p-3">
      <div className="flex items-center gap-2 text-sm"><Layers className="size-4 text-muted-foreground" /><p className="flex-1"><b className="font-medium">{count(all.length + 1, "picture")} of one view.</b> <span className="text-muted-foreground">Click one to compare it with the first.</span></p>
        {moment && <Button size="sm" variant="ghost" onClick={moment}><Images />Whole moment</Button>}{close && <Button size="icon-sm" variant="ghost" aria-label="Close" onClick={close}><X /></Button>}</div>
      <ul className="flex gap-3 overflow-x-auto pb-1">
        <li className="grid w-36 shrink-0 content-start gap-1.5"><button type="button" onClick={() => open(top.id)} aria-label="Open the chosen photo" className="relative overflow-hidden rounded-lg ring-2 ring-primary ring-inset outline-none focus-visible:ring-3 focus-visible:ring-ring"><Photo src={`/api/tag/${top.id}.jpg`} alt="" className="block aspect-square w-full object-cover p-0.5" /><State chosen={top.chosen} /><Score p={top} /></button><Signs p={top} /></li>
        {all.map((x, i) => <li key={x.id} className="grid w-36 shrink-0 content-start gap-1.5"><button type="button" onClick={() => compare(i)} aria-label="Compare with the chosen photo" className="relative overflow-hidden rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring"><Photo src={`/api/tag/${x.id}.jpg`} alt="" className="block aspect-square w-full object-cover" />{x.pic && <Score p={x.pic} />}</button>
          {x.pic ? <><Signs p={x.pic} /><Reason p={x.pic} /></> : <span title="Taken at nearly the same moment. Only the best frame of a shot is scored" className="inline-flex items-center gap-1.5 text-xs text-muted-foreground"><Equal aria-hidden className="size-3.5" />Same shot</span>}</li>)}
      </ul>
    </div>);
}

/** Two photos at the same size, and which of them goes in. Arrow keys go through the others. */
export function Compare({ top, all, n, go, close, change, busy, swap, pick }: { top: Pic; all: Other[]; n: number; go: (n: number) => void; close: () => void; change: boolean; busy: boolean; swap: (instead: string) => void; pick: (id: string, to: For) => void }) {
  const x = all[n], many = all.length;
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === "ArrowRight") go((n + 1) % many); else if (e.key === "ArrowLeft") go((n + many - 1) % many); };
    addEventListener("keydown", key); return () => removeEventListener("keydown", key);
  }, [n, many, go]);
  if (!x) return null;
  const side = "grid content-start gap-2", large = "h-[38vh] w-full rounded-lg bg-muted object-contain md:h-[62vh]";
  return (
    <Dialog open onOpenChange={(o) => !o && close()}><DialogContent className="max-h-[96vh] w-[96vw] max-w-[96vw] gap-3 overflow-y-auto p-4 sm:max-w-6xl">
      <DialogHeader><DialogTitle>Which one goes in?</DialogTitle><DialogDescription>{x.pic ? (x.pic.lost ? `${REASONS[x.pic.lost.why].say}.` : "Both are in.") : "Another frame of the same shot. Only the best frame is scored, so this one has no score."}</DialogDescription></DialogHeader>
      <div className="grid gap-4 md:grid-cols-2">
        <div className={side}><div className="relative"><Photo eager src={`/api/quality/${top.id}.jpg`} alt="The chosen photo" className={large} /><State chosen={top.chosen} /><Score p={top} /></div><Signs p={top} /></div>
        <div className={side}><div className="relative"><Photo eager src={`/api/quality/${x.id}.jpg`} alt="The other photo" className={large} />{x.pic && <><State chosen={x.pic.chosen} /><Score p={x.pic} /></>}</div>{x.pic ? <Signs p={x.pic} /> : <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground"><Equal className="size-3.5" />Same shot</span>}
          {change && <div className="flex flex-wrap gap-2"><Button size="sm" disabled={busy} onClick={() => swap(x.id)}><ArrowLeftRight />Use this one instead</Button>{x.pic && <Button size="sm" variant="outline" disabled={busy} onClick={() => pick(x.id, "album")}><CopyPlus />Take both</Button>}<Button size="sm" variant="ghost" disabled={busy} onClick={close}><Check />Fine as it is</Button></div>}</div>
      </div>
      {many > 1 && <div className="flex items-center justify-center gap-2 text-sm text-muted-foreground"><Button size="icon-sm" variant="outline" aria-label="Back" onClick={() => go((n + many - 1) % many)}><ChevronLeft /></Button><span className="tabular-nums">{n + 1} of {many} others</span><Button size="icon-sm" variant="outline" aria-label="Next" onClick={() => go((n + 1) % many)}><ChevronRight /></Button></div>}
    </DialogContent></Dialog>);
}

/** All photos of one occasion in order of time, with those that are in marked. */
export function Moment({ photos, open, close }: { photos: Pic[]; open: (id: string) => void; close: () => void }) {
  const in_ = photos.filter((x) => x.chosen === "album" || x.chosen === "print").length;
  return (
    <Dialog open onOpenChange={(o) => !o && close()}><DialogContent className="max-h-[94vh] w-[96vw] max-w-[96vw] overflow-y-auto sm:max-w-6xl">
      <DialogHeader><DialogTitle>The whole moment</DialogTitle><DialogDescription>{in_} of {count(photos.length, "photo")} are in the album. They stand in order of time; click one for more.</DialogDescription></DialogHeader>
      <ul className="grid grid-cols-3 gap-2 sm:grid-cols-5 lg:grid-cols-7">{photos.map((p) => { const on = p.chosen === "album" || p.chosen === "print"; return <li key={p.id} className="grid content-start gap-1"><button type="button" onClick={() => open(p.id)} aria-label={on ? "In the album. Open large" : "Not in the album. Open large"} className="relative overflow-hidden rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring"><Photo src={`/api/tag/${p.id}.jpg`} alt="" className={cn("block aspect-square w-full object-cover", !on && "opacity-55")} />{on && <span aria-hidden className="absolute inset-0 rounded-lg ring-3 ring-primary ring-inset" />}{on && <span className="absolute top-1.5 left-1.5 grid size-5 place-items-center rounded-full bg-primary text-primary-foreground"><Check className="size-3.5" /></span>}<Score p={p} /></button><Reason p={p} /></li>; })}</ul>
    </DialogContent></Dialog>);
}
