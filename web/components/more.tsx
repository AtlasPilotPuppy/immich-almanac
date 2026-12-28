"use client";
import { useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";

/** Whether this place is in view, or will be soon. */
function useNear(go: () => void, on: boolean) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!on || !ref.current) return;
    const o = new IntersectionObserver((l) => l.some((e) => e.isIntersecting) && go(), { rootMargin: "1000px 0px" });
    o.observe(ref.current);
    return () => o.disconnect();
  }, [go, on]);
  return ref;
}

/** The end of a list that goes on: the next ones come by themselves before one gets there. The button is for the keyboard, and for when it did not work. */
export function More({ more, busy, failed, load }: { more: boolean; busy: boolean; failed: boolean; load: () => void }) {
  const ref = useNear(load, more && !busy && !failed);
  return <div ref={ref} className="grid justify-items-center" aria-live="polite">{more && <Button variant="outline" disabled={busy} onClick={load}>{busy && <Loader2 className="animate-spin" />}{busy ? "Loading more" : failed ? "Try again" : "Show more"}</Button>}</div>;
}

/** Something further down a page, with questions of its own: it starts when somebody comes near, or needs it now. */
export function Near({ now = false, children, className = "h-72" }: { now?: boolean; children: React.ReactNode; className?: string }) {
  const [on, setOn] = useState(now), [go] = useState(() => () => setOn(true)), ref = useNear(go, !on);
  if (now && !on) setOn(true);
  return on || now ? children : <div ref={ref} className={className} />;
}
