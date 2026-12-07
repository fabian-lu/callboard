"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Suspense, useState } from "react";
import { LogOut, Map, Menu, Settings, User as UserIcon } from "lucide-react";
import { Character } from "./character";
import { Brand } from "./brand";
import { IfRegistrationOpen } from "./if-registration-open";
import { DemoBanner } from "./demo-banner";
import { TourFromUrl } from "./tour";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { useMeta, useSession } from "@/hooks/data";
import { useAssistant } from "./assistant/assistant-context";
import { ModelPicker } from "./assistant/model-picker";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

const NAV_USER = [
  { href: "/board", label: "My board" },
  { href: "/projects", label: "Projects" },
  { href: "/venues", label: "Venues" },
  { href: "/dates", label: "Dates" },
  { href: "/profile", label: "Research profile" },
];
const NAV_PUBLIC = [
  { href: "/venues", label: "Venues" },
  { href: "/dates", label: "Dates" },
  { href: "/#how", label: "How it works" },
];

export function SiteHeader() {
  const { user, mutate } = useSession();
  const { signInHref, demo } = useMeta();
  const pathname = usePathname();
  const router = useRouter();
  const assistant = useAssistant();
  const [open, setOpen] = useState(false);
  const nav = user ? [...NAV_USER, ...(user.role === "admin" ? [{ href: "/admin", label: "Admin" }] : [])] : NAV_PUBLIC;

  async function signOut() {
    await api("/api/auth/logout", { method: "POST" }).catch(() => {});
    await mutate(null, { revalidate: false });
    router.push("/");
  }

  return (
    <header className="border-b border-border bg-white">
      <DemoBanner />
      <Suspense>
        <TourFromUrl />
      </Suspense>
      <div className="mx-auto flex max-w-[1320px] items-center justify-between gap-6 px-5 pt-5 pb-4 sm:px-8">
        <Brand />
        <div className="flex items-center gap-2">
          {user && assistant && <ModelPicker compact className="hidden lg:inline-flex" />}
          {user && assistant && (
            <Button
              data-tour="assistant"
              variant={assistant.open ? "default" : "outline"}
              onClick={() => assistant.setOpen(!assistant.open)}
              className="hidden sm:inline-flex"
            >
              <span className="-my-1 grid size-7 place-items-center bg-white">
                <Character pose="avatar" size={24} />
              </span>
              Assistant
            </Button>
          )}
          {user ? (
            <DropdownMenu>
              <DropdownMenuTrigger
                render={
                  <Button variant="ghost" size="icon" aria-label="Account">
                    <span className="grid size-9 place-items-center bg-[var(--sand)] text-sm font-bold uppercase">{(user.name || user.email)[0]}</span>
                  </Button>
                }
              />
              <DropdownMenuContent align="end" className="w-60 rounded-none">
                <DropdownMenuGroup>
                  <DropdownMenuLabel className="font-normal">
                    <div className="font-semibold text-foreground">{user.name || "Your account"}</div>
                    <div className="truncate text-xs text-muted-foreground">{user.email}</div>
                  </DropdownMenuLabel>
                </DropdownMenuGroup>
                <DropdownMenuSeparator />
                <DropdownMenuItem onClick={() => router.push("/profile")}>
                  <UserIcon /> Research profile
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => router.push("/profile#account")}>
                  <Settings /> Account & calendar
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem onClick={() => router.push("/board?tour=board")}>
                  <Map /> Take the tour
                </DropdownMenuItem>
                <DropdownMenuItem onClick={signOut}>
                  <LogOut /> Sign out
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          ) : (
            <div className="hidden items-center gap-2 sm:flex">
              {demo ? (
                <>
                  <Button variant="ghost" onClick={() => router.push("/login")}>
                    Sign in
                  </Button>
                  <Button onClick={() => router.push("/start")}>Start demo</Button>
                </>
              ) : (
                <>
                  <Button variant="ghost" onClick={() => router.push(signInHref)}>
                    Sign in
                  </Button>
                  <IfRegistrationOpen>
                    <Button onClick={() => router.push("/register")}>Create account</Button>
                  </IfRegistrationOpen>
                </>
              )}
            </div>
          )}
          <Sheet open={open} onOpenChange={setOpen}>
            <SheetTrigger render={<Button variant="ghost" size="icon" className="md:hidden" aria-label="Menu" />}>
              <Menu />
            </SheetTrigger>
            <SheetContent side="right" className="w-[300px] rounded-none p-6">
              <SheetTitle className="mb-4 text-lg font-bold">Menu</SheetTitle>
              <nav className="flex flex-col gap-1">
                {nav.map((n) => (
                  <Link key={n.href} href={n.href} onClick={() => setOpen(false)} className="py-2 text-lg font-semibold">
                    {n.label}
                  </Link>
                ))}
                {user && assistant && (
                  <button
                    className="py-2 text-left text-lg font-semibold"
                    onClick={() => {
                      setOpen(false);
                      assistant.setOpen(true);
                    }}
                  >
                    Assistant
                  </button>
                )}
                {!user && (
                  <>
                    <Link href={signInHref} onClick={() => setOpen(false)} className="py-2 text-lg font-semibold">
                      {demo ? "Start" : "Sign in"}
                    </Link>
                    <IfRegistrationOpen>
                      <Link href="/register" onClick={() => setOpen(false)} className="py-2 text-lg font-semibold">
                        Create account
                      </Link>
                    </IfRegistrationOpen>
                  </>
                )}
              </nav>
            </SheetContent>
          </Sheet>
        </div>
      </div>
      <nav className="mx-auto hidden max-w-[1320px] gap-7 px-8 pb-3 md:flex" aria-label="Main">
        {nav.map((n) => {
          const active = n.href !== "/#how" && (pathname === n.href || pathname.startsWith(n.href + "/"));
          return (
            <Link
              key={n.href}
              href={n.href}
              data-tour={`nav-${n.href.replace(/^\/#?/, "")}`}
              className={cn(
                "border-b-2 pb-1 text-[17px] font-semibold transition-colors",
                active ? "border-black" : "border-transparent text-black/80 hover:border-[var(--sand)] hover:text-black",
              )}
            >
              {n.label}
            </Link>
          );
        })}
      </nav>
    </header>
  );
}
