// What a photo is good for, as almanac.worth works it out: the quality stays what it is, and who, when and what it expresses may still
// bring an ordinary photo into an album.
export type Said = { kind: string; score?: number; feeling?: number; expresses?: string[]; keep?: string; scores?: Record<string, number>; marks?: Record<string, string[]>; best?: number[]; skip?: boolean };
export type Draft = Said & { why?: string };
export type Task = { id: string; photos: string[]; kind: string; answer: Said | null; allowed: boolean; open: boolean; draft: Draft | null; file: string[]; worth: string[]; measured: Record<string, string[]>; technical: number | null };
export type Dimension = { name: string; part: string; low: string; high: string; faults: Record<string, string>; strengths: Record<string, string> };
export type Quality = {
  kinds: Record<string, { name: string; good: string; weigh: Record<string, number> }>; questions: Record<string, { ask: string; options: Record<string, string> }>; scale: Record<string, string>;
  feeling: { name: string; ask: string; scale: Record<string, string>; options: Record<string, { name: string }> };
  worth: { lift: number[]; from: number; album: number; priceless: { from: number; feeling: number; points: number }; feeling: [number, number][]; reasons: Record<string, { points: number; says: string }> };
  dimensions: Record<string, Dimension>; tasks: Task[]; shift: Record<string, number>; critics: string[]; names: boolean; what: string;
};

/** The words for what a photo is and how good it is, without the photos to judge. */
export type Kinds = Omit<Quality, "tasks" | "shift" | "critics" | "names" | "what">;

export function reasons(q: Quality, s: Said, t: Task) { return [...(s.kind === "group" ? ["group"] : []), ...t.worth.filter((k) => k !== "group")]; }
const points = (q: Quality, s: Said, t: Task) => reasons(q, s, t).reduce((a, k) => a + q.worth.reasons[k].points, 0);
export function album(q: Quality, s: Said, t: Task): number {
  const w = q.worth, score = s.score ?? 0, felt = s.feeling ?? -1, sum = points(q, s, t);
  if (score >= w.priceless.from && (felt >= w.priceless.feeling || sum >= w.priceless.points)) return Math.max(w.album, Math.min(10, score + w.lift.at(-1)!));
  if (score < w.from) return score;
  return Math.min(10, score + w.lift[Math.min(w.lift.length - 1, (w.feeling.find(([least]) => felt >= least)?.[1] ?? 0) + sum)]);
}
export const purpose = (q: Quality, s: Said, t: Task) => ((s.score ?? 0) >= 8 ? "best" : album(q, s, t) >= q.worth.album ? "album" : (s.score ?? 0) >= 3 ? "keep" : "out");

/** What stands there when a photo comes up: the person's own answer, else the server's, moved by how this person usually corrects it. */
export function begun(q: Quality, t: Task): Said {
  const d = t.draft;
  if (t.answer && !t.answer.skip) return structuredClone(t.answer);
  if (t.photos.length > 1) return { kind: t.kind, ...(d?.best ? { best: [...d.best] } : {}) };
  if (!d) return { kind: t.kind };
  const fit = (k: string, n: number) => Math.min(10, Math.max(0, Math.round(n + (q.shift[k] ?? 0))));
  const s: Said = { kind: d.kind, score: fit("score", d.score!), ...(d.feeling === undefined ? {} : { feeling: fit("feeling", d.feeling), ...(d.expresses?.length ? { expresses: [...d.expresses] } : {}) }) };
  return { ...s, keep: purpose(q, s, t), scores: Object.fromEntries(Object.entries(d.scores ?? {}).map(([k, n]) => [k, fit(k, n)])), marks: structuredClone(d.marks ?? {}) };
}
export const whole = (q: Quality, s: Said) => s.score !== undefined && Object.keys(q.questions).every((k) => s[k as keyof Said]);
/** The mean of the details, weighed for this kind of photo. */
export function details(q: Quality, s: Said): number | null {
  const w = q.kinds[s.kind]?.weigh ?? {}, of = Object.entries(s.scores ?? {}).map(([k, n]) => [n, w[k] ?? 1]).filter((x) => x[1] > 0);
  return of.length < 3 ? null : of.reduce((a, [n, x]) => a + n * x, 0) / of.reduce((a, [, x]) => a + x, 0);
}
