"use client";
import { useRef } from "react";
import { Slider } from "radix-ui";
import { cn } from "@/lib/utils";

const THUMB = { lg: 24, sm: 18 };

/** 0 to 10. The small mark above the line is what the server said, so that one sees at a glance where one disagrees. */
export function ScoreSlider({ value, server, onChange, label, size = "sm", text }: { value?: number; server?: number; onChange: (n: number) => void; label: string; size?: "lg" | "sm"; text?: string }) {
  const w = THUMB[size], shown = value ?? Math.round(server ?? 5), last = useRef(shown), at = (n: number) => `calc(${n * 10}% + ${(0.5 - n / 10) * w}px)`;
  return (
    <div className={cn("relative select-none", size === "lg" ? "pt-4" : "pt-3")}>
      {server !== undefined && <span aria-hidden title={`The server said ${server}`} className="pointer-events-none absolute top-0 -translate-x-1/2 text-muted-foreground" style={{ left: at(server) }}><svg width="10" height="7" viewBox="0 0 10 7"><path d="M0 0h10L5 7z" fill="currentColor" /></svg></span>}
      <Slider.Root min={0} max={10} step={1} value={[shown]} onValueChange={([n]) => { last.current = n; onChange(n); }} onPointerDown={() => { last.current = shown; }} onPointerUp={() => { if (value === undefined) onChange(last.current); }} className={cn("relative flex w-full touch-none items-center", size === "lg" ? "h-8" : "h-6")}>
        <Slider.Track className={cn("relative grow overflow-hidden rounded-full bg-muted", size === "lg" ? "h-3" : "h-1.5")}><Slider.Range className={cn("absolute h-full bg-primary", value === undefined && "opacity-0")} /></Slider.Track>
        <Slider.Thumb aria-label={label} aria-valuetext={value === undefined ? "Not rated" : `${value}${text ? `: ${text}` : ""}`} style={{ width: w, height: w }} className={cn("grid place-items-center rounded-full border-2 border-primary bg-background text-[11px] font-semibold tabular-nums shadow-sm outline-none transition-shadow hover:ring-4 hover:ring-primary/20 focus-visible:ring-4 focus-visible:ring-primary/40", value === undefined && "border-dashed border-muted-foreground")}>{size === "lg" ? value : ""}</Slider.Thumb>
      </Slider.Root>
      {size === "lg" && <div aria-hidden className="relative mt-1 h-4 text-[11px] text-muted-foreground tabular-nums">{Array.from({ length: 11 }, (_, n) => <span key={n} className={cn("absolute -translate-x-1/2", n === value && "font-semibold text-foreground")} style={{ left: at(n) }}>{n}</span>)}</div>}
    </div>
  );
}
