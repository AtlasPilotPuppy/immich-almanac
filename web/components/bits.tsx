"use client";
import { useState } from "react";
import { Check, ImageOff, Info, Minus, Plus } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

export function Chip({ on, onClick, tone, children, disabled, title }: { on: boolean; onClick: () => void; tone?: "plus" | "minus"; children: React.ReactNode; disabled?: boolean; title?: string }) {
  const Icon = tone === "plus" ? Plus : Minus;
  return <button type="button" aria-pressed={on} disabled={disabled} title={title} onClick={onClick} className={cn("inline-flex items-center gap-1 rounded-full border px-3 py-1 text-sm transition-colors outline-none enabled:hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50", on && "border-primary bg-primary/10 text-foreground enabled:hover:bg-primary/15")}>{tone && <Icon className={cn("size-3", on ? "" : "text-muted-foreground")} />}{children}</button>;
}

/** A word to put into a text field. */
export const Suggest = ({ onClick, title, children }: { onClick: () => void; title?: string; children: React.ReactNode }) => (
  <button type="button" title={title} onClick={onClick} className="inline-flex items-center gap-1 rounded-full border border-dashed px-2.5 py-0.5 text-sm transition-colors outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50"><Plus className="size-3 text-muted-foreground" />{children}</button>);

/** One choice with a line about it: around a checkbox, a switch or a radio button. */
export function Pick({ id, children, about, control }: { id: string; children: React.ReactNode; about?: React.ReactNode; control: React.ReactNode }) {
  return <Label htmlFor={id} className="flex cursor-pointer items-start gap-3 rounded-lg border p-3 font-normal transition-colors hover:bg-muted/50 has-data-checked:border-primary/50 has-data-checked:bg-primary/5 has-disabled:cursor-default has-disabled:opacity-60"><span className="mt-0.5">{control}</span><span className="grid gap-1 leading-snug"><span className="font-medium">{children}</span>{about && <span className="text-xs text-muted-foreground">{about}</span>}</span></Label>;
}

/** What a page is for, at its top. */
export const Intro = ({ children }: { children: React.ReactNode }) => <p className="flex max-w-prose gap-2.5 text-sm text-muted-foreground"><Info className="mt-0.5 size-4 shrink-0" /><span>{children}</span></p>;

export const Loading = ({ tall = false }: { tall?: boolean }) => <div className="grid gap-4" role="status" aria-label="Loading"><Skeleton className="h-12" /><Skeleton className={tall ? "h-[60vh]" : "h-72"} /></div>;
export const Nothing = ({ children }: { children: React.ReactNode }) => <Card><CardContent className="grid place-items-center gap-3 py-10 text-center text-sm text-muted-foreground">{children}</CardContent></Card>;

/** A picture from this person's own library, through the server. It leaves a quiet box behind when it may not be shown any more. */
export function Photo({ src, alt, className, eager }: { src: string; alt: string; className?: string; eager?: boolean }) {
  const [gone, setGone] = useState("");
  if (gone === src) return <span className={cn("grid place-items-center bg-muted text-muted-foreground", className)}><ImageOff className="size-5" /><span className="sr-only">This picture cannot be shown</span></span>;
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={src} alt={alt} loading={eager ? "eager" : "lazy"} onError={() => setGone(src)} className={cn("bg-muted", className)} />;
}

export function Large({ src, alt, about, close }: { src: string | null; alt: string; about?: string; close: () => void }) {
  return <Dialog open={!!src} onOpenChange={(o) => !o && close()}><DialogContent className="w-fit max-w-[96vw] gap-2 p-2 sm:max-w-[96vw]"><DialogTitle className="sr-only">{alt}</DialogTitle><DialogDescription className={about ? "order-last px-2 pb-1" : "sr-only"}>{about ?? "The photo in large"}</DialogDescription>{src && <Photo eager src={src} alt={alt} className="max-h-[86vh] w-auto max-w-full rounded-lg object-contain" />}</DialogContent></Dialog>;
}

/** A photo or a sheet one can mark by a click. */
export function Tile({ src, alt, on, mark, note, onClick, className }: { src: string; alt: string; on: boolean; mark: string; note?: string; onClick: () => void; className?: string }) {
  return (
    <button type="button" aria-pressed={on} onClick={onClick} className={cn("group grid content-start gap-1.5 rounded-xl text-left outline-none focus-visible:ring-3 focus-visible:ring-ring")}>
      <span className={cn("relative block overflow-hidden rounded-xl ring-offset-2 ring-offset-background transition", on ? "ring-3 ring-warn" : "group-hover:brightness-95")}><Photo src={src} alt={alt} className={cn("block w-full object-cover", className)} />{on && <span className="absolute top-2 right-2 grid size-7 place-items-center rounded-full bg-warn text-background"><Check className="size-4" /></span>}</span>
      <span className={cn("px-0.5 text-xs", on ? "font-medium text-warn" : "text-muted-foreground")}>{on ? mark : note}</span>
    </button>
  );
}

/** What there is to do with this page, always in reach. */
export const Bar = ({ children }: { children: React.ReactNode }) => <div className="sticky bottom-0 z-10 -mx-4 flex flex-wrap items-center gap-3 border-t bg-background/90 px-4 py-3 backdrop-blur md:-mx-6 md:px-6">{children}</div>;
