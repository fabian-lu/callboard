"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Loader2, MailCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError } from "@/lib/api";
import { safeNextPath } from "@/lib/navigation";
import { useMeta, useSession } from "@/hooks/data";
import type { User } from "@/lib/types";

export function AuthFrame({ title, intro, children }: { title: string; intro?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="mx-auto grid max-w-[1320px] gap-10 px-5 py-14 sm:px-8 md:grid-cols-[1fr_440px] md:py-20">
      <div className="hidden md:block">
        <div className="kicker mb-3">Callboard</div>
        <h1 className="text-[52px] leading-[1.02] font-extrabold tracking-[-0.03em]">{title}</h1>
        {intro && <p className="mt-5 max-w-md text-[17px] leading-relaxed text-black/70">{intro}</p>}
      </div>
      <div className="border border-border bg-white p-7 sm:p-9">
        <h1 className="mb-6 text-[28px] font-bold md:hidden">{title}</h1>
        {children}
      </div>
    </div>
  );
}

function Field({ id, label, hint, ...props }: { id: string; label: string; hint?: string } & React.ComponentProps<typeof Input>) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id} className="text-[13px] font-semibold">
        {label}
      </Label>
      <Input id={id} name={id} className="h-11 rounded-none border-[var(--input)] text-[15px]" {...props} />
      {hint && <p className="text-[12.5px] text-muted-foreground">{hint}</p>}
    </div>
  );
}

function ErrorText({ children }: { children: React.ReactNode }) {
  return <p className="border-l-2 border-[var(--urgent)] bg-[#fbeeec] px-3 py-2 text-[13.5px] text-[var(--urgent)]">{children}</p>;
}

function Submit({ busy, children }: { busy: boolean; children: React.ReactNode }) {
  return (
    <Button type="submit" size="lg" className="w-full" disabled={busy}>
      {busy && <Loader2 className="animate-spin" />}
      {children}
    </Button>
  );
}

export function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const { mutate } = useSession();
  const { registrationOpen, demo } = useMeta();
  useEffect(() => {
    if (demo) router.replace("/start");
  }, [demo, router]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [unverified, setUnverified] = useState<string | null>(null);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setErr(null);
    setUnverified(null);
    try {
      const user = await api<User>("/api/auth/login", { json: { email: f.get("email"), password: f.get("password") } });
      await mutate(user, { revalidate: false });
      router.push(safeNextPath(params.get("next")));
    } catch (e) {
      if (e instanceof ApiError && e.status === 403) setUnverified(String(f.get("email")));
      setErr(e instanceof Error ? e.message : "Sign-in failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      <Field id="email" label="HSBI email" type="email" autoComplete="email" required placeholder="name@hsbi.de" />
      <Field id="password" label="Password" type="password" autoComplete="current-password" required />
      {err && <ErrorText>{err}</ErrorText>}
      {unverified && <ResendLink email={unverified} />}
      <Submit busy={busy}>Sign in</Submit>
      <div className="flex justify-between text-[14px]">
        <Link href="/forgot" className="link-u">
          Forgot password?
        </Link>
        {registrationOpen && (
          <Link href="/register" className="link-u font-semibold">
            Create an account
          </Link>
        )}
      </div>
    </form>
  );
}

function ResendLink({ email }: { email: string }) {
  const [sent, setSent] = useState(false);
  return sent ? (
    <p className="text-[13.5px] text-muted-foreground">We sent a new confirmation link to {email}.</p>
  ) : (
    <button
      type="button"
      className="link-u text-[13.5px]"
      onClick={async () => {
        await api("/api/auth/resend", { json: { email } }).catch(() => {});
        setSent(true);
      }}
    >
      Send the confirmation email again
    </button>
  );
}

export function RegisterForm() {
  const { registrationOpen } = useMeta();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    if (f.get("password") !== f.get("password2")) {
      setErr("The two passwords don't match.");
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      await api("/api/auth/register", { json: { name: f.get("name"), email: f.get("email"), password: f.get("password") } });
      setDone(String(f.get("email")));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Registration failed");
    } finally {
      setBusy(false);
    }
  }

  if (!registrationOpen)
    return (
      <div className="space-y-4">
        <h2 className="text-[22px] font-bold">Registration is closed at the moment</h2>
        <p className="text-black/70">New accounts cannot be created right now. If you already have one, sign in.</p>
        <Link href="/login" className="link-u font-semibold">
          Sign in
        </Link>
      </div>
    );

  if (done)
    return (
      <div className="space-y-4">
        <MailCheck className="size-8" />
        <h2 className="text-[22px] font-bold">Check your inbox</h2>
        <p className="text-black/70">
          We sent a confirmation link to <b>{done}</b>. Open it to activate your account. The link works for 48 hours.
        </p>
        <ResendLink email={done} />
      </div>
    );

  return (
    <form onSubmit={submit} className="space-y-5">
      <Field id="name" label="Name" autoComplete="name" required placeholder="Ada Lovelace" />
      <Field id="email" label="HSBI email" type="email" autoComplete="email" required placeholder="name@hsbi.de" hint="Only @hsbi.de addresses can register." />
      <Field id="password" label="Password" type="password" autoComplete="new-password" required minLength={10} hint="At least 10 characters." />
      <Field id="password2" label="Repeat password" type="password" autoComplete="new-password" required minLength={10} />
      {err && <ErrorText>{err}</ErrorText>}
      <Submit busy={busy}>Create account</Submit>
      <p className="text-[14px]">
        Already registered?{" "}
        <Link href="/login" className="link-u font-semibold">
          Sign in
        </Link>
      </p>
    </form>
  );
}

export function VerifyBox() {
  const params = useSearchParams();
  const router = useRouter();
  const { mutate } = useSession();
  const token = params.get("token");
  const [fetchErr, setErr] = useState<string | null>(null);
  const err = token ? fetchErr : "This link is incomplete.";
  const ran = useRef(false);
  useEffect(() => {
    if (ran.current || !token) return;
    ran.current = true;
    api<User>("/api/auth/verify", { json: { token } })
      .then(async (u) => {
        await mutate(u, { revalidate: false });
        router.replace("/welcome");
      })
      .catch((e) => setErr(e instanceof Error ? e.message : "This link did not work."));
  }, [token, router, mutate]);
  return err ? (
    <div className="space-y-4">
      <ErrorText>{err}</ErrorText>
      <p className="text-[14px]">
        Links expire after 48 hours. <Link href="/login" className="link-u">Sign in</Link> to get a new one.
      </p>
    </div>
  ) : (
    <p className="flex items-center gap-2 text-black/70">
      <Loader2 className="size-4 animate-spin" /> Confirming your address…
    </p>
  );
}

export function ForgotForm() {
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    await api("/api/auth/forgot", { json: { email: new FormData(e.currentTarget).get("email") } }).catch(() => {});
    setBusy(false);
    setSent(true);
  }
  return sent ? (
    <p className="text-black/70">If an account exists for that address, a reset link is on its way. It works for two hours.</p>
  ) : (
    <form onSubmit={submit} className="space-y-5">
      <Field id="email" label="HSBI email" type="email" autoComplete="email" required />
      <Submit busy={busy}>Send reset link</Submit>
    </form>
  );
}

export function ResetForm() {
  const params = useSearchParams();
  const router = useRouter();
  const { mutate } = useSession();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    if (f.get("password") !== f.get("password2")) return setErr("The two passwords don't match.");
    setBusy(true);
    setErr(null);
    try {
      const u = await api<User>("/api/auth/reset", { json: { token: params.get("token"), password: f.get("password") } });
      await mutate(u, { revalidate: false });
      router.replace("/board");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Reset failed");
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit} className="space-y-5">
      <Field id="password" label="New password" type="password" autoComplete="new-password" required minLength={10} hint="At least 10 characters." />
      <Field id="password2" label="Repeat new password" type="password" autoComplete="new-password" required minLength={10} />
      {err && <ErrorText>{err}</ErrorText>}
      <Submit busy={busy}>Set new password</Submit>
    </form>
  );
}
