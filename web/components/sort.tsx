"use client";
import { ArrowDown, ArrowUp } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

/** An order is a word, with "~" behind it when it is turned round. */
export const order = (value: string): [string, boolean] => (value.endsWith("~") ? [value.slice(0, -1), true] : [value, false]);
/** The same things in that order. by: compares two of them as the order usually is. */
export function inOrder<T>(l: T[], value: string, by: Record<string, (a: T, b: T) => number>): T[] {
  const [k, back] = order(value), f = by[k];
  return f ? [...l].sort((a, b) => (back ? f(b, a) : f(a, b))) : back ? [...l].reverse() : l;
}

/** In which order a page shows its things. all: { key: [name, what comes first, what comes first the other way round] }. */
export function SortBy({ value, all, set }: { value: string; all: Record<string, [string, string, string]>; set: (k: string) => void }) {
  const [k, back] = order(value), first = all[k][back ? 2 : 1], I = back ? ArrowUp : ArrowDown;
  return (
    <span className="inline-flex items-center gap-1">
      <Select value={k} onValueChange={set}><SelectTrigger aria-label="Order" size="sm"><SelectValue /></SelectTrigger><SelectContent>{Object.entries(all).map(([key, [name]]) => <SelectItem key={key} value={key}>{name}</SelectItem>)}</SelectContent></Select>
      <Button size="sm" variant="outline" aria-label={`${first}. Turn the order round`} title="Turn the order round" onClick={() => set(back ? k : `${k}~`)}><I className="text-muted-foreground" />{first}</Button>
    </span>);
}
