"use client";
import { Intro, Loading, Nothing } from "@/components/bits";
import { AskFor, Request, useCredits, useMoney } from "@/components/credits";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useHome } from "@/lib/api";
import { usd } from "@/lib/format";

export default function Requests() {
  const { data: home } = useHome(), { data: m } = useMoney(), credits = useCredits();
  if (!home || !m) return <Loading />;
  const boss = home.money.manager, open = m.requests.filter((r) => r.state === "open"), old = m.requests.filter((r) => r.state !== "open");
  return (
    <div className="grid gap-4 md:gap-6">
      <div className="flex flex-wrap items-center gap-3"><div className="flex-1"><Intro>{boss ? "Somebody wants to start something and does not have enough credits. With your yes they get what is missing, and it starts." : `When something costs more than your credits, a manager can approve it. You have ${usd(home.money.left)}${home.money.monthly ? `, and get ${usd(home.money.monthly)} every month` : ""}.`}</Intro></div>{!boss && <AskFor own need={1} what="" trigger="Ask for credits" ask={(note, much) => credits({ do: "ask", usd: much, note })} />}</div>
      {open.length ? <ul className="grid gap-3">{open.map((r) => <Request key={r.id} r={r} home={home} />)}</ul> : <Nothing>No request is waiting.</Nothing>}
      {old.length > 0 && <Card><CardHeader><CardTitle>Earlier</CardTitle></CardHeader><CardContent><ul className="grid gap-3">{old.map((r) => <Request key={r.id} r={r} home={home} />)}</ul></CardContent></Card>}
    </div>
  );
}
