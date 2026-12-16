"use client";

import React, { useState } from "react";
import Link from "next/link";
import { ArrowRight, CheckCircle2, Moon, Sun } from "lucide-react";
import { BrandMark } from "@/components/SaaSShell";
import { useTheme } from "@/components/ThemeProvider";
import { Badge, Button } from "@/components/ui";

const CALL_DEMOS = [
  {
    id: "tracking",
    label: "Order Tracking (Hindi)",
    callSid: "CA_DEMO_1001",
    agent: "delivery_agent",
    latency: "840ms",
    status: "AI Resolved",
    tool: "track_shipment(order='ORD-1001')",
    toolOut: "BlueDart Express · Delhi NCR Hub · In transit (ETA +2d)",
    customer: "Namaste, mera order ORD-1001 abhi kahan pahuncha hai?",
    assistant:
      "Namaste Rahul ji. Aapka order ORD-1001 abhi BlueDart Express ke Delhi NCR Hub par hai aur 2 dino mein deliver ho jayega.",
  },
  {
    id: "refund",
    label: "Supervisor Refund",
    callSid: "CA_DEMO_1002",
    agent: "refund_agent",
    latency: "920ms",
    status: "HITL Escalation",
    tool: "check_return_eligibility(order='ORD-1002')",
    toolOut: "Eligible (2d since delivery) · Rs. 3,499 > Rs. 2,000 cap",
    customer: "I received smartwatch ORD-1002 with a strap defect and need a refund.",
    assistant:
      "ORD-1002 is within our 7-day return window. Because Rs. 3,499 exceeds our instant approval cap, I have queued this for supervisor review.",
  },
  {
    id: "product",
    label: "Product Evidence",
    callSid: "CA_DEMO_1006",
    agent: "product_info",
    latency: "760ms",
    status: "Grounded Answer",
    tool: "get_product_reviews(sku='SHP-AUD-101')",
    toolOut: "4.5/5 avg (verified buyers) · 1 Yr Warranty",
    customer: "Are SonicPods Pro earbuds good quality for metro commute?",
    assistant:
      "SonicPods Pro hold a 4.5/5 rating with 1-year warranty. Verified buyers highlight strong ANC and 4-day battery life.",
  },
];

const CAPABILITIES = [
  {
    title: "Twilio + Deepgram + ElevenLabs",
    desc: "Sub-second bilingual Hindi and English speech streaming with interruption handling and LiveKit WebRTC support.",
  },
  {
    title: "7-Agent LangGraph Workflow",
    desc: "Dedicated Supervisor routes calls to Order, Shipment, Product, Returns, Support, or Human Escalation.",
  },
  {
    title: "Strict Policy & DB Grounding",
    desc: "Every tracking update, delivery ETA, and review citation queries live store APIs and indexed KB documents.",
  },
  {
    title: "Enterprise Multi-Tenancy",
    desc: "HttpOnly cookies, CSRF protection, Argon2id hashing, 7-role RBAC, read replicas, and Prometheus metrics.",
  },
];

export default function LandingPage() {
  const { theme, toggleTheme } = useTheme();
  const [activeDemo, setActiveDemo] = useState(CALL_DEMOS[0]);

  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--ink)]">
      <header className="border-b border-[var(--border)] bg-[var(--surface)]">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-6">
          <div className="flex items-center gap-2.5">
            <BrandMark />
            <span className="text-sm font-semibold tracking-tight">ShopEase</span>
            <Badge tone="neutral">Enterprise Voice SaaS</Badge>
          </div>

          <div className="flex items-center gap-2.5">
            <Button
              variant="outline"
              className="px-2.5 py-1.5"
              onClick={toggleTheme}
              aria-label="Toggle theme"
            >
              {theme === "dark" ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
            </Button>
            <Link href="/login">
              <Button variant="outline" className="text-xs">
                Sign in
              </Button>
            </Link>
            <Link href="/signup">
              <Button variant="primary" className="text-xs">
                Get started
              </Button>
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-6 pb-20 pt-14 lg:pt-20">
        <div className="grid gap-12 lg:grid-cols-12 lg:items-center">
          <div className="lg:col-span-6">
            <Badge tone="blue">Built for E-Commerce Support Teams</Badge>
            <h1 className="mt-4 text-4xl font-semibold leading-tight tracking-tight sm:text-5xl">
              Autonomous voice support grounded in live store data.
            </h1>
            <p className="mt-4 max-w-xl text-base leading-relaxed text-[var(--ink-muted)]">
              Connect your online store to handle inbound and outbound customer calls in Hindi and
              English. Resolve order tracking, returns, and product queries automatically—with
              supervisor approvals built in.
            </p>

            <div className="mt-7 flex flex-wrap items-center gap-3">
              <Link href="/signup">
                <Button variant="primary" className="px-5 py-2.5">
                  Create business workspace
                  <ArrowRight className="h-4 w-4" />
                </Button>
              </Link>
              <Link href="/login">
                <Button variant="outline" className="px-5 py-2.5">
                  Sign in to Demo Store
                </Button>
              </Link>
            </div>

            <div className="mt-8 grid gap-2 text-xs text-[var(--ink-muted)] sm:grid-cols-2">
              <span className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 text-[var(--accent)]" /> Real DB &amp; courier API calls
              </span>
              <span className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 text-[var(--accent)]" /> Isolated multi-tenant workspaces
              </span>
            </div>
          </div>

          <div className="lg:col-span-6">
            <div className="overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--surface)] shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--surface-muted)] px-4 py-3">
                <span className="text-xs font-semibold">Interactive Call Trace</span>
                <div className="flex flex-wrap gap-1">
                  {CALL_DEMOS.map((demo) => (
                    <button
                      key={demo.id}
                      type="button"
                      onClick={() => setActiveDemo(demo)}
                      className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                        activeDemo.id === demo.id
                          ? "bg-[var(--surface)] text-[var(--ink)] shadow-sm ring-1 ring-[var(--border)]"
                          : "text-[var(--ink-muted)] hover:text-[var(--ink)]"
                      }`}
                    >
                      {demo.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-4 p-5 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-3 text-xs">
                  <span className="font-mono text-[var(--ink-muted)]">
                    {activeDemo.callSid} · <span className="text-[var(--ink)]">{activeDemo.agent}</span>
                  </span>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[var(--ink-muted)]">{activeDemo.latency}</span>
                    <Badge tone={activeDemo.id === "refund" ? "amber" : "green"}>
                      {activeDemo.status}
                    </Badge>
                  </div>
                </div>

                <div>
                  <div className="text-xs font-medium text-[var(--ink-muted)]">Customer</div>
                  <p className="mt-1 rounded-md border border-[var(--border)] bg-[var(--bg)] p-3 text-xs leading-relaxed">
                    &ldquo;{activeDemo.customer}&rdquo;
                  </p>
                </div>

                <div>
                  <div className="text-xs font-medium text-[var(--ink-muted)]">Verified Backend Tool</div>
                  <div className="mt-1 rounded-md border border-[var(--border)] bg-[var(--surface-muted)] p-3 font-mono text-xs">
                    <div className="font-medium text-[var(--accent)]">{activeDemo.tool}</div>
                    <div className="mt-1 text-[var(--ink-muted)]">{activeDemo.toolOut}</div>
                  </div>
                </div>

                <div>
                  <div className="text-xs font-medium text-[var(--ink-muted)]">Voice Agent Response</div>
                  <p className="mt-1 rounded-md border border-[var(--border)] bg-[var(--bg)] p-3 text-xs leading-relaxed">
                    {activeDemo.assistant}
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>

        <section className="mt-16 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {CAPABILITIES.map((item) => (
            <div
              key={item.title}
              className="rounded-lg border border-[var(--border)] bg-[var(--surface)] p-5 shadow-[0_1px_2px_rgba(16,24,40,0.03)]"
            >
              <h3 className="text-sm font-semibold">{item.title}</h3>
              <p className="mt-2 text-xs leading-relaxed text-[var(--ink-muted)]">{item.desc}</p>
            </div>
          ))}
        </section>
      </main>
    </div>
  );
}
