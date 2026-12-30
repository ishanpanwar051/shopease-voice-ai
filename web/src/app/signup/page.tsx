"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Moon, ShieldCheck, Sun } from "lucide-react";
import { BrandMark } from "@/components/SaaSShell";
import { signupWorkspace } from "@/lib/api";
import { toFriendlyError } from "@/lib/format";
import { useTheme } from "@/components/ThemeProvider";
import { Button, Input } from "@/components/ui";

export default function SignupPage() {
  const router = useRouter();
  const { theme, toggleTheme } = useTheme();
  const [businessName, setBusinessName] = useState("");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await signupWorkspace({
        business_name: businessName,
        full_name: fullName,
        email,
        username,
        password,
      });
      router.push("/dashboard");
    } catch (err) {
      setError(toFriendlyError(err, "We could not create your workspace. Please try again."));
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
            Launch your store&apos;s AI voice support desk in minutes.
          </h2>
          <p className="mt-3 max-w-sm text-sm leading-relaxed text-[var(--ink-muted)]">
            Includes dedicated customer profiles, order &amp; shipment tracking, policy docs, team
            permissions, and live analytics.
          </p>
        </div>

        <div className="flex items-center gap-2 text-xs text-[var(--ink-muted)]">
          <ShieldCheck className="h-4 w-4 text-[var(--accent)]" />
          Private store workspaces · Usage tracking · Team activity history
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
          <h1 className="text-xl font-semibold tracking-tight">Create business workspace</h1>
          <p className="mt-1 text-xs text-[var(--ink-muted)]">
            Set up your store owner account to begin handling support calls.
          </p>

          {error && (
            <div className="mt-4 rounded-md border border-red-500/30 bg-red-50 px-3 py-2 text-xs text-red-700 dark:bg-red-950/30 dark:text-red-300">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-5 space-y-3.5">
            <div>
              <label className="mb-1 block text-xs font-medium">Business / Store Name</label>
              <Input
                value={businessName}
                onChange={(e) => setBusinessName(e.target.value)}
                placeholder="Acme Electronics"
                required
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Full Name</label>
              <Input
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Riya Sharma"
                required
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Work Email</label>
              <Input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="riya@acme.in"
                required
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Username</label>
              <Input
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="riya_acme"
                required
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Password (min 6 chars)</label>
              <Input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>
            <Button variant="primary" type="submit" className="w-full" disabled={loading}>
              {loading ? "Creating workspace..." : "Create workspace"}
            </Button>
          </form>

          <p className="mt-5 border-t border-[var(--border)] pt-4 text-center text-xs text-[var(--ink-muted)]">
            Already have a workspace?{" "}
            <Link href="/login" className="font-medium text-[var(--accent)] hover:underline">
              Sign in
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}
