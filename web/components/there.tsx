"use client";
import Link from "next/link";
import { useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { Loader2, Mail, MailPlus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Photo } from "@/components/bits";
import { about, Person, Unknown, useCompany, type Company, type Row } from "@/components/company";
import { FaceButton } from "@/components/readers";
import { post } from "@/lib/api";
import { count, num } from "@/lib/format";
import type { Me } from "@/lib/site";

const FEW = 14;

/** Everybody recognised on one trip. A face opens the page about them; one without a name can be named here, with an address. */
export function There({ trip, me }: { trip: string; me: Me }) {
  const { mutate: every } = useSWRConfig(), changed = () => void every((k) => Array.isArray(k) && k[0] === "readers");
  const { data: d, error, mutate } = useSWR<Company, Error>(["there", trip], () => post<Company>("company", { trip }), { revalidateOnFocus: false });
  const [open, setOpen] = useState<string | null>(null), [naming, setNaming] = useState<Row | null>(null), [all, setAll] = useState(false), { data: whole, mutate: again } = useCompany();
  if (error) return null;
  if (!d) return <Card><CardContent className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" />Looking who is in these photos</CardContent></Card>;
  const known = [...d.accounts, ...d.people].sort((a, b) => b.photos - a.photos), everybody = whole ? [...whole.people, ...whole.accounts] : known;
  const x = everybody.find((p) => p.person === open || p.also.some((a) => a.person === open)) ?? known.find((p) => p.person === open);
  const put = (c: Company) => { void again(c, false); void mutate(); changed(); }, mail = (r: Row) => d.contacts.find((c) => c.id === r.contact)?.email, faces = all ? d.unnamed : d.unnamed.slice(0, FEW);
  if (!known.length && !d.unnamed.length) return null;
  return (
    <Card><CardHeader><CardTitle>Who is in it</CardTitle><CardDescription className="max-w-prose">Everybody recognised in the photos you can open. Choose a face to see your photos and trips with them.</CardDescription></CardHeader>
      <CardContent className="grid gap-5 text-sm">
        {known.length > 0 && <ul className="flex flex-wrap gap-2">{known.map((r) => <li key={r.person} className="grid w-24 content-start justify-items-center gap-1 text-center text-xs">
          <Link href={about(r)} className="grid w-full justify-items-center gap-1 rounded-lg p-1 outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50"><Photo src={`/api/seen/${r.person}.jpg`} alt="" className="size-20 rounded-full object-cover" /><span className="line-clamp-2 font-medium">{r.user === me.user ? "You" : r.name}</span><span className="text-muted-foreground">{count(r.photos, "photo")}</span></Link>
          {!r.user && <Button size="xs" variant={mail(r) ? "ghost" : "outline"} title={mail(r)} aria-label={mail(r) ? `Address of ${r.name}` : `Add an address for ${r.name}`} onClick={() => setOpen(r.person)}>{mail(r) ? <Mail /> : <MailPlus />}{mail(r) ? "Address" : "Add address"}</Button>}</li>)}</ul>}
        {d.unnamed.length > 0 && <section className="grid gap-2 border-t pt-4" aria-label="Without a name"><div><h3 className="font-medium">Who are they?</h3><p className="text-muted-foreground">{count(d.unnamed.length, "face")} without a name in two or more photos of this trip. Click one to say who it is and, if you like, add their mail address.</p></div>
          <div className="flex flex-wrap gap-2">{faces.map((r) => <FaceButton key={r.person} person={r.person} name="Who is this?" below={`${count(r.photos, "photo")}${r.of ? `, by ${r.of.split(" ")[0]}` : ""}`} onClick={() => setNaming(r)} />)}</div>
          {d.unnamed.length > FEW && <Button size="sm" variant="ghost" className="justify-self-start" onClick={() => setAll(!all)}>{all ? "Fewer" : `${num(d.unnamed.length - FEW)} more`}</Button>}</section>}
      </CardContent>
      <Dialog open={!!x} onOpenChange={(o) => !o && setOpen(null)}>{x && <Person key={x.person} x={x} contacts={d.contacts} done={() => { void again(); void mutate(); changed(); }} close={() => setOpen(null)} all={everybody} put={put} />}</Dialog>
      <Dialog open={!!naming} onOpenChange={(o) => !o && setNaming(null)}>{naming && <Unknown key={naming.person} x={naming} all={everybody} contacts={d.contacts} put={(c) => { put(c); setNaming(null); }} close={() => setNaming(null)} />}</Dialog>
    </Card>);
}
