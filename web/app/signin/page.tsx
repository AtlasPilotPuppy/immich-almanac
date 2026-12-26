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
  const { data: ways } = useApi<{ password: boolean; button: string | null; silent?: boolean }>("ways");
  const [no, setNo] = useState(""), [busy, setBusy] = useState(false);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- the address is only known in the browser
  useEffect(() => { setNo(new URLSearchParams(location.search).get("why") ?? ""); }, []);
  const go = async (work: () => Promise<void>) => {
    setBusy(true); setNo("");
    try { await work(); } catch (e) { setNo((e as Error).message); setBusy(false); }
  };
  return (
    <main className="grid min-h-svh place-items-center bg-sidebar p-6">
      <div className="w-full max-w-sm">
        <div className="mb-6 flex items-center justify-center gap-2 text-lg font-semibold"><span className="grid size-8 place-items-center rounded-lg bg-primary text-primary-foreground"><BookImage className="size-4.5" /></span>Almanac</div>
        <Card>
          <CardHeader className="text-center"><CardTitle className="text-xl">Welcome</CardTitle><CardDescription>Sign in the way you sign in to Immich.</CardDescription></CardHeader>
          <CardContent className="grid gap-5">
            {!ways && !no && <Skeleton className="h-9" />}
            {ways?.button && <Button variant={ways.password ? "outline" : "default"} size="lg" disabled={busy} onClick={() => go(async () => { leave((await post<{ url: string }>("signin/away")).url); })}>{ways.button}</Button>}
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
