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
import { formatStatusLabel, toFriendlyError } from "@/lib/format";

interface AIInsights {
  ai_vs_human: { name: string; value: number }[];
  sentiment_breakdown: { name: string; value: number }[];
  common_queries: { query: string; count: number }[];
  common_complaints: { complaint: string; count: number }[];
  delivery_complaints_count: number;
  avg_resolution_seconds: number;
  csat_average: number | null;
  failed_ai_count: number;
  avg_ai_latency_ms?: number;
  avg_transcript_confidence?: number | null;
  total_estimated_cost_usd?: number;
  cost_per_call_usd?: number;
  monthly_llm_tokens?: number;
  monthly_tts_characters?: number;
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
      if (custs.length > 0) setCustomerId((prev) => prev || custs[0].id);
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't load support insights right now. Please try again."));
    } finally {
      setLoading(false);
    }
  }, []);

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
      setError(toFriendlyError(err, "We couldn't schedule that follow-up call. Please try again."));
    } finally {
      setSending(false);
    }
  }

  const sentimentChartData = insights
    ? insights.sentiment_breakdown.map((s) => ({ ...s, name: formatStatusLabel(s.name) }))
    : [];

  return (
    <SaaSShell
      title="Support Insights & Follow-Ups"
      subtitle="See how customer calls are resolved, monitor satisfaction trends, and schedule proactive callbacks."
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
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Loading support insights...</Card>
      ) : (
        <div className="space-y-6">
          <div className="grid gap-4 md:grid-cols-4">
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Average Call Length</p>
              <p className="mt-1 text-2xl font-bold">{insights.avg_resolution_seconds}s</p>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Delivery Complaints</p>
              <p className="mt-1 text-2xl font-bold">{insights.delivery_complaints_count}</p>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Missed / Unanswered Calls</p>
              <p className="mt-1 text-2xl font-bold">{insights.failed_ai_count}</p>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Customer Satisfaction</p>
              <p className="mt-1 text-2xl font-bold">
                {insights.csat_average !== null ? `${insights.csat_average}/5` : "No ratings yet"}
              </p>
            </Card>
          </div>

          <div className="grid gap-4 md:grid-cols-3">
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Speech Clarity</p>
              <p className="mt-1 text-xl font-bold">
                {insights.avg_transcript_confidence != null
                  ? `${Math.round(insights.avg_transcript_confidence * 100)}%`
                  : "No calls yet"}
              </p>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Estimated Monthly Spend</p>
              <p className="mt-1 text-xl font-bold">
                ${(insights.total_estimated_cost_usd ?? 0).toFixed(4)}
              </p>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Average Cost per Call</p>
              <p className="mt-1 text-xl font-bold">
                ${(insights.cost_per_call_usd ?? 0).toFixed(4)}
              </p>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <h3 className="mb-3 text-base font-semibold">Call Resolution Breakdown</h3>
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
              <h3 className="mb-3 text-base font-semibold">Customer Mood on Calls</h3>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie data={sentimentChartData} dataKey="value" nameKey="name" outerRadius={85} label>
                      {sentimentChartData.map((entry, idx) => (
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
              <h3 className="mb-3 text-base font-semibold">Schedule Follow-Up Call</h3>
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
                    <option value="delivery_delay">Delivery Delay Update</option>
                    <option value="refund_followup">Return or Refund Follow-Up</option>
                    <option value="csat_survey">Satisfaction Feedback Call</option>
                    <option value="scheduled_callback">Customer Callback</option>
                  </select>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Input
                    placeholder="Order # (optional)"
                    value={orderNumber}
                    onChange={(e) => setOrderNumber(e.target.value)}
                  />
                  <Input
                    placeholder="Call time (leave blank to call now)"
                    value={scheduledFor}
                    onChange={(e) => setScheduledFor(e.target.value)}
                  />
                </div>
                <Input
                  placeholder="Call note or callback reason"
                  value={customNote}
                  onChange={(e) => setCustomNote(e.target.value)}
                />
                <label className="flex items-center gap-2 text-xs text-[var(--ink-muted)]">
                  <input
                    type="checkbox"
                    checked={respectHours}
                    onChange={(e) => setRespectHours(e.target.checked)}
                  />
                  Respect store calling hours (9:00 AM - 9:00 PM IST for immediate calls)
                </label>
                <Button type="submit" variant="primary" disabled={sending || !customerId}>
                  <Send className="h-4 w-4" />
                  {sending ? "Scheduling..." : "Schedule Follow-Up Call"}
                </Button>
              </form>
            </Card>

            <Card>
              <div className="mb-3 flex items-center gap-2">
                <Bell className="h-4 w-4 text-[var(--accent)]" />
                <h3 className="text-base font-semibold">Alerts & Reported Complaints</h3>
              </div>
              {insights.common_complaints.length === 0 && notifications.length === 0 ? (
                <EmptyState title="All clear" description="No complaints or alerts recorded yet." />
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
                    <div key={c.complaint} className="flex items-center justify-between rounded-md bg-[var(--surface-muted)] px-3 py-2 text-xs">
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
