"use client";
import { useState } from "react";
import { Check, ChevronDown, ChevronRight, Loader2, Plus, X } from "lucide-react";
import { toast } from "sonner";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Checkbox } from "@/components/ui/checkbox";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Switch } from "@/components/ui/switch";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { MonthPicker, month } from "@/components/month";
import { Bar, Chip, Intro, Loading, Photo, Pick } from "@/components/bits";
import { Warn } from "@/components/run";
import useSWR from "swr";
import { post, tell } from "@/lib/api";
import { count, list, model, nice, num, usd } from "@/lib/format";
import { useFaces, useMe, type Face, type Me, type Profile } from "@/lib/site";

type Set_ = (change: (p: Profile) => Partial<Profile>) => void;
type Part = { me: Me; p: Profile; set: Set_ };
const slug = (t: string) => [...t.trim().toLowerCase()].map((c) => (/[\p{L}\p{N}]/u.test(c) ? c : "_")).join("").replace(/^_+|_+$/g, "");
const short = (t: string) => t.split(":")[0];
const KIN = ["partner", "mother", "father", "brother", "sister", "son", "daughter", "grandmother", "grandfather", "grandchild", "aunt", "uncle", "cousin", "niece", "nephew", "parent-in-law", "sibling-in-law", "friend", "pet"];

const Section = ({ title, about, children }: { title: string; about?: React.ReactNode; children: React.ReactNode }) => <Card><CardHeader><CardTitle>{title}</CardTitle>{about && <CardDescription className="max-w-prose">{about}</CardDescription>}</CardHeader><CardContent className="grid gap-4">{children}</CardContent></Card>;
const Added = ({ children, remove }: { children: React.ReactNode; remove: () => void }) => <span className="inline-flex items-center gap-1 rounded-full border border-primary bg-primary/10 py-1 pr-1.5 pl-3 text-sm">{children}<button type="button" aria-label="Remove" onClick={remove} className="grid size-5 place-items-center rounded-full outline-none hover:bg-primary/20 focus-visible:ring-3 focus-visible:ring-ring/50"><X className="size-3" /></button></span>;

function Hobbies({ me, p, set }: Part) {
  const [find, setFind] = useState(""), [where, setWhere] = useState(""), [fresh, setFresh] = useState(""), word = find.trim().toLowerCase();
  const groups: Me["activities"] = Object.fromEntries(Object.entries(me.activities).map(([g, v]) => [g, { ...v, activities: { ...v.activities, ...p.own[g]?.activities } }]));
  Object.entries(p.own).forEach(([g, v]) => { if (g[0] !== "@" && !groups[g]) groups[g] = { name: v.name ?? "", activities: v.activities }; });
  const name = (k: string) => { const [g, a] = k.split("/"); return groups[g]?.activities[a] ?? a; }, flip = (k: string) => set((o) => ({ hobbies: o.hobbies.includes(k) ? o.hobbies.filter((x) => x !== k) : [...o.hobbies, k] }));
  const chip = (k: string) => <Chip key={k} on={p.hobbies.includes(k)} title={name(k)} onClick={() => flip(k)}>{short(name(k))}</Chip>;
  const hits = Object.entries(groups).flatMap(([g, v]) => Object.keys(v.activities).filter((a) => `${v.name} ${v.activities[a]}`.toLowerCase().includes(word)).map((a) => `${g}/${a}`)), into = where || "mountain", id = slug(find);
  const add = () => { const g = into === "+" ? `own_${slug(fresh)}` : into, title = into === "+" ? fresh.trim() : groups[g]?.name; if (!id || !title) return; set((o) => ({ own: { ...o.own, [g]: { name: title, activities: { ...o.own[g]?.activities, [id]: find.trim() } } }, hobbies: [...new Set([...o.hobbies, `${g}/${id}`])] })); setFind(""); setFresh(""); };
  return (
    <Section title="What do you do often?" about="Your hobbies settle close calls: when only one model sees paragliding, that is enough if you paraglide. Add what is missing, as exactly as you like.">
      <div className="flex flex-wrap gap-1.5">{p.hobbies.length ? p.hobbies.map(chip) : <span className="text-sm text-muted-foreground">None yet</span>}</div>
      <Input value={find} onChange={(e) => setFind(e.target.value)} placeholder="Search, or type something new" aria-label="Search activities" className="sm:max-w-sm" />
      {word ? <><div className="flex flex-wrap gap-1.5">{hits.slice(0, 30).map(chip)}</div>
        <div className="flex flex-wrap items-center gap-2 text-sm">Add “{find.trim()}” to<Select value={into} onValueChange={setWhere}><SelectTrigger aria-label="Group" className="w-48"><SelectValue /></SelectTrigger><SelectContent>{Object.entries(groups).filter(([g]) => g !== "other").map(([g, v]) => <SelectItem key={g} value={g}>{v.name}</SelectItem>)}<SelectItem value="+">A new group</SelectItem></SelectContent></Select>{into === "+" && <Input value={fresh} onChange={(e) => setFresh(e.target.value)} placeholder="Name of the new group" aria-label="Name of the new group" className="w-52" />}<Button size="sm" variant="outline" disabled={!id || (into === "+" && !slug(fresh))} onClick={add}><Plus />Add</Button></div></>
        : <div className="grid items-start gap-x-6 gap-y-1 sm:grid-cols-2 lg:grid-cols-3">{Object.entries(groups).filter(([g]) => !["other", "reference", "work"].includes(g)).map(([g, v]) => <Collapsible key={g}><CollapsibleTrigger className="flex w-full items-center gap-2 rounded-md py-1.5 text-left text-sm outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50 [&[data-state=open]>svg]:rotate-90"><ChevronRight className="size-4 text-muted-foreground transition-transform" />{v.name}<span className="text-muted-foreground">{p.hobbies.filter((k) => k.startsWith(`${g}/`)).length || ""}</span></CollapsibleTrigger><CollapsibleContent className="flex flex-wrap gap-1.5 py-2 pl-6">{Object.keys(v.activities).map((a) => chip(`${g}/${a}`))}</CollapsibleContent></Collapsible>)}</div>}
    </Section>
  );
}

function OwnTags({ me, p, set }: Part) {
  const [text, setText] = useState<Record<string, string>>({});
  const change = (f: string, make: (a: Record<string, string>) => Record<string, string>) => set((o) => ({ own: { ...o.own, [`@${f}`]: { name: null, activities: make(o.own[`@${f}`]?.activities ?? {}) } } }));
  return (
    <Section title="Your own tags" about="Scenes, subjects or light you want to find later, such as “bush strip” or “our cabin”. The models get them as possible answers.">
      {Object.entries(me.facets).filter(([, v]) => v.max !== 1).map(([f, v]) => <form key={f} className="grid items-center gap-2 sm:grid-cols-[8rem_1fr]" onSubmit={(e) => { e.preventDefault(); const t = text[f] ?? "", id = slug(t); if (id) { change(f, (a) => ({ ...a, [id]: t.trim() })); setText({ ...text, [f]: "" }); } }}><Label htmlFor={`tag-${f}`}>{v.name}</Label><div className="flex flex-wrap items-center gap-1.5">{Object.entries(p.own[`@${f}`]?.activities ?? {}).map(([k, t]) => <Added key={k} remove={() => change(f, (a) => Object.fromEntries(Object.entries(a).filter(([x]) => x !== k)))}>{t}</Added>)}<Input id={`tag-${f}`} value={text[f] ?? ""} onChange={(e) => setText({ ...text, [f]: e.target.value })} placeholder="Add, then Enter" className="w-40" /></div></form>)}
    </Section>
  );
}

function Home({ me, p, set }: Part) {
  const h = me.health, lives = h?.lives ?? [], folks = [...lives, ...(h?.known ?? []).filter((k) => !lives.some((l) => l.ids.includes(k.person))).map((k) => ({ ids: [k.person], name: k.name }))], [all, setAll] = useState(false);
  const { data: faces } = useFaces();
  if (!folks.length) return null;
  const first = (ids: string[]) => since(faces?.named, ids);
  const here = (ids: string[]) => ids.some((i) => p.household.includes(i)), say = (ids: string[], yes: boolean) => set((o) => { const house = o.household.filter((x) => !ids.includes(x)), apart = o.apart.filter((x) => !ids.includes(x)); if (!yes) return { household: house, apart: [...apart, ...ids] }; const from = first(ids), periods = { ...o.periods }; if (from && !ids.some((i) => periods[i])) ids.forEach((i) => { periods[i] = [from, null]; }); return { household: [...house, ...ids], apart, periods }; });
  const asked = lives.filter((l) => !l.ids.some((i) => p.household.includes(i) || p.apart.includes(i))), shown = all ? folks : folks.filter((k, i) => i < 12 || here(k.ids));
  const span = (ids: string[]) => ids.map((i) => p.periods[i]).find(Boolean) ?? [null, null], put = (ids: string[], n: 0 | 1, v: string) => set((o) => { const x: [string | null, string | null] = [...span(ids)]; x[n] = v || null; const periods = { ...o.periods }; ids.forEach((i) => { if (x[0] || x[1]) periods[i] = x; else delete periods[i]; }); return { periods }; });
  return (
    <Section title="Who lives with you?" about="Titles never name them, only those who made the trip special. The questions are guesses from your own photos. Nothing counts until you save.">
      {asked.map((q) => <div key={q.name} className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="min-w-52 flex-1"><b className="font-medium">Do you live with {q.name}?</b> <span className="text-muted-foreground">{q.partner && "You share your libraries. "}{q.weeks > 0 && `In photos at home in ${q.weeks} of the ${q.of} weeks of the last year with photos there.`}</span></p><Button size="sm" variant="outline" onClick={() => say(q.ids, true)}>Yes</Button><Button size="sm" variant="outline" onClick={() => say(q.ids, false)}>No</Button></div>)}
      <div className="flex flex-wrap gap-1.5">{shown.map((k) => <Chip key={k.ids[0]} on={here(k.ids)} onClick={() => say(k.ids, !here(k.ids))}>{k.name}</Chip>)}{!all && folks.length > shown.length && <Button size="sm" variant="ghost" onClick={() => setAll(true)}>{num(folks.length - shown.length)} more</Button>}</div>
      {folks.some((k) => here(k.ids)) && <div className="grid gap-3"><p className="text-sm text-muted-foreground">Since when? It begins with your first picture together, unless you choose another month. Before and after these dates they count as a companion, and titles may name them.</p>
        {folks.filter((k) => here(k.ids)).map((k) => { const now = span(k.ids), g = k.ids.map((i) => h?.together[i]).find(Boolean); return <div key={k.ids[0]} className="flex flex-wrap items-center gap-2 text-sm"><b className="w-32 font-medium">{k.name}</b>from<MonthPicker label={`${k.name}: from`} value={now[0]} none="Always" most={now[1]} quick={[...(first(k.ids) ? [[first(k.ids)!, "First picture together"] as [string, string]] : []), ...(g?.guess ? [[g.guess, "Often together from"] as [string, string]] : [])]} set={(m) => put(k.ids, 0, m ?? "")} />until<MonthPicker label={`${k.name}: until`} value={now[1]} none="Still" least={now[0]} set={(m) => put(k.ids, 1, m ?? "")} />
          {first(k.ids) && <span className="text-muted-foreground">First picture together: {month(first(k.ids)!)}.{now[0] !== first(k.ids) && <Button size="sm" variant="link" className="h-auto px-1.5 py-0" onClick={() => put(k.ids, 0, first(k.ids)!)}>Use it</Button>}{g && ` Libraries shared both ways since ${month(g.shared)}.`}</span>}</div>; })}</div>}
    </Section>
  );
}

/** Who somebody is: ready-made words to choose from, or one's own. */
function Relation({ value, set, label }: { value: string; set: (v: string) => void; label: string }) {
  const [open, setOpen] = useState(false), [own, setOwn] = useState(""), take = (v: string) => { set(v); setOpen(false); setOwn(""); };
  return (
    <Popover open={open} onOpenChange={setOpen}><PopoverTrigger asChild><Button size="sm" variant="outline" aria-label={`${label}: ${value || "choose"}`} className="w-40 justify-between font-normal">{value ? <span className="truncate capitalize">{value}</span> : <span className="text-muted-foreground">Choose</span>}<ChevronDown className="text-muted-foreground" /></Button></PopoverTrigger>
      <PopoverContent className="grid w-80 gap-3"><div className="flex flex-wrap gap-1.5">{[...KIN, ...(value && !KIN.includes(value) ? [value] : [])].map((k) => <Chip key={k} on={k === value} onClick={() => take(k)}>{k}</Chip>)}</div>
        <form className="flex gap-2 border-t pt-3" onSubmit={(e) => { e.preventDefault(); if (own.trim()) take(own.trim().toLowerCase()); }}><Input value={own} onChange={(e) => setOwn(e.target.value)} maxLength={30} aria-label="Your own word" placeholder="Your own word" /><Button size="sm" variant="outline" disabled={!own.trim()}><Plus />Add</Button></form></PopoverContent></Popover>
  );
}

const CLOSEST = ["partner", "wife", "husband", "spouse", "fiancé", "fiancée", "girlfriend", "boyfriend", "son", "daughter", "child"], NOT_KIN = ["friend", "colleague", "neighbour", "neighbor", "roommate", "coach", "teacher"];
/** As the server has it (almanac.profile.close). */
const usual = (rel: string) => (CLOSEST.includes(rel) ? 2 : NOT_KIN.includes(rel) ? 0 : 1);
/** The first month with a photo of somebody, by their account or their face. */
const since = (named: Face[] | undefined, ids: string[]) => named?.filter((f) => f.first && (ids.includes(f.person) || (f.account && ids.includes(f.account)))).map((f) => f.first!).sort()[0] ?? null;

function Family({ me, p, set }: Part) {
  const { data: faces } = useFaces(), start = (n: string) => n.trim().split(" ")[0].toLowerCase(), users = Object.entries(me.names).filter(([i, n]) => i !== me.user && n.trim()), taken = new Set([me.names[me.user] ?? "", ...users.map(([, n]) => n)].map(start));
  const folk: [string, string][] = [...users, ...(me.health?.known ?? []).filter((k) => !taken.has(start(k.name))).map((k): [string, string] => [k.person, k.name])], free = folk.filter(([i]) => !(i in p.relations)), [who, setWho] = useState("");
  if (!folk.length) return null;
  const now = free.some(([i]) => i === who) ? who : (free[0]?.[0] ?? ""), face = (i: string) => faces?.named.find((f) => f.person === i || f.account === i)?.person, level = (i: string) => p.closeness[i] ?? usual(p.relations[i]);
  const rel = (i: string, v: string) => set((o) => ({ relations: { ...o.relations, [i]: v }, closeness: Object.fromEntries(Object.entries(o.closeness).filter(([x]) => x !== i)) }));
  const row = folk.filter(([i]) => i in p.relations).sort((a, b) => level(b[0]) - level(a[0]) || a[1].localeCompare(b[1]));
  return (
    <Section title="Who are they to you?" about="Photos with them count for more in your albums and prints: those closest to you always, other family when you are not at home together. Only you see this. It stays on this server and is never sent to a model.">
      {row.map(([i, n]) => <div key={i} className="flex flex-wrap items-center gap-2 text-sm">{face(i) ? <Photo src={`/api/face/${face(i)}.jpg`} alt="" className="size-9 rounded-full object-cover" /> : <span className="grid size-9 place-items-center rounded-full bg-muted text-xs">{n.slice(0, 1)}</span>}<b className="w-32 truncate font-medium">{n}</b><Relation label={n} value={p.relations[i]} set={(v) => rel(i, v)} />
        <ToggleGroup type="single" size="sm" variant="outline" value={String(level(i))} aria-label={`How much photos with ${n} count`} onValueChange={(v) => v && set((o) => ({ closeness: { ...o.closeness, [i]: +v } }))}>{[["0", "Normal"], ["1", "Family"], ["2", "Closest"]].map(([v, t]) => <ToggleGroupItem key={v} value={v}>{t}</ToggleGroupItem>)}</ToggleGroup>
        <Button size="icon" variant="ghost" aria-label={`Remove ${n}`} onClick={() => set((o) => ({ relations: Object.fromEntries(Object.entries(o.relations).filter(([x]) => x !== i)), closeness: Object.fromEntries(Object.entries(o.closeness).filter(([x]) => x !== i)) }))}><X /></Button></div>)}
      {free.length > 0 && <div className="flex flex-wrap items-center gap-2 border-t pt-4 text-sm"><Select value={now} onValueChange={setWho}><SelectTrigger aria-label="Person" className="w-44"><SelectValue /></SelectTrigger><SelectContent>{free.map(([i, n]) => <SelectItem key={i} value={i}>{n}</SelectItem>)}</SelectContent></Select>is my<Relation key={now} label="Relationship" value="" set={(v) => rel(now, v)} /></div>}
    </Section>
  );
}

const PLACES: [string, string, string][] = [["kind", "Country and kind of place", "“Small airfield nearby”, without its name."], ["name", "Names", "Towns, parks and airfields by name."], ["coordinates", "Rough coordinates", "To about 1 km. Never for spots you are at often, such as home."]];

/** Each step tells more and holds the ones before it: whoever has the coordinates knows the town. */
function Places({ p, set }: { p: Profile; set: Set_ }) {
  const at = PLACES.findIndex(([k]) => k === p.places);
  return <div className="grid gap-2 sm:grid-cols-3">{PLACES.map(([k, name, about], i) => <Pick key={k} id={`places-${k}`} about={about} control={<Checkbox id={`places-${k}`} checked={i <= at} onCheckedChange={(on) => set(() => ({ places: on ? k : (PLACES[i - 1]?.[0] ?? "off") }))} />}>{name}</Pick>)}</div>;
}

function Options<K extends "route" | "names" | "signs" | "judge_names">({ p, set, k, all, label }: { p: Profile; set: Set_; k: K; all: [string, string, string][]; label: string }) {
  return <RadioGroup aria-label={label} value={p[k] ?? ""} onValueChange={(v) => set(() => ({ [k]: v }) as Partial<Profile>)} className="grid gap-2 sm:grid-cols-2">{all.map(([v, name, about]) => <Pick key={v} id={`${k}-${v}`} about={about} control={<RadioGroupItem id={`${k}-${v}`} value={v} />}>{name}</Pick>)}</RadioGroup>;
}

type Vault = { here: boolean; since: string | null; stacks: boolean; ready: boolean; needs: string[]; for_stacks: string[]; names: boolean; for_names: string[]; faces: boolean; for_faces: string[]; scores: boolean; for_scores: string[] };

/** The key albums are made with. It goes to this server, is stored encrypted, and never comes back to the page. */
function ImmichKey() {
  const { data: v, mutate } = useSWR<Vault, Error>("immich-key", () => post<Vault>("immich", {})), [key, setKey] = useState(""), [busy, setBusy] = useState(false);
  const say = async (body: object, done: string) => { setBusy(true); const r = await tell<Vault>("immich", body); setBusy(false); if (r) { await mutate(r, false); setKey(""); toast.success(done); } };
  if (!v) return null;
  return (
    <Section title="Albums in Immich" about="Almanac makes albums in your name, with a key that you create in Immich and can delete there at any time. It cannot delete photos.">
      {v.ready ? <p className="flex flex-wrap items-center gap-3 text-sm"><Check className="size-4 text-good" />{v.here ? `Your key is here${[v.stacks && "stack photos", v.scores && "write scores"].filter(Boolean).length ? `, and may also ${[v.stacks && "stack photos", v.scores && "write scores"].filter(Boolean).join(" and ")}` : ""}. It is stored encrypted.` : "The person who runs this server has set up a key for you."}{v.here && <Button size="sm" variant="outline" disabled={busy} onClick={() => say({ forget: true }, "Removed. Delete it in Immich too.")}>Remove it</Button>}</p>
        : <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); if (key.trim()) void say({ key }, "Your key works. Albums that were waiting are made now."); }}>
          <ol className="grid list-decimal gap-1 pl-5 text-sm text-muted-foreground"><li>In Immich, open Account settings, API keys, New API key.</li><li>Tick only these: <span className="text-foreground">{v.needs.join(", ")}</span>. To stack photos too, also {v.for_stacks.join(", ")}. To have scores written on your photos, also {v.for_scores.join(", ")}. To have names you give here written there, also {v.for_names.join(", ")}. So that Immich recognises people you name on a single photo, also {v.for_faces.join(", ")}.</li><li>Paste the key here.</li></ol>
          <div className="flex flex-wrap gap-2"><Input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} aria-label="Immich key" placeholder="Immich key" className="sm:max-w-sm" /><Button disabled={busy || !key.trim()}>{busy ? <Loader2 className="animate-spin" /> : <Check />}Check and keep</Button></div></form>}
    </Section>
  );
}

const HOW = { vote: "all are asked, and two must agree", cascade: "the next is asked only when the last was unsure", first: "the next is asked only when the last failed" };
const NODES = [["person", "people"], ["town", "towns"], ["dish", "dishes"], ["custom", "customs"], ["festival", "festivals"], ["activity", "activities"]];

function Form({ me, put }: { me: Me; put: (m: Me) => void }) {
  // What the page shows as chosen is what is saved, also where it is only the default so far.
  const [first] = useState<Profile>(() => ({ ...structuredClone(me.profile), route: me.profile.route ?? me.route, places: me.profile.places ?? me.places, names: me.profile.names ?? me.names_level, signs: me.profile.signs ?? me.signs_level, judge_names: me.profile.judge_names ?? me.judge_names }));
  const [p, setP] = useState(first), [busy, setBusy] = useState(false), set: Set_ = (change) => setP((o) => ({ ...o, ...change(o) })), g = me.graph, s = me.scoring, part = { me, p, set }, to = list(s.to.map(nice));
  const save = async () => { setBusy(true); const m = await tell<Me>("profile", { ...p, relations: Object.fromEntries(Object.entries(p.relations).filter(([, v]) => v.trim())) }); setBusy(false); if (m) { put(m); toast.success("Saved. New runs follow it."); } };
  return (
    <div className="grid gap-4 md:gap-6">
      <Intro>What Almanac knows about you, and what the models may be told. It makes labels, titles and captions better. Others do not see these answers.</Intro>
      {me.alerts.map((a) => <Warn key={a}>{a}</Warn>)}
      <Section title="May photos leave this server?"><RadioGroup aria-label="May photos leave this server?" value={p.consent === null ? "" : String(p.consent)} onValueChange={(v) => set(() => ({ consent: v === "true" }))} className="grid gap-2 sm:grid-cols-2">
        <Pick id="consent-yes" about="Only small copies, never originals: contact sheets, single trip photos for a score, and key pictures. For captions also the time, light and weather, and what you choose below." control={<RadioGroupItem id="consent-yes" value="true" />}>Yes</Pick><Pick id="consent-no" about="Nothing of yours is sent, whatever anybody else chooses. Trips are still found, from dates and places." control={<RadioGroupItem id="consent-no" value="false" />}>No</Pick></RadioGroup>
        {p.consent === null && <p className="text-sm text-muted-foreground">You have not answered yet. Until then the default of this server counts: {me.consent_default === "opt_out" ? "yes" : "no"}.</p>}</Section>
      <Section title="Trips with others"><Pick id="share-trips" about={`Those who were on a trip with you see the photos you took there, here and in the trip’s shared album in Immich, which your key adds them to. Never those held back as private, and nothing from other days. Switched off, it ends at once.${p.share_trips === null && me.adding.includes(me.user) ? " An admin has switched this on for you; your choice here stands above that." : ""}`} control={<Switch id="share-trips" checked={p.share_trips ?? me.everyone.auto_add.includes(me.user)} onCheckedChange={(share_trips) => set(() => ({ share_trips }))} />}>Add my photos of a trip for everybody who was on it</Pick>
        <Pick id="join-faces" about={`Somebody who was on a trip with you may say that a person in your photos and one in theirs are the same. Switched off, you are asked on the Faces page first.${me.everyone.join_faces ? " On this server the face and its name are shown to everybody a join concerns, whatever you choose here." : ""}${p.join_faces === null ? ` This server’s default is ${me.everyone.join_faces ? "on" : "off"}; your choice here stands above it.` : ""}`} control={<Switch id="join-faces" checked={p.join_faces ?? me.everyone.join_faces} onCheckedChange={(join_faces) => set(() => ({ join_faces }))} />}>Others may join faces in my photos without asking me</Pick></Section>
      <ImmichKey />
      <Hobbies {...part} /><OwnTags {...part} /><Home {...part} /><Family {...part} />
      <Section title="Which models look at your photos?" about="They label each occasion from its contact sheet."><Options p={p} set={set} k="route" label="Models" all={Object.entries(me.routes).map(([k, r]) => [k, k.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase()), `${r.about} ${list(r.models.map(model))}${r.models.length > 1 ? `: ${HOW[r.how]}` : ""}. About ${usd(r.usd * 1000)} for 1,000 occasions.`])} /></Section>
      <Section title="What may they know about places?" about="Tick all that may be told. Coordinates give away the name, and a name the country, so those come along. With nothing ticked they see only the photos and the date."><Places p={p} set={set} /></Section>
      <Section title="What may the caption writers know?" about="A trip of several people uses the most careful choice among them."><Options p={p} set={set} k="names" label="Names" all={[["names", "First names", "Better captions. First names of people recognised in the pictures."], ["codes", "No names", "People are P1 and P2. Names are put in on this server afterwards."]]} />
        <Options p={p} set={set} k="signs" label="Words on signs" all={[["all", "All words on signs", "Also names, phone numbers and addresses. Never passwords or papers."], ["some", "Only harmless words on signs", "A café or a summit board, but no names, numbers or addresses."]]} /></Section>
      <Section title="May the photo judges know who is in a picture?" about="Small models score single photos. A name tells them that it is somebody you know. Who is family is worked out here either way."><Options p={p} set={set} k="judge_names" label="Names for the judges" all={[["names", "First names", "Of people recognised in the picture, and only if everybody whose photo it is agreed."], ["none", "No names", "They only see the picture and the occasion."]]} />
        {s.to.length > 0 && <Pick id="score" about={`With every run, a small copy of the best new photo of each view goes to ${to}, with what was measured, the date, place and occasion. Albums and prints are picked from the scores. About ${usd(s.usd * 1000)} for 1,000 photos. Photos held back are never sent.`} control={<Switch id="score" checked={p.score === null || p.score === undefined ? s.on : !!p.score} onCheckedChange={(v) => set(() => ({ score: v ? { to: s.to, what: s.what } : false }))} />}>Have my new trip photos scored</Pick>}</Section>
      <Section title="Knowledge graph"><Pick id="graph" about="Links your occasions to towns, people, dishes, customs, festivals and activities. It grows with every update. Free, and it stays on this server; caption writers are told only that you were in a town before." control={<Switch id="graph" checked={p.graph} onCheckedChange={(graph) => set(() => ({ graph }))} />}>Build my knowledge graph and keep it up to date</Pick>
        {g.occasions > 0 && <div className="flex flex-wrap items-center gap-3"><p className="min-w-52 flex-1 text-sm text-muted-foreground">So far: {list([count(g.occasions, "occasion"), ...NODES.filter(([k]) => g.nodes[k]).map(([k, n]) => `${num(g.nodes[k])} ${n}`)])}. Last change: {g.changed}.{!g.on && " It is kept, but no longer updated."}</p>
          <AlertDialog><AlertDialogTrigger asChild><Button size="sm" variant="outline">Delete it</Button></AlertDialogTrigger><AlertDialogContent><AlertDialogHeader><AlertDialogTitle>Delete your knowledge graph?</AlertDialogTitle><AlertDialogDescription>Your photos, trips and captions stay.</AlertDialogDescription></AlertDialogHeader><AlertDialogFooter><AlertDialogCancel>Keep it</AlertDialogCancel><AlertDialogAction onClick={async () => { const m = await tell<Me>("graph", { forget: true }); if (m) put(m); }}>Delete</AlertDialogAction></AlertDialogFooter></AlertDialogContent></AlertDialog></div>}</Section>
      <Bar><Button disabled={busy || (me.profile.done && JSON.stringify(p) === JSON.stringify(first))} onClick={save}>{busy ? <Loader2 className="animate-spin" /> : <Check />}Save</Button><span className="text-sm text-muted-foreground">Hobbies and tags you add are sent to the models as possible answers. Relationships are never sent.</span></Bar>
    </div>
  );
}

export default function You() {
  const { data: me, mutate } = useMe();
  if (!me) return <Loading tall />;
  return <Form key={JSON.stringify(me.profile)} me={me} put={(m) => void mutate(m, false)} />;
}
