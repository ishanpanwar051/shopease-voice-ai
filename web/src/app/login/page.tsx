"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Eye, EyeOff, Moon, ShieldCheck, Sun } from "lucide-react";
import { BrandMark } from "@/components/SaaSShell";
import { loginWorkspace, signupWorkspace, verifyMfaLogin } from "@/lib/api";
import { toFriendlyError } from "@/lib/format";
import { useTheme } from "@/components/ThemeProvider";
import { Button, Input } from "@/components/ui";

export default function LoginPage() {
  const router = useRouter();
  const { theme, toggleTheme } = useTheme();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [mfaRequired, setMfaRequired] = useState(false);
  const [mfaChallenge, setMfaChallenge] = useState("");
  const [mfaCode, setMfaCode] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);

  async function handleDemoLaunch() {
    setError("");
    setDemoLoading(true);
    try {
      const rand = Math.random().toString(36).slice(2, 8);
      const pw = `Demo!${crypto.getRandomValues(new Uint32Array(1))[0].toString(36)}${rand}`;
      await signupWorkspace({
        business_name: `Demo Store ${rand.toUpperCase()}`,
        full_name: "Demo Reviewer",
        email: `demo.${rand}@shopease.local`,
        username: `demo_${rand}`,
        password: pw,
      });
      router.push("/dashboard");
    } catch (err) {
      setError(toFriendlyError(err, "Could not launch the demo workspace. Please try again."));
    } finally {
      setDemoLoading(false);
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await loginWorkspace(username, password);
      if (res.mfa_required && res.mfa_challenge_token) {
        setMfaRequired(true);
        setMfaChallenge(res.mfa_challenge_token);
        return;
      }
      router.push("/dashboard");
    } catch (err) {
      setError(toFriendlyError(err, "Sign-in did not succeed. Please check your details and try again."));
    } finally {
      setLoading(false);
    }
  }

  async function handleMfaSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await verifyMfaLogin(mfaCode, mfaChallenge);
      router.push("/dashboard");
    } catch (err) {
      setError(toFriendlyError(err, "Verification code was not accepted. Please try again."));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex min-h-screen bg-[var(--bg)] text-[var(--ink)]">
      <aside className="hidden w-[42%] flex-col justify-between border-r border-[var(--border)] bg-[var(--surface)] p-10 lg:flex">
        <div>
          <Link href="/" className="inline-flex items-center gap-2.5">
            <BrandMark />
            <span className="text-sm font-semibold tracking-tight">ShopEase</span>
          </Link>

          <h2 className="mt-14 text-3xl font-semibold leading-snug tracking-tight">
            Always-on phone support for growing stores.
          </h2>
          <p className="mt-3 max-w-sm text-sm leading-relaxed text-[var(--ink-muted)]">
            Manage inbound customer conversations, shipment lookups, manager refund approvals, and
            team escalations inside your store workspace.
          </p>
        </div>

        <div className="space-y-4">
          <div className="rounded-lg border border-[var(--border)] bg-[var(--bg)] p-4 text-xs">
            <div className="flex items-center justify-between text-[var(--ink-muted)]">
              <span>Order Status Call · Hindi</span>
              <span className="font-medium text-emerald-600 dark:text-emerald-400">Resolved · 42s</span>
            </div>
            <p className="mt-2 leading-relaxed text-[var(--ink)]">
              &ldquo;Aapka order ORD-1001 BlueDart Express ke Delhi NCR Hub par transit mein hai.&rdquo;
            </p>
          </div>
          <div className="flex items-center gap-2 text-xs text-[var(--ink-muted)]">
            <ShieldCheck className="h-4 w-4 text-[var(--accent)]" />
            Protected sessions · Two-step verification · Team access controls
          </div>
        </div>
      </aside>

      <main className="relative flex flex-1 flex-col justify-center px-6 py-12 sm:px-12">
        <div className="absolute right-6 top-6 flex items-center gap-2">
          <Link href="/" className="text-xs font-medium text-[var(--ink-muted)] hover:text-[var(--ink)]">
            Back to home
          </Link>
          <Button
            variant="outline"
            className="px-2.5 py-1.5"
            onClick={toggleTheme}
            aria-label="Toggle theme"
          >
            {theme === "dark" ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
          </Button>
        </div>

        <div className="mx-auto w-full max-w-sm rounded-lg border border-[var(--border)] bg-[var(--surface)] p-7 shadow-sm">
          <Link href="/" className="mb-6 inline-flex items-center gap-2 lg:hidden">
            <BrandMark />
            <span className="text-sm font-semibold">ShopEase</span>
          </Link>

          <h1 className="text-xl font-semibold tracking-tight">
            {mfaRequired ? "Two-factor verification" : "Sign in to your workspace"}
          </h1>
          <p className="mt-1 text-xs text-[var(--ink-muted)]">
            {mfaRequired
              ? "Enter the 6-digit code from your authenticator app."
              : "Access your store dashboard, call logs, and support queue."}
          </p>

          {error && (
            <div className="mt-4 rounded-md border border-red-500/30 bg-red-50 px-3 py-2 text-xs text-red-700 dark:bg-red-950/30 dark:text-red-300">
              {error}
            </div>
          )}

          {!mfaRequired ? (
            <form onSubmit={handleSubmit} className="mt-5 space-y-4">
              <div>
                <label className="mb-1.5 block text-xs font-medium">Username or Email</label>
                <Input
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="admin@shopease.local"
                  autoComplete="username"
                  required
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium">Password</label>
                <div className="relative">
                  <Input
                    type={showPassword ? "text" : "password"}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    autoComplete="current-password"
                    className="pr-10"
                    required
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[var(--ink-muted)] hover:text-[var(--ink)]"
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </div>
              <Button variant="primary" type="submit" className="w-full" disabled={loading || demoLoading}>
                {loading ? "Signing in..." : "Sign in"}
              </Button>
              <div className="relative flex items-center py-0.5">
                <div className="flex-grow border-t border-[var(--border)]" />
                <span className="mx-2 text-[11px] text-[var(--ink-muted)]">or</span>
                <div className="flex-grow border-t border-[var(--border)]" />
              </div>
              <Button
                variant="outline"
                type="button"
                className="w-full"
                disabled={loading || demoLoading}
                onClick={handleDemoLaunch}
              >
                {demoLoading ? "Launching demo store..." : "Launch Instant Demo Store"}
              </Button>
              <p className="text-center text-[11px] text-[var(--ink-muted)]">
                Creates an isolated preview workspace — no signup form needed.
              </p>
            </form>
          ) : (
            <form onSubmit={handleMfaSubmit} className="mt-5 space-y-4">
              <div>
                <label className="mb-1.5 block text-xs font-medium">6-Digit Authenticator Code</label>
                <Input
                  value={mfaCode}
                  onChange={(e) => setMfaCode(e.target.value)}
                  placeholder="123456"
                  maxLength={6}
                  className="font-mono tracking-widest"
                  required
                />
              </div>
              <Button variant="primary" type="submit" className="w-full" disabled={loading}>
                {loading ? "Verifying..." : "Verify & continue"}
              </Button>
            </form>
          )}

          <p className="mt-5 border-t border-[var(--border)] pt-4 text-center text-xs text-[var(--ink-muted)]">
            New business?{" "}
            <Link href="/signup" className="font-medium text-[var(--accent)] hover:underline">
              Create workspace
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}
