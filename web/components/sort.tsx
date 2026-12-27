"use client";
import { ArrowDownWideNarrow } from "lucide-react";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

/** In which order a page shows its things. all: { key: name }. */
export function SortBy({ value, all, set }: { value: string; all: Record<string, string>; set: (k: string) => void }) {
  return <Select value={value} onValueChange={set}><SelectTrigger aria-label="Order" size="sm"><ArrowDownWideNarrow className="text-muted-foreground" /><SelectValue /></SelectTrigger><SelectContent>{Object.entries(all).map(([k, name]) => <SelectItem key={k} value={k}>{name}</SelectItem>)}</SelectContent></Select>;
}
