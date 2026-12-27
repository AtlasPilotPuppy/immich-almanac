"use client";
import { useEffect, useState } from "react";
import { BookImage, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { leave, post, useApi } from "@/lib/api";

export default function SignIn() {
  const { data: ways } = useApi<{ password: boolean; button: string | null; silent?: boolean; signed_in: boolean }>("ways");
  const [no, setNo] = useState(""), [busy, setBusy] = useState(false);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- the address is only known in the browser
  useEffect(() => { setNo(new URLSearchParams(location.search).get("why") ?? ""); }, []);
  const go = async (work: () => Promise<void>) => {
    setBusy(true); setNo("");
    try { await work(); } catch (e) { setNo((e as Error).message); setBusy(false); }
  };
  const away = () => go(async () => { leave((await post<{ url: string }>("signin/away")).url); });
  // Somebody who followed a link from another site is often signed in already. ?go (a link on a start page) presses the button of the provider.
  useEffect(() => {
    if (!ways) return;
    const asked = new URLSearchParams(location.search);
    if (ways.signed_in) {
      const to = new URL(location.href); // changed in place, never read again from text: "//elsewhere" would be another site
      if (/^[\\/]*signin/.test(to.pathname)) { to.pathname = "/"; to.search = ""; }
      to.pathname = to.pathname.replace(/^[\\/]+/, "/"); to.hash = "";
      if (Date.now() - Number(sessionStorage.getItem("back") ?? 0) < 10_000) return; // never round and round
      sessionStorage.setItem("back", String(Date.now()));
      location.replace(to.origin === location.origin ? to.href : "/");
    } else if (ways.button && asked.has("go") && !asked.has("why")) {
      history.replaceState(null, "", "/signin"); // the back button then shows the form
      // eslint-disable-next-line react-hooks/set-state-in-effect -- once, on arrival
      void away();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, when the answer is there
  }, [ways]);
  return (
    <main className="grid min-h-svh place-items-center bg-sidebar p-6">
      <div className="w-full max-w-sm">
        <div className="mb-6 flex items-center justify-center gap-2 text-lg font-semibold"><span className="grid size-8 place-items-center rounded-lg bg-primary text-primary-foreground"><BookImage className="size-4.5" /></span>Almanac</div>
        <Card>
          <CardHeader className="text-center"><CardTitle className="text-xl">Welcome</CardTitle><CardDescription>Sign in the way you sign in to Immich.</CardDescription></CardHeader>
          <CardContent className="grid gap-5">
            {!ways && !no && <Skeleton className="h-9" />}
            {ways?.button && <Button variant={ways.password ? "outline" : "default"} size="lg" disabled={busy} onClick={away}>{ways.button}</Button>}
            {ways?.button && ways.password && <div className="flex items-center gap-3 text-xs text-muted-foreground before:h-px before:flex-1 before:bg-border after:h-px after:flex-1 after:bg-border">or with your password</div>}
            {ways?.password && (
              <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); const f = new FormData(e.currentTarget); void go(async () => { await post("signin", { email: f.get("email"), password: f.get("password") }); leave("/"); }); }}>
                <div className="grid gap-2"><Label htmlFor="email">Email</Label><Input id="email" name="email" type="email" autoComplete="username" required /></div>
                <div className="grid gap-2"><Label htmlFor="password">Password</Label><Input id="password" name="password" type="password" autoComplete="current-password" required /></div>
                <Button type="submit" size="lg" disabled={busy}>{busy && <Loader2 className="animate-spin" />}Sign in</Button>
              </form>
            )}
            <p role="alert" className="text-center text-sm text-destructive empty:hidden">{no || (ways?.silent ? "Immich does not answer at the moment." : "")}</p>
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
