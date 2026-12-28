import { useSyncExternalStore } from "react";
import useSWR, { type SWRConfiguration } from "swr";
import { toast } from "sonner";

export type Step = "score" | "label" | "write";
export type Price = {
  rows: { key: "score" | "label" | "occasion" | "photo_top" | "photo" | "album_top" | "album"; step: Step; what: string; by: string; n: number; of: string; usd: number; later: number }[];
  usd: number; later: number; trips: number; images: number; unsorted: number; to: string[]; exact: boolean; lost?: number; under_way?: number;
};
/** may: this person can change it. Of the runs of others somebody who does not manage gets only id, by, who, state and place. */
export type Run = {
  id: number; by: string | null; who: string | null; may: boolean; place: number | null; asked: { id: number; usd: number; note: string | null; at: string } | null; declined: string | null; since: string; until: string | null; people: string[]; look: boolean;
  state: "sorting" | "ready" | "asked" | "line" | "sending" | "look" | "paused" | "done" | "stopped"; problem: string | null; error: string | null;
  /** Nothing has come back for a while, although something waits. */
  still?: { since: string; waiting: number; why: string | null } | null;
  limit: number | null; spent: number; to_look: number; skipped: { trip: string; title: string; why: string }[]; price: Price | null; sorted?: number; to_sort?: number; sorting?: string | null;
  asked_at: string; went_at: string | null; starts_at: string | null; ended_at: string | null;
  steps: { step: Step; laid: boolean; done: number; failed: number; of: number; usd: number; minutes: number | null; /** What is still to be written, as far as it can be told. */ ahead: { n: number; of: number; usd: number; minutes: number | null } | null }[];
};
type Service = { sorting?: { n: number; of: number; photo: number; photos: number }; ok: boolean; ago: number | null; providers?: string[]; writes?: boolean; mail?: boolean };
/** left: what this person can still spend, whatever ends it. For managers that is the budget; aside: given to others and not spent. trips: about how many that is enough for. */
export type Home = {
  money: { manager: boolean; names: boolean; left: number; given: number; monthly: number; mails: boolean; requests: number; trips: number | null; aside?: number };
  budget_monthly: number; choose: string[];
  user: string; name: string; access: { first: string; allowed: string[] } | null; recent: string; runs: Run[];
  services: { runner: Service; worker: Service }; spent: number; month: number; budget: number;
  auto: { usd: number; to: string[]; unseen: boolean; since: string } | null;
  look_first: boolean; names: boolean; scoring: boolean; cloud: boolean; to: string[]; needed: string[];
};
export type Person = {
  id: string; name: string; years: Record<string, number>; copied: number; undated: number; images: number; kept: number; trips: number; scored: number; labelled: number;
  sorted: string | null; since: string | null; cloud: boolean; said: boolean; partners: string[];
};
export type Usage = {
  budget: number; spent: number; scores: Record<string, number>;
  rows: { day: string; step: Step; tier: string; model: string; provider: string; calls: number; usd: number; read: number; cached: number; wrote: number; failed: number }[];
};

/** Every photo of the server once. usd: for what is still to send; rest_usd: a guess for what is not sorted yet; older: a guess for the years not sorted yet. */
export type Fate = "sent" | "to_send" | "repeat" | "no_memory" | "misdated" | "private" | "ordinary" | "weak" | "older" | "rest" | "people" | "archived";
/** {person: {what: {month: photos}}}. "2011" without a month: only the year is known. "": not even that. */
export type Counted = { at: string; since: string; n: Record<string, Record<string, Record<string, number>>> };
export type Reach = { images: number; sorted: number; at: string; since: string; n: Partial<Record<Fate, number>>; usd: number; rest_usd: number; todo: Record<Step, { n: number; usd: number }>; held: { trips: number; other: number; others: number }; older: { send: number; usd: number } };

export type Purse = { left: number; short: boolean; need: number };
export type Asked = {
  id: number; user: string; name: string; what: "run" | "write" | "score" | "credits"; usd: number; missing: number | null; note: string | null; state: "open" | "approved" | "declined" | "expired" | "withdrawn";
  by: string | null; answer: string | null; problem: string | null; at: string; answered: string | null; n: number | null; trip: { id: string; title: string } | null;
  run: { id: number; since: string; until: string | null; people: string[]; steps: Step[]; photos: number; trips: number | null } | null;
};
export type Money = {
  people: { id: string; name: string; may: boolean; manager: boolean; always: boolean; mails: boolean; monthly: number; given: number; spent: number; left: number | null }[];
  said: { user: string; name: string; usd: number; why: "given" | "monthly" | "approved"; by: string | null; note: string | null; at: string }[];
  requests: Asked[]; itself?: number; before?: number;
};

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

/** To a page that starts from nothing, so that no data of one person stays for the next. */
export const leave = (to: string) => location.assign(to);

async function ask<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try { r = await fetch(`/api/${path}`, init); } catch { throw new ApiError(0, "No connection to the server. Is it still running?"); }
  if (r.status === 401 && !path.startsWith("signin")) { leave("/signin"); return new Promise(() => {}); }
  if (!r.ok) throw new ApiError(r.status, (await r.text()).replace(/^'|'$/g, "") || "Something went wrong. Please try again.");
  return r.json();
}
export const get = <T,>(path: string) => ask<T>(path);
export const post = <T,>(path: string, body: unknown = {}) => ask<T>(path, { method: "POST", body: JSON.stringify(body) });

/** Like post, but tells the person when it did not work, and then gives null. */
export async function tell<T>(path: string, body: unknown = {}): Promise<T | null> {
  try { return await post<T>(path, body); } catch (e) { toast.error((e as Error).message); return null; }
}

let line = Promise.resolve(), waits = 0;
const heard = new Set<() => void>();
/** Sent in the background, one after the other, while the page goes on. last: nothing else waits behind it, so its answer is how things are now. */
export function later<T>(path: string, body: unknown, done: (answer: T | null, last: boolean) => void) {
  const say = (n: number) => { waits += n; heard.forEach((f) => f()); };
  say(1);
  line = line.then(async () => { const r = await tell<T>(path, body); say(-1); done(r, waits === 0); });
}
/** How many of these are still on their way. */
export const useWaiting = () => useSyncExternalStore((f) => { heard.add(f); return () => { heard.delete(f); }; }, () => waits, () => 0);

export const useApi = <T,>(path: string | null, options?: SWRConfiguration<T>) => useSWR<T, ApiError>(path, get, { revalidateOnFocus: false, ...options });
export const useHome = () => useApi<Home>("home", { refreshInterval: (h) => (h?.runs.some((r) => r.state === "sending" || r.state === "sorting") ? 3000 : 15000), revalidateOnFocus: true });
/** What the overview counts anew: every minute while somebody looks at it. */
export const EACH_MINUTE = { refreshInterval: 60000, revalidateOnFocus: true };
export const OPEN = ["sorting", "ready", "asked", "line", "sending", "look", "paused"];
/** Open runs this person can change: their own first, then what is being sent. */
export const openRuns = (h?: Home) => (h?.runs ?? []).filter((r) => r.may && OPEN.includes(r.state)).sort((a, b) => +(b.by === h!.user) - +(a.by === h!.user) || +(b.state === "sending") - +(a.state === "sending") || b.id - a.id);
export const openRun = (h?: Home): Run | undefined => openRuns(h)[0];
