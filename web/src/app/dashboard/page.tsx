"use client";

import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { RefreshCw } from "lucide-react";
import { AnalyticsSummary, apiRequest } from "@/lib/api";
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
      setError(err instanceof Error ? err.message : "Failed to load analytics.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    fetchOverview();
  }, []);

  const kpis = data
    ? [
        { label: "Total Calls", value: data.total_calls },
        { label: "Incoming / Outgoing", value: `${data.inbound_calls} / ${data.outbound_calls}` },
        { label: "Answered / Missed", value: `${data.answered_calls} / ${data.missed_calls}` },
        { label: "AI Resolution Rate", value: `${data.ai_resolution_rate}%` },
        { label: "Human Escalation Rate", value: `${data.human_escalation_rate}%` },
        { label: "Avg Call Duration", value: `${data.average_duration_seconds}s` },
        {
          label: "Customer Satisfaction",
          value: data.customer_satisfaction !== null ? `${data.customer_satisfaction}/5` : "N/A",
        },
        { label: "Total Support Tickets", value: data.total_tickets },
      ]
    : [];

  return (
    <SaaSShell
      title="Main Dashboard"
      subtitle="Real-time multi-tenant voice operations and AI resolution overview"
    >
      <div className="mb-5 flex items-center justify-between">
        <div className="text-xs text-slate-500 dark:text-slate-400">
          {data ? `Workspace: ${data.tenant_name}` : "Loading workspace metrics..."}
        </div>
        <Button variant="outline" onClick={fetchOverview} disabled={loading}>
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </Button>
      </div>

      {error && (
        <div className="mb-4 rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-500">
          {error}
        </div>
      )}

      {data && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {kpis.map((item) => (
              <Card key={item.label}>
                <div className="text-xs font-medium text-slate-500 dark:text-slate-400">
                  {item.label}
                </div>
                <div className="mt-2 text-2xl font-bold">{item.value}</div>
              </Card>
            ))}
          </div>

          <div className="mt-6 grid gap-5 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <div className="mb-4 flex items-center justify-between">
                <h2 className="text-sm font-semibold">Daily Call Volume (Inbound vs Outbound)</h2>
                <Badge tone="blue">Recharts</Badge>
              </div>
              {data.daily_volume.length === 0 ? (
                <EmptyState
                  title="No call volume recorded yet"
                  description="Trigger a call or test a simulated conversation to populate daily analytics."
                />
              ) : (
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.daily_volume}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.25} />
                      <XAxis dataKey="date" tick={{ fontSize: 12 }} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                      <Tooltip />
                      <Bar dataKey="inbound" fill="#3b82f6" radius={[4, 4, 0, 0]} name="Inbound" />
                      <Bar dataKey="outbound" fill="#10b981" radius={[4, 4, 0, 0]} name="Outbound" />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>

            <Card>
              <h2 className="mb-4 text-sm font-semibold">Recent Activity</h2>
              {data.recent_activity.length === 0 ? (
                <EmptyState
                  title="No recent calls"
                  description="Incoming and outgoing customer interactions will appear here."
                />
              ) : (
                <div className="space-y-3">
                  {data.recent_activity.map((act) => (
                    <div
                      key={act.call_sid}
                      className="rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800"
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-semibold">{act.call_sid}</span>
                        <Badge tone={act.status === "completed" ? "green" : "amber"}>
                          {act.status}
                        </Badge>
                      </div>
                      <p className="mt-1 line-clamp-2 text-slate-500 dark:text-slate-400">
                        {act.summary}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>
        </>
      )}
    </SaaSShell>
  );
}
