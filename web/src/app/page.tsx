"use client";

import React from "react";
import Link from "next/link";
import {
  Bot,
  Headphones,
  Moon,
  PhoneCall,
  ShieldCheck,
  Sun,
  Truck,
} from "lucide-react";
import { useTheme } from "@/components/ThemeProvider";
import { Badge, Button, Card } from "@/components/ui";

export default function LandingPage() {
  const { theme, toggleTheme } = useTheme();

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-slate-950">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-600 text-white">
            <Headphones className="h-5 w-5" />
          </div>
          <span className="text-base font-bold tracking-tight">ShopEase SaaS</span>
        </div>
        <div className="flex items-center gap-3">
          <Button variant="outline" onClick={toggleTheme} aria-label="Toggle theme">
            {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </Button>
          <Link href="/login">
            <Button variant="outline">Sign In</Button>
          </Link>
          <Link href="/signup">
            <Button variant="primary">Create Workspace</Button>
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-6 pb-20 pt-12">
        <div className="max-w-3xl">
          <Badge tone="blue">Multi-Tenant E-Commerce Voice AI Platform</Badge>
          <h1 className="mt-4 text-4xl font-bold tracking-tight text-slate-900 dark:text-white sm:text-5xl">
            Autonomous AI Voice Support Built for Online Stores.
          </h1>
          <p className="mt-4 text-base text-slate-600 dark:text-slate-400">
            Connect your e-commerce business and let ShopEase handle inbound and outbound customer
            calls in Hindi and English—powered by LangGraph agents, verified order and shipment
            APIs, RAG policy lookup, and instant human escalation.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link href="/signup">
              <Button variant="primary" className="px-6 py-2.5">
                Start Free Business Workspace
              </Button>
            </Link>
            <Link href="/login">
              <Button variant="outline" className="px-6 py-2.5">
                Sign In to Existing Store
              </Button>
            </Link>
          </div>
        </div>

        <div className="mt-16 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          <Card>
            <PhoneCall className="h-5 w-5 text-blue-500" />
            <h3 className="mt-3 text-sm font-semibold">Twilio + LiveKit Voice</h3>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              Real-time telephony with Deepgram STT, ElevenLabs multilingual TTS, and barge-in handling.
            </p>
          </Card>
          <Card>
            <Bot className="h-5 w-5 text-emerald-500" />
            <h3 className="mt-3 text-sm font-semibold">7-Agent LangGraph Flow</h3>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              Dedicated agents for orders, delivery tracking, product evidence, returns, and escalation.
            </p>
          </Card>
          <Card>
            <Truck className="h-5 w-5 text-amber-500" />
            <h3 className="mt-3 text-sm font-semibold">Zero Hallucination Rules</h3>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              Grounded strictly in verified database records, courier APIs, and uploaded policy documents.
            </p>
          </Card>
          <Card>
            <ShieldCheck className="h-5 w-5 text-indigo-500" />
            <h3 className="mt-3 text-sm font-semibold">Strict Tenant Isolation</h3>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              Role-based access, audit trails, usage metering, and isolated store workspaces.
            </p>
          </Card>
        </div>
      </main>
    </div>
  );
}
