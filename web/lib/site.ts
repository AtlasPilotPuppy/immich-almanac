import useSWR from "swr";
import { post, useApi } from "@/lib/api";

export type Keys = { n: number; auto: number; wish: number | null; top: boolean; days: number; big: number; feasts: number; standout: number };
export type Trip = {
  id: string; kind: "trip" | "journey" | "chapter" | "day"; parent: string | null; beside: string | null; members: string[]; source: "own" | "partners" | "album";
  status: "proposed" | "approved" | "published" | "refused"; dates: string; first: string; last: string; title: string; typed: boolean; description: string; flags: string[];
  people: string[]; maybe: string[]; titled: string[]; ideas: [string, string][]; by: Record<string, number>; photos: number; left_out: number; held: number; looked_at: number; activities: string[];
  near: string[] | null; placed: boolean; chosen: number; prints: number; guests: Record<string, number>; size: { good: number; auto: number; wish: number | null }; owner: string | null; behind: boolean; wait: string | null; immich: string | null; open: boolean; live: boolean; album: { name: string; share: number } | null; keys: Keys | null; weight: number | null; written: boolean; cover: string[];
};
export type Sheet = { id: string; sha: string; owner: string; at: string; towns: string[]; allowed: boolean; trip: string | null };
export type Group = { name: string | null; activities: Record<string, string> };
export type Scoring = { to: string[]; what: string };
export type Profile = {
  hobbies: string[]; own: Record<string, Group>; household: string[]; apart: string[]; relations: Record<string, string>; periods: Record<string, [string | null, string | null]>; closeness: Record<string, number>; share_trips: boolean | null; join_faces: boolean | null;
  route: string | null; places: string | null; names: string | null; signs: string | null; judge_names: string | null; graph: boolean; score: Scoring | false | null; done: boolean; consent: boolean | null;
};
/** Seconds between two looks for RAW and finished pictures to stack, in words. */
export const oftenPairs = (n: number) => (n === 0 ? "With the look for new photos" : n < 60 ? `Every ${n} seconds` : n === 60 ? "Every minute" : `Every ${n / 60} minutes`);
/** Minutes between two looks for new photos, in words. */
export const oftenLooks = (n: number) => (n < 60 ? `Every ${n} minutes` : n === 60 ? "Every hour" : n === 1440 ? "Once a day" : `Every ${n / 60} hours`);
export const WRITES = { run: "With each run", day: "At most once a day", week: "At most once a week", over: "When a trip is over", asked: "Only when somebody asks" };
export type Everyone = { private_filter: "careful" | "balanced"; look_every: number; write_every: keyof typeof WRITES; near: number; join_faces: boolean; cloud: boolean; every_hours: number; pairs_every: number; everybody: boolean; score: Scoring | null; db_write: boolean; mail_to: "guests" | "all"; gets: "there" | "ask" | "members"; guest_upload: boolean; least: number | null; longest: number; keys: number; album_owner: string; send_shared: boolean; write_back: boolean; write_words: boolean; link_albums: boolean; take_changes: boolean; admins_lend: boolean; open_words: boolean; auto_add: string[]; same_people: boolean; album_else: string; choices: { hours: number[]; pairs: number[]; looks: number[]; writes: (keyof typeof WRITES)[]; least: (number | null)[]; longest: number[]; keys: number[] } };
type Jobs = { queued?: number; running?: number; done?: number; dead?: number };
export type Progress = { build: "" | "running" | "failed"; score: Jobs; detect: Jobs; publish: Jobs; caption: Jobs; budget: number; spent: number; problem: string | null };
export type Life = { ids: string[]; name: string; partner: boolean; weeks: number; of: number };
export type Health = {
  photos: number; years: { period: string; photos: number; place: number; place_after_filling: number; camera: number; received: number; screenshots: number }[]; advice: { what: string; do: string }[];
  people: { named: number; photos_with_a_name: number; photos_with_faces: number; name_next: { person: string; photos: number }[] }; known: { person: string; name: string; photos: number }[];
  lives: Life[]; together: Record<string, { guess: string | null; shared: string }>;
};
export type Me = {
  user: string; immich_at: string; suggested: number; ties: "rows" | "grid"; admin: boolean; adding: string[]; names: Record<string, string>; groups: { source: string; members: string[] }[]; profile: Profile; everyone: Everyone; alerts: string[];
  consent_default: "opt_in" | "opt_out";
  scoring: { to: string[]; what: string; usd: number; on: boolean; least: number }; graph: { on: boolean; occasions: number; changed: string | null; nodes: Record<string, number> };
  activities: Record<string, { name: string; activities: Record<string, string> }>; facets: Record<string, { name: string; ask: string; min: number; max?: number; options: Record<string, string> }>;
  routes: Record<string, { about: string; models: string[]; how: "vote" | "cascade" | "first"; usd: number }>; providers: string[]; route: string; places: string; names_level: string; signs_level: string; judge_names: string;
  health: Health | null; progress: Progress;
};

/** Somebody recognised in this person's photos. called: their name in titles; others: what they are called elsewhere. */
export type Face = { person: string; name: string; called: string; account: string | null; photos: number; first: string | null; state: "here" | "asked" | "made" | null; others: { user: string; person: string; name: string }[] };
export type Faces = { named: Face[]; unnamed: Face[]; same: boolean };
export const useFaces = () => useSWR<Faces, Error>("faces", () => post<Faces>("faces", {}), { revalidateOnFocus: false });

/** What a tile shows of a trip. parts: how many it has. */
export type Small = Pick<Trip, "id" | "kind" | "parent" | "members" | "source" | "status" | "dates" | "first" | "title" | "photos" | "chosen" | "open" | "wait" | "behind" | "near" | "placed" | "written" | "flags" | "immich" | "cover"> & { parts: number };
export type Part = Small & Pick<Trip, "description" | "weight">;
/** One trip, with its parts and what it belongs to. trip: null if it is not here any more. wider: a smaller copy for everybody who was there. */
export type Whole = { trip: Trip | null; up?: { id: string; title: string } | null; parts?: Part[]; wider?: Small[] };
export type Titled = Pick<Trip, "id" | "title" | "parent" | "status" | "looked_at">;

/** What the server knows of the person who is signed in, and how far their work is. */
export const useMe = () => useApi<Me>("state");
export const oneTrip = (id: string) => `trip?id=${id}`;
export const useTrip = (id: string | null) => useApi<Whole>(id && oneTrip(id));
/** The names of all trips, to choose one from. */
export const useTitles = () => useApi<Titled[]>("titles");
/** How much waits for this person: trips to decide and contact sheets to look at. */
export const useWaits = () => useApi<{ trips: number; sheets: number }>("waits");
export const useSheets = () => useApi<Sheet[]>("sets");
export const useProgress = () => useApi<Progress>("progress", { refreshInterval: (p) => (p?.build === "running" ? 3000 : 0) });

export const root = (all: Titled[], id: string | null): string => { const t = all.find((x) => x.id === id); return t?.parent && all.some((x) => x.id === t.parent) ? root(all, t.parent) : (t?.id ?? ""); };
export const waiting = (s?: Sheet[]) => s?.filter((x) => !x.allowed) ?? [];
