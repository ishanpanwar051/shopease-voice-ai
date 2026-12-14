"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  BarChart3,
  BookOpen,
  Bot,
  CreditCard,
  Headphones,
  LifeBuoy,
  LogOut,
  Moon,
  Package,
  PhoneCall,
  Plug,
  Radio,
  RotateCcw,
  Settings,
  Sun,
  Truck,
  Users,
  UserCheck,
} from "lucide-react";
import { apiRequest, logoutWorkspace, UserProfile } from "@/lib/api";
import { useTheme } from "./ThemeProvider";
import { Badge, Button } from "./ui";

const NAV_GROUPS = [
  {
    label: "Workspace",
    items: [
      { href: "/dashboard", label: "Dashboard", icon: Activity, ready: true },
      { href: "/analytics", label: "AI Analytics", icon: BarChart3, ready: true },
      { href: "/live-calls", label: "Live Call Monitoring", icon: Radio, ready: true },
      { href: "/calls", label: "Call History", icon: PhoneCall, ready: true },
    ],
  },
  {
    label: "CRM & E-Commerce",
    items: [
      { href: "/customers", label: "Customers", icon: Users, ready: true },
      { href: "/orders", label: "Orders", icon: Package, ready: true },
      { href: "/shipments", label: "Shipment Tracking", icon: Truck, ready: true },
      { href: "/products", label: "Products & Reviews", icon: BookOpen, ready: true },
      { href: "/returns", label: "Returns & Refunds", icon: RotateCcw, ready: true },
      { href: "/tickets", label: "Support Tickets", icon: LifeBuoy, ready: true },
    ],
  },
  {
    label: "AI & Administration",
    items: [
      { href: "/voice-agent", label: "AI Voice Agent", icon: Bot, ready: true },
      { href: "/knowledge-base", label: "Knowledge Base", icon: BookOpen, ready: true },
      { href: "/team", label: "Team Management", icon: UserCheck, ready: true },
      { href: "/integrations", label: "Integrations", icon: Plug, ready: true },
      { href: "/monitoring", label: "Infra Monitoring", icon: Activity, ready: true },
      { href: "/billing", label: "Billing & Usage", icon: CreditCard, ready: true },
      { href: "/settings", label: "Settings", icon: Settings, ready: true },
    ],
  },
];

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

  useEffect(() => {
    apiRequest<UserProfile>("/auth/me")
      .then(setProfile)
      .catch(() => router.replace("/login"));
  }, [router]);

  async function handleLogout() {
    await logoutWorkspace();
    router.push("/login");
  }

  return (
    <div className="flex min-h-screen bg-slate-50 dark:bg-slate-950">
      <aside className="hidden w-64 shrink-0 border-r border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 lg:flex lg:flex-col">
        <Link href="/dashboard" className="mb-6 flex items-center gap-2.5 px-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600 text-white">
            <Headphones className="h-4 w-4" />
          </div>
          <div>
            <div className="text-sm font-semibold">ShopEase</div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400">Voice AI SaaS</div>
          </div>
        </Link>

        <nav className="flex-1 space-y-5 overflow-y-auto">
          {NAV_GROUPS.map((group) => (
            <div key={group.label}>
              <div className="mb-1.5 px-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                {group.label}
              </div>
              <div className="space-y-0.5">
                {group.items.map((item) => {
                  const Icon = item.icon;
                  const active = pathname === item.href;
                  if (!item.ready) {
                    return (
                      <div
                        key={item.href}
                        title="Scheduled for upcoming phase"
                        className="flex items-center justify-between rounded-lg px-2.5 py-2 text-xs text-slate-400 dark:text-slate-600"
                      >
                        <span className="flex items-center gap-2.5">
                          <Icon className="h-4 w-4" />
                          {item.label}
                        </span>
                        <span className="text-[10px]">Next</span>
                      </div>
                    );
                  }
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      className={`flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-medium transition ${
                        active
                          ? "bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-400"
                          : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
                      }`}
                    >
                      <Icon className="h-4 w-4" />
                      {item.label}
                    </Link>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        <div className="mt-4 border-t border-slate-200 pt-3 dark:border-slate-800">
          {profile && (
            <div className="mb-3 rounded-lg bg-slate-100 p-2.5 dark:bg-slate-800/70">
              <div className="truncate text-xs font-semibold">{profile.tenant_name}</div>
              <div className="mt-1 flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
                <span className="truncate">{profile.username}</span>
                <Badge tone="blue">{profile.role}</Badge>
              </div>
            </div>
          )}
          <Button variant="ghost" className="w-full justify-start" onClick={handleLogout}>
            <LogOut className="h-4 w-4" />
            Sign Out
          </Button>
        </div>
      </aside>

      <div className="flex flex-1 flex-col">
        <header className="flex items-center justify-between border-b border-slate-200 bg-white px-6 py-4 dark:border-slate-800 dark:bg-slate-900">
          <div>
            <h1 className="text-lg font-semibold">{title}</h1>
            {subtitle && (
              <p className="text-xs text-slate-500 dark:text-slate-400">{subtitle}</p>
            )}
          </div>
          <div className="flex items-center gap-2">
            {profile?.plan && <Badge tone="green">{profile.plan} plan</Badge>}
            <Button variant="outline" onClick={toggleTheme} aria-label="Toggle theme">
              {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </Button>
          </div>
        </header>

        <main className="flex-1 p-6">{children}</main>
      </div>
    </div>
  );
}
