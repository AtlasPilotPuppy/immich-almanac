"use client";
import { useState } from "react";
import { ArrowRight, Check, Loader2, Undo2 } from "lucide-react";
import useSWR from "swr";
import { Button } from "@/components/ui/button";
import { Bar, Chip, Intro, Loading, Nothing, Tile } from "@/components/bits";
import { SortBy } from "@/components/sort";
import { Update } from "@/components/update";
import { post, tell } from "@/lib/api";
import { num } from "@/lib/format";

const OUT = "Screenshots and documents", FINE = "Probably fine";
type Held = { piles: Record<string, number>; photos: { id: string; why: string | null }[] };

function Page({ held, back, done, next }: { held: Held; back: boolean; done: (n: number) => Promise<unknown>; next: () => void }) {
  const [on, setOn] = useState<string[]>([]), [busy, setBusy] = useState(false), rest = held.photos.length - on.length;
  const save = async () => { setBusy(true); const r = await tell<{ done: number }>("review", back ? { fine: on, keep: [] } : { fine: held.photos.filter((x) => !on.includes(x.id)).map((x) => x.id), keep: on }); if (r) { await done(r.done); scrollTo(0, 0); } setBusy(false); };
  return (
    <><div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 xl:grid-cols-6">{held.photos.map((x) => <Tile key={x.id} src={`/api/held/${x.id}.jpg`} alt={`Held back${x.why ? `, looks like: ${x.why}` : ""}`} on={on.includes(x.id)} mark={back ? "A real photo" : "Stays private"} note={x.why ?? undefined} className="aspect-square" onClick={() => setOn(on.includes(x.id) ? on.filter((i) => i !== x.id) : [...on, x.id])} />)}</div>
      <Bar><Button disabled={busy || (back && !on.length)} onClick={save}>{busy ? <Loader2 className="animate-spin" /> : back ? <Undo2 /> : <Check />}{back ? `Put ${on.length ? num(on.length) : "them"} back` : rest ? `These ${num(rest)} are fine${on.length ? `, ${num(on.length)} stay private` : ""}` : `Keep these ${num(on.length)} private`}</Button>
        <Button variant="outline" disabled={busy} onClick={next}>{back ? "Next page" : "Decide later"}<ArrowRight /></Button><span className="text-sm text-muted-foreground">{back ? "Click the real photos." : "Click the photos that should stay private."}</span></Bar></>
  );
}

export default function HeldBack() {
  const [chosen, setChosen] = useState<string | null>(null), [skip, setSkip] = useState(0), [told, setTold] = useState(0), [order, setOrder] = useState("likely");
  const { data: piles, mutate: again } = useSWR("held", () => post<Held>("held", { pile: null, skip: 0 }), { revalidateOnFocus: false });
  const names = Object.keys(piles?.piles ?? {}).sort((a, b) => +(a === OUT) - +(b === OUT) || +(b === FINE) - +(a === FINE) || piles!.piles[b] - piles!.piles[a]), pile = chosen && names.includes(chosen) ? chosen : (names[0] ?? null);
  const { data: held, mutate } = useSWR(pile && ["held", pile, skip, order], () => post<Held>("held", { pile, skip, order }), { revalidateOnFocus: false });
  if (!piles) return <Loading tall />;
  const back = pile === OUT;
  return (
    <div className="grid gap-4 md:gap-6">
      <Intro>A local filter thinks these photos look private, or are no memories. Until you say they are fine they are never sent and stay out of albums. The filter is wrong often, so a quick look is worth it. Only photos from the days of your trips are listed, and you can stop at any time.</Intro>
      <Update due={told > 0} say="Your answers are saved. An update puts the photos into trips and draws new contact sheets. It is free." />
      {!names.length ? <Nothing>Nothing is held back.</Nothing> : <>
        <div className="flex flex-wrap items-center gap-1.5">{names.map((k) => <Chip key={k} on={k === pile} onClick={() => { setChosen(k); setSkip(0); }}>{k} <span className="text-muted-foreground tabular-nums">{num(piles.piles[k])}</span></Chip>)}<span className="ml-auto"><SortBy value={order} all={{ likely: "Likely mistakes first", new: "Newest first", old: "Oldest first" }} set={(k) => { setOrder(k); setSkip(0); }} /></span></div>
        <p className="max-w-prose text-sm text-muted-foreground">{back ? "Screenshots, papers, and photos of a phone, a monitor or a strip of film. These are never memories, so you need not review them. If one is a real photo, click it and put it back." : pile === FINE ? "A second, closer check found something ordinary in these." : "Those the filter is least sure about are likely mistakes."}</p>
        {!held ? <Loading /> : !held.photos.length ? <Nothing><p>No more in this pile.</p>{skip > 0 && <Button variant="outline" onClick={() => setSkip(0)}>Start it again</Button>}</Nothing>
          : <Page key={`${pile} ${order} ${skip} ${held.photos[0].id}`} held={held} back={back} done={async (n) => { setTold(told + n); await Promise.all([again(), mutate()]); }} next={() => { setSkip(skip + held.photos.length); scrollTo(0, 0); }} />}</>}
    </div>
  );
}
