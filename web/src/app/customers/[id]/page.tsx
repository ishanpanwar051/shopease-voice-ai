"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { formatLanguageLabel, formatStatusLabel, toFriendlyError } from "@/lib/format";

interface CustomerDetail {
  id: number;
  external_customer_id: string;
  name: string;
  phone: string;
  email: string;
  preferred_language: string;
  marketing_opt_out: boolean;
  notes: string;
  orders: {
    id: number;
    order_number: string;
    status: string;
    payment_status: string;
    total_amount: number;
    items_summary: string;
    delivery_date: string;
    tracking_number: string;
  }[];
  calls: {
    call_sid: string;
    direction: string;
    status: string;
    duration_seconds: number;
    resolved_by_ai: boolean;
    summary: string;
    started_at: string | null;
  }[];
  tickets: {
    id: number;
    ticket_number: string;
    subject: string;
    priority: string;
    status: string;
  }[];
  refunds: {
    id: number;
    amount: number;
    status: string;
    reason: string;
  }[];
}

export default function CustomerDetailPage() {
  const params = useParams<{ id: string }>();
  const [data, setData] = useState<CustomerDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    apiRequest<CustomerDetail>(`/api/customers/${params.id}`)
      .then(setData)
      .catch((err) => setError(toFriendlyError(err, "We couldn't load this customer profile.")))
      .finally(() => setLoading(false));
  }, [params.id]);

  return (
    <SaaSShell
      title={data ? data.name : "Customer Profile"}
      subtitle={data ? `${data.phone} · ${data.external_customer_id}` : "Customer history & preferences"}
    >
      <div className="mb-4">
        <Link href="/customers">
          <Button variant="outline" className="px-3 py-1.5 text-xs">
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Customers
          </Button>
        </Link>
      </div>

      {loading ? (
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Loading customer profile...</Card>
      ) : error || !data ? (
        <EmptyState title="Customer not found" description={error || "Invalid customer record."} />
      ) : (
        <div className="space-y-6">
          <div className="grid gap-4 md:grid-cols-4">
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Email</p>
              <p className="mt-1 font-medium">{data.email || "Not provided"}</p>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Preferred Language</p>
              <div className="mt-2">
                <Badge tone="blue">{formatLanguageLabel(data.preferred_language)}</Badge>
              </div>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Follow-Up Calling</p>
              <div className="mt-2">
                <Badge tone={data.marketing_opt_out ? "amber" : "green"}>
                  {data.marketing_opt_out ? "Do Not Call" : "Allowed"}
                </Badge>
              </div>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Orders / Tickets / Refunds</p>
              <p className="mt-1 font-semibold">
                {data.orders.length} / {data.tickets.length} / {data.refunds.length}
              </p>
            </Card>
          </div>

          <Card>
            <h3 className="mb-3 text-base font-semibold">Orders</h3>
            {data.orders.length === 0 ? (
              <p className="text-sm text-[var(--ink-muted)]">No orders placed by this customer yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-[var(--border)] text-xs text-[var(--ink-muted)] ">
                    <tr>
                      <th className="py-2 pr-4">Order</th>
                      <th className="py-2 pr-4">Items</th>
                      <th className="py-2 pr-4">Status</th>
                      <th className="py-2 pr-4">Amount</th>
                      <th className="py-2">Tracking</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]">
                    {data.orders.map((o) => (
                      <tr key={o.id}>
                        <td className="py-2.5 pr-4 font-medium text-[var(--accent)]">
                          <Link href={`/orders/${o.order_number}`}>{o.order_number}</Link>
                        </td>
                        <td className="py-2.5 pr-4">{o.items_summary}</td>
                        <td className="py-2.5 pr-4">
                          <Badge>{formatStatusLabel(o.status)}</Badge>
                        </td>
                        <td className="py-2.5 pr-4">Rs. {o.total_amount}</td>
                        <td className="py-2.5 font-mono text-xs">{o.tracking_number || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <h3 className="mb-3 text-base font-semibold">Recent Voice Calls</h3>
              {data.calls.length === 0 ? (
                <p className="text-sm text-[var(--ink-muted)]">No voice calls logged yet.</p>
              ) : (
                <div className="space-y-3">
                  {data.calls.map((c) => (
                    <div key={c.call_sid} className="rounded-md border border-[var(--border)] p-3 ">
                      <div className="flex items-center justify-between">
                        <span className="font-mono text-xs">{c.call_sid}</span>
                        <Badge tone={c.resolved_by_ai ? "green" : "amber"}>{formatStatusLabel(c.status)}</Badge>
                      </div>
                      <p className="mt-1 text-xs text-[var(--ink-muted)] ">
                        {c.summary || `${c.direction} call (${c.duration_seconds}s)`}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card>
              <h3 className="mb-3 text-base font-semibold">Support Tickets & Refunds</h3>
              {data.tickets.length === 0 && data.refunds.length === 0 ? (
                <p className="text-sm text-[var(--ink-muted)]">No support tickets or refunds on file.</p>
              ) : (
                <div className="space-y-3">
                  {data.tickets.map((t) => (
                    <div key={t.id} className="rounded-md border border-[var(--border)] p-3 ">
                      <div className="flex items-center justify-between">
                        <span className="font-medium">{t.ticket_number}</span>
                        <Badge tone="blue">{formatStatusLabel(t.status)}</Badge>
                      </div>
                      <p className="mt-1 text-xs text-[var(--ink-muted)]">{t.subject}</p>
                    </div>
                  ))}
                  {data.refunds.map((r) => (
                    <div key={r.id} className="rounded-md border border-[var(--border)] p-3 ">
                      <div className="flex items-center justify-between">
                        <span className="font-medium">Refund #{r.id} — Rs. {r.amount}</span>
                        <Badge tone={r.status === "approved" ? "green" : "amber"}>{formatStatusLabel(r.status)}</Badge>
                      </div>
                      <p className="mt-1 text-xs text-[var(--ink-muted)]">{r.reason}</p>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>
        </div>
      )}
    </SaaSShell>
  );
}
