"use client";
import { useState } from "react";
import { Check, Loader2, Plus, Undo2 } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { Chip, Suggest } from "@/components/bits";
import { tell } from "@/lib/api";
import { model } from "@/lib/format";
import { tagIcon } from "@/lib/tag-icons";
import { useMe, type Me } from "@/lib/site";
import { cn } from "@/lib/utils";

export type Said = { kind?: string; score?: number; top?: boolean; keep?: string; focus?: string; light?: string };
export type Shot = { id: string; frames: string[]; kind: string | null; guess: Said; said: Said; technical: number | null; print: boolean; top?: string };
export type Set_ = { id: string; at: string; towns: string[]; owner: string; change: boolean; tags: { list: string; key: string; by: string[]; on: boolean }[]; closed: string[]; asked: number; typed: boolean; seen: [string, string][]; photos: Shot[] };
export type Tags = { sets: Set_[]; found: number; skip: number; page: number; unsure: number; all: number; change: boolean };
export const LOOKS: Record<string, Record<string, string>> = { focus: { sharp: "sharp", soft: "maybe soft", missed: "out of focus", wanted: "blur suits it" }, light: { good: "good light", dark: "dark", bright: "very bright", mood: "moody light" } };

/** One choice on a line from little to much. The models' choice stands below, also when a person says otherwise. */
function Level({ f, options, name, value, set, models }: { f: string; options: string[]; name: (k: string) => string; value?: string; set?: (k: string) => void; models: string[] }) {
  const at = options.indexOf(value ?? "");
  return (
    <div className="grid max-w-md gap-2 pt-1"><Slider aria-label="How much does it matter?" min={0} max={options.length - 1} step={1} disabled={!set} value={[Math.max(0, at)]} onValueChange={([n]) => set?.(options[n])} className={cn(at < 0 && "opacity-50")} />
      <div className="flex justify-between gap-2">{options.map((k) => { const I = tagIcon(f, k); return <button key={k} type="button" disabled={!set} aria-pressed={k === value} onClick={() => set?.(k)} className={cn("inline-flex items-center gap-1.5 rounded-md px-1 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50", k === value ? "font-medium text-foreground" : "text-muted-foreground")}><I className={cn("size-4", k === value && "text-primary")} />{name(k)}</button>; })}</div>
      <p className="text-xs text-muted-foreground">{at < 0 ? "Nobody has said yet. " : ""}{models.length ? `The models: ${models.join(", ")}` : ""}</p></div>
  );
}

const slug = (t: string) => [...t.trim().toLowerCase()].map((c) => (/[\p{L}\p{N}]/u.test(c) ? c : "_")).join("").replace(/^_+|_+$/g, "");

/** More tags for one row: those of the list, and new ones of one's own, which the models get as possible answers from then on. */
function More({ f, me, label, all, name, pick }: { f: string; me: Me; label: string; all: string[]; name: (k: string) => string; pick: (k: string) => void }) {
  const [open, setOpen] = useState(false), [find, setFind] = useState(""), [group, setGroup] = useState("home"), [busy, setBusy] = useState(false), { mutate } = useMe();
  const word = find.trim().toLowerCase(), hits = all.filter((k) => !word || name(k).toLowerCase().includes(word)), id = slug(find), known = hits.some((k) => name(k).toLowerCase() === word), done = (k: string) => { pick(k); setFind(""); setOpen(false); };
  const add = async () => {
    const g = f === "activity" ? group : `@${f}`, own = me.profile.own; setBusy(true);
    const m = await tell<Me>("profile", { ...me.profile, own: { ...own, [g]: { name: f === "activity" ? me.activities[g].name : null, activities: { ...own[g]?.activities, [id]: find.trim() } } } }); setBusy(false);
    if (m) { await mutate(m, false); toast.success(`“${find.trim()}” is a tag of yours now.`); done(f === "activity" ? `${g}/${id}` : id); }
  };
  return (
    <Popover open={open} onOpenChange={setOpen}><PopoverTrigger asChild><Button size="sm" variant="outline" className="rounded-full border-dashed" aria-label={`Add to ${label}`}><Plus />Add</Button></PopoverTrigger>
      <PopoverContent className="grid w-96 max-w-[90vw] gap-3"><Input autoFocus value={find} onChange={(e) => setFind(e.target.value)} maxLength={60} placeholder="Search, or type something new" aria-label={`Search ${label}`} />
        <div className="flex max-h-56 flex-wrap gap-1.5 overflow-y-auto">{hits.slice(0, 60).map((k) => { const I = tagIcon(f, k); return <Chip key={k} on={false} onClick={() => done(k)}><I className="size-3.5 text-muted-foreground" />{name(k)}</Chip>; })}</div>
        {id && !known && <div className="flex flex-wrap items-center gap-2 border-t pt-3 text-sm">{f === "activity" && <Select value={group} onValueChange={setGroup}><SelectTrigger aria-label="Group" size="sm"><SelectValue /></SelectTrigger><SelectContent>{Object.entries(me.activities).filter(([g]) => g !== "other").map(([g, v]) => <SelectItem key={g} value={g}>{v.name}</SelectItem>)}</SelectContent></Select>}<Button size="sm" disabled={busy} onClick={add}>{busy ? <Loader2 className="animate-spin" /> : <Plus />}Add “{find.trim()}” as my own</Button></div>}</PopoverContent></Popover>
  );
}

/** The tags of one occasion, to correct. narrow: beside a photo, where there is little room. */
export function Labels({ s, me, edited, narrow = false }: { s: Set_; me: Me; edited: () => Promise<unknown>; narrow?: boolean }) {
  const lists = ["activity", ...Object.keys(me.facets)], first = Object.fromEntries(lists.map((f) => [f, s.tags.filter((t) => t.list === f && t.on).map((t) => t.key)]));
  const [on, setOn] = useState<Record<string, string[]>>(first), [find, setFind] = useState(""), [busy, setBusy] = useState(false);
  const name = (f: string, k: string) => { if (f === "activity") { const [g, a] = k.split("/"); return (me.activities[g]?.activities[a] ?? (a ?? g).replaceAll("_", " ")).split(":")[0]; } return (me.facets[f]?.options[k] ?? k.replaceAll("_", " ")).split(" | ")[0]; };
  const by = (f: string, k: string) => s.tags.find((t) => t.list === f && t.key === k)?.by ?? [], one = (f: string) => me.facets[f]?.max === 1;
  const flip = (f: string, k: string) => setOn((o) => ({ ...o, [f]: o[f].includes(k) ? o[f].filter((x) => x !== k) : one(f) ? [k] : [...o[f], k] }));
  const key = (x: Record<string, string[]>) => JSON.stringify(lists.map((f) => [...x[f]].sort())), same = key(on) === key(first), word = find.trim().toLowerCase();
  const every = [...Object.entries(me.activities).flatMap(([g, v]) => Object.keys(v.activities).map((a) => ["activity", `${g}/${a}`])), ...Object.entries(me.facets).flatMap(([f, v]) => Object.keys(v.options).map((k) => [f, k]))];
  const hits = word.length < 2 ? [] : every.filter(([f, k]) => !on[f].includes(k) && !s.closed.includes(`${f}:${k}`) && name(f, k).toLowerCase().includes(word)).slice(0, 12);
  const send = async (labels: object | null) => { setBusy(true); if (await tell("tag", { set: s.id, labels })) await edited(); setBusy(false); };
  return (
    <div className="grid gap-3">
      {lists.map((f) => { const keys = [...new Set([...s.tags.filter((t) => t.list === f).map((t) => t.key), ...on[f]])]; return (keys.length > 0 || s.change) && <div key={f} className={cn("grid gap-1.5", !narrow && "sm:grid-cols-[8rem_1fr]")}><span className="pt-1 text-sm text-muted-foreground">{f === "activity" ? "Activity" : me.facets[f].name}</span>
        {one(f) ? <Level f={f} options={Object.keys(me.facets[f].options)} name={(k) => name(f, k)} value={on[f][0]} set={s.change ? (k) => setOn((o) => ({ ...o, [f]: [k] })) : undefined} models={s.asked > 0 ? s.tags.filter((t) => t.list === f && t.by.length).map((t) => `${name(f, t.key)} (${t.by.length} of ${s.asked})`) : []} />
          : <div className="flex flex-wrap items-start gap-1.5">{keys.map((k) => { const n = by(f, k).length, I = tagIcon(f, k); return <Chip key={k} on={on[f].includes(k)} disabled={!s.change} title={n ? `Seen by ${by(f, k).map(model).join(", ")}` : "Added by you"} onClick={() => flip(f, k)}><I className="size-3.5 text-muted-foreground" />{name(f, k)}{s.asked > 1 && n > 0 && <span className="text-xs text-muted-foreground">{n}/{s.asked}</span>}</Chip>; })}
            {s.change && <More f={f} me={me} label={f === "activity" ? "Activity" : me.facets[f].name} all={every.filter(([l, k]) => l === f && !keys.includes(k) && !s.closed.includes(`${f}:${k}`)).map(([, k]) => k)} name={(k) => name(f, k)} pick={(k) => setOn((o) => ({ ...o, [f]: [...new Set([...o[f], k])] }))} />}</div>}</div>; })}
      {!s.tags.length && <p className="text-sm text-muted-foreground">{s.typed && !s.asked ? "Somebody said there is nothing to tag here, so no model will be asked. “Back to the models” takes that back." : `No model has looked at this one.${s.change ? " You can add tags yourself." : ""}`}</p>}
      {s.change && <div className="flex flex-wrap items-center gap-2"><Input value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find in all lists" aria-label="Find a tag in all lists" className="w-44" />{hits.map(([f, k]) => <Suggest key={f + k} onClick={() => { flip(f, k); setFind(""); }}>{name(f, k)}</Suggest>)}{word.length > 1 && !hits.length && <span className="text-sm text-muted-foreground">Nothing by that name. The + in a row adds a tag of your own.</span>}
        {(!same || (!s.typed && s.asked > 0)) && <Button size="sm" disabled={busy} onClick={() => send(on)}>{busy ? <Loader2 className="animate-spin" /> : <Check />}{same ? "These are right" : "Save tags"}</Button>}{s.typed && <><Badge variant="secondary"><Check />Checked by a person</Badge><Button size="sm" variant="ghost" disabled={busy} onClick={() => send(null)}><Undo2 />Back to the models</Button></>}</div>}
      {s.seen.length > 0 && <Collapsible><CollapsibleTrigger className="rounded text-sm text-muted-foreground underline-offset-4 outline-none hover:underline focus-visible:ring-3 focus-visible:ring-ring/50">What each model saw</CollapsibleTrigger><CollapsibleContent className="mt-2 grid gap-1.5 text-sm">{s.seen.map(([who, text]) => <p key={who}><b className="font-medium">{model(who)}:</b> {text}</p>)}</CollapsibleContent></Collapsible>}
    </div>
  );
}
