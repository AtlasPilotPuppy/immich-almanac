"use client";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useState } from "react";
import { Check, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectSeparator, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Intro, Loading, Pick } from "@/components/bits";
import { Warn } from "@/components/run";
import { tell, useApi, useHome, type Home, type Person } from "@/lib/api";
import { always, from, inside, list, nice, num, usd } from "@/lib/format";
import { oftenLooks, oftenPairs, useMe, WRITES, type Everyone, type Me } from "@/lib/site";

const Columns = dynamic(() => import("@/components/charts").then((m) => m.Columns), { ssr: false, loading: () => <div className="h-36" /> });

const ALL = "1900-01-01", today = () => new Date().toISOString().slice(0, 10);
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

function Save({ off, busy, onClick }: { off: boolean; busy: boolean; onClick: () => void }) { return <Button disabled={off || busy} onClick={onClick}>{busy ? <Loader2 className="animate-spin" /> : <Check />}Save</Button>; }

function Start({ home, crowd, put }: { home: Home; crowd?: Person[]; put: (h: Home) => void }) {
  const [day, setDay] = useState(home.recent), [busy, setBusy] = useState(false), all = always(day), ok = /^\d{4}-\d\d-\d\d$/.test(day) && day <= today();
  const years = new Map<string, number>(); crowd?.forEach((c) => Object.entries(c.years).forEach(([y, n]) => years.set(y, (years.get(y) ?? 0) + n)));
  const l = [...years].sort(), first = Number(l.find(([, n]) => n > 500)?.[0] ?? 0), last = Number(l.at(-1)?.[0] ?? 0), n = ok ? crowd?.reduce((a, c) => a + inside(c.years, day, null), 0) : undefined, whole = crowd?.reduce((a, c) => a + c.images, 0);
  return (
    <Card><CardHeader><CardTitle>Start with photos from</CardTitle><CardDescription className="max-w-prose">Only a line to begin at, so that the first runs stay small. Photos from this day on are sorted and offered for runs first. Older ones can be done at any time, in a run of their own.</CardDescription></CardHeader>
      <CardContent className="grid gap-4"><div className="flex flex-wrap items-center gap-3"><ToggleGroup type="single" variant="outline" value={all ? "all" : "day"} onValueChange={(v) => v && setDay(v === "all" ? ALL : always(home.recent) ? `${new Date().getFullYear() - 4}-01-01` : home.recent)} aria-label="Where to begin"><ToggleGroupItem value="day">A day</ToggleGroupItem><ToggleGroupItem value="all">Everything</ToggleGroupItem></ToggleGroup>
        {!all && <Input type="date" aria-label="First day" value={day} max={today()} onChange={(e) => setDay(e.target.value)} className="w-44" />}{n !== undefined && whole !== undefined && <span className="text-sm text-muted-foreground">About {num(n)} of {num(whole)} images</span>}</div>
        {crowd && last > 0 && <Columns label="images" className="h-36" strong={(y) => ok && y >= day.slice(0, 4)} data={Array.from({ length: Math.max(0, last - first + 1) }, (_, i) => ({ x: String(first + i), n: years.get(String(first + i)) ?? 0 }))} />}
        {ok && day < home.recent && <p className="text-sm text-muted-foreground">The older photos are sorted next, which is free and may take a while.{home.auto && " Work by itself then reaches back to this day too, within its limit for a month."}</p>}
        {ok && day > home.recent && <p className="text-sm text-muted-foreground">Trips before {from(day)} that were found already stay.</p>}</CardContent>
      <CardFooter><Save off={!ok || day === home.recent} busy={busy} onClick={async () => { setBusy(true); const h = await tell<Home>("start", { start: day }); setBusy(false); if (h) { put(h); toast.success(always(day) ? "All photos count from now on." : `It starts with ${from(day)} now.`); } }} /></CardFooter></Card>
  );
}

function Money({ home, put }: { home: Home; put: (h: Home) => void }) {
  const [budget, setBudget] = useState(String(home.budget)), [auto, setAuto] = useState(home.auto), [grow, setGrow] = useState(String(home.budget_monthly)), [busy, setBusy] = useState(false), to = list(home.to.map(nice));
  const field = (id: string, value: string, set: (v: string) => void) => <div className="relative w-32"><span className="absolute top-1/2 left-3 -translate-y-1/2 text-sm text-muted-foreground">$</span><Input id={id} type="number" min={0} step={0.01} value={value} onChange={(e) => set(e.target.value)} className="pl-6 tabular-nums" /></div>;
  return (
    <Card><CardHeader><CardTitle>Money</CardTitle><CardDescription>{usd(home.spent)} spent so far. Nothing is sent once the budget is reached.</CardDescription></CardHeader>
      <CardContent className="grid gap-4">{!home.money.manager && <p className="text-sm text-muted-foreground">A manager sets these. Your own credits are under <Link href="/costs" className="underline underline-offset-4">Costs</Link>.</p>}
        <div className="flex flex-wrap gap-4"><div className="grid gap-1.5"><Label htmlFor="budget">Budget for everything together</Label>{field("budget", budget, setBudget)}</div><div className="grid gap-1.5"><Label htmlFor="grow">Added to it every month</Label>{field("grow", grow, setGrow)}</div></div>
        <p className="text-xs text-muted-foreground">{+grow > 0 ? "It grows on the first of each month. What is not used stays." : "It stays as it is until somebody raises it."} How much of it each person can spend is set under <Link href="/people" className="underline underline-offset-4">People</Link>.</p>
        {+budget < home.spent && <Warn>This is less than what is spent already, so nothing more would be sent.</Warn>}
        <Pick id="auto" about="Off: only what people start costs anything. It uses nobody’s credits, and leaves alone what people were given. On: when enough new photos have come together, a run starts by itself and scores and labels them. When it also writes captions is set further down." control={<Switch id="auto" checked={!!auto} onCheckedChange={(v) => setAuto(v ? { usd: 5, to: home.to, unseen: !home.look_first, since: home.recent } : null)} />}>Work on new photos by itself</Pick>
        {auto && <div className="grid gap-4 border-l-2 pl-4"><div className="grid gap-1.5"><Label htmlFor="monthly">At most in 30 days</Label>{field("monthly", String(auto.usd), (v) => setAuto({ ...auto, usd: +v }))}</div>
          <Pick id="unseen" about={`They go to ${to} at once. Otherwise each one waits under Quick look.`} control={<Switch id="unseen" checked={auto.unseen} onCheckedChange={(unseen) => setAuto({ ...auto, unseen })} />}>Contact sheets go without anybody looking first</Pick></div>}</CardContent>
      <CardFooter><Save off={!home.money.manager || budget === "" || grow === "" || (+budget === home.budget && +grow === home.budget_monthly && same(auto, home.auto))} busy={busy} onClick={async () => { setBusy(true); const h = await tell<Home>("spending", { budget: +budget, monthly: +grow, auto: auto && { ...auto, to: home.to } }); setBusy(false); if (h) { put(h); toast.success("Saved."); } }} /></CardFooter></Card>
  );
}

function Choose<T extends string | number | null>({ id, name, about, value, all, say, set }: { id: string; name: string; about: string; value: T; all: T[]; say: (n: T) => string; set: (n: T) => void }) {
  return <div className="grid items-center gap-2 sm:grid-cols-[1fr_16rem]"><div><Label htmlFor={id}>{name}</Label><p className="mt-1 max-w-prose text-xs text-muted-foreground">{about}</p></div><Select value={JSON.stringify(value)} onValueChange={(v) => set(JSON.parse(v))}><SelectTrigger id={id} className="w-full"><SelectValue /></SelectTrigger><SelectContent>{all.map((n) => <SelectItem key={String(n)} value={JSON.stringify(n)}>{say(n)}</SelectItem>)}</SelectContent></Select></div>;
}

const RULES: [string, string][] = [["most", "Most photos in the album"], ["taken", "Most photos taken on the trip"], ["asked", "Whoever asks for it"]];

function Defaults({ me, put, writes, mail }: { me: Me; put: (m: Me) => void; writes: boolean; mail: boolean }) {
  const [e, setE] = useState<Everyone>(me.everyone), [busy, setBusy] = useState(false), c = e.choices, set = (x: Partial<Everyone>) => setE({ ...e, ...x }), s = me.scoring, to = list(s.to.map(nice)), home = Object.keys(me.names).sort((a, b) => me.names[a].localeCompare(me.names[b]));
  return (
    <Card><CardHeader><CardTitle>Defaults for everybody</CardTitle><CardDescription>What a person chose under <Link href="/you" className="underline underline-offset-4">About you</Link> stands above these. A no to the cloud always holds.{!me.admin && " Only an admin of Immich can change who sees and sends what."}</CardDescription></CardHeader>
      <CardContent className="grid gap-5">
        <div className="grid gap-2"><Pick id="everybody" about="Otherwise only for people who have been through About you. Sorting is free, and nothing leaves the server." control={<Switch id="everybody" checked={e.everybody} onCheckedChange={(everybody) => set({ everybody })} />}>Sort every library</Pick>
          <Pick id="cloud" about="Otherwise nothing of a person is sent before they say yes themselves." control={<Switch id="cloud" disabled={!me.admin} checked={e.cloud} onCheckedChange={(cloud) => set({ cloud })} />}>The cloud is allowed unless a person says no</Pick>
          {s.to.length > 0 && <Pick id="score" about={`One small copy of the best photo of each view goes to ${to}, with what was measured, the date, place and occasion. About ${usd(s.usd * 1000)} for 1,000 photos. Photos held back are never sent.`} control={<Switch id="score" disabled={!me.admin} checked={!!e.score} onCheckedChange={(v) => set({ score: v ? { to: s.to, what: s.what } : null })} />}>Score the trip photos of everybody</Pick>}
          {s.to.length > 0 && <Pick id="shared" about="What somebody adds to a shared album of a trip is scored, labelled and written about like the photos of those who were on it. Only what they added, and never against their no to the cloud." control={<Switch id="shared" disabled={!me.admin} checked={e.send_shared} onCheckedChange={(send_shared) => set({ send_shared })} />}>Photos that others put into shared albums too</Pick>}
          <Pick id="write" about="Photos in albums that Almanac made get tags in Immich, such as Almanac/Quality/7, Almanac/Emotion/8, Almanac/Moment/3, Almanac/Activity/Paragliding and Almanac/Print, and stars where nobody gave any. Immich keeps both in a small file (XMP) beside each photo, which other programs read; the photo itself is not changed. Switched off, all of it is taken away again. Each person's key must allow it." control={<Switch id="write" disabled={!me.admin} checked={e.write_back} onCheckedChange={(write_back) => set({ write_back })} />}>Write the scores into Immich</Pick>
          <Pick id="captions" about="For photos in albums that Almanac made, and only where the description in Immich is empty. What is written about an occasion goes to its best photo, not to all of them. The words are then found by Immich’s search. Whatever somebody writes there themselves stays, and counts here too. Switched off, Almanac’s words are taken away again." control={<Switch id="captions" disabled={!me.admin} checked={e.write_words} onCheckedChange={(write_words) => set({ write_words })} />}>Write captions into Immich</Pick>
          <Pick id="link" about="A line at the end of the album’s text leads to the page of the trip here, at the address you see in your browser now. Existing albums get it with their next update." control={<Switch id="link" disabled={!me.admin} checked={e.link_albums} onCheckedChange={(link_albums) => set({ link_albums })} />}>Link albums in Immich to their page here</Pick>
          <Pick id="take" about="What somebody does in Immich with their own album or photo always counts here at once. With this on, so does what others do with a shared album: photos they take out or put in, its name and its text. Otherwise it waits as a suggestion under From Immich. Likes and comments are always only suggestions." control={<Switch id="take" disabled={!me.admin} checked={e.take_changes} onCheckedChange={(take_changes) => set({ take_changes })} />}>Changes that others make in Immich count at once</Pick>
          <Pick id="direct" about={writes ? "Where somebody’s key is missing or may not, names, tags and stars go straight into Immich’s database. Almanac’s login there can do nothing else, above all not change or delete a photo. Stars and tags written this way are not in the small file beside the photo." : "Almanac has no login that may write into Immich’s database. deploy/roles-write.sql makes one."} control={<Switch id="direct" disabled={!me.admin || (!writes && !e.db_write)} checked={e.db_write} onCheckedChange={(db_write) => set({ db_write })} />}>Write straight into Immich&apos;s database where a key is missing</Pick>
          <Pick id="guests" about="Guests without an account open an album with a link of their own. With this on, whoever makes the link can also let them add photos. These go into the library of the album’s owner, as Immich does it, and are scored like the owner’s." control={<Switch id="guests" disabled={!me.admin} checked={e.guest_upload} onCheckedChange={(guest_upload) => set({ guest_upload })} />}>Guests may add photos</Pick>
          {me.admin && <div className="flex flex-wrap items-center gap-3"><Button variant="outline" size="sm" disabled={!mail || busy} onClick={async () => { setBusy(true); if (await tell("testmail")) toast.success("On its way to the address of your Immich account. If it does not come, Queue says why."); setBusy(false); }}>Send myself a test mail</Button><span className="text-xs text-muted-foreground">{mail ? "Links for guests go out from the server’s mail account." : "No mail account is set up, so links are passed on by hand."}</span></div>}
          <Pick id="same" about="Faces are compared on this server, so “Mom” in one library and her full name in another are one person, under one name in titles and captions. A name one of you gave then helps the others. Nothing changes in Immich." control={<Switch id="same" checked={e.same_people} disabled={!me.admin} onCheckedChange={(same_people) => set({ same_people })} />}>Recognise the same person in everybody’s library</Pick>
          <Pick id="join" about="On the Faces page anybody can say that a face in their library and one in somebody else’s are the same person. Switched off, the other person is asked first. Each person can choose for their own library under About you. With this on, faces and their names are open to everybody they are joined for. Whose photos go together, and who gets an album, never depends on it." control={<Switch id="join" checked={e.join_faces} disabled={!me.admin} onCheckedChange={(join_faces) => set({ join_faces })} />}>Join faces across libraries without asking</Pick>
          <Pick id="lend" about="When somebody was with others and did not share the photos they took there, a trip’s page shows how many there are. With this on, an admin can say yes for them: Almanac then makes a shared album in that person’s Immich, with their key. Photos that look private are never part of it." control={<Switch id="lend" disabled={!me.admin} checked={e.admins_lend} onCheckedChange={(admins_lend) => set({ admins_lend })} />}>Admins may share photos for others</Pick>
          <Pick id="words" about="Whoever can see a trip also reads what the models said about each photo and how others scored it. Switched off, only the people on the trip read that, and about a guest’s photo only the guest." control={<Switch id="words" disabled={!me.admin} checked={e.open_words} onCheckedChange={(open_words) => set({ open_words })} />}>Show comments and scores to everybody who sees a trip</Pick></div>
        <Choose id="mailto" name="Who hears of an album by mail" about="When you share an album with a guest. The mail, and everybody it goes to, is shown before anything is sent, and each can be taken off. Whoever is newly added to an album also gets Immich’s own invitation." value={e.mail_to} all={["guests", "all"] as const} say={(k) => ({ guests: "Only the guests", all: "Everybody in the album, and the guests" })[k]} set={(mail_to) => set({ mail_to })} />
        <Choose id="gets" name="Who gets the album of a trip" about="Each person is asked in once. Whoever leaves an album in Immich is not put back, and somebody’s no to sharing their photos always holds." value={e.gets} all={["there", "ask", "members"] as const} say={(k) => ({ there: "Everybody who was there", ask: "Ask on each trip", members: "Only the people whose trip it is" })[k]} set={(gets) => set({ gets })} />
        <Choose id="near" name="Big moments near home" about="Birthdays, festivals, visits and evenings with friends that were no trip. A day counts when several signs come together: far more photos than usual, a celebration, a birthday, rare visitors, many people, or several of you taking photos." value={e.near} all={[0, 1, 2, 3]} say={(n) => ["Off", "Only the clearest", "The usual ones", "Many, also doubtful ones"][n]} set={(near) => set({ near })} />
        <Choose id="looks" name="Look for new photos" about="How often the server compares with Immich, sorts what is new into trips and chooses photos. This is free, and works without any run." value={e.look_every} all={c.looks} say={oftenLooks} set={(look_every) => set({ look_every })} />
        <Choose id="hours" name="Score and label by itself" about="How often a run may start by itself, if that is switched on under Money. These steps are the cheap ones." value={e.every_hours} all={c.hours} say={(n) => `Every ${n} hours`} set={(every_hours) => set({ every_hours })} />
        <Choose id="writes" name="Write captions by itself" about="The last steps, which cost the most per trip. While a trip goes on, only its occasions can be written about: its title, text and key pictures always wait until it is over. On the page of a trip you can have all of it written at any time." value={e.write_every} all={c.writes} say={(k) => WRITES[k]} set={(write_every) => set({ write_every })} />
        <Choose id="pairs" name="Stack RAW and JPEG" about="How often the server looks for a new RAW file and its finished picture, for people who switched stacks on under Library check. This is free. Repeated pictures are always stacked with the look for new photos." value={e.pairs_every} all={c.pairs} say={oftenPairs} set={(pairs_every) => set({ pairs_every })} />
        {s.to.length > 0 && <><Choose id="least" name="Send new photos" about="Many at once cost less each, because the question stays the same and is only paid in full once. Counted over everybody." value={e.least} all={c.least} say={(n) => (n === null ? `Once it pays off (${s.least} photos)` : n === 1 ? "As soon as there are any" : `Once there are ${n}`)} set={(least) => set({ least })} />
          <Choose id="longest" name="But wait no longer than" about="After this time a small number goes too." value={e.longest} all={c.longest} say={(n) => `${n} days`} set={(longest) => set({ longest })} /></>}
        <Choose id="keys" name="Key pictures of a trip" about="Each gets a caption of its own, on special trips by the best and dearest writer. You can also set the number for one trip, on its page." value={e.keys} all={c.keys} say={(n) => ({ 0: "None", 0.5: "Half as many", 1: "As many as it is special", 1.5: "Half as many again", 2: "Twice as many" })[n] ?? String(n)} set={(keys) => set({ keys })} />
        <div className="grid items-center gap-2 sm:grid-cols-[1fr_16rem]"><div><Label htmlFor="owner">Whose shared albums are</Label><p className="mt-1 max-w-prose text-xs text-muted-foreground">By a rule, or always one person. The album is made in their Immich, if they have a key. Everybody on the trip can change it, there and here.</p></div>
          <Select value={e.album_owner} onValueChange={(album_owner) => set({ album_owner })}><SelectTrigger id="owner" className="w-full"><SelectValue /></SelectTrigger><SelectContent><SelectGroup><SelectLabel>By a rule</SelectLabel>{RULES.map(([k, say]) => <SelectItem key={k} value={k}>{say}</SelectItem>)}</SelectGroup><SelectSeparator /><SelectGroup><SelectLabel>Always the same person</SelectLabel>{home.map((u) => <SelectItem key={u} value={u}>{me.names[u]}</SelectItem>)}</SelectGroup></SelectContent></Select></div>
        {!RULES.some(([k]) => k === e.album_owner) && <Choose id="else" name={`If ${me.names[e.album_owner] ?? "that person"} was not on the trip`} about="Then this rule says whose it is." value={e.album_else} all={RULES.map(([k]) => k)} say={(k) => RULES.find(([x]) => x === k)![1]} set={(album_else) => set({ album_else })} />}</CardContent>
      <CardFooter><Save off={same(e, me.everyone)} busy={busy} onClick={async () => { setBusy(true); const m = await tell<Me>("everyone", { ...e, address: window.location.origin }); setBusy(false); if (m) { put(m); toast.success("Saved."); } }} /></CardFooter></Card>
  );
}

export default function Page() {
  const { data: home, mutate } = useHome(), { data: me, mutate: mine } = useMe(), { data: crowd } = useApi<Person[]>("people");
  if (!home || !me) return <Loading tall />;
  const put = (h: Home) => void mutate(h, false);
  return (
    <div className="grid gap-4 md:gap-6">
      <Intro>These settings count for everybody on this server. What concerns only you is under About you.</Intro>
      <Start key={home.recent} home={home} crowd={crowd} put={put} />
      <Money key={JSON.stringify([home.budget, home.budget_monthly, home.auto])} home={home} put={put} />
      <Defaults key={JSON.stringify(me.everyone)} me={me} writes={!!home.services.runner.writes} mail={!!home.services.worker.mail} put={(m) => { void mine(m, false); void mutate(); }} />
    </div>
  );
}
