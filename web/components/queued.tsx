"use client";
import { useRef } from "react";
import { Clock, Hourglass, Pause, PenLine, Tag, type LucideIcon } from "lucide-react";
import useSWR from "swr";
import { post } from "@/lib/api";
import { cn } from "@/lib/utils";

/** What is still missing on a photo, and why it does not go on by itself, if it does not. */
export type Step = "label" | "score" | "caption";
export type Queued = { new: number; every: number; photos: Record<string, [Step, string | null][]> };
const STEPS: Record<Step, { I: LucideIcon; say: string }> = { label: { I: Tag, say: "Waits for its labels: what is going on in it" }, score: { I: Hourglass, say: "Waits for a score" }, caption: { I: PenLine, say: "Waits for a caption" } };

/** Asked again as long as something waits. done: called when something came. */
export function useQueued(trip: string, done: () => void) {
  const last = useRef<number | null>(null);
  return useSWR(["queued", trip], () => post<Queued>("queued", { trip }), {
    revalidateOnFocus: false, refreshInterval: (d) => (d && Object.keys(d.photos).length ? 20000 : d?.new ? 60000 : 0),
    onSuccess: (d) => { const n = d.new + Object.keys(d.photos).length; if (last.current !== null && n < last.current) done(); last.current = n; } }).data;
}

export const saySteps = (steps: Queued["photos"][string]) => signs(steps).map((x) => x.say).join(". ");
const signs = (steps: Queued["photos"][string]) => { const held = steps.find(([, why]) => why)?.[1]; return held ? [{ I: Pause, say: `${STEPS[steps[0][0]].say}. ${held}`, held: true }] : steps.map(([k]) => ({ ...STEPS[k], held: false })); };

/** On the corner of a photo. Never by colour alone: each has a sign of its own, and words. */
export function Waits({ steps, className }: { steps?: Queued["photos"][string]; className?: string }) {
  if (!steps?.length) return null;
  const all = signs(steps), say = saySteps(steps);
  return <span role="img" aria-label={say} title={say} className={cn("inline-flex items-center gap-1 rounded-full bg-background/90 px-1.5 py-1 shadow-sm", all[0].held && "text-warn", className)}>{all.map(({ I, say: k }) => <I key={k} aria-hidden className="size-3.5" />)}</span>;
}

export const WaitLegend = ({ q }: { q: Queued }) => {
  const every = Object.values(q.photos).flatMap(signs), n = (I: LucideIcon) => every.filter((x) => x.I === I).length;
  return <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">{([[Clock, "new, not sorted yet", q.new], [Tag, "for labels", n(Tag)], [Hourglass, "for a score", n(Hourglass)], [PenLine, "for a caption", n(PenLine)], [Pause, "for somebody to say yes", n(Pause)]] as const).filter(([, , x]) => x > 0).map(([I, say, x]) => <span key={say} className="inline-flex items-center gap-1 tabular-nums"><I aria-hidden className="size-3.5" />{x} {say}</span>)}</p>;
};

/** Photos nobody checked yet: a place for each, and no picture. */
export const Blank = () => <li className="grid content-start gap-1.5"><span className="grid aspect-square w-full place-items-center rounded-lg border border-dashed bg-muted/40 text-muted-foreground"><Clock aria-hidden className="size-6" /></span><span className="text-xs text-muted-foreground">New in Immich</span></li>;
