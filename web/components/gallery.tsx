"use client";
import { useState } from "react";
import { Expand, Loader2, UserX } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Photo } from "@/components/bits";
import { Viewer } from "@/components/viewer";
import { cn } from "@/lib/utils";

export type Look = { photo: string; face: string | null };
const src = (l: Look) => (l.face ? `/api/cut/${l.face}.jpg` : `/api/spot/${l.photo}.jpg`);

/** Somebody's face, as large as it gets, with all others of theirs beside it. The whole photo is one step away. drop: a face that is somebody else. */
export function Gallery({ looks, drop }: { looks: Look[] | undefined; drop?: (l: Look) => void }) {
  const [n, setN] = useState(0), [whole, setWhole] = useState(false);
  if (!looks) return <Loader2 className="mx-auto my-16 animate-spin text-muted-foreground" aria-label="Loading" />;
  if (!looks.length) return <p className="text-sm text-muted-foreground">No photo of them that you can open.</p>;
  const at = Math.min(n, looks.length - 1), l = looks[at], go = (by: number) => setN((at + by + looks.length) % looks.length);
  return (
    <div className="grid gap-3 sm:grid-cols-[15rem_minmax(0,1fr)]">
      <div className="grid content-start justify-items-center gap-2"><button type="button" onClick={() => setWhole(true)} aria-label="See the whole photo" className="relative block w-full max-w-64 overflow-hidden rounded-xl outline-none focus-visible:ring-3 focus-visible:ring-ring"><Photo key={src(l)} eager src={src(l)} alt="The face in large" className="block aspect-square w-full object-cover" /><span className="absolute right-2 bottom-2 inline-flex items-center gap-1.5 rounded-md bg-black/65 px-2 py-1 text-xs text-white"><Expand className="size-3.5" />Whole photo</span></button>
        {drop && looks.length > 1 && <Button size="sm" variant="ghost" onClick={() => drop(l)}><UserX />This one is somebody else</Button>}</div>
      <ul className="grid max-h-72 grid-cols-[repeat(auto-fill,minmax(4.25rem,1fr))] content-start gap-1.5 overflow-y-auto p-0.5">{looks.map((x, i) => <li key={x.face ?? x.photo}><button type="button" aria-pressed={i === at} aria-label={`Face ${i + 1} of ${looks.length}`} onClick={() => setN(i)} className={cn("block w-full overflow-hidden rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring", i === at && "ring-2 ring-primary")}><Photo src={src(x)} alt="" className="block aspect-square w-full object-cover" /></button></li>)}</ul>
      {whole && <Viewer src={`/api/spotted/${l.photo}.jpg`} alt="The whole photo" go={looks.length > 1 ? go : undefined} at={looks.length > 1 ? `${at + 1} of ${looks.length}` : undefined} close={() => setWhole(false)} />}
    </div>);
}
