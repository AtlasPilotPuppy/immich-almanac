"use client";
import { useEffect, useRef, useState } from "react";
import { Loader2, RefreshCw } from "lucide-react";
import { useSWRConfig } from "swr";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { get, tell } from "@/lib/api";
import { count, num } from "@/lib/format";
import type { Progress, Trip } from "@/lib/site";

/** Sorts what is in Immich now into this trip, and says what came of it. Free. quiet: whoever asked says it. True once it is done. */
export function useFresh(t: Trip, reload: () => Promise<Trip | null | undefined>) {
  const [on, setOn] = useState(false), here = useRef(true), all = useSWRConfig().mutate;
  useEffect(() => { here.current = true; return () => { here.current = false; }; }, []);
  const go = async (quiet = false) => {
    setOn(true);
    let p = await tell<Progress>("build", { trip: t.id });
    if (!p) { setOn(false); return false; }
    while (p.build === "running" && here.current) { await new Promise((r) => setTimeout(r, 2000)); p = await get<Progress>("progress").catch(() => p!); }
    if (!here.current) return false;
    if (p.build === "failed") { setOn(false); toast.error("The photos could not be sorted. Please try again."); return false; }
    const now = await reload();
    await all((k) => Array.isArray(k) && k[1] === t.id); // its photos, people and what is held back
    if (!here.current) return false;
    setOn(false);
    if (!now) return false;
    if (quiet) return true;
    const more = now.photos - t.photos;
    toast.success(more > 0 ? `${count(more, "new photo")}. ${num(now.chosen)} are picked for the album now.` : "Nothing new for this trip.");
    return true;
  };
  return { on, go };
}

export const Refresh = ({ on, go }: { on: boolean; go: () => void }) => (
  <Button size="sm" variant="outline" disabled={on} onClick={go}>{on ? <Loader2 className="animate-spin" /> : <RefreshCw />}{on ? "Looking in Immich" : "Look for new photos"}</Button>
);
