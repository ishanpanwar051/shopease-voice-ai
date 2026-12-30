"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowRight, Bot, PhoneOutgoing, RefreshCw, RotateCcw, Ticket } from "lucide-react";
import { AnalyticsSummary, apiRequest } from "@/lib/api";
import { formatStatusLabel, toFriendlyError } from "@/lib/format";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState } from "@/components/ui";

export default function DashboardPage() {
  const [data, setData] = useState<AnalyticsSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function fetchOverview() {
    setLoading(true);
    setError("");
    try {
      const res = await apiRequest<AnalyticsSummary>("/api/analytics");
      setData(res);
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't load your dashboard summary. Please try again."));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    fetchOverview();
  }, []);

  return (
    <SaaSShell
      title="Dashboard"
      subtitle="Customer call activity, automatic resolutions, and items needing review"
    >
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <span className="text-sm font-medium text-[var(--ink)]">
            {data ? data.tenant_name : "Loading workspace..."}
          </span>
          <Badge tone="neutral">Last 7 days</Badge>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" className="text-xs" onClick={fetchOverview} disabled={loading}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </Button>
          <Link href="/voice-agent">
            <Button variant="outline" className="text-xs">
              <Bot className="h-3.5 w-3.5" />
              Test Phone Assistant
            </Button>
          </Link>
          <Link href="/live-calls">
            <Button variant="primary" className="text-xs">
              <PhoneOutgoing className="h-3.5 w-3.5" />
              Outbound Call
            </Button>
          </Link>
        </div>
      </div>

      {error && (
        <div className="mb-5 rounded-lg border border-red-500/30 bg-red-50 p-3 text-xs text-red-700 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </div>
      )}

      {data && (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card>
              <div className="text-xs font-medium text-[var(--ink-muted)]">Total Voice Calls</div>
              <div className="mt-2 text-2xl font-semibold tabular-nums tracking-tight">
                {data.total_calls}
              </div>
              <div className="mt-1.5 text-xs text-[var(--ink-muted)]">
                {data.inbound_calls} inbound · {data.outbound_calls} outbound
              </div>
            </Card>

            <Card>
              <div className="text-xs font-medium text-[var(--ink-muted)]">Auto-Resolved Calls</div>
              <div className="mt-2 text-2xl font-semibold tabular-nums tracking-tight text-[var(--accent)]">
                {data.ai_resolution_rate}%
              </div>
              <div className="mt-1.5 text-xs text-[var(--ink-muted)]">
                {data.answered_calls} answered · {data.human_handoff_count} transferred
              </div>
            </Card>

            <Card>
              <div className="text-xs font-medium text-[var(--ink-muted)]">Average Call Length</div>
              <div className="mt-2 text-2xl font-semibold tabular-nums tracking-tight">
                {data.average_duration_seconds}s
              </div>
              <div className="mt-1.5 text-xs text-[var(--ink-muted)]">
                {data.successful_calls} completed calls
              </div>
            </Card>

            <Card>
              <div className="text-xs font-medium text-[var(--ink-muted)]">Customer Satisfaction</div>
              <div className="mt-2 text-2xl font-semibold tabular-nums tracking-tight">
                {data.customer_satisfaction !== null ? `${data.customer_satisfaction} / 5` : "No ratings yet"}
              </div>
              <div className="mt-1.5 text-xs text-[var(--ink-muted)]">
                {data.total_customers} customers · {data.total_orders} orders
              </div>
            </Card>
          </div>

          <div className="grid gap-5 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold">Call Volume Trend</h2>
                  <p className="text-xs text-[var(--ink-muted)]">
                    Inbound customer inquiries vs proactive outbound follow-ups
                  </p>
                </div>
                <div className="flex items-center gap-4 text-xs text-[var(--ink-muted)]">
                  <span className="flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full bg-[var(--accent)]" /> Inbound
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full bg-slate-500" /> Outbound
                  </span>
                </div>
              </div>

              {data.daily_volume.length === 0 ? (
                <EmptyState
                  title="No call volume recorded yet"
                  description="Place a call or run a test conversation in Phone Assistant to see activity trends here."
                />
              ) : (
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={data.daily_volume}>
                      <defs>
                        <linearGradient id="inboundFill" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#0f766e" stopOpacity={0.22} />
                          <stop offset="95%" stopColor="#0f766e" stopOpacity={0} />
                        </linearGradient>
                        <linearGradient id="outboundFill" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#64748b" stopOpacity={0.16} />
                          <stop offset="95%" stopColor="#64748b" stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="currentColor" opacity={0.1} vertical={false} />
                      <XAxis dataKey="date" tick={{ fontSize: 11 }} stroke="currentColor" opacity={0.55} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11 }} stroke="currentColor" opacity={0.55} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "var(--surface)",
                          border: "1px solid var(--border)",
                          borderRadius: "8px",
                          fontSize: "12px",
                          color: "var(--ink)",
                          boxShadow: "0 4px 12px rgba(16,24,40,0.08)",
                        }}
                      />
                      <Area
                        type="monotone"
                        dataKey="inbound"
                        stroke="var(--accent)"
                        strokeWidth={2}
                        fill="url(#inboundFill)"
                        name="Inbound"
                      />
                      <Area
                        type="monotone"
                        dataKey="outbound"
                        stroke="#64748b"
                        strokeWidth={2}
                        fill="url(#outboundFill)"
                        name="Outbound"
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>

            <Card className="flex flex-col justify-between">
              <div>
                <h2 className="text-sm font-semibold">Needs Attention</h2>
                <p className="text-xs text-[var(--ink-muted)]">
                  Manager reviews &amp; active customer requests
                </p>

                <div className="mt-4 space-y-3">
                  <div className="flex items-center justify-between rounded-md border border-[var(--border)] bg-[var(--bg)] p-3.5">
                    <div className="flex items-center gap-3">
                      <div className="flex h-8 w-8 items-center justify-center rounded-md bg-amber-500/10 text-amber-600 dark:text-amber-400">
                        <RotateCcw className="h-4 w-4" />
                      </div>
                      <div>
                        <div className="text-xs font-semibold">Pending Refund Approvals</div>
                        <div className="text-xs text-[var(--ink-muted)]">
                          {data.pending_refunds} awaiting manager approval
                        </div>
                      </div>
                    </div>
                    <Link href="/returns">
                      <Button variant="outline" className="px-2.5 py-1 text-xs">
                        Review
                      </Button>
                    </Link>
                  </div>

                  <div className="flex items-center justify-between rounded-md border border-[var(--border)] bg-[var(--bg)] p-3.5">
                    <div className="flex items-center gap-3">
                      <div className="flex h-8 w-8 items-center justify-center rounded-md bg-teal-500/10 text-[var(--accent)]">
                        <Ticket className="h-4 w-4" />
                      </div>
                      <div>
                        <div className="text-xs font-semibold">Support Tickets</div>
                        <div className="text-xs text-[var(--ink-muted)]">
                          {data.total_tickets} total logged
                        </div>
                      </div>
                    </div>
                    <Link href="/tickets">
                      <Button variant="outline" className="px-2.5 py-1 text-xs">
                        Open
                      </Button>
                    </Link>
                  </div>
                </div>
              </div>

              <div className="mt-5 flex items-center justify-between border-t border-[var(--border)] pt-3.5 text-xs text-[var(--ink-muted)]">
                <span>Transferred to team: {data.human_escalation_rate}%</span>
                <Link
                  href="/analytics"
                  className="inline-flex items-center gap-1 font-medium text-[var(--accent)] hover:underline"
                >
                  Support insights <ArrowRight className="h-3 w-3" />
                </Link>
              </div>
            </Card>
          </div>

          <Card className="overflow-hidden p-0">
            <div className="flex items-center justify-between border-b border-[var(--border)] px-5 py-4">
              <div>
                <h2 className="text-sm font-semibold">Recent Conversations</h2>
                <p className="text-xs text-[var(--ink-muted)]">
                  Latest voice sessions with transcripts and automated summaries
                </p>
              </div>
              <Link
                href="/calls"
                className="inline-flex items-center gap-1 text-xs font-medium text-[var(--accent)] hover:underline"
              >
                All calls <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>

            {data.recent_activity.length === 0 ? (
              <div className="p-6">
                <EmptyState
                  title="No recent conversations"
                  description="Customer inbound and outbound calls will appear here."
                />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-[var(--border)] bg-[var(--surface-muted)]/60 text-xs font-medium text-[var(--ink-muted)]">
                    <tr>
                      <th className="px-5 py-3">Call Reference</th>
                      <th className="px-5 py-3">Type</th>
                      <th className="px-5 py-3">Outcome</th>
                      <th className="px-5 py-3">Summary</th>
                      <th className="px-5 py-3 text-right">Details</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]">
                    {data.recent_activity.map((act) => (
                      <tr key={act.call_sid} className="hover:bg-[var(--surface-muted)]/40">
                        <td className="px-5 py-3.5 font-mono text-xs font-medium text-[var(--ink)]">
                          <Link href={`/calls/${encodeURIComponent(act.call_sid)}`} className="hover:underline">
                            {act.call_sid}
                          </Link>
                        </td>
                        <td className="px-5 py-3.5">
                          <Badge tone="neutral">{formatStatusLabel(act.direction)}</Badge>
                        </td>
                        <td className="px-5 py-3.5">
                          <Badge tone={act.status === "completed" ? "green" : "amber"}>
                            {formatStatusLabel(act.status)}
                          </Badge>
                        </td>
                        <td className="max-w-md truncate px-5 py-3.5 text-xs text-[var(--ink-muted)]">
                          {act.summary}
                        </td>
                        <td className="px-5 py-3.5 text-right">
                          <Link href={`/calls/${encodeURIComponent(act.call_sid)}`}>
                            <Button variant="outline" className="px-2.5 py-1 text-xs">
                              Transcript
                            </Button>
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}
    </SaaSShell>
  );
}
