"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Headphones } from "lucide-react";
import { signupWorkspace } from "@/lib/api";
import { Button, Card, Input } from "@/components/ui";

export default function SignupPage() {
  const router = useRouter();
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
      setError(err instanceof Error ? err.message : "Signup failed.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 p-6 dark:bg-slate-950">
      <Card className="w-full max-w-md p-7">
        <Link href="/" className="mb-5 flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600 text-white">
            <Headphones className="h-4 w-4" />
          </div>
          <span className="font-semibold">ShopEase SaaS</span>
        </Link>
        <h1 className="text-xl font-bold">Create Business Workspace</h1>
        <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
          Each business gets its own isolated customers, orders, knowledge base, and AI voice settings.
        </p>

        {error && (
          <div className="mt-4 rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-500">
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
            <label className="mb-1 block text-xs font-medium">Your Full Name</label>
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
            {loading ? "Creating workspace..." : "Create Workspace"}
          </Button>
        </form>

        <p className="mt-4 text-center text-xs text-slate-500 dark:text-slate-400">
          Already have a workspace?{" "}
          <Link href="/login" className="font-medium text-blue-600 hover:underline dark:text-blue-400">
            Sign in
          </Link>
        </p>
      </Card>
    </div>
  );
}
