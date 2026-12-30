"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { RotateCcw } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { formatStatusLabel, toFriendlyError } from "@/lib/format";

interface ReturnRow {
  id: number;
  order_number: string;
  order_status: string;
  order_amount: number;
  customer_name: string;
  customer_phone: string;
  reason: string;
  eligibility_note: string;
  status: string;
  reviewed_by: string;
  created_at: string | null;
}

interface RefundRow {
  id: number;
  order_number: string;
  customer_name: string;
  amount: number;
  reason: string;
  status: string;
  requires_human_approval: boolean;
  reviewed_by: string;
  reviewer_note: string;
  created_at: string | null;
}

export default function ReturnsPage() {
  const [returns, setReturns] = useState<ReturnRow[]>([]);
  const [refunds, setRefunds] = useState<RefundRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [orderNumber, setOrderNumber] = useState("");
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [retData, refData] = await Promise.all([
        apiRequest<ReturnRow[]>("/api/returns"),
        apiRequest<RefundRow[]>("/api/refunds"),
      ]);
      setReturns(retData);
      setRefunds(refData);
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't load returns and refunds right now."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  async function handleCreateReturn(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError("");
    setNotice("");
    try {
      const res = await apiRequest<{ message: string }>("/api/returns", {
        method: "POST",
        body: JSON.stringify({ order_number: orderNumber, reason }),
      });
      setNotice(res.message);
      setOrderNumber("");
      setReason("");
      await loadData();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't start this return request. Please check the order number."));
    } finally {
      setSubmitting(false);
    }
  }

  async function handleReview(refundId: number, decision: "approved" | "rejected") {
    setError("");
    setNotice("");
    try {
      const res = await apiRequest<{ message: string }>(`/api/refunds/${refundId}/review`, {
        method: "POST",
        body: JSON.stringify({ decision, note: `Reviewed via dashboard (${decision})` }),
      });
      setNotice(res.message);
      await loadData();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't save the refund decision."));
    }
  }

  return (
    <SaaSShell
      title="Returns & Refunds"
      subtitle="Verify return eligibility and approve or decline high-value refund requests."
    >
      {notice && (
        <Card className="mb-4 border-emerald-200 bg-emerald-50 text-sm text-emerald-700 dark:border-emerald-900/50 dark:bg-emerald-950/30 dark:text-emerald-300">
          {notice}
        </Card>
      )}
      {error && (
        <Card className="mb-4 border-red-200 bg-red-50 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </Card>
      )}

      <Card className="mb-6">
        <div className="mb-3 flex items-center gap-2">
          <RotateCcw className="h-4 w-4 text-[var(--accent)]" />
          <h3 className="text-base font-semibold">Start Return or Refund Request</h3>
        </div>
        <form onSubmit={handleCreateReturn} className="grid gap-3 md:grid-cols-4">
          <Input
            required
            placeholder="Order Number (e.g. ORD-1001)"
            value={orderNumber}
            onChange={(e) => setOrderNumber(e.target.value)}
          />
          <div className="md:col-span-2">
            <Input
              required
              placeholder="Return / Refund Reason"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </div>
          <Button type="submit" variant="primary" disabled={submitting}>
            {submitting ? "Checking..." : "Check & Submit"}
          </Button>
        </form>
      </Card>

      {loading ? (
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Loading return & refund queues...</Card>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <h3 className="mb-3 text-base font-semibold">Refund Approval Queue ({refunds.length})</h3>
            {refunds.length === 0 ? (
              <EmptyState title="No refund transactions" description="Eligible returns appear here automatically." />
            ) : (
              <div className="space-y-3">
                {refunds.map((r) => (
                  <div key={r.id} className="rounded-md border border-[var(--border)] p-4 ">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <Link href={`/orders/${r.order_number}`} className="font-semibold text-[var(--accent)]">
                          {r.order_number}
                        </Link>
                        <span className="ml-2 text-sm font-medium">Rs. {r.amount}</span>
                      </div>
                      <Badge
                        tone={
                          r.status === "approved"
                            ? "green"
                            : r.status === "rejected"
                              ? "red"
                              : "amber"
                        }
                      >
                        {formatStatusLabel(r.status)}
                      </Badge>
                    </div>
                    <p className="mt-1 text-xs text-[var(--ink-muted)]">
                      {r.customer_name} · {r.reason}
                    </p>
                    {r.status === "pending_approval" && (
                      <div className="mt-3 flex gap-2">
                        <Button
                          variant="primary"
                          className="px-3 py-1 text-xs"
                          onClick={() => handleReview(r.id, "approved")}
                        >
                          Approve Refund
                        </Button>
                        <Button
                          variant="danger"
                          className="px-3 py-1 text-xs"
                          onClick={() => handleReview(r.id, "rejected")}
                        >
                          Reject
                        </Button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card>
            <h3 className="mb-3 text-base font-semibold">Return Requests ({returns.length})</h3>
            {returns.length === 0 ? (
              <EmptyState title="No returns requested" description="Return requests submitted here or during customer calls appear automatically." />
            ) : (
              <div className="space-y-3">
                {returns.map((ret) => (
                  <div key={ret.id} className="rounded-md border border-[var(--border)] p-4 ">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold">{ret.order_number}</span>
                      <Badge tone={ret.status === "approved" ? "green" : "amber"}>{formatStatusLabel(ret.status)}</Badge>
                    </div>
                    <p className="mt-1 text-xs text-[var(--ink-muted)]">
                      {ret.customer_name} · {ret.reason}
                    </p>
                    <p className="mt-1 text-xs text-[var(--ink-muted)]">{ret.eligibility_note}</p>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}
    </SaaSShell>
  );
}
