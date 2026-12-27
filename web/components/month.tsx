"use client";
import { useState } from "react";
import { CalendarDays, ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";

const NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const month = (m: string) => `${NAMES[+m.slice(5) - 1]} ${m.slice(0, 4)}`;

/** A month like "2024-07", or none. quick: months worth a click of their own, with what they stand for. */
export function MonthPicker({ value, set, none, label, quick = [], least, most }: { value: string | null; set: (m: string | null) => void; none: string; label: string; quick?: [string, string][]; least?: string | null; most?: string | null }) {
  const now = new Date().toISOString().slice(0, 7), [open, setOpen] = useState(false), [year, setYear] = useState(+(value ?? quick[0]?.[0] ?? now).slice(0, 4));
  const take = (m: string | null) => { set(m); setOpen(false); }, off = (m: string) => m > (most ?? now) || (!!least && m < least);
  return (
    <Popover open={open} onOpenChange={(o) => { setOpen(o); if (o) setYear(+(value ?? quick[0]?.[0] ?? now).slice(0, 4)); }}>
      <PopoverTrigger asChild><Button variant="outline" size="sm" aria-label={`${label}: ${value ? month(value) : none}`} className="w-36 justify-start font-normal"><CalendarDays className="text-muted-foreground" />{value ? month(value) : <span className="text-muted-foreground">{none}</span>}</Button></PopoverTrigger>
      <PopoverContent className="grid gap-3">
        <div className="flex items-center justify-between"><Button size="icon" variant="ghost" aria-label="Year before" onClick={() => setYear(year - 1)}><ChevronLeft /></Button><b className="text-sm font-medium tabular-nums" aria-live="polite">{year}</b><Button size="icon" variant="ghost" aria-label="Year after" disabled={year >= +now.slice(0, 4)} onClick={() => setYear(year + 1)}><ChevronRight /></Button></div>
        <div className="grid grid-cols-4 gap-1">{NAMES.map((n, i) => { const m = `${year}-${String(i + 1).padStart(2, "0")}`; return <Button key={n} size="sm" variant={m === value ? "default" : "ghost"} aria-pressed={m === value} disabled={off(m)} onClick={() => take(m)}>{n}</Button>; })}</div>
        <div className="grid gap-1 border-t pt-2">{quick.filter(([m]) => !off(m)).map(([m, say]) => <Button key={say} size="sm" variant="ghost" className={cn("h-auto justify-between py-1.5 font-normal", m === value && "bg-muted")} onClick={() => take(m)}><span>{say}</span><span className="text-muted-foreground">{month(m)}</span></Button>)}<Button size="sm" variant="ghost" className="justify-start font-normal" onClick={() => take(null)}>{none}</Button></div>
      </PopoverContent>
    </Popover>
  );
}
