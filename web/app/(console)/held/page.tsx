"use client";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { ArrowRight, Check, Loader2, Undo2 } from "lucide-react";
import useSWR from "swr";
import { Button } from "@/components/ui/button";
import { Bar, Chip, Intro, Loading, Nothing } from "@/components/bits";
import { Judge, type Held } from "@/components/judge";
import { SortBy } from "@/components/sort";
import { Update } from "@/components/update";
import { post, tell } from "@/lib/api";
import { num } from "@/lib/format";

const OUT = "Screenshots and documents", FINE = "Probably fine", KEPT = "Kept private", UNCLEAR = "Unclear";

function Page({ held, back, kept, done, next }: { held: Held; back: boolean; kept: boolean; done: (n: number) => Promise<unknown>; next: () => void }) {
  const [on, setOn] = useState<string[]>([]), [busy, setBusy] = useState(false), rest = held.photos.length - on.length;
  const save = async () => { setBusy(true); const r = await tell<{ done: number }>("review", back ? { fine: on, keep: [] } : { fine: held.photos.filter((x) => !on.includes(x.id)).map((x) => x.id), keep: on }); if (r) { await done(r.done); scrollTo(0, 0); } setBusy(false); };
  return (
    <><Judge photos={held.photos} on={on} set={setOn} mark={kept ? "Not private" : back ? "A real photo" : "Stays private"} />
      <Bar><Button disabled={busy || (back && !on.length)} onClick={save}>{busy ? <Loader2 className="animate-spin" /> : back ? <Undo2 /> : <Check />}{back ? (kept ? `${on.length ? num(on.length) : "They"} are not private` : `Put ${on.length ? num(on.length) : "them"} back`) : rest ? `These ${num(rest)} are fine${on.length ? `, ${num(on.length)} stay private` : ""}` : `Keep these ${num(on.length)} private`}</Button>
        <Button variant="outline" disabled={busy} onClick={next}>{back ? "Next page" : "Decide later"}<ArrowRight /></Button><span className="text-sm text-muted-foreground">{kept ? "Tap those that are not private." : back ? "Tap the real photos." : "Tap the photos that should stay private."} A pile counts as one.</span></Bar></>
  );
}

function HeldBack() {
  const [chosen, setChosen] = useState<string | null>(null), [skip, setSkip] = useState(0), [told, setTold] = useState(0), [order, setOrder] = useState("likely");
  const asked = useSearchParams().get("days") === "all", [everywhere, setEverywhere] = useState(asked);
  const { data: piles, mutate: again } = useSWR(["held", everywhere], () => post<Held>("held", { pile: null, skip: 0, everywhere }), { revalidateOnFocus: false });
  const names = Object.keys(piles?.piles ?? {}).sort((a, b) => +(a === OUT) - +(b === OUT) || +(a === KEPT) - +(b === KEPT) || +(b === FINE) - +(a === FINE) || piles!.piles[b] - piles!.piles[a]), pile = chosen && names.includes(chosen) ? chosen : (names[0] ?? null);
  const { data: held, mutate } = useSWR(pile && ["held", everywhere, pile, skip, order], () => post<Held>("held", { pile, skip, order, everywhere }), { revalidateOnFocus: false });
  if (!piles) return <Loading tall />;
  const back = pile === OUT || pile === KEPT;
  return (
    <div className="grid gap-4 md:gap-6">
      <Intro>A local filter thinks these photos look private, or are no memories. Until you say they are fine they are never sent and stay out of albums. The filter is wrong often, so a quick look is worth it. You can stop at any time.</Intro>
      <div role="radiogroup" aria-label="Which days" className="flex flex-wrap items-center gap-1.5">{([[false, "Days of your trips"], [true, "All days"]] as const).map(([k, name]) => <Chip key={name} on={everywhere === k} onClick={() => { setEverywhere(k); setChosen(null); setSkip(0); }}>{name}</Chip>)}<span className="text-sm text-muted-foreground">{everywhere ? "Those on ordinary days change no album for now." : "These are the ones an album may be missing."}</span></div>
      <Update due={told > 0} say="Your answers are saved. An update puts the photos into trips and draws new contact sheets. It is free." />
      {!names.length ? <Nothing>Nothing is held back.</Nothing> : <>
        <div className="flex flex-wrap items-center gap-1.5">{names.map((k) => <Chip key={k} on={k === pile} onClick={() => { setChosen(k); setSkip(0); }}>{k} <span className="text-muted-foreground tabular-nums">{num(piles.piles[k])}</span></Chip>)}<span className="ml-auto"><SortBy value={order} all={{ likely: ["Likely mistakes", "Most likely first", "Least likely first"], time: ["Date", "Oldest first", "Newest first"] }} set={(k) => { setOrder(k); setSkip(0); }} /></span></div>
        <p className="max-w-prose text-sm text-muted-foreground">{pile === KEPT ? "You said these are private. If you changed your mind about one, tap it and let it go." : back ? "Screenshots, papers, and photos of a phone, a monitor or a strip of film. These are never memories, so you need not review them. If one is a real photo, click it and put it back." : pile === UNCLEAR ? "The filter holds these back without knowing what they show." : pile === FINE ? "A second, closer check found something ordinary in these." : "Those the filter is least sure about are likely mistakes."}</p>
        {!held ? <Loading /> : !held.photos.length ? <Nothing><p>No more in this pile.</p>{skip > 0 && <Button variant="outline" onClick={() => setSkip(0)}>Start it again</Button>}</Nothing>
          : <Page key={`${everywhere} ${pile} ${order} ${skip} ${held.photos[0].id}`} held={held} back={back} kept={pile === KEPT} done={async (n) => { setTold(told + n); await Promise.all([again(), mutate()]); }} next={() => { setSkip(skip + held.photos.length); scrollTo(0, 0); }} />}</>}
    </div>
  );
}

export default function Held_() { return <Suspense fallback={<Loading tall />}><HeldBack /></Suspense>; }
