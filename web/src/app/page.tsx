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
    callRef: "Inbound Call · Hindi",
    specialist: "Delivery Specialist",
    duration: "42s",
    status: "Resolved Automatically",
    actionTitle: "Checked Shipment #BD-99881122",
    actionDetail: "In transit at BlueDart Delhi NCR Hub · Est. delivery in 2 days",
    customer: "Namaste, mera order ORD-1001 abhi kahan pahuncha hai?",
    assistant:
      "Namaste Rahul ji. Aapka order ORD-1001 abhi BlueDart Express ke Delhi NCR Hub par hai aur 2 dino mein deliver ho jayega.",
  },
  {
    id: "refund",
    label: "Return & Refund",
    callRef: "Inbound Call · English",
    specialist: "Returns Specialist",
    duration: "68s",
    status: "Sent for Manager Approval",
    actionTitle: "Checked Return Eligibility · Order ORD-1002",
    actionDetail: "Within 7-day return window · Rs. 3,499 queued for manager sign-off",
    customer: "I received smartwatch ORD-1002 with a strap defect and need a refund.",
    assistant:
      "ORD-1002 is within our 7-day return window. Because Rs. 3,499 exceeds instant approval limits, I have queued this for quick manager sign-off.",
  },
  {
    id: "product",
    label: "Product Quality",
    callRef: "Inbound Call · English",
    specialist: "Catalog Specialist",
    duration: "38s",
    status: "Resolved Automatically",
    actionTitle: "Checked Product Specs & Verified Reviews",
    actionDetail: "SonicPods Pro · 4.5/5 verified rating · 1-year warranty",
    customer: "Are SonicPods Pro earbuds good quality for daily metro calls?",
    assistant:
      "SonicPods Pro hold a 4.5/5 rating with a 1-year warranty. Verified buyers highlight strong noise cancellation and 4-day battery backup.",
  },
];

const CAPABILITIES = [
  {
    title: "Natural Hindi & English Voice",
    desc: "Answers calls on the first ring in conversational Hindi, Hinglish, or English with smooth interruption handling.",
  },
  {
    title: "Live Order & Courier Updates",
    desc: "Reads real shipment scans, courier hubs, and delivery slots before replying—so shoppers only get verified dates.",
  },
  {
    title: "Policy-Safe Returns & Approvals",
    desc: "Applies your exact return-window rules automatically and routes high-value refunds to a manager before any payout.",
  },
  {
    title: "Warm Team Handoff",
    desc: "Transfers complex issues straight to your support team with a full transcript, sentiment score, and open ticket.",
  },
];

const LAUNCH_STEPS = [
  {
    step: "01",
    title: "Connect your store catalog & policies",
    desc: "Sync products, orders, shipping rules, and return FAQs into your workspace in minutes.",
  },
  {
    step: "02",
    title: "Set brand tone & approval thresholds",
    desc: "Customize English/Hindi greetings, business calling hours, and supervisor refund limits.",
  },
  {
    step: "03",
    title: "Handle inbound & follow-up calls 24/7",
    desc: "Automate order tracking, delivery alerts, and review answers without putting callers on hold.",
  },
];

export default function LandingPage() {
  const { theme, toggleTheme } = useTheme();
  const [activeDemo, setActiveDemo] = useState(CALL_DEMOS[0]);

  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--ink)]">
      <header className="border-b border-[var(--border)] bg-[var(--surface)]">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-6">
          <div className="flex items-center gap-6">
            <div className="flex items-center gap-2.5">
              <BrandMark />
              <span className="text-sm font-semibold tracking-tight">ShopEase</span>
            </div>
            <nav className="hidden items-center gap-5 text-xs font-medium text-[var(--ink-muted)] sm:flex">
              <a href="#capabilities" className="hover:text-[var(--ink)]">
                Capabilities
              </a>
              <a href="#workflow" className="hover:text-[var(--ink)]">
                How it works
              </a>
            </nav>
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
                Start free
              </Button>
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-6 pb-20 pt-14 lg:pt-20">
        <div className="grid gap-12 lg:grid-cols-12 lg:items-center">
          <div className="lg:col-span-6">
            <Badge tone="blue">AI Voice Support for Online Stores</Badge>
            <h1 className="mt-4 text-4xl font-semibold leading-tight tracking-tight sm:text-5xl">
              Resolve customer support calls automatically — in Hindi &amp; English.
            </h1>
            <p className="mt-4 max-w-xl text-base leading-relaxed text-[var(--ink-muted)]">
              ShopEase answers inbound and follow-up calls on the first ring. It checks live orders,
              courier hubs, and return policies so shoppers get fast, accurate answers without hold
              music.
            </p>

            <div className="mt-7 flex flex-wrap items-center gap-3">
              <Link href="/signup">
                <Button variant="primary" className="px-5 py-2.5">
                  Create free workspace
                  <ArrowRight className="h-4 w-4" />
                </Button>
              </Link>
              <Link href="/login">
                <Button variant="outline" className="px-5 py-2.5">
                  Sign in to Demo Store
                </Button>
              </Link>
            </div>

            <div className="mt-8 flex flex-wrap gap-x-6 gap-y-2 text-xs text-[var(--ink-muted)]">
              <span className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 text-[var(--accent)]" /> 24/7 instant pickup
              </span>
              <span className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 text-[var(--accent)]" /> Verified store answers
              </span>
              <span className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 text-[var(--accent)]" /> Built-in manager approvals
              </span>
            </div>
          </div>

          <div className="lg:col-span-6">
            <div className="overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--surface)] shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--surface-muted)] px-4 py-3">
                <span className="text-xs font-semibold">Live Call Experience</span>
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
                  <span className="text-[var(--ink-muted)]">
                    {activeDemo.callRef} ·{" "}
                    <span className="font-medium text-[var(--ink)]">{activeDemo.specialist}</span>
                  </span>
                  <div className="flex items-center gap-2">
                    <span className="text-[var(--ink-muted)]">{activeDemo.duration}</span>
                    <Badge tone={activeDemo.id === "refund" ? "amber" : "green"}>
                      {activeDemo.status}
                    </Badge>
                  </div>
                </div>

                <div>
                  <div className="text-xs font-medium text-[var(--ink-muted)]">Shopper says</div>
                  <p className="mt-1 rounded-md border border-[var(--border)] bg-[var(--bg)] p-3 text-xs leading-relaxed">
                    &ldquo;{activeDemo.customer}&rdquo;
                  </p>
                </div>

                <div>
                  <div className="text-xs font-medium text-[var(--ink-muted)]">Checking Store Records</div>
                  <div className="mt-1 rounded-md border border-[var(--border)] bg-[var(--surface-muted)] p-3 text-xs">
                    <div className="font-semibold text-[var(--accent)]">{activeDemo.actionTitle}</div>
                    <div className="mt-0.5 text-[var(--ink-muted)]">{activeDemo.actionDetail}</div>
                  </div>
                </div>

                <div>
                  <div className="text-xs font-medium text-[var(--ink-muted)]">Agent replies</div>
                  <p className="mt-1 rounded-md border border-[var(--border)] bg-[var(--bg)] p-3 text-xs leading-relaxed">
                    {activeDemo.assistant}
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>

        <section id="capabilities" className="mt-20 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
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

        <section id="workflow" className="mt-16 rounded-lg border border-[var(--border)] bg-[var(--surface)] p-6 sm:p-8">
          <div className="max-w-xl">
            <h2 className="text-lg font-semibold tracking-tight">Launch your store voice desk in minutes</h2>
            <p className="mt-1 text-xs text-[var(--ink-muted)]">
              No complex phone trees or manual call routing required. Connect your store policies and go live.
            </p>
          </div>
          <div className="mt-6 grid gap-6 md:grid-cols-3">
            {LAUNCH_STEPS.map((s) => (
              <div key={s.step} className="border-t border-[var(--border)] pt-4">
                <div className="font-mono text-xs font-semibold text-[var(--accent)]">{s.step}</div>
                <h3 className="mt-2 text-sm font-semibold">{s.title}</h3>
                <p className="mt-1 text-xs leading-relaxed text-[var(--ink-muted)]">{s.desc}</p>
              </div>
            ))}
          </div>
        </section>
      </main>
    </div>
  );
}
