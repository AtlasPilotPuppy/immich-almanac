"use client";
import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, ExternalLink, Loader2, Maximize2, Minimize2, ScanFace } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Photo } from "@/components/bits";
import { useImmich } from "@/components/immich";
import { cn } from "@/lib/utils";

/** A pop-up that fills the whole screen of a phone. */
export const PHONE = "max-sm:top-0 max-sm:left-0 max-sm:h-dvh max-sm:max-h-dvh max-sm:w-full max-sm:max-w-none max-sm:translate-x-0 max-sm:translate-y-0 max-sm:content-start max-sm:rounded-none max-sm:[&>[data-slot=dialog-close]]:size-11";
export type Box = { key: string; at: [number, number, number, number]; name: string; onClick?: () => void };

/** One photo in large, whatever it was opened from: arrows, arrow keys or a swipe go on, F or the button fills the screen. side: what is told about it.
 * boxes: faces to show on it, when asked for. */
export function Viewer({ src, alt, go, at, close, side, boxes, ahead = [] }: { src: string; alt: string; go?: (by: number) => void; at?: string; close: () => void; side?: React.ReactNode; boxes?: Box[]; ahead?: string[] }) {
  const [full, setFull] = useState(false), [faces, setFaces] = useState(false), [loaded, setLoaded] = useState(""), [pull, setPull] = useState(0), from = useRef<{ x: number; y: number; id: number } | null>(null);
  // The browser's own full screen where there is one; an iPhone has none, and there the photo fills the page.
  const fill = (on: boolean) => { setFull(on); if (on) void document.documentElement.requestFullscreen?.().catch(() => undefined); else if (document.fullscreenElement) void document.exitFullscreen().catch(() => undefined); };
  useEffect(() => { const left = () => { if (!document.fullscreenElement) setFull(false); }; document.addEventListener("fullscreenchange", left); return () => { document.removeEventListener("fullscreenchange", left); if (document.fullscreenElement) void document.exitFullscreen().catch(() => undefined); }; }, []);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const on = e.target as HTMLElement;
      if (on.getAttribute("role") === "slider" || on.closest("input, textarea, select, [contenteditable]") || e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === "ArrowRight") go?.(1); else if (e.key === "ArrowLeft") go?.(-1); else if (e.key.toLowerCase() === "f") fill(!full);
    };
    addEventListener("keydown", key); return () => removeEventListener("keydown", key);
  }, [go, full]);
  const end = (e: React.PointerEvent) => { const s = from.current; from.current = null; setPull(0); if (!s || s.id !== e.pointerId || !go) return; const dx = e.clientX - s.x; if (Math.abs(dx) > 50 && Math.abs(dx) > 1.5 * Math.abs(e.clientY - s.y)) go(dx < 0 ? 1 : -1); };
  const there = useImmich().photo(src);
  const arrow = "absolute top-1/2 size-11 -translate-y-1/2 opacity-80";
  return (
    <Dialog open onOpenChange={(o) => !o && close()}><DialogContent onEscapeKeyDown={(e) => { if (full) { e.preventDefault(); fill(false); } }} className={cn("gap-4 overflow-y-auto p-3", PHONE, "max-sm:p-0 max-sm:pb-6 max-sm:[&>[data-slot=dialog-close]]:bg-black/50 max-sm:[&>[data-slot=dialog-close]]:text-white", full && "[&>[data-slot=dialog-close]]:bg-black/50 [&>[data-slot=dialog-close]]:text-white",
      full ? "top-0 left-0 h-dvh max-h-dvh w-screen max-w-none translate-x-0 translate-y-0 content-stretch rounded-none bg-black p-0 max-sm:pb-0 sm:max-w-none" : side ? "max-h-[96dvh] sm:w-[96vw] sm:max-w-6xl md:grid-cols-[minmax(0,1fr)_22rem]" : "max-h-[96dvh] sm:w-fit sm:max-w-[96vw]")}>
      <DialogTitle className="sr-only">{alt}</DialogTitle><DialogDescription className="sr-only">The photo in large. Arrow keys go on, F fills the screen.</DialogDescription>
      <div className={cn("relative grid min-h-40 touch-pan-y touch-pinch-zoom place-items-center overflow-hidden select-none max-sm:min-h-[50dvh] max-sm:bg-black", full ? "h-dvh" : side && "md:sticky md:top-0 md:h-[calc(96dvh-1.5rem)] md:self-start")} onPointerDown={(e) => { if (e.pointerType !== "mouse" && e.isPrimary) from.current = { x: e.clientX, y: e.clientY, id: e.pointerId }; }}
        onPointerMove={(e) => { const s = from.current; if (s && s.id === e.pointerId && go) setPull(e.clientX - s.x); }} onPointerUp={end} onPointerCancel={() => { from.current = null; setPull(0); }}>
        <div className="relative w-fit max-w-full" style={pull ? { transform: `translateX(${pull}px)` } : undefined}><Photo key={src} eager src={src} alt={alt} onLoad={() => setLoaded(src)} className={cn("w-auto max-w-full object-contain", full ? "max-h-dvh" : "max-h-[88dvh] max-sm:max-h-[70dvh] sm:rounded-lg")} />
          {faces && boxes?.map((b) => <button key={b.key} type="button" onClick={b.onClick} disabled={!b.onClick} className={cn("absolute rounded-md border-2 outline-none focus-visible:ring-3 focus-visible:ring-ring", b.name ? "border-white/90" : "border-dashed border-warn")} style={{ left: `${b.at[0] * 100}%`, top: `${b.at[1] * 100}%`, width: `${(b.at[2] - b.at[0]) * 100}%`, height: `${(b.at[3] - b.at[1]) * 100}%` }}>
            <span className="absolute top-full left-1/2 mt-1 -translate-x-1/2 rounded bg-black/75 px-1.5 py-0.5 text-xs whitespace-nowrap text-white">{b.name || "Who is this?"}</span></button>)}</div>
        {loaded !== src && <Loader2 className="absolute size-6 animate-spin text-muted-foreground" aria-label="Loading" />}
        {go && <><Button variant="secondary" size="icon" aria-label="Back" className={cn(arrow, "left-2")} onClick={() => go(-1)}><ChevronLeft /></Button><Button variant="secondary" size="icon" aria-label="Next" className={cn(arrow, "right-2")} onClick={() => go(1)}><ChevronRight /></Button></>}
        <div className="absolute bottom-2 left-2 flex items-center gap-1.5">{at && <span className="rounded-md bg-black/65 px-2 py-1 text-xs text-white tabular-nums">{at}</span>}</div>
        <div className="absolute right-2 bottom-2 flex gap-1.5">{there && <Button asChild variant="secondary" size="icon" className="size-10 opacity-80"><a href={there} target="_blank" rel="noreferrer" aria-label="Open in Immich" title="Open in Immich"><ExternalLink /></a></Button>}{!!boxes?.length && <Button variant="secondary" size="icon" className="size-10 opacity-80 aria-pressed:bg-primary aria-pressed:text-primary-foreground" aria-pressed={faces} aria-label="Show the faces" title="Show the faces" onClick={() => setFaces(!faces)}><ScanFace /></Button>}
          <Button variant="secondary" size="icon" className="size-10 opacity-80" aria-label={full ? "Leave full screen" : "Full screen"} title={full ? "Leave full screen (F)" : "Full screen (F)"} onClick={() => fill(!full)}>{full ? <Minimize2 /> : <Maximize2 />}</Button></div>
        <span hidden>{ahead.map((a) => <Photo key={a} eager src={a} alt="" />)}</span>
      </div>
      {side && !full && <div className="grid min-w-0 content-start gap-5 text-sm max-sm:px-4 md:pt-6 md:pr-2">{side}</div>}
    </DialogContent></Dialog>);
}
