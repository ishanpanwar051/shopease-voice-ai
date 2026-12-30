"use client";

import React, { useEffect, useState } from "react";
import { CreditCard, ShieldCheck } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Card } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { formatAuditEvent, formatStatusLabel, toFriendlyError } from "@/lib/format";

interface BillingInfo {
  period_ym: string;
  plan_name: string;
  status: string;
  monthly_call_limit: number;
  monthly_ticket_limit: number;
  call_utilization_pct?: number;
  ticket_utilization_pct?: number;
  estimated_cost_usd?: number;
  usage: {
    calls_count: number;
    tickets_created: number;
    automated_followups: number;
    llm_tokens?: number;
    tts_characters?: number;
    estimated_cost_usd?: number;
  };
}

interface AuditRow {
  id: number;
  actor_name: string;
  action: string;
  resource_type: string;
  resource_id: string;
  created_at: string | null;
}

export default function BillingPage() {
  const [billing, setBilling] = useState<BillingInfo | null>(null);
  const [audits, setAudits] = useState<AuditRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([
      apiRequest<BillingInfo>("/api/billing"),
      apiRequest<AuditRow[]>("/api/audit-logs"),
    ])
      .then(([b, a]) => {
        setBilling(b);
        setAudits(a);
      })
      .catch((err) => setError(toFriendlyError(err, "We couldn't load your plan and usage summary.")))
      .finally(() => setLoading(false));
  }, []);

  return (
    <SaaSShell
      title="Plan, Usage & Activity"
      subtitle="Review your monthly plan allowance, estimated service usage, and workspace activity history."
    >
      {error && (
        <Card className="mb-4 border-red-200 bg-red-50 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </Card>
      )}

      {loading || !billing ? (
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Loading plan &amp; activity history...</Card>
      ) : (
        <div className="space-y-6">
          <div className="grid gap-4 md:grid-cols-4">
            <Card>
              <div className="flex items-center gap-2">
                <CreditCard className="h-4 w-4 text-[var(--accent)]" />
                <p className="text-xs text-[var(--ink-muted)]">Active Plan ({billing.period_ym})</p>
              </div>
              <p className="mt-2 text-2xl font-bold capitalize">{formatStatusLabel(billing.plan_name)}</p>
              <Badge tone="green">{formatStatusLabel(billing.status)}</Badge>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Monthly Voice Calls</p>
              <p className="mt-2 text-2xl font-bold">
                {billing.usage.calls_count} / {billing.monthly_call_limit}
              </p>
              <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[var(--surface-muted)]">
                <div
                  className="h-full bg-[var(--accent)]"
                  style={{ width: `${Math.min(100, billing.call_utilization_pct ?? 0)}%` }}
                />
              </div>
              <p className="mt-1 text-[11px] text-[var(--ink-muted)]">
                {billing.call_utilization_pct ?? 0}% monthly allowance used
              </p>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Support Tickets</p>
              <p className="mt-2 text-2xl font-bold">
                {billing.usage.tickets_created} / {billing.monthly_ticket_limit}
              </p>
              <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[var(--surface-muted)]">
                <div
                  className="h-full bg-emerald-600"
                  style={{ width: `${Math.min(100, billing.ticket_utilization_pct ?? 0)}%` }}
                />
              </div>
              <p className="mt-1 text-[11px] text-[var(--ink-muted)]">
                {billing.ticket_utilization_pct ?? 0}% monthly allowance used
              </p>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Estimated Monthly Spend</p>
              <p className="mt-2 text-2xl font-bold">
                ${(billing.estimated_cost_usd ?? 0).toFixed(4)}
              </p>
              <p className="mt-1 text-[11px] text-[var(--ink-muted)]">
                {billing.usage.calls_count} {billing.usage.calls_count === 1 ? "call" : "calls"} ·{" "}
                {billing.usage.tickets_created} {billing.usage.tickets_created === 1 ? "ticket" : "tickets"} ·{" "}
                {billing.usage.automated_followups} {billing.usage.automated_followups === 1 ? "follow-up" : "follow-ups"}
              </p>
            </Card>
          </div>

          <Card>
            <div className="mb-3 flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-emerald-600" />
              <h3 className="text-base font-semibold">Workspace Activity History</h3>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-[var(--border)] text-xs text-[var(--ink-muted)] ">
                  <tr>
                    <th className="py-2 pr-4">Team Member</th>
                    <th className="py-2 pr-4">Activity</th>
                    <th className="py-2 pr-4">Item</th>
                    <th className="py-2">Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {audits.map((a) => {
                    const ev = formatAuditEvent(a.action, a.resource_type, a.resource_id);
                    return (
                      <tr key={a.id}>
                        <td className="py-2 pr-4 font-medium">{a.actor_name}</td>
                        <td className="py-2 pr-4 text-xs font-medium">{ev.label}</td>
                        <td className="py-2 pr-4 text-xs text-[var(--ink-muted)]">{ev.target}</td>
                        <td className="py-2 text-xs text-[var(--ink-muted)]">
                          {a.created_at ? new Date(a.created_at).toLocaleString() : ""}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </SaaSShell>
  );
}
