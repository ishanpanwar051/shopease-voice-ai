"use client";

import React, { useEffect, useState } from "react";
import { CreditCard, ShieldCheck } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Card } from "@/components/ui";
import { apiRequest } from "@/lib/api";

interface BillingInfo {
  period_ym: string;
  plan_name: string;
  status: string;
  monthly_call_limit: number;
  monthly_ticket_limit: number;
  usage: {
    calls_count: number;
    tickets_created: number;
    automated_followups: number;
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
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load billing."))
      .finally(() => setLoading(false));
  }, []);

  return (
    <SaaSShell
      title="Billing, Usage & Audit Trail"
      subtitle="Subscription quota utilization and strict tenant compliance audit logs."
    >
      {error && (
        <Card className="mb-4 border-red-200 bg-red-50 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </Card>
      )}

      {loading || !billing ? (
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Loading billing & audit logs...</Card>
      ) : (
        <div className="space-y-6">
          <div className="grid gap-4 md:grid-cols-4">
            <Card>
              <div className="flex items-center gap-2">
                <CreditCard className="h-4 w-4 text-[var(--accent)]" />
                <p className="text-xs text-[var(--ink-muted)]">Active Plan ({billing.period_ym})</p>
              </div>
              <p className="mt-2 text-2xl font-bold capitalize">{billing.plan_name}</p>
              <Badge tone="green">{billing.status}</Badge>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Monthly Voice Calls</p>
              <p className="mt-2 text-2xl font-bold">
                {billing.usage.calls_count} / {billing.monthly_call_limit}
              </p>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Tickets Created</p>
              <p className="mt-2 text-2xl font-bold">
                {billing.usage.tickets_created} / {billing.monthly_ticket_limit}
              </p>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Automated Follow-Ups</p>
              <p className="mt-2 text-2xl font-bold">{billing.usage.automated_followups}</p>
            </Card>
          </div>

          <Card>
            <div className="mb-3 flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-emerald-600" />
              <h3 className="text-base font-semibold">Tenant Audit Trail</h3>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-[var(--border)] text-xs text-[var(--ink-muted)] ">
                  <tr>
                    <th className="py-2 pr-4">Actor</th>
                    <th className="py-2 pr-4">Action</th>
                    <th className="py-2 pr-4">Resource</th>
                    <th className="py-2">Timestamp</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {audits.map((a) => (
                    <tr key={a.id}>
                      <td className="py-2 pr-4 font-medium">{a.actor_name}</td>
                      <td className="py-2 pr-4 font-mono text-xs">{a.action}</td>
                      <td className="py-2 pr-4 text-xs text-[var(--ink-muted)]">
                        {a.resource_type}:{a.resource_id}
                      </td>
                      <td className="py-2 text-xs text-[var(--ink-muted)]">
                        {a.created_at ? new Date(a.created_at).toLocaleString() : ""}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </SaaSShell>
  );
}
