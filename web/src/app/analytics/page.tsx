"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  BarChart,
  Bar,
  CartesianGrid,
  Cell,
  PieChart,
  Pie,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Bell, Send } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";
import { apiRequest } from "@/lib/api";

interface AIInsights {
  ai_vs_human: { name: string; value: number }[];
  sentiment_breakdown: { name: string; value: number }[];
  common_queries: { query: string; count: number }[];
  common_complaints: { complaint: string; count: number }[];
  delivery_complaints_count: number;
  avg_resolution_seconds: number;
  csat_average: number | null;
  failed_ai_count: number;
}

interface NotificationRow {
  id: number;
  title: string;
  message: string;
  is_read: boolean;
  created_at: string | null;
}

interface CustomerOpt {
  id: number;
  name: string;
  phone: string;
}

const COLORS = ["#0f766e", "#0284c7", "#d97706", "#64748b"];

export default function AnalyticsPage() {
  const [insights, setInsights] = useState<AIInsights | null>(null);
  const [notifications, setNotifications] = useState<NotificationRow[]>([]);
  const [customers, setCustomers] = useState<CustomerOpt[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [customerId, setCustomerId] = useState<number>(0);
  const [campaignType, setCampaignType] = useState("order_update");
  const [orderNumber, setOrderNumber] = useState("");
  const [scheduledFor, setScheduledFor] = useState("");
  const [customNote, setCustomNote] = useState("");
  const [respectHours, setRespectHours] = useState(true);
  const [sending, setSending] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [ins, notifs, custs] = await Promise.all([
        apiRequest<AIInsights>("/api/analytics/ai-insights"),
        apiRequest<NotificationRow[]>("/api/notifications"),
        apiRequest<CustomerOpt[]>("/api/customers"),
      ]);
      setInsights(ins);
      setNotifications(notifs);
      setCustomers(custs);
      if (custs.length > 0 && !customerId) setCustomerId(custs[0].id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load AI analytics.");
    } finally {
      setLoading(false);
    }
  }, [customerId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  async function handleFollowup(e: React.FormEvent) {
    e.preventDefault();
    setSending(true);
    setError("");
    setNotice("");
    try {
      const res = await apiRequest<{ message: string }>("/api/campaigns/followup", {
        method: "POST",
        body: JSON.stringify({
          customer_id: customerId,
          campaign_type: campaignType,
          order_number: orderNumber,
          scheduled_for: scheduledFor,
          custom_note: customNote,
          respect_calling_hours: respectHours,
        }),
      });
      setNotice(res.message);
      setCustomNote("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Follow-up blocked or failed.");
    } finally {
      setSending(false);
    }
  }

  return (
    <SaaSShell
      title="AI Analytics & Automated Follow-ups"
      subtitle="AI vs human resolution trends, sentiment analysis, delivery complaints, and automated follow-up campaigns."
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

      {loading || !insights ? (
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Loading AI analytics...</Card>
      ) : (
        <div className="space-y-6">
          <div className="grid gap-4 md:grid-cols-4">
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Avg Resolution Time</p>
              <p className="mt-1 text-2xl font-bold">{insights.avg_resolution_seconds}s</p>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Delivery Complaints</p>
              <p className="mt-1 text-2xl font-bold">{insights.delivery_complaints_count}</p>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Failed / Missed AI Calls</p>
              <p className="mt-1 text-2xl font-bold">{insights.failed_ai_count}</p>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">CSAT Average</p>
              <p className="mt-1 text-2xl font-bold">
                {insights.csat_average !== null ? `${insights.csat_average}/5` : "N/A"}
              </p>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <h3 className="mb-3 text-base font-semibold">AI vs Human Resolution</h3>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={insights.ai_vs_human}>
                    <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                    <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                    <YAxis allowDecimals={false} />
                    <Tooltip />
                    <Bar dataKey="value" fill="var(--accent)" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card>
              <h3 className="mb-3 text-base font-semibold">Call Sentiment Distribution</h3>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie data={insights.sentiment_breakdown} dataKey="value" nameKey="name" outerRadius={85} label>
                      {insights.sentiment_breakdown.map((entry, idx) => (
                        <Cell key={entry.name} fill={COLORS[idx % COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <h3 className="mb-3 text-base font-semibold">Schedule Compliant Follow-Up</h3>
              <form onSubmit={handleFollowup} className="space-y-3">
                <div className="grid gap-3 sm:grid-cols-2">
                  <select
                    className="rounded-md border border-[var(--border-strong)] bg-[var(--bg)] px-3 py-2 text-sm text-[var(--ink)]"
                    value={customerId}
                    onChange={(e) => setCustomerId(Number(e.target.value))}
                  >
                    {customers.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name} ({c.phone})
                      </option>
                    ))}
                  </select>
                  <select
                    className="rounded-md border border-[var(--border-strong)] bg-[var(--bg)] px-3 py-2 text-sm text-[var(--ink)]"
                    value={campaignType}
                    onChange={(e) => setCampaignType(e.target.value)}
                  >
                    <option value="order_update">Order Update Call</option>
                    <option value="delivery_delay">Delivery Delay Alert</option>
                    <option value="refund_followup">Return / Refund Follow-up</option>
                    <option value="csat_survey">CSAT Survey</option>
                    <option value="scheduled_callback">Scheduled Callback</option>
                  </select>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Input
                    placeholder="Order # (optional)"
                    value={orderNumber}
                    onChange={(e) => setOrderNumber(e.target.value)}
                  />
                  <Input
                    placeholder="Schedule timestamp (blank = immediate)"
                    value={scheduledFor}
                    onChange={(e) => setScheduledFor(e.target.value)}
                  />
                </div>
                <Input
                  placeholder="Campaign note / callback reason"
                  value={customNote}
                  onChange={(e) => setCustomNote(e.target.value)}
                />
                <label className="flex items-center gap-2 text-xs text-[var(--ink-muted)]">
                  <input
                    type="checkbox"
                    checked={respectHours}
                    onChange={(e) => setRespectHours(e.target.checked)}
                  />
                  Enforce tenant calling hours compliance (09:00-21:00 IST for immediate calls)
                </label>
                <Button type="submit" variant="primary" disabled={sending || !customerId}>
                  <Send className="h-4 w-4" />
                  {sending ? "Dispatching..." : "Dispatch Follow-Up Job"}
                </Button>
              </form>
            </Card>

            <Card>
              <div className="mb-3 flex items-center gap-2">
                <Bell className="h-4 w-4 text-[var(--accent)]" />
                <h3 className="text-base font-semibold">Alerts & Reported Complaints</h3>
              </div>
              {insights.common_complaints.length === 0 && notifications.length === 0 ? (
                <EmptyState title="All clear" description="No complaints or automation alerts logged yet." />
              ) : (
                <div className="space-y-2.5 max-h-72 overflow-y-auto">
                  {notifications.slice(0, 6).map((n) => (
                    <div key={n.id} className="rounded-md border border-[var(--border)] p-3 text-xs ">
                      <div className="flex items-center justify-between font-semibold">
                        <span>{n.title}</span>
                        <Badge tone="blue">{n.is_read ? "Read" : "New"}</Badge>
                      </div>
                      <p className="mt-1 text-[var(--ink-muted)]">{n.message}</p>
                    </div>
                  ))}
                  {insights.common_complaints.map((c) => (
                    <div key={c.complaint} className="flex items-center justify-between rounded-md bg-[var(--surface-muted)] px-3 py-2 text-xs /50">
                      <span>{c.complaint}</span>
                      <Badge tone="amber">{c.count}</Badge>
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
