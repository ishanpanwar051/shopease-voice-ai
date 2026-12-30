"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  BarChart3,
  BookOpen,
  Bot,
  BrainCircuit,
  CreditCard,
  LifeBuoy,
  LogOut,
  Menu,
  Moon,
  Package,
  PhoneCall,
  Plug,
  Radio,
  RotateCcw,
  Search,
  Settings,
  ShieldCheck,
  Sun,
  Truck,
  Users,
  UserCheck,
  X,
} from "lucide-react";
import { AnalyticsSummary, apiRequest, logoutWorkspace, UserProfile } from "@/lib/api";
import { formatRoleLabel, isPlatformAdminUser } from "@/lib/format";
import { useTheme } from "./ThemeProvider";
import { Button } from "./ui";

const MERCHANT_NAV_GROUPS = [
  {
    label: "Overview",
    items: [
      { href: "/dashboard", label: "Dashboard", icon: Activity },
      { href: "/live-calls", label: "Live Calls", icon: Radio },
      { href: "/calls", label: "Call History", icon: PhoneCall },
      { href: "/analytics", label: "Support Insights", icon: BarChart3 },
      { href: "/intelligence", label: "Intelligence", icon: BrainCircuit },
    ],
  },
  {
    label: "Commerce & Support",
    items: [
      { href: "/orders", label: "Orders", icon: Package },
      { href: "/shipments", label: "Shipments", icon: Truck },
      { href: "/customers", label: "Customers", icon: Users },
      { href: "/products", label: "Products", icon: BookOpen },
      { href: "/returns", label: "Returns & Refunds", icon: RotateCcw, badgeKey: "refunds" as const },
      { href: "/tickets", label: "Support Tickets", icon: LifeBuoy, badgeKey: "tickets" as const },
    ],
  },
  {
    label: "Store & Assistant",
    items: [
      { href: "/voice-agent", label: "Phone Assistant", icon: Bot },
      { href: "/knowledge-base", label: "Policies & FAQs", icon: BookOpen },
      { href: "/integrations", label: "Connected Services", icon: Plug },
      { href: "/team", label: "Team", icon: UserCheck },
      { href: "/billing", label: "Plan & Usage", icon: CreditCard },
      { href: "/settings", label: "Settings", icon: Settings },
    ],
  },
];

const ADMIN_NAV_GROUP = {
  label: "Platform Admin",
  items: [
    { href: "/monitoring", label: "System Telemetry", icon: ShieldCheck },
  ],
};

export function BrandMark() {
  return (
    <svg width="26" height="26" viewBox="0 0 28 28" fill="none" aria-hidden="true">
      <rect width="28" height="28" rx="7" className="fill-[var(--ink)]" />
      <path
        d="M8.5 14V14.01M11.5 10.5V17.5M14.5 8V20M17.5 11V17M20.5 13V15"
        stroke="var(--bg)"
        strokeWidth="2.1"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function SaaSShell({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const { theme, toggleTheme } = useTheme();
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [voiceMode, setVoiceMode] = useState<"live" | "demo" | null>(null);
  const [counts, setCounts] = useState<{ refunds: number; tickets: number }>({ refunds: 0, tickets: 0 });
  const [quickQuery, setQuickQuery] = useState("");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  useEffect(() => {
    apiRequest<UserProfile>("/auth/me")
      .then(setProfile)
      .catch(() => router.replace("/login"));
    apiRequest<AnalyticsSummary>("/api/analytics")
      .then((a) => {
        setCounts({ refunds: a.pending_refunds || 0, tickets: a.total_tickets || 0 });
        setVoiceMode(a.voice_mode === "live" ? "live" : "demo");
      })
      .catch(() => {});
  }, [router]);

  async function handleLogout() {
    await logoutWorkspace();
    router.push("/login");
  }

  function handleQuickSearch(e: React.FormEvent) {
    e.preventDefault();
    const q = quickQuery.trim();
    if (!q) return;
    if (q.toUpperCase().startsWith("ORD-")) {
      router.push(`/orders/${encodeURIComponent(q.toUpperCase())}`);
    } else if (q.toUpperCase().startsWith("CA") || q.toUpperCase().startsWith("SIM-")) {
      router.push(`/calls/${encodeURIComponent(q)}`);
    } else {
      router.push(`/orders?q=${encodeURIComponent(q)}`);
    }
    setQuickQuery("");
  }

  const initials = (profile?.full_name || profile?.username || "SE")
    .split(" ")
    .map((w) => w[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  const isPlatformAdmin = isPlatformAdminUser(profile?.permissions, profile?.role);
  const navGroups = isPlatformAdmin ? [...MERCHANT_NAV_GROUPS, ADMIN_NAV_GROUP] : MERCHANT_NAV_GROUPS;

  const sidebarContent = (
    <div className="flex h-full flex-col">
      <div className="mb-5 flex items-center justify-between px-2 pt-0.5">
        <Link href="/dashboard" className="flex items-center gap-2.5">
          <BrandMark />
          <div className="leading-tight">
            <div className="text-sm font-semibold tracking-tight text-[var(--ink)]">ShopEase</div>
            <div className="text-[11px] text-[var(--ink-muted)]">Voice Customer Support</div>
          </div>
        </Link>
        <button
          type="button"
          onClick={() => setMobileNavOpen(false)}
          className="rounded p-1 text-[var(--ink-muted)] lg:hidden"
          aria-label="Close navigation"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <nav className="flex-1 space-y-5 overflow-y-auto pr-1">
        {navGroups.map((group) => (
          <div key={group.label}>
            <div className="mb-1.5 px-2.5 text-[11px] font-medium text-[var(--ink-muted)]/80">
              {group.label}
            </div>
            <div className="space-y-0.5">
              {group.items.map((item) => {
                const Icon = item.icon;
                const active =
                  pathname === item.href ||
                  (item.href !== "/dashboard" && pathname.startsWith(`${item.href}/`));
                const badgeKey = "badgeKey" in item ? item.badgeKey : undefined;
                const badgeVal =
                  badgeKey === "refunds"
                    ? counts.refunds
                    : badgeKey === "tickets"
                    ? counts.tickets
                    : 0;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setMobileNavOpen(false)}
                    className={`flex items-center justify-between rounded-md px-2.5 py-1.5 text-[13px] font-medium transition-colors ${
                      active
                        ? "bg-[var(--surface-muted)] text-[var(--ink)]"
                        : "text-[var(--ink-muted)] hover:bg-[var(--surface-muted)]/60 hover:text-[var(--ink)]"
                    }`}
                  >
                    <span className="flex items-center gap-2.5">
                      <Icon className={`h-4 w-4 ${active ? "text-[var(--accent)]" : "opacity-75"}`} />
                      {item.label}
                    </span>
                    {badgeVal > 0 && (
                      <span className="rounded-full bg-[var(--surface-muted)] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[var(--ink)] ring-1 ring-[var(--border)]">
                        {badgeVal}
                      </span>
                    )}
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      <div className="mt-4 border-t border-[var(--border)] pt-3">
        {profile && (
          <div className="mb-2 flex items-center gap-2.5 rounded-md px-2 py-1.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[var(--ink)] text-xs font-semibold text-[var(--bg)]">
              {initials}
            </div>
            <div className="min-w-0 flex-1">
              <div className="truncate text-xs font-medium text-[var(--ink)]">
                {profile.tenant_name}
              </div>
              <div className="truncate text-[11px] text-[var(--ink-muted)]">
                {profile.full_name || profile.username} · {formatRoleLabel(profile.role)}
              </div>
            </div>
          </div>
        )}
        <Button variant="ghost" className="w-full justify-start px-2.5 py-1.5 text-xs" onClick={handleLogout}>
          <LogOut className="h-3.5 w-3.5" />
          Sign out
        </Button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[var(--bg)] text-[var(--ink)]">
      <aside className="hidden w-60 shrink-0 border-r border-[var(--border)] bg-[var(--surface)] px-3 py-4 lg:block">
        {sidebarContent}
      </aside>

      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-black/40" onClick={() => setMobileNavOpen(false)} />
          <aside className="relative z-10 w-64 border-r border-[var(--border)] bg-[var(--surface)] px-3 py-4">
            {sidebarContent}
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center justify-between gap-4 border-b border-[var(--border)] bg-[var(--surface)] px-5 sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              className="rounded-md border border-[var(--border)] p-1.5 text-[var(--ink-muted)] hover:text-[var(--ink)] lg:hidden"
              aria-label="Open menu"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="min-w-0">
              <h1 className="truncate text-sm font-semibold tracking-tight sm:text-base">{title}</h1>
              {subtitle && (
                <p className="hidden truncate text-xs text-[var(--ink-muted)] sm:block">{subtitle}</p>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <form onSubmit={handleQuickSearch} className="relative hidden md:block">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--ink-muted)]" />
              <input
                value={quickQuery}
                onChange={(e) => setQuickQuery(e.target.value)}
                placeholder="Search order (ORD-1001)..."
                className="w-52 rounded-md border border-[var(--border)] bg-[var(--bg)] py-1.5 pl-8 pr-3 text-xs text-[var(--ink)] placeholder:text-[var(--ink-muted)]/70 focus:border-[var(--accent)] focus:outline-none"
              />
            </form>

            {voiceMode && (
              <Link
                href="/integrations"
                title={
                  voiceMode === "live"
                    ? "Live phone calling and AI assistant are connected."
                    : "Demo Mode – Your AI assistant is currently running in demonstration mode."
                }
                className="hidden items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--bg)] px-2.5 py-1 text-[11px] font-medium text-[var(--ink-muted)] hover:text-[var(--ink)] xl:inline-flex"
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    voiceMode === "live" ? "bg-emerald-500" : "bg-amber-500"
                  }`}
                />
                {voiceMode === "live" ? "Live Calling Active" : "Demo Mode"}
              </Link>
            )}

            <Button
              variant="outline"
              className="px-2.5 py-1.5"
              onClick={toggleTheme}
              aria-label="Toggle theme"
            >
              {theme === "dark" ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
            </Button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 p-5 sm:p-7">{children}</main>
      </div>
    </div>
  );
}
