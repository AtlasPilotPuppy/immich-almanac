const plain = new Intl.NumberFormat("en-US");
export const num = (n: number) => plain.format(Math.round(n));
export const short = (n: number) => (n < 10000 ? num(n) : Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(n));
export const usd = (n: number) => (n > 0 && n < 0.01 ? "under $0.01" : `$${n.toFixed(2)}`);
export const count = (n: number, one: string, many = `${one}s`) => `${num(n)} ${n === 1 ? one : many}`;
export const list = (l: string[]) => new Intl.ListFormat("en", { type: "conjunction" }).format(l);
export const nice = (k: string) => ({ openai: "OpenAI", fireworks: "Fireworks" })[k] ?? k;
export const model = (m: string) => m.replaceAll("-", " ").replace(/^./, (c) => c.toUpperCase());
export const when = (s: string | null) => (s ? new Date(s).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "–");
const year = (d: string, back = 0) => (d.endsWith("-01-01") ? String(+d.slice(0, 4) + back) : new Date(`${d}T12:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }));
export const from = (d: string) => year(d);
/** Everything there is, when nobody chose where to begin. */
export const always = (d: string) => d < "1980";
export const span = (a: string, b: string | null) => (b ? (always(a) ? `Before ${year(b)}` : `${year(a)} to ${year(b, -1)}`) : always(a) ? "All photos" : `${year(a)} until now`);
export const STEP = { score: "Score photos", label: "Label occasions", write: "Write titles and captions" } as const;
/** A person's pictures between two days, counted by whole years as far as the server tells. */
export const inside = (years: Record<string, number>, a: string, b: string | null) =>
  Object.entries(years).reduce((n, [y, k]) => n + (+y >= +a.slice(0, 4) && (!b || +y < +b.slice(0, 4) || (+y === +b.slice(0, 4) && !b.endsWith("-01-01"))) ? k : 0), 0);
