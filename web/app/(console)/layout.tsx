"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTheme } from "next-themes";
import { CircleDollarSign, EyeOff, Gauge, HandCoins, Images, Inbox, LayoutDashboard, ListTodo, LogOut, Luggage, Map as MapIcon, MoonStar, Play, Route, ScanEye, ScanFace, Settings, SlidersHorizontal, Stethoscope, Sun, Tags, TextQuote, UserRound, Users } from "lucide-react";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Separator } from "@/components/ui/separator";
import { Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarHeader, SidebarInset, SidebarMenu, SidebarMenuBadge, SidebarMenuButton, SidebarMenuItem, SidebarProvider, SidebarRail, SidebarTrigger, useSidebar } from "@/components/ui/sidebar";
import { Logo } from "@/components/logo";
import { leave, openRun, tell, useHome } from "@/lib/api";
import { usd } from "@/lib/format";
import { useMe } from "@/lib/site";

const PAGES = [
  { group: "Work", items: [{ to: "/", name: "Overview", icon: LayoutDashboard }, { to: "/runs", name: "Runs", icon: Play }, { to: "/queue", name: "Queue", icon: ListTodo }, { to: "/costs", name: "Costs", icon: CircleDollarSign }, { to: "/requests", name: "Requests", icon: HandCoins }, { to: "/people", name: "People", icon: Users }] },
  { group: "Photos", items: [{ to: "/rate", name: "Rate photos", icon: SlidersHorizontal }, { to: "/trips", name: "Trips", icon: Luggage }, { to: "/faces", name: "Faces", icon: ScanFace }, { to: "/map", name: "Map", icon: MapIcon }, { to: "/when", name: "Who, when, where", icon: Route }, { to: "/captions", name: "Captions", icon: TextQuote }, { to: "/changes", name: "From Immich", icon: Inbox }, { to: "/look", name: "Quick look", icon: ScanEye }, { to: "/held", name: "Held back", icon: EyeOff }, { to: "/tags", name: "Tags", icon: Tags }] },
  { group: "Setup", items: [{ to: "/settings", name: "Settings", icon: Settings }, { to: "/you", name: "About you", icon: UserRound }, { to: "/check", name: "Library check", icon: Stethoscope }] },
];
const STATE = { sorting: "Sorting", ready: "Waiting for your yes", asked: "Waiting for approval", line: "In line", sending: "Running", look: "Waiting for a look", paused: "Paused", done: "", stopped: "" };

function Nav() {
  const path = usePathname(), { setOpenMobile } = useSidebar(), { data: home } = useHome(), { data: me } = useMe();
  return PAGES.map((g) => (
    <SidebarGroup key={g.group}>
      <SidebarGroupLabel>{g.group}</SidebarGroupLabel>
      <SidebarGroupContent><SidebarMenu>
        {g.items.map(({ to, name, icon: Icon }) => (
          <SidebarMenuItem key={to}>
            <SidebarMenuButton asChild isActive={path === to || (to === "/faces" && path === "/person")} tooltip={name}>
              <Link href={to} aria-current={path === to ? "page" : undefined} onClick={() => setOpenMobile(false)}><Icon /><span>{name}</span></Link>
            </SidebarMenuButton>
            {to === "/requests" && !!home?.money.requests && <SidebarMenuBadge>{home.money.requests}</SidebarMenuBadge>}
            {to === "/changes" && !!me?.suggested && <SidebarMenuBadge>{me.suggested}</SidebarMenuBadge>}
          </SidebarMenuItem>
        ))}
      </SidebarMenu></SidebarGroupContent>
    </SidebarGroup>
  ));
}

export default function Shell({ children }: { children: React.ReactNode }) {
  const { data: home, error } = useHome(), path = usePathname(), { resolvedTheme, setTheme } = useTheme(), run = openRun(home);
  const title = PAGES.flatMap((g) => g.items).find((i) => i.to === path)?.name ?? (path === "/person" ? "Person" : "Almanac");
  return (
    <SidebarProvider>
      <Sidebar collapsible="icon" variant="inset">
        <SidebarHeader>
          <SidebarMenu><SidebarMenuItem><SidebarMenuButton size="lg" asChild><Link href="/"><Logo className="size-8! shrink-0" /><span className="text-base font-semibold">Almanac</span></Link></SidebarMenuButton></SidebarMenuItem></SidebarMenu>
        </SidebarHeader>
        <SidebarContent><Nav /></SidebarContent>
        <SidebarFooter>
          <SidebarMenu><SidebarMenuItem>
            <DropdownMenu>
              <DropdownMenuTrigger asChild><SidebarMenuButton size="lg"><Avatar className="size-8"><AvatarFallback>{home?.name.slice(0, 1) ?? ""}</AvatarFallback></Avatar><span className="truncate font-medium">{home?.name}</span></SidebarMenuButton></DropdownMenuTrigger>
              <DropdownMenuContent side="top" align="start" className="w-52"><DropdownMenuItem onSelect={async () => { if (await tell("signout")) leave("/signin"); }}><LogOut />Sign out</DropdownMenuItem></DropdownMenuContent>
            </DropdownMenu>
          </SidebarMenuItem></SidebarMenu>
        </SidebarFooter>
        <SidebarRail />
      </Sidebar>
      <SidebarInset className="min-w-0">
        <header className="sticky top-0 z-20 flex h-14 shrink-0 items-center gap-2 rounded-t-xl border-b bg-background/85 px-4 backdrop-blur">
          <SidebarTrigger /><Separator orientation="vertical" className="mx-1 data-vertical:h-4 data-vertical:self-center" /><h1 className="truncate font-medium">{title}</h1>
          <div className="ml-auto flex items-center gap-2">
            {run && path !== "/runs" && <Button asChild variant="outline" size="sm"><Link href="/runs"><span className={`size-2 rounded-full ${!run.still && (run.state === "sending" || run.state === "sorting") ? "animate-pulse bg-primary" : "bg-warn"}`} />{run.still ? "Standing still" : STATE[run.state]}</Link></Button>}
            {home?.money.manager && home.money.requests > 0 && path !== "/requests" && <Button asChild variant="outline" size="sm"><Link href="/requests" aria-label={`${home.money.requests} requests`}><HandCoins />{home.money.requests}<span className="hidden sm:inline">{home.money.requests === 1 ? "request" : "requests"}</span></Link></Button>}
            {home && <Button asChild variant="ghost" size="sm" className={home.money.manager ? "hidden sm:inline-flex" : ""}><Link href="/costs"><Gauge />{usd(home.money.left)}<span className="hidden sm:inline">{home.money.manager ? "left" : "of credits"}</span></Link></Button>}
            <Button variant="ghost" size="icon" aria-label="Light or dark" onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}><Sun className="dark:hidden" /><MoonStar className="hidden dark:block" /></Button>
          </div>
        </header>
        <div className="mx-auto w-full max-w-7xl p-4 md:p-6">
          {error && !home ? <div className="grid place-items-center gap-3 py-24 text-center"><Images className="size-8 text-muted-foreground" /><p>{error.message}</p><Button onClick={() => location.reload()}>Try again</Button></div> : children}
        </div>
      </SidebarInset>
    </SidebarProvider>
  );
}
