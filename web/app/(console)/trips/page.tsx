"use client";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { preload } from "swr";
import { ArrowLeft, ArrowRight, BookImage, Check, CheckCircle2, ExternalLink, Loader2, Search, Star, Undo2 } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Slider } from "@/components/ui/slider";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { Intro, Loading, Nothing, Photo, Suggest } from "@/components/bits";
import { Lend } from "@/components/lend";
import { Back, DayName, Linked, Rename, useWords } from "@/components/words";
import { Follows, StillGoing, Writing } from "@/components/going";
import { Refresh, useFresh } from "@/components/fresh";
import { More, Near } from "@/components/more";
import { SortBy } from "@/components/sort";
import { InImmich, useImmich } from "@/components/immich";
import { Warn } from "@/components/run";
import { get, tell } from "@/lib/api";
import { count, list, num } from "@/lib/format";
import { once, usePages, useSettled } from "@/lib/pages";
import { oneTrip, useMe, useTrip, useWaits, type Me, type Part, type Small, type Trip, type Whole } from "@/lib/site";
import { cn } from "@/lib/utils";

// Both are further down on the page of one trip, and are asked for when somebody comes near.
const There = dynamic(() => import("@/components/there").then((m) => m.There), { ssr: false, loading: () => <Loading /> });
const Picks = dynamic(() => import("@/components/picks").then((m) => m.Picks), { ssr: false, loading: () => <Loading /> });

const KIND = { trip: "", journey: "Journey", chapter: "Part of the journey", day: "Big day" };
const STATUS = { proposed: "", approved: "Album is being made", published: "Album made", refused: "Not an album" };
const pic = (t: { id: string }, a: string, size: "cover" | "tile" | "hero" = "cover") => `/api/${size}/${t.id}-${a}.jpg`;

function Mosaic({ t }: { t: Pick<Trip, "id" | "cover"> }) {
  const l = t.cover;
  if (!l.length) return <div className="grid aspect-3/2 place-items-center bg-muted text-sm text-muted-foreground">No photo to show</div>;
  if (l.length < 4) return <Photo src={pic(t, l[0], "tile")} alt="" className="block aspect-3/2 w-full object-cover" />;
  return <div className="grid aspect-3/2 grid-cols-3 grid-rows-3 gap-0.5">{l.map((a, i) => <Photo key={a} src={pic(t, a, i ? "cover" : "tile")} alt="" className={cn("size-full min-h-0 object-cover", i === 0 && "col-span-2 row-span-3")} />)}</div>;
}

function Tile({ t, me }: { t: Small; me: Me }) {
  const parts = t.parts, soon = () => void preload(oneTrip(t.id), get), others = t.members.filter((m) => m !== me.user).map((m) => me.names[m]), album = useImmich().album(t.immich);
  return (
    <div className="relative grid"><Link href={`/trips?id=${t.id}`} onPointerEnter={soon} onFocus={soon} className="group overflow-hidden rounded-xl border bg-card outline-none transition-shadow hover:shadow-md focus-visible:ring-3 focus-visible:ring-ring">
      <Mosaic t={t} />
      <div className="grid gap-1 p-4"><h3 className="leading-snug font-medium">{t.title}</h3><p className="text-sm text-muted-foreground">{num(t.chosen)} of {count(t.photos, "photo")}{parts ? `, ${count(parts, "part")}` : ""}</p>
        <div className="mt-1 flex flex-wrap gap-1.5">{t.open && <Badge>Still travelling</Badge>}{t.status !== "proposed" && <Badge variant="secondary">{t.wait ? "Waits for Immich" : STATUS[t.status]}</Badge>}{t.behind && <Badge variant="outline" className="text-warn">Changed since</Badge>}{KIND[t.kind] && <Badge variant="outline">{KIND[t.kind]}</Badge>}{t.near && <Badge variant="outline">{t.placed ? "Near home" : "No place known"}</Badge>}{others.length > 0 && <Badge variant="outline">{t.members.includes(me.user) ? "With" : "Only"} {list(others)}</Badge>}{t.written && <Badge variant="outline">Written</Badge>}{t.flags.length > 0 && <Badge variant="outline" className="text-warn">Please check</Badge>}</div></div>
    </Link>
      {album && <Button asChild size="icon" variant="secondary" className="absolute top-2 right-2 size-9 opacity-90 shadow-sm"><a href={album} target="_blank" rel="noreferrer" aria-label={`Open the album “${t.title}” in Immich`} title="Open the album in Immich"><ExternalLink /></a></Button>}</div>
  );
}

function KeyPictures({ t, done }: { t: Trip; done: (t: Partial<Trip>) => void }) {
  const k = t.keys!, [n, setN] = useState(k.n), [busy, setBusy] = useState(false), max = Math.max(20, Math.min(60, k.auto * 2));
  const why = ([[k.big, "big day"], [k.feasts, "celebration"], [k.standout, "standout moment"]] as const).filter(([x]) => x).map(([x, w]) => count(x, w));
  const set = async (to: number | null) => { setBusy(true); const r = await tell<{ trip: Trip }>("keys", { trip: t.id, n: to }); setBusy(false); if (r) { done(r.trip); setN(r.trip.keys!.n); } };
  return (
    <Card><CardHeader><CardTitle>Key pictures</CardTitle><CardDescription>The few photos that stand for the trip. Each gets a caption of its own, which costs the most per photo.{k.top ? " This trip is special enough for the best writer." : ""}</CardDescription></CardHeader>
      <CardContent className="grid gap-3"><div className="flex items-center gap-4"><Slider aria-label="Number of key pictures" min={0} max={max} step={1} value={[n]} onValueChange={([x]) => setN(x)} /><b className="w-8 text-right text-2xl font-semibold tabular-nums">{n}</b></div>
        <p className="text-xs text-muted-foreground">{k.wish === null ? `Worked out from ${list([count(k.days, "day"), ...why])}.` : `Your number. Without it, it would be ${k.auto}.`}</p>
        <div className="flex gap-2">{n !== k.n && <Button size="sm" disabled={busy} onClick={() => set(n)}>{busy && <Loader2 className="animate-spin" />}Use {n}</Button>}{k.wish !== null && <Button size="sm" variant="outline" disabled={busy} onClick={() => set(null)}><Undo2 />Back to {k.auto}</Button>}</div></CardContent></Card>
  );
}

function AlbumSize({ t, done }: { t: Trip; done: (t: Partial<Trip>) => void }) {
  const { good, auto, wish } = t.size, [n, setN] = useState(t.chosen), [busy, setBusy] = useState(false), least = Math.min(good, 5);
  const set = async (to: number | null) => { setBusy(true); const r = await tell<{ trip: Trip }>("size", { trip: t.id, n: to }); setBusy(false); if (r) { done(r.trip); setN(r.trip.chosen); } };
  return (
    <div className="grid gap-2 rounded-lg border p-3"><div className="flex items-baseline justify-between gap-3"><b className="text-sm font-medium">Photos in this album</b><span className="text-sm text-muted-foreground tabular-nums"><b className="text-lg font-semibold text-foreground">{num(n)}</b> of {num(good)} good ones</span></div>
      <Slider aria-label="Number of photos in this album" min={least} max={good} step={1} value={[n]} onValueChange={([x]) => setN(x)} />
      <p className="text-xs text-muted-foreground">{wish === null ? "The best of each occasion, more from the big ones." : `Your number. Without it, it would be ${num(auto)}.`}</p>
      {(n !== t.chosen || wish !== null) && <div className="flex flex-wrap gap-2">{n !== t.chosen && <Button size="sm" disabled={busy} onClick={() => set(n)}>{busy && <Loader2 className="animate-spin" />}Use {num(n)}</Button>}{wish !== null && <Button size="sm" variant="outline" disabled={busy} onClick={() => set(null)}><Undo2 />Back to {num(auto)}</Button>}</div>}</div>
  );
}

/** One album for the whole journey and one for each part, in one go. Immich has no albums within albums: each part says what it belongs to. */
function Albums({ t, parts, me, words, put }: { t: Trip; parts: Part[]; me: Me; words: { title: string; description: string }; put: (t: Partial<Trip>) => void }) {
  const all = [t, ...parts].filter((x) => x.status === "proposed" && x.chosen > 0), [on, setOn] = useState<string[]>(all.filter((x) => x.kind !== "day").map((x) => x.id)), [busy, setBusy] = useState(0);
  const others = t.members.filter((m) => m !== me.user).map((m) => me.names[m]), picked = all.filter((x) => on.includes(x.id));
  if (!all.length) return null;
  const make = async () => {
    let n = 0;
    for (const x of picked) { setBusy(++n); const r = await tell<{ trip: Trip }>("trip", { id: x.id, action: "approve", ...(x.id === t.id ? words : { title: x.title, description: x.description }) }); if (!r) { n--; break; } put(r.trip); }
    setBusy(0); if (n) toast.success(`${count(n, "album")} on the way to Immich.`);
  };
  return (
    <div className="grid gap-3 rounded-lg border p-4"><div><h3 className="font-medium">Make them together</h3><p className="text-sm text-muted-foreground">{others.length ? `Each is shared with ${list(others)}, who can add photos too. ` : ""}Immich shows them side by side; the text of each part says which journey it belongs to.</p></div>
      <ul className="grid gap-2">{all.map((x) => <li key={x.id} className="flex items-start gap-3"><Checkbox id={`make-${x.id}`} className="mt-0.5" checked={on.includes(x.id)} disabled={!!busy} onCheckedChange={(v) => setOn(v ? [...on, x.id] : on.filter((i) => i !== x.id))} /><Label htmlFor={`make-${x.id}`} className="grid flex-1 gap-0.5 font-normal"><span>{x.id === t.id ? words.title : x.title}</span><span className="text-xs text-muted-foreground">{x.id === t.id ? "Whole journey" : KIND[x.kind]}, {count(x.chosen, "photo")}</span></Label>{x.id !== t.id && <Rename t={x} put={put} />}</li>)}</ul>
      <Button className="justify-self-start" disabled={!!busy || !picked.length || (on.includes(t.id) && !words.title.trim())} onClick={make}>{busy ? <Loader2 className="animate-spin" /> : <BookImage />}{busy ? `${busy} of ${picked.length}` : `Make ${count(picked.length, others.length ? "shared album" : "album")}`}</Button></div>
  );
}

function Detail({ t, me, up, parts, wider, put, reload }: { t: Trip; me: Me; up: Whole["up"]; parts: Part[]; wider: Small[]; put: (t: Partial<Trip>) => void; reload: () => Promise<Trip | null | undefined> }) {
  const words = useWords({ name: t.title, text: t.description }), { name, text } = words, [used, setUsed] = useState<string[]>([]), [busy, setBusy] = useState(""), [big, setBig] = useState<string | null>(null), [person, setPerson] = useState<string | null>(null), [live, setLive] = useState(false);
  const fresh = useFresh(t, reload), [tab, setTab] = useState("album");
  const open = t.status === "proposed", edit = t.status !== "refused", there = t.status === "published", mine = t.members.includes(me.user), partner = me.groups.some((g) => g.source === "partners");
  const chapters = parts.filter((x) => x.kind === "chapter"), days = parts.filter((x) => x.kind === "day");
  const act = async (action: string, say: string) => { setBusy(action); const r = await tell<{ trip: Trip }>("trip", { id: t.id, action, ...(edit ? { title: name, description: text } : {}), ...(action === "approve" && live ? { live } : {}) }); setBusy(""); if (r) { put(r.trip); words.reset({ name: r.trip.title, text: r.trip.description }); toast.success(say); } };
  const also = (key: string, x: string) => { words.change({ text: `${text.trim()} ${x}`.trim() }, `click ${key}`); setUsed([...used, key]); }, left = <T,>(l: T[], key: (x: T) => string) => l.filter((x) => !used.includes(key(x)) || !text.includes(key(x).slice(1)));
  const maybe = left(t.maybe, (x) => `m${x}`), ideas = left(t.ideas, ([x]) => `i${x}`), changed = name !== t.title || text !== t.description;
  const by = Object.entries(t.by).map(([o, n]) => `${num(n)} by ${me.names[o] ?? "others, from a shared album"}`), wait = (a: string) => busy === a && <Loader2 className="animate-spin" />;
  const alone = t.source === "own" && partner && !(t.kind in { chapter: 1, day: 1 }) ? (mine ? "Only you were on this one, so the album is yours alone." : `Only ${me.names[t.members[0]]} was on this one. You see it because you share your libraries. The album is made in your Immich and shared with ${me.names[t.members[0]]}.`) : null;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 md:gap-6">
      <div className="flex flex-wrap items-center gap-2"><Button asChild variant="ghost" size="sm" className="max-w-full min-w-0 shrink"><Link href={up ? `/trips?id=${up.id}` : "/trips"}><ArrowLeft /><span className="truncate">{up ? up.title : "All trips"}</span></Link></Button>{KIND[t.kind] && <Badge variant="outline">{t.kind === "day" && (t.weight ?? 0) >= 2.5 ? "One of the days that mattered most" : KIND[t.kind]}</Badge>}{t.open && <Badge>Still travelling</Badge>}{!open && <Badge variant="secondary">{there && <CheckCircle2 />}{t.wait ? "Waits for Immich" : STATUS[t.status]}</Badge>}{mine && edit && <span className="ml-auto"><Refresh on={fresh.on} go={fresh.go} /></span>}</div>
      <div className="grid items-start gap-4 md:gap-6 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <div className="grid gap-2">{t.cover[0] ? <button type="button" onClick={() => setBig(t.cover[0])} aria-label="Open large" className="overflow-hidden rounded-xl outline-none focus-visible:ring-3 focus-visible:ring-ring"><Photo eager src={pic(t, t.cover[0], "hero")} alt="Photo from this trip" className="block aspect-3/2 w-full object-cover" /></button> : <Mosaic t={t} />}
          <div className="grid grid-cols-6 gap-2">{t.cover.slice(1, 13).map((a) => <button key={a} type="button" onClick={() => setBig(a)} aria-label="Open large" className="overflow-hidden rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring"><Photo src={pic(t, a)} alt="" className="block aspect-square w-full object-cover" /></button>)}</div></div>
        <Card><CardHeader><CardTitle>Album</CardTitle><CardDescription>{t.dates}{t.people.length ? `, with ${list(t.people)}` : ""}</CardDescription></CardHeader><CardContent className="grid gap-4">
          {t.open && <StillGoing />}
          {t.near && <p className="text-sm text-muted-foreground">{t.placed ? "Found near home" : "No photo of it says where it was taken. Found"}, because of: {list(t.near)}.</p>}
          {alone && <p className="text-sm text-muted-foreground">{alone}</p>}
          <div className="grid gap-1.5"><Label htmlFor="name">Name</Label><Input id="name" value={name} maxLength={200} disabled={!edit} onChange={(e) => words.change({ name: e.target.value }, "name")} /></div>
          <div className="grid gap-1.5"><Label htmlFor="text">Description</Label><Textarea id="text" rows={4} value={text} maxLength={2000} disabled={!edit} onChange={(e) => words.change({ text: e.target.value }, "text")} />
            {edit && maybe.length > 0 && <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">In a photo or two. Were they there? {maybe.map((x) => <Suggest key={x} title="Add to the description" onClick={() => also(`m${x}`, `With ${x}.`)}>{x}</Suggest>)}</div>}
            {edit && ideas.length > 0 && <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">Nearby, if you were there: {ideas.map(([x, why]) => <Suggest key={x} title={why} onClick={() => also(`i${x}`, `${x}.`)}>{x}</Suggest>)}</div>}</div>
          {edit && mine && <Back trip={t.id} words={words} saved={{ name: t.title, text: t.description }} names={me.names} />}
          {edit && mine && t.kind === "day" && <DayName trip={t.id} />}
          {edit && mine && <Linked trip={t.id} />}
          {t.flags.length > 0 && <Warn>Please check: {t.flags.join("; ")}.{t.flags.some((x) => x.startsWith("the name ")) && " This is not in the facts: it is what the writer knows, or a mistake."}</Warn>}
          {t.album && <Warn>Your album “{t.album.name}” already holds {Math.round(t.album.share * 100)}% of these.</Warn>}
          {t.members.length > 1 && t.owner && <p className="text-sm text-muted-foreground">{t.status === "proposed" ? "It will be" : "It is"} {t.owner === me.user ? "your album" : `${me.names[t.owner]}’s album`}, shared with {list(t.members.filter((m) => m !== t.owner).map((m) => (m === me.user ? "you" : me.names[m])))}.{Object.keys(t.guests).length > 0 && ` ${list(Object.entries(t.guests).map(([o, n]) => `${me.names[o] ?? "Somebody"} (${num(n)})`))} also ${Object.keys(t.guests).length > 1 ? "have" : "has"} photos in it${(me.everyone.admins_lend && me.admin) || Object.keys(t.guests).every((o) => me.adding.includes(o)) ? ", so they are asked in as well and see the whole album" : ", which only they can add in Immich"}.`} Everybody on the trip can change it here.</p>}
          {t.status === "approved" && <Warn>{t.wait ? `Not in Immich yet: ${t.wait}.` : "The album is being made."} Until then, and after that too, you can go on choosing photos and words here.{t.wait?.includes("key") && <> <Link href="/you" className="underline underline-offset-4">Add a key</Link></>}</Warn>}
          {there && <p className="text-sm text-good">{t.wait !== null ? (t.wait ? `The changes wait: ${t.wait}.` : "The changes are on their way to Immich.") : t.behind || changed ? "The album is in Immich. What you changed here since is not in it yet." : t.immich ? "Everyone on this trip can see the album in Immich, as chosen here." : "The album is in Immich, but not shared with you there, or somebody deleted it."}</p>}
          {edit && mine && t.size.good > 5 && <AlbumSize key={`${t.id}${t.chosen}${t.size.wish}`} t={t} done={put} />}
          {mine && edit && !t.parent && (t.open || t.live) && <Follows t={t} on={open ? live : t.live} set={open ? setLive : undefined} done={put} />}
          <div className="flex flex-wrap gap-2">{open ? <><Button disabled={!!busy || !name.trim() || !t.chosen} onClick={() => act("approve", "The album is being made.")}>{wait("approve") || <BookImage />}{t.members.length > 1 || !mine ? "Make the shared album" : "Make the album"}</Button>{mine && <><Button variant="outline" disabled={!!busy || !changed} onClick={() => act("save", "Saved.")}>{wait("save") || <Check />}Save words</Button><Button variant="ghost" disabled={!!busy} onClick={() => act("refuse", "It will not be proposed again.")}>Not an album</Button></>}</> : <>{there && mine && <Button disabled={!!busy || !name.trim() || !t.chosen || t.wait !== null || !(t.behind || changed)} onClick={() => act("update", "The album in Immich follows.")}>{wait("update") || <BookImage />}Update the album in Immich</Button>}{there && <InImmich album={t.immich} />}
            {!there && edit && mine && <Button variant="outline" disabled={!!busy || !changed || !name.trim()} onClick={() => act("save", "Saved.")}>{wait("save") || <Check />}Save words</Button>}{!there && <Button variant="ghost" disabled={!!busy} onClick={() => act("reopen", "It is open again.")}><Undo2 />{edit ? "Do not make it yet" : "Undo"}</Button>}</>}</div>
          {there && mine && <p className="text-xs text-muted-foreground">An update adds and takes out only what Almanac put there. Photos, a name or a text that somebody changed in Immich stay as they are, and are listed under <Link href="/changes" className="underline underline-offset-4">From Immich</Link>.</p>}
          <p className="border-t pt-3 text-xs text-muted-foreground"><b className="font-medium text-foreground">{num(t.chosen)} of {count(t.photos, "photo")} for the album{t.prints ? `, ${num(t.prints)} worth a print` : ""}.</b> {by.join(", ")}. Left out: {num(t.left_out - t.held)} repeated or received pictures, screenshots and documents{t.held ? <>, and {num(t.held)} that look private ({mine && edit ? <a href="#chosen" onClick={() => setTab("private")} className="underline underline-offset-4">see them</a> : <Link href="/held" className="underline underline-offset-4">Held back</Link>})</> : null}. {t.looked_at ? `The models looked at ${count(t.looked_at, "occasion")}: ${t.activities.join(", ") || "nothing clear"}.` : "No model has looked at it yet: the name comes from dates and places only."}</p>
          {open && t.kind === "trip" && !t.people.length && t.activities.some((a) => /children|family|meals|birthday/.test(a)) && <Warn>This looks like a visit. Name the people in Immich, or write who it was with.</Warn>}</CardContent></Card>
      </div>
      {parts.length > 0 && <Card><CardHeader><CardTitle>{[chapters.length && count(chapters.length, "part"), days.length && count(days.length, "big day")].filter(Boolean).join(" and ")}</CardTitle><CardDescription>Make one album for the whole journey, one for each part, or both.</CardDescription></CardHeader><CardContent className="grid gap-4">
        {mine && <Albums t={t} parts={parts} me={me} words={{ title: name, description: text }} put={put} />}
        {days.some((d) => d.weight) && <ol className="grid gap-1.5 text-sm">{[...days].sort((a, b) => (b.weight ?? 0) - (a.weight ?? 0)).slice(0, 5).map((d) => <li key={d.id}><Link href={`/trips?id=${d.id}`} className="inline-flex items-baseline gap-2 underline-offset-4 hover:underline"><Star className="size-3.5 shrink-0 translate-y-0.5 text-chart-4" />{d.title.replace(`, ${d.dates}`, "")}<span className="text-muted-foreground">{d.dates}</span></Link></li>)}</ol>}
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{parts.map((x) => <Tile key={x.id} t={x} me={me} />)}</div></CardContent></Card>}
      {wider.length > 0 && <Card><CardHeader><CardTitle>For everyone who was there</CardTitle><CardDescription>A smaller album, with only the photos all of you can see already. Each of them can add their own photos in Immich.</CardDescription></CardHeader><CardContent className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{wider.map((x) => <Tile key={x.id} t={x} me={me} />)}</CardContent></Card>}
      {mine && edit && <Near now={!!person}><There trip={t} me={me} show={person} setShow={setPerson} sent={() => { setTab("guests"); document.getElementById("chosen")?.scrollIntoView(); }} /></Near>}
      {mine && edit && <Lend trip={t} me={me} changed={reload} />}
      {edit && mine && !t.parent && t.source !== "album" && <div className="grid items-start gap-4 md:gap-6 lg:grid-cols-2"><Writing t={t} changed={reload} />{t.keys && <KeyPictures key={`${t.id}${t.keys.n}`} t={t} done={put} />}</div>}
      <Card id="chosen" className="scroll-mt-20"><CardHeader><CardTitle>What goes in</CardTitle><CardDescription>Picked from quality, what a photo expresses, and who and what is in it. Your choice always wins.</CardDescription></CardHeader><CardContent><Near now={!!big || tab !== "album"}><Picks tab={tab} setTab={setTab} fresh={mine && edit ? fresh : undefined} key={`${t.id}${t.size.wish}`} first={big} shut={() => setBig(null)} open={mine && edit ? setPerson : undefined} trip={t} changed={(chosen, prints) => put({ id: t.id, chosen, prints, behind: there })} again={put} /></Near></CardContent></Card>
    </div>
  );
}

const SORTS: Record<string, [string, string, string]> = { new: ["Date", "Newest first", "Oldest first"], big: ["How special", "Most first", "Least first"], prints: ["Prints", "Most first", "Fewest first"], photos: ["Photos", "Most first", "Fewest first"] };
const VIEWS = { every: "Everything", open: "Trips to decide", near: "Big moments", album: "In one of your albums already", made: "Your albums", done: "Not albums" };
type Page = { counts: Record<keyof typeof VIEWS, number>; of: number; next: number | null; trips: Small[] };

function One({ id, me }: { id: string; me: Me }) {
  const { data: d, error, mutate } = useTrip(id), t = d?.trip;
  if (!d) return error ? <Nothing>{error.message}</Nothing> : <Loading tall />;
  if (!t) return <div className="grid gap-4"><Warn>This trip is not here any more. The last update may have cut it differently.</Warn><Button asChild variant="outline" className="justify-self-start"><Link href="/trips"><ArrowLeft />All trips</Link></Button></div>;
  // Its own cover stays: an answer about words or photos comes without one.
  const put = (n: Partial<Trip>) => void mutate((d) => d?.trip ? { ...d, trip: d.trip.id === n.id ? { ...d.trip, ...n, cover: n.cover ?? d.trip.cover } : d.trip, parts: d.parts?.map((x) => (x.id === n.id ? { ...x, ...n, cover: x.cover } : x)) } : d, false);
  return <Detail key={t.id} t={t} me={me} up={d.up} parts={d.parts ?? []} wider={d.wider ?? []} put={put} reload={async () => (await mutate())?.trip} />;
}

type Asked = { view: keyof typeof VIEWS; find: string; by: string };

function List({ me, ask, set }: { me: Me; ask: Asked; set: (a: Asked) => void }) {
  const { view, find, by } = ask, word = useSettled(find.trim()), { pages, error, old, more } = usePages<Page>("trips", { view, find: word, by }), { data: waits } = useWaits();
  const pool = me.groups.find((g) => g.source === "partners"), n = waits?.sheets ?? 0, counts = pages?.[0]?.counts, shown = once(pages?.flatMap((p) => p.trips) ?? []);
  return (
    <div className="grid gap-4 md:gap-6">
      <Intro>Trips and big moments found in your photos, each as a proposal for an album. Nothing is made in Immich until you say so.{pool && ` ${list(pool.members.map((m) => me.names[m]))} share everything, so a trip you took together uses the photos of both, and its album is shared.`}</Intro>
      {n > 0 && <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="min-w-52 flex-1">{count(n, "contact sheet")} wait for your look. Until then many titles come from dates and places only.</p><Button asChild size="sm" variant="outline"><Link href="/look">Quick look<ArrowRight /></Link></Button></div>}
      <div className="flex flex-wrap items-center gap-3"><Tabs value={view} onValueChange={(v) => set({ ...ask, view: v as Asked["view"] })}><TabsList className="h-auto! flex-wrap">{Object.entries(VIEWS).map(([k, name]) => <TabsTrigger key={k} value={k}>{name} <span className="text-muted-foreground tabular-nums">{counts?.[k as Asked["view"]] ?? ""}</span></TabsTrigger>)}</TabsList></Tabs>
        <div className="relative min-w-52 flex-1 sm:max-w-xs"><Search className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" /><Input type="search" value={find} maxLength={100} onChange={(e) => set({ ...ask, find: e.target.value })} placeholder="Place, person or activity" aria-label="Find a trip" className="pl-8" /></div><SortBy value={by} all={SORTS} set={(k) => set({ ...ask, by: k })} /></div>
      {!pages ? (error ? <Nothing>{error.message}</Nothing> : <Loading tall />) : shown.length ? <><div aria-busy={old} className={cn("grid gap-4 transition-opacity sm:grid-cols-2 md:gap-6 xl:grid-cols-3", old && "opacity-60")}>{shown.map((x) => <Tile key={x.id} t={x} me={me} />)}</div><More {...more} /></> : <Nothing>{word ? "No trip matches this." : "Nothing here."}</Nothing>}
    </div>
  );
}

function Trips() {
  // What was looked for stays here while one of them is open.
  const { data: me } = useMe(), id = useSearchParams().get("id"), [ask, set] = useState<Asked>({ view: "every", find: "", by: "new" });
  return !me ? <Loading tall /> : id ? <One key={id} id={id} me={me} /> : <List me={me} ask={ask} set={set} />;
}

export default function Page() { return <Suspense fallback={<Loading tall />}><Trips /></Suspense>; }
