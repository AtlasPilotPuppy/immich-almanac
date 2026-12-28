import useSWR, { type SWRConfiguration } from "swr";
import { toast } from "sonner";

export type Step = "score" | "label" | "write";
export type Price = {
  rows: { key: "score" | "label" | "occasion" | "photo_top" | "photo" | "album_top" | "album"; step: Step; what: string; by: string; n: number; of: string; usd: number; later: number }[];
  usd: number; later: number; trips: number; images: number; unsorted: number; to: string[]; exact: boolean; lost?: number; under_way?: number;
};
export type Run = {
  id: number; by: string | null; since: string; until: string | null; people: string[]; look: boolean;
  state: "sorting" | "ready" | "sending" | "paused" | "done" | "stopped"; problem: string | null; error: string | null;
  limit: number | null; spent: number; to_look: number; skipped: { trip: string; title: string; why: string }[]; price: Price | null; sorted?: number; to_sort?: number; sorting?: string | null;
  asked_at: string; went_at: string | null; starts_at: string | null; ended_at: string | null;
  steps: { step: Step; laid: boolean; done: number; failed: number; of: number; usd: number; minutes: number | null }[];
};
type Service = { ok: boolean; ago: number | null; providers?: string[]; writes?: boolean; mail?: boolean };
export type Home = {
  user: string; name: string; access: { first: string; allowed: string[] } | null; recent: string; runs: Run[];
  services: { runner: Service; worker: Service }; spent: number; month: number; budget: number;
  auto: { usd: number; to: string[]; unseen: boolean; since: string } | null;
  look_first: boolean; names: boolean; scoring: boolean; cloud: boolean; to: string[]; needed: string[];
};
export type Person = {
  id: string; name: string; years: Record<string, number>; taken: Record<string, number>; copied: number; undated: number; images: number; kept: number; trips: number; scored: number; labelled: number;
  sorted: string | null; since: string | null; cloud: boolean; said: boolean; partners: string[];
};
export type Usage = {
  budget: number; spent: number; scores: Record<string, number>;
  rows: { day: string; step: Step; tier: string; model: string; provider: string; calls: number; usd: number; read: number; cached: number; wrote: number; failed: number }[];
};

/** Every photo of the server once. usd: for what is still to send; older: a guess for the years not sorted yet. */
export type Fate = "sent" | "to_send" | "repeat" | "no_memory" | "misdated" | "private" | "ordinary" | "weak" | "older" | "rest";
export type Reach = { images: number; sorted: number; since: string; n: Partial<Record<Fate, number>>; usd: number; older: { send: number; usd: number } };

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

export const useApi = <T,>(path: string | null, options?: SWRConfiguration<T>) => useSWR<T, ApiError>(path, get, { revalidateOnFocus: false, ...options });
export const useHome = () => useApi<Home>("home", { refreshInterval: (h) => (h?.runs.some((r) => r.state === "sending" || r.state === "sorting") ? 3000 : 15000), revalidateOnFocus: true });
export const OPEN = ["sorting", "ready", "sending", "paused"];
export const openRun = (h?: Home) => h?.runs.find((r) => OPEN.includes(r.state));
