"use client";
import { Loader2, RefreshCw } from "lucide-react";
import { useSWRConfig } from "swr";
import { useEffect, useRef } from "react";
import { Button } from "@/components/ui/button";
import { tell } from "@/lib/api";
import { useProgress, type Progress } from "@/lib/site";

/** Cuts trips and draws contact sheets again, with what a person has said since. Free. */
export function Update({ due, say }: { due: boolean; say: string }) {
  const { data: p, mutate } = useProgress(), all = useSWRConfig().mutate, on = p?.build === "running", was = useRef(false);
  useEffect(() => { if (was.current && !on) { void all("trips"); void all("sets"); void all("state"); } was.current = on; }, [on, all]);
  if (!due && !on && p?.build !== "failed") return null;
  return <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm"><p className="min-w-52 flex-1">{on ? "Updating trips and contact sheets. A large library takes some minutes; you can go on meanwhile." : p?.build === "failed" ? "The last update did not finish. Please try again." : say}</p><Button size="sm" variant={due ? "default" : "outline"} disabled={on} onClick={async () => { const r = await tell<Progress>("build"); if (r) await mutate(r, false); }}>{on ? <Loader2 className="animate-spin" /> : <RefreshCw />}Update trips</Button></div>;
}
