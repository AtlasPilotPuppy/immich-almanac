"use client";
import { useState } from "react";
import Link from "next/link";
import { Check, HandCoins, Hourglass, Loader2, Send, Undo2, X } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Warn } from "@/components/run";
import { tell, useApi, useHome, type Asked, type Home, type Money, type Purse } from "@/lib/api";
import { count, list, num, span, STEP, usd, when } from "@/lib/format";

export const useMoney = () => useApi<Money>("money", { refreshInterval: 15000, revalidateOnFocus: true });

/** Does something with credits, and brings both the page and the numbers at its top up to date. */
export function useCredits() {
  const { mutate } = useMoney(), { mutate: top } = useHome();
  return async (body: object, said?: string) => {
    const r = await tell<{ money: Money; home: Home }>("credits", body);
    if (r) { void mutate(r.money, false); void top(r.home, false); if (said) toast.success(said); }
    return !!r;
  };
}

export const Dollars = ({ id, value, set, min = 0 }: { id: string; value: string; set: (v: string) => void; min?: number }) => (
  <div className="relative w-28"><span className="absolute top-1/2 left-3 -translate-y-1/2 text-sm text-muted-foreground">$</span><Input id={id} type="number" inputMode="decimal" min={min} step={0.01} value={value} onChange={(e) => set(e.target.value)} className="pl-6 tabular-nums" /></div>
);

/** Instead of a button that would cost more than somebody has. need: what is asked for; own: they say how much themselves. */
export function AskFor({ need, what, ask, own, trigger }: { need: number; what: string; ask: (note: string, usd: number) => Promise<unknown>; own?: boolean; trigger?: string }) {
  const [open, setOpen] = useState(false), [note, setNote] = useState(""), [much, setMuch] = useState(need.toFixed(2)), [busy, setBusy] = useState(false), { data: home } = useHome();
  return (
    <Dialog open={open} onOpenChange={(o) => { setOpen(o); if (o) setMuch(need.toFixed(2)); }}><DialogTrigger asChild><Button variant={own ? "outline" : "default"}><HandCoins />{trigger ?? "Ask for approval"}</Button></DialogTrigger>
      <DialogContent><DialogHeader><DialogTitle>{own ? "Ask for credits" : `Ask for ${usd(need)}`}</DialogTitle><DialogDescription>{own ? "A manager is told, and can give you more, or less." : `For ${what}. You have ${usd(home?.money.left ?? 0)}. A manager sees the price and your note. With a yes it starts by itself, and only what it really costs is taken from your credits.`}</DialogDescription></DialogHeader>
        <form id="ask" className="grid gap-4" onSubmit={async (e) => { e.preventDefault(); setBusy(true); const done = await ask(note, +much); setBusy(false); if (done) { setOpen(false); setNote(""); toast.success("Asked. You see the answer under Requests."); } }}>
          {own && <div className="grid gap-1.5"><Label htmlFor="ask-usd">How much?</Label><Dollars id="ask-usd" value={much} set={setMuch} min={0.01} /></div>}
          <div className="grid gap-1.5"><Label htmlFor="ask-note">What is it for? <span className="font-normal text-muted-foreground">If you like</span></Label><Input id="ask-note" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} /></div></form>
        <DialogFooter><Button form="ask" type="submit" disabled={busy || !(+much > 0)}>{busy ? <Loader2 className="animate-spin" /> : <Send />}Ask</Button></DialogFooter></DialogContent></Dialog>
  );
}

/** What a request that waits looks like where it was made. */
export function Waiting({ asked, back }: { asked: { id: number; usd: number }; back?: () => void }) {
  const credits = useCredits(), [busy, setBusy] = useState(false);
  return <div className="flex flex-wrap items-center gap-2 rounded-lg border p-3 text-sm"><Hourglass className="size-4 text-warn" /><p className="min-w-48 flex-1"><b className="font-medium">{usd(asked.usd)} asked for.</b> <span className="text-muted-foreground">It starts by itself as soon as a manager says yes.</span></p><Button size="sm" variant="ghost" disabled={busy} onClick={async () => { setBusy(true); if (await credits({ do: "withdraw", id: asked.id }, "Taken back.")) back?.(); setBusy(false); }}><Undo2 />Take it back</Button></div>;
}

/** What is left, and whether it is enough. */
export const Left = ({ p }: { p: Pick<Purse, "left"> }) => { const { data: home } = useHome(); return <>{usd(p.left)} {home?.money.manager ? "is left in the budget" : `of your credits ${p.left === 1 ? "is" : "are"} left`}.</>; };

const WHAT = { run: "A run", write: "Captions of a trip", score: "Scores for a trip", credits: "Credits" } as const;
const STATES = { open: "Waiting", approved: "Approved", declined: "Declined", expired: "Nobody answered", withdrawn: "Taken back" } as const;

function Answer({ r, over }: { r: Asked; over: number }) {
  const credits = useCredits(), [yes, setYes] = useState<boolean | null>(null), [note, setNote] = useState(""), [much, setMuch] = useState((r.missing ?? 0).toFixed(2)), [busy, setBusy] = useState(false);
  return (
    <Dialog open={yes !== null} onOpenChange={(o) => { if (!o) setYes(null); }}>
      <div className="flex gap-2"><Button onClick={() => { setMuch((r.missing ?? 0).toFixed(2)); setYes(true); }}><Check />Approve</Button><Button variant="outline" onClick={() => setYes(false)}><X />Decline</Button></div>
      <DialogContent><DialogHeader><DialogTitle>{yes ? `Approve ${r.name}’s request?` : `Decline ${r.name}’s request?`}</DialogTitle><DialogDescription>{!yes ? "Nothing starts, and nothing is given." : r.what === "credits" ? `${r.name} asked for ${usd(r.usd)}.` : `${usd(r.usd)} are needed. ${!r.missing ? `${r.name} has enough by now, so nothing has to be given. ` : r.missing < r.usd ? `${r.name} has a part of it already. ` : ""}It starts as soon as you approve.${r.missing ? " With less it goes as far as the credits last." : ""}`}</DialogDescription></DialogHeader>
        <form id="answer" className="grid gap-4" onSubmit={async (e) => { e.preventDefault(); setBusy(true); if (await credits({ do: "answer", id: r.id, yes, note, ...(yes ? { usd: +much } : {}) }, yes ? "Approved." : "Declined.")) setYes(null); setBusy(false); }}>
          {yes && <div className="grid gap-1.5"><Label htmlFor="much">Give</Label><Dollars id="much" value={much} set={setMuch} />{+much > 0 && +much > over && <Warn>Together with what others were given, this is more than the budget has. Nothing is sent once the budget is used up.</Warn>}</div>}
          <div className="grid gap-1.5"><Label htmlFor="why">A word to {r.name} <span className="font-normal text-muted-foreground">If you like</span></Label><Input id="why" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} /></div></form>
        <DialogFooter><Button form="answer" type="submit" variant={yes ? "default" : "destructive"} disabled={busy || (!!yes && !(+much >= 0 && much !== ""))}>{busy && <Loader2 className="animate-spin" />}{yes ? "Approve" : "Decline"}</Button></DialogFooter></DialogContent></Dialog>
  );
}

export function Request({ r, home }: { r: Asked; home: Home }) {
  const mine = r.user === home.user, open = r.state === "open", over = home.money.left - (home.money.aside ?? 0), credits = useCredits();
  const about = r.run ? [span(r.run.since, r.run.until), `photos of ${list(r.run.people)}`, r.run.trips ? count(r.run.trips, "trip") : "", r.run.photos ? `${num(r.run.photos)} photos to score` : "", r.run.steps.map((s) => STEP[s]).join(", ")].filter(Boolean).join(" · ") : r.n ? count(r.n, r.what === "score" ? "photo" : "text") : "";
  return (
    <li className="grid gap-3 rounded-xl border p-4 sm:grid-cols-[1fr_auto] sm:items-center">
      <div className="grid min-w-0 gap-1 text-sm"><p className="flex flex-wrap items-baseline gap-x-2 text-base"><b className="font-medium">{usd(r.usd)}</b><span>{r.trip ? <>{WHAT[r.what]}: <Link href={`/trips?id=${r.trip.id}`} className="underline underline-offset-4">{r.trip.title || "without a name yet"}</Link></> : WHAT[r.what]}</span>{!open && <Badge variant={r.state === "approved" ? "secondary" : "outline"}>{STATES[r.state]}</Badge>}</p>
        <p className="text-muted-foreground">{mine ? "You" : r.name}, {when(r.at)}{about && ` · ${about}`}</p>
        {r.note && <p>“{r.note}”</p>}
        {!open && (r.by || r.answer) && <p className="text-muted-foreground">{r.by}{r.answer ? `: “${r.answer}”` : ""}{r.answered ? `, ${when(r.answered)}` : ""}</p>}
        {r.problem && <Warn>It could not begin: {r.problem}. The credits stay, so it can be started again.</Warn>}</div>
      {open && (home.money.manager ? <Answer r={r} over={over} /> : mine && <Button size="sm" variant="outline" onClick={() => credits({ do: "withdraw", id: r.id }, "Taken back.")}><Undo2 />Take it back</Button>)}
    </li>
  );
}

type Row = Money["people"][number];

/** To one person or to several at once. */
function Give({ people, all, over }: { people: Row[]; all?: boolean; over: number }) {
  const credits = useCredits(), one = all ? null : people[0], [open, setOpen] = useState(false), [who, setWho] = useState<string[]>([]), [much, setMuch] = useState(""), [each, setEach] = useState(""), [note, setNote] = useState(""), [busy, setBusy] = useState(false);
  const begin = (o: boolean) => { setOpen(o); if (o) { setWho(people.filter((p) => one || (p.may && !p.given)).map((p) => p.id)); setMuch(one ? "1.00" : "2.00"); setEach(one ? one.monthly.toFixed(2) : "0.50"); setNote(""); } };
  const total = (+much || 0) * who.length;
  return (
    <Dialog open={open} onOpenChange={begin}><DialogTrigger asChild><Button size="sm" variant={one ? "outline" : "default"}><HandCoins />{one ? "Give" : "Give to several"}</Button></DialogTrigger>
      <DialogContent className="max-h-[90dvh] overflow-y-auto"><DialogHeader><DialogTitle>{one ? `Credits for ${one.name}` : "Give credits to several people"}</DialogTitle><DialogDescription>{one ? `${usd(one.left ?? 0)} left. An amount below zero takes some back.` : "Everybody who is ticked gets the same. Those who were given something before are not ticked."}</DialogDescription></DialogHeader>
        <form id="give" className="grid gap-4" onSubmit={async (e) => { e.preventDefault(); setBusy(true); if (await credits({ do: "give", users: who, usd: +much, monthly: +each, note }, "Saved.")) setOpen(false); setBusy(false); }}>
          {!one && <ul className="grid gap-x-4 sm:grid-cols-2">{people.map((p) => <li key={p.id} className="flex items-center gap-2 py-1.5 text-sm"><Checkbox id={`g-${p.id}`} checked={who.includes(p.id)} onCheckedChange={(v) => setWho(v === true ? [...who, p.id] : who.filter((x) => x !== p.id))} /><label htmlFor={`g-${p.id}`} className="flex-1">{p.name}{!p.may && <span className="text-xs text-muted-foreground"> cannot sign in</span>}</label></li>)}</ul>}
          <div className="flex flex-wrap gap-4"><div className="grid gap-1.5"><Label htmlFor="give-now">Now</Label><Dollars id="give-now" value={much} set={setMuch} min={one ? -1000 : 0} /></div><div className="grid gap-1.5"><Label htmlFor="give-each">And every month</Label><Dollars id="give-each" value={each} set={setEach} /></div></div>
          <p className="text-xs text-muted-foreground">The monthly part comes on the first of each month, from next month on. What is not used stays.</p>
          <div className="grid gap-1.5"><Label htmlFor="give-note">Note <span className="font-normal text-muted-foreground">They see it</span></Label><Input id="give-note" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} /></div>
          {!one && total > 0 && <p className="text-sm">{usd(total)} together.</p>}
          {total > over && <Warn>That is more than the budget has left for it. Nothing is sent once the budget is used up, also if somebody has credits.</Warn>}</form>
        <DialogFooter><Button form="give" type="submit" disabled={busy || !who.length || much === "" || each === ""}>{busy && <Loader2 className="animate-spin" />}Save</Button></DialogFooter></DialogContent></Dialog>
  );
}

/** Who has how much, who manages, and who gets mails. */
export function Pools({ home }: { home: Home }) {
  const { data: m } = useMoney(), credits = useCredits(), [busy, setBusy] = useState("");
  if (!m || !home.money.manager) return null;
  const aside = home.money.aside ?? 0, over = home.money.left - aside, others = m.people.filter((p) => !p.manager), coming = others.filter((p) => p.may).reduce((a, p) => a + p.monthly, 0), here = m.people.filter((p) => p.may || p.manager);
  const set = async (p: Row, body: object, said: string) => { setBusy(p.id); await credits({ user: p.id, ...body }, said); setBusy(""); };
  return (
    <Card><CardHeader className="max-sm:grid-cols-1!"><CardTitle>Credits and managers</CardTitle><CardDescription className="max-w-prose">Looking, choosing and naming are free for everybody. Whoever starts something that asks a model pays with their credits. Managers need none: they give credits, answer requests and set the budget.</CardDescription>{others.length > 0 && <CardAction className="hidden sm:block"><Give all people={others} over={over} /></CardAction>}</CardHeader>
      <CardContent className="grid gap-4">
        {others.length > 0 && <div className="sm:hidden"><Give all people={others} over={over} /></div>}
        <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4 [&_dd]:text-lg [&_dd]:font-semibold [&_dd]:tabular-nums [&_dt]:text-muted-foreground"><div><dt>Left in the budget</dt><dd>{usd(home.money.left)}</dd></div><div><dt>Given, not spent yet</dt><dd>{usd(aside)}</dd></div><div><dt>Free for managers</dt><dd>{usd(Math.max(0, over))}</dd></div><div><dt>Comes every month</dt><dd>{usd(coming)}</dd></div></dl>
        {over < 0 && <Warn>More was given than the budget has left. Raise the budget in the <Link href="/settings" className="underline underline-offset-4">settings</Link>, or it runs out before the credits do.</Warn>}
        {coming > home.budget_monthly && coming > 0 && <p className="text-sm text-muted-foreground">Credits grow by {usd(coming)} a month, the budget by {usd(home.budget_monthly)}. You can let the budget grow too, in the <Link href="/settings" className="underline underline-offset-4">settings</Link>.</p>}
        <ul className="grid">{here.map((p) => (
          <li key={p.id} className="grid gap-x-6 gap-y-3 border-b py-3 text-sm last:border-0 md:grid-cols-[1fr_auto_auto_6rem] md:items-center">
            <div><b className="font-medium">{p.name}</b>{p.manager && <Badge variant="secondary" className="ml-2">{p.always ? "Admin of Immich" : "Manager"}</Badge>}<span className="block text-muted-foreground tabular-nums">{p.manager ? `${usd(p.spent)} spent` : `${usd(p.left ?? 0)} left · ${usd(p.given)} given · ${usd(p.spent)} spent${p.monthly ? ` · ${usd(p.monthly)} a month` : ""}`}</span></div>
            {p.always ? <span className="hidden md:block" /> : <div className="flex items-center gap-2"><Switch id={`m-${p.id}`} checked={p.manager} disabled={!home.money.names || busy === p.id} onCheckedChange={(on) => set(p, { do: "manage", on }, on ? `${p.name} is a manager now.` : `${p.name} is no manager any more.`)} /><label htmlFor={`m-${p.id}`}>Manages</label></div>}
            <div className="flex items-center gap-2"><Switch id={`e-${p.id}`} checked={p.mails} disabled={busy === p.id || (!home.money.names && p.id !== home.user)} onCheckedChange={(on) => set(p, { do: "mails", on }, on ? `${p.name} gets mails.` : `${p.name} gets no mails.`)} /><label htmlFor={`e-${p.id}`}>Mails</label></div>
            {p.manager ? <span className="hidden md:block" /> : <div className="md:text-right"><Give key={`${p.left}`} people={[p]} over={over} /></div>}</li>))}</ul>
        <p className="text-xs text-muted-foreground">Mails: managers hear of new requests, at most once an hour, and when the budget is nearly used up. Others hear the answer to theirs. {home.money.names ? "" : "Only an admin of Immich says who manages."}</p>
      </CardContent></Card>
  );
}

/** Given and taken, newest first. */
export function Said({ m, home }: { m: Money; home: Home }) {
  if (!m.said.length) return null;
  return <Card><CardHeader><CardTitle>{home.money.manager ? "Credits given" : "Your credits"}</CardTitle></CardHeader><CardContent><ul className="grid text-sm">{m.said.map((s, i) => <li key={i} className="flex flex-wrap items-baseline gap-x-3 border-b py-2 last:border-0"><b className="w-16 font-medium tabular-nums">{s.usd < 0 ? `–${usd(-s.usd)}` : usd(s.usd)}</b>{home.money.manager && <span>{s.name}</span>}<span className="text-muted-foreground">{s.why === "monthly" ? "for the month" : `${s.why === "approved" ? "approved" : s.usd < 0 ? "taken back" : "given"}${s.by ? ` by ${s.by}` : ""}`}{s.note ? `, “${s.note}”` : ""}</span><span className="ml-auto text-xs text-muted-foreground">{when(s.at)}</span></li>)}</ul></CardContent></Card>;
}
