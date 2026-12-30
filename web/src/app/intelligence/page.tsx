"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  BookOpen,
  BrainCircuit,
  CheckCircle2,
  Cpu,
  MessageSquareHeart,
  RefreshCw,
  ShieldCheck,
  TrendingDown,
  Users,
} from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";
import {
  ChurnCustomerRow,
  DriftReport,
  ModelPerfData,
  OverviewData,
  PriorityPredItem,
  RagEvalRow,
  RegistryData,
  SentimentHistory,
  UnifiedInsight,
} from "@/components/intelligence/types";
import { apiRequest } from "@/lib/api";
import { formatStatusLabel, toFriendlyError } from "@/lib/format";

type TabKey =
  | "overview"
  | "churn"
  | "sentiment"
  | "priority"
  | "models"
  | "mlops"
  | "rag"
  | "insights";

const TABS: { key: TabKey; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { key: "overview", label: "Overview", icon: Activity },
  { key: "churn", label: "Customer Churn", icon: TrendingDown },
  { key: "sentiment", label: "Sentiment", icon: MessageSquareHeart },
  { key: "priority", label: "Ticket Priority", icon: AlertTriangle },
  { key: "models", label: "Model Performance", icon: BarChart3 },
  { key: "mlops", label: "MLOps & Drift", icon: Cpu },
  { key: "rag", label: "RAG Evaluation", icon: BookOpen },
  { key: "insights", label: "Customer Insights", icon: Users },
];

const PIE_COLORS = ["#0f766e", "#64748b", "#d97706", "#dc2626"];

function riskTone(risk: string): "green" | "amber" | "red" | "neutral" {
  const k = risk.toLowerCase();
  if (k === "high" || k === "critical") return "red";
  if (k === "medium" || k === "urgent") return "amber";
  if (k === "low") return "green";
  return "neutral";
}

function sentimentTone(sent: string): "green" | "amber" | "red" | "neutral" {
  const k = sent.toLowerCase();
  if (k === "positive" || k === "satisfaction") return "green";
  if (k === "negative" || k === "anger") return "red";
  if (k === "frustration" || k === "medium") return "amber";
  return "neutral";
}

export default function IntelligencePage() {
  const [tab, setTab] = useState<TabKey>("overview");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [churnData, setChurnData] = useState<{ customers: ChurnCustomerRow[]; distribution: { bucket: string; count: number }[] } | null>(null);
  const [sentimentHist, setSentimentHist] = useState<SentimentHistory | null>(null);
  const [prioData, setPrioData] = useState<{ distribution: { name: string; value: number }[]; recent: PriorityPredItem[] } | null>(null);
  const [perfData, setPerfData] = useState<ModelPerfData | null>(null);
  const [registry, setRegistry] = useState<RegistryData | null>(null);
  const [driftReports, setDriftReports] = useState<DriftReport[]>([]);
  const [ragRuns, setRagRuns] = useState<RagEvalRow[]>([]);
  const [selectedCustId, setSelectedCustId] = useState<number>(0);
  const [unified, setUnified] = useState<UnifiedInsight | null>(null);

  // Live analyzers
  const [sentInput, setSentInput] = useState("I have been waiting for my order for 5 days. Nobody is helping me.");
  const [sentResult, setSentResult] = useState<Record<string, unknown> | null>(null);

  const [tktMsg, setTktMsg] = useState("Money deducted twice for order ORD-1002 and no refund received!");
  const [tktOrderStatus, setTktOrderStatus] = useState("delayed");
  const [tktRefundStatus, setTktRefundStatus] = useState("stuck");
  const [tktDelay, setTktDelay] = useState(5);
  const [tktComplaints, setTktComplaints] = useState(2);
  const [tktValue, setTktValue] = useState(3499);
  const [tktResult, setTktResult] = useState<Record<string, unknown> | null>(null);

  const loadAll = useCallback(async () => {
    setError("");
    try {
      const [ov, ch, sh, pr, pf, reg, dr, rg] = await Promise.all([
        apiRequest<OverviewData>("/api/v1/intelligence/overview"),
        apiRequest<{ customers: ChurnCustomerRow[]; distribution: { bucket: string; count: number }[] }>("/api/v1/intelligence/churn/customers"),
        apiRequest<SentimentHistory>("/api/v1/intelligence/sentiment/history"),
        apiRequest<{ distribution: { name: string; value: number }[]; recent: PriorityPredItem[] }>("/api/v1/intelligence/tickets/predictions"),
        apiRequest<ModelPerfData>("/api/v1/intelligence/models/performance"),
        apiRequest<RegistryData>("/api/v1/intelligence/models/registry"),
        apiRequest<DriftReport[]>("/api/v1/intelligence/drift/reports"),
        apiRequest<RagEvalRow[]>("/api/v1/intelligence/rag/evaluations"),
      ]);
      setOverview(ov);
      setChurnData(ch);
      setSentimentHist(sh);
      setPrioData(pr);
      setPerfData(pf);
      setRegistry(reg);
      setDriftReports(dr);
      setRagRuns(rg);
      if (ch.customers.length > 0) {
        setSelectedCustId((prev) => prev || ch.customers[0].customer_id);
      }
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't load customer intelligence data right now."));
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!selectedCustId) return;
    apiRequest<UnifiedInsight>(`/api/v1/intelligence/customers/${selectedCustId}/insights`)
      .then(setUnified)
      .catch(() => setUnified(null));
  }, [selectedCustId]);

  async function runAction(label: string, fn: () => Promise<string>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const msg = await fn();
      setNotice(msg);
      await loadAll();
      if (selectedCustId) {
        const u = await apiRequest<UnifiedInsight>(`/api/v1/intelligence/customers/${selectedCustId}/insights`).catch(() => null);
        setUnified(u);
      }
    } catch (err) {
      setError(toFriendlyError(err, `Failed to ${label}.`));
    } finally {
      setBusy(false);
    }
  }

  const latestRagByCfg = Array.from(
    ragRuns.reduce((map, row) => {
      if (!map.has(row.config_name)) map.set(row.config_name, row);
      return map;
    }, new Map<string, RagEvalRow>()).values()
  );

  const isAdmin = Boolean(overview?.is_platform_admin || registry?.is_platform_admin);

  return (
    <SaaSShell
      title="Customer Intelligence"
      subtitle="Churn prediction, multilingual sentiment, ticket priority triage, model monitoring & RAG evaluation"
    >
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface)] p-1">
          {TABS.map((t) => {
            const Icon = t.icon;
            const active = tab === t.key;
            return (
              <button
                key={t.key}
                type="button"
                onClick={() => setTab(t.key)}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                  active
                    ? "bg-[var(--accent)] text-white"
                    : "text-[var(--ink-muted)] hover:bg-[var(--surface-muted)] hover:text-[var(--ink)]"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {t.label}
              </button>
            );
          })}
        </div>
        <Button variant="outline" className="text-xs" onClick={() => loadAll()} disabled={busy}>
          <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
          Refresh
        </Button>
      </div>

      {overview?.dataset_notice && (
        <div className="mb-4 rounded-md border border-amber-600/25 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-800 dark:bg-amber-950/30 dark:text-amber-300">
          <strong className="font-semibold">Experimental Models Notice:</strong> {overview.dataset_notice}
        </div>
      )}
      {error && (
        <div className="mb-4 rounded-md border border-red-600/25 bg-red-50 px-3.5 py-2.5 text-xs text-red-700 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </div>
      )}
      {notice && (
        <div className="mb-4 flex items-center gap-2 rounded-md border border-emerald-600/25 bg-emerald-50 px-3.5 py-2.5 text-xs text-emerald-700 dark:bg-emerald-950/30 dark:text-emerald-300">
          <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
          {notice}
        </div>
      )}

      {tab === "overview" && (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Total Customers</p>
              <p className="mt-2 text-2xl font-semibold tabular-nums">{overview?.total_customers ?? 0}</p>
              <p className="mt-1 text-xs text-[var(--ink-muted)]">{overview?.tenant_name || "Workspace"}</p>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">High-Risk Churn Customers</p>
              <p className="mt-2 text-2xl font-semibold tabular-nums text-red-600 dark:text-red-400">
                {overview?.high_risk_customers ?? 0}
              </p>
              <p className="mt-1 text-xs text-[var(--ink-muted)]">
                {overview?.model_snapshots.churn
                  ? `ROC-AUC ${overview.model_snapshots.churn.test_roc_auc} (experimental)`
                  : "Train model to enable"}
              </p>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Critical / Urgent Tickets</p>
              <p className="mt-2 text-2xl font-semibold tabular-nums text-amber-600 dark:text-amber-400">
                {overview?.critical_tickets ?? 0}
              </p>
              <p className="mt-1 text-xs text-[var(--ink-muted)]">
                {overview?.model_snapshots.ticket_priority
                  ? `Macro-F1 ${overview.model_snapshots.ticket_priority.test_macro_f1} (experimental)`
                  : "Train model to enable"}
              </p>
            </Card>
            <Card>
              <p className="text-xs text-[var(--ink-muted)]">Model Drift Status</p>
              <div className="mt-2">
                <Badge tone={overview?.active_drift_alert ? "red" : "green"}>
                  {overview?.active_drift_alert ? "Drift Alert Active" : "Stable / No Drift"}
                </Badge>
              </div>
              <p className="mt-2 text-xs text-[var(--ink-muted)]">
                {overview?.latest_rag_eval
                  ? `RAG Recall@3: ${overview.latest_rag_eval.recall_at_k} (${overview.latest_rag_eval.num_cases} cases)`
                  : "Run RAG evaluation"}
              </p>
            </Card>
          </div>

          <div className="grid gap-5 lg:grid-cols-2">
            <Card>
              <h3 className="mb-3 text-sm font-semibold">Churn Probability Distribution</h3>
              {churnData && churnData.distribution.some((b) => b.count > 0) ? (
                <div className="h-56">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={churnData.distribution}>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.12} vertical={false} />
                      <XAxis dataKey="bucket" tick={{ fontSize: 11 }} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Bar dataKey="count" fill="#0f766e" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <EmptyState
                  title="No churn scores logged yet"
                  description="Open Customer Churn and click Score All Customers to generate SHAP-explained predictions."
                />
              )}
            </Card>

            <Card>
              <h3 className="mb-3 text-sm font-semibold">Sentiment Distribution</h3>
              {sentimentHist && sentimentHist.sentiment_breakdown.length > 0 ? (
                <div className="h-56">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie data={sentimentHist.sentiment_breakdown} dataKey="value" nameKey="name" outerRadius={78} label>
                        {sentimentHist.sentiment_breakdown.map((entry, idx) => (
                          <Cell key={entry.name} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <EmptyState
                  title="No sentiment predictions yet"
                  description="Use the Sentiment tab to analyze English, Hinglish, or Hindi customer messages."
                />
              )}
            </Card>
          </div>
        </div>
      )}

      {tab === "churn" && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold">Customer Churn Risk &amp; SHAP Explanations</h2>
              <p className="text-xs text-[var(--ink-muted)]">
                Probability-based scores computed from purchase recency, delays, refunds, complaints, and sentiment.
              </p>
            </div>
            <Button
              variant="primary"
              className="text-xs"
              disabled={busy}
              onClick={() =>
                runAction("score customers", async () => {
                  const res = await apiRequest<{ scored_count: number }>("/api/v1/intelligence/churn/score-all", {
                    method: "POST",
                  });
                  return `Scored ${res.scored_count} customers with SHAP explanations.`;
                })
              }
            >
              <BrainCircuit className="h-3.5 w-3.5" />
              Score All Customers
            </Button>
          </div>

          <Card className="overflow-x-auto p-0">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[var(--border)] bg-[var(--surface-muted)] uppercase text-[var(--ink-muted)]">
                <tr>
                  <th className="px-4 py-3">Customer</th>
                  <th className="px-4 py-3">Probability</th>
                  <th className="px-4 py-3">Risk</th>
                  <th className="px-4 py-3">Top SHAP Reasons</th>
                  <th className="px-4 py-3">Retention Action</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {(churnData?.customers || []).map((c) => (
                  <tr key={c.customer_id}>
                    <td className="px-4 py-3">
                      <div className="font-medium">{c.name}</div>
                      <div className="text-[11px] text-[var(--ink-muted)]">{c.phone}</div>
                    </td>
                    <td className="px-4 py-3 font-mono tabular-nums">
                      {c.churn_probability !== null ? `${Math.round(c.churn_probability * 100)}%` : "—"}
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={riskTone(c.risk_category)}>{formatStatusLabel(c.risk_category)}</Badge>
                    </td>
                    <td className="px-4 py-3 max-w-xs">
                      {c.reasons.length === 0 ? (
                        <span className="text-[var(--ink-muted)]">Not scored yet</span>
                      ) : (
                        <ul className="space-y-0.5 text-[11px] text-[var(--ink-muted)]">
                          {c.reasons.slice(0, 3).map((r) => (
                            <li key={r.feature}>• {r.reason}</li>
                          ))}
                        </ul>
                      )}
                    </td>
                    <td className="px-4 py-3 max-w-xs text-[11px] text-[var(--ink-muted)]">
                      {c.recommended_action || "—"}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <Button
                        variant="outline"
                        className="px-2.5 py-1 text-xs"
                        disabled={busy}
                        onClick={() =>
                          runAction("score customer", async () => {
                            const r = await apiRequest<{ churn_probability: number; risk_category: string }>(
                              `/api/v1/intelligence/churn/predict/${c.customer_id}`,
                              { method: "POST" }
                            );
                            return `${c.name}: ${Math.round(r.churn_probability * 100)}% (${r.risk_category} risk).`;
                          })
                        }
                      >
                        Score
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </div>
      )}

      {tab === "sentiment" && (
        <div className="grid gap-5 lg:grid-cols-2">
          <Card>
            <h3 className="mb-1 text-sm font-semibold">Live Multilingual Sentiment &amp; Emotion Analyzer</h3>
            <p className="mb-3 text-xs text-[var(--ink-muted)]">
              Supports English, Hinglish, and Devanagari Hindi. Probabilistic scores — sarcasm can affect accuracy.
            </p>
            <textarea
              rows={3}
              value={sentInput}
              onChange={(e) => setSentInput(e.target.value)}
              className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg)] p-3 text-xs focus:border-[var(--accent)] focus:outline-none"
            />
            <div className="mt-3">
              <Button
                variant="primary"
                className="text-xs"
                disabled={busy || !sentInput.trim()}
                onClick={() =>
                  runAction("analyze sentiment", async () => {
                    const res = await apiRequest<Record<string, unknown>>("/api/v1/intelligence/sentiment/analyze", {
                      method: "POST",
                      body: JSON.stringify({ text: sentInput, source_type: "manual" }),
                    });
                    setSentResult(res);
                    return `Analyzed (${String(res.engine)}): ${String(res.sentiment)} / ${String(res.emotion)}.`;
                  })
                }
              >
                Analyze Message
              </Button>
            </div>
            {sentResult && (
              <div className="mt-4 space-y-2 rounded-md border border-[var(--border)] bg-[var(--surface-muted)] p-3 text-xs">
                <div className="flex flex-wrap gap-2">
                  <Badge tone={sentimentTone(String(sentResult.sentiment))}>Sentiment: {String(sentResult.sentiment)}</Badge>
                  <Badge tone={sentimentTone(String(sentResult.emotion))}>Emotion: {String(sentResult.emotion)}</Badge>
                  <Badge tone={riskTone(String(sentResult.urgency))}>Urgency: {String(sentResult.urgency)}</Badge>
                  <Badge tone="neutral">Confidence: {Math.round(Number(sentResult.confidence || 0) * 100)}%</Badge>
                </div>
                <p className="text-[11px] text-[var(--ink-muted)]">
                  Engine: {String(sentResult.engine)} · Model: {String(sentResult.model_version)}
                </p>
              </div>
            )}
          </Card>

          <Card>
            <h3 className="mb-3 text-sm font-semibold">Recent Sentiment Logs</h3>
            {!sentimentHist || sentimentHist.recent.length === 0 ? (
              <EmptyState title="No logged analyses yet" description="Run a message check to start logging sentiment trends." />
            ) : (
              <div className="max-h-72 space-y-2 overflow-y-auto">
                {sentimentHist.recent.slice(0, 12).map((r) => (
                  <div key={r.id} className="rounded-md border border-[var(--border)] p-2.5 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex gap-1.5">
                        <Badge tone={sentimentTone(r.sentiment)}>{r.sentiment}</Badge>
                        <Badge tone="neutral">{r.emotion}</Badge>
                        <Badge tone={riskTone(r.urgency)}>{r.urgency}</Badge>
                      </div>
                      <span className="font-mono text-[11px] text-[var(--ink-muted)]">
                        {Math.round(r.confidence * 100)}%
                      </span>
                    </div>
                    <p className="mt-1.5 text-[11px] text-[var(--ink-muted)]">{r.text_preview}</p>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}

      {tab === "priority" && (
        <div className="grid gap-5 lg:grid-cols-2">
          <Card>
            <h3 className="mb-1 text-sm font-semibold">ML Ticket Priority Triage</h3>
            <p className="mb-3 text-xs text-[var(--ink-muted)]">
              Assists support staff — Critical tickets trigger an escalation alert for immediate human review.
            </p>
            <div className="space-y-3 text-xs">
              <textarea
                rows={3}
                value={tktMsg}
                onChange={(e) => setTktMsg(e.target.value)}
                className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg)] p-2.5 text-xs"
              />
              <div className="grid gap-2 sm:grid-cols-2">
                <select
                  value={tktOrderStatus}
                  onChange={(e) => setTktOrderStatus(e.target.value)}
                  className="rounded-md border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 py-2"
                >
                  <option value="processing">Order: Processing</option>
                  <option value="in_transit">Order: In Transit</option>
                  <option value="delayed">Order: Delayed</option>
                  <option value="delivered">Order: Delivered</option>
                  <option value="cancelled">Order: Cancelled</option>
                </select>
                <select
                  value={tktRefundStatus}
                  onChange={(e) => setTktRefundStatus(e.target.value)}
                  className="rounded-md border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 py-2"
                >
                  <option value="none">Refund: None</option>
                  <option value="pending_approval">Refund: Pending Approval</option>
                  <option value="stuck">Refund: Stuck</option>
                  <option value="approved">Refund: Approved</option>
                  <option value="rejected">Refund: Rejected</option>
                </select>
              </div>
              <div className="grid gap-2 sm:grid-cols-3">
                <label>
                  Delay (days)
                  <Input type="number" min={0} value={tktDelay} onChange={(e) => setTktDelay(Number(e.target.value))} />
                </label>
                <label>
                  Prev Complaints
                  <Input type="number" min={0} value={tktComplaints} onChange={(e) => setTktComplaints(Number(e.target.value))} />
                </label>
                <label>
                  Order Value (Rs.)
                  <Input type="number" min={0} value={tktValue} onChange={(e) => setTktValue(Number(e.target.value))} />
                </label>
              </div>
              <Button
                variant="primary"
                className="text-xs"
                disabled={busy}
                onClick={() =>
                  runAction("predict priority", async () => {
                    const res = await apiRequest<Record<string, unknown>>("/api/v1/intelligence/tickets/predict-priority", {
                      method: "POST",
                      body: JSON.stringify({
                        message_text: tktMsg,
                        order_status: tktOrderStatus,
                        refund_status: tktRefundStatus,
                        delivery_delay_days: tktDelay,
                        previous_complaints: tktComplaints,
                        order_value: tktValue,
                      }),
                    });
                    setTktResult(res);
                    return `Suggested priority: ${String(res.predicted_priority).toUpperCase()}.`;
                  })
                }
              >
                Predict Priority
              </Button>
            </div>
            {tktResult && (
              <div className="mt-4 space-y-2 rounded-md border border-[var(--border)] bg-[var(--surface-muted)] p-3 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={riskTone(String(tktResult.predicted_priority))}>
                    Priority: {String(tktResult.predicted_priority).toUpperCase()}
                  </Badge>
                  <Badge tone="neutral">Confidence: {Math.round(Number(tktResult.confidence || 0) * 100)}%</Badge>
                  {Boolean(tktResult.escalate_recommended) && <Badge tone="red">Escalate to Human Now</Badge>}
                </div>
                <p className="text-[11px] text-[var(--ink-muted)]">{String(tktResult.human_note || "")}</p>
              </div>
            )}
          </Card>

          <Card>
            <h3 className="mb-3 text-sm font-semibold">Recent Priority Predictions</h3>
            {!prioData || prioData.recent.length === 0 ? (
              <EmptyState title="No priority predictions yet" description="Run a prediction to populate triage analytics." />
            ) : (
              <div className="max-h-80 space-y-2 overflow-y-auto">
                {prioData.recent.slice(0, 12).map((p) => (
                  <div key={p.id} className="flex items-center justify-between rounded-md border border-[var(--border)] p-2.5 text-xs">
                    <div>
                      <Badge tone={riskTone(p.predicted_priority)}>{p.predicted_priority.toUpperCase()}</Badge>
                      {p.escalate_recommended && (
                        <span className="ml-2 text-[11px] font-medium text-red-600 dark:text-red-400">Escalation flagged</span>
                      )}
                      <div className="mt-1 text-[11px] text-[var(--ink-muted)]">
                        Model {p.model_version} · {p.dataset_source}
                      </div>
                    </div>
                    <span className="font-mono">{Math.round(p.confidence * 100)}%</span>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}

      {tab === "models" && (
        <div className="space-y-6">
          {perfData?.churn && (
            <Card>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-semibold">Churn Model Comparison (Holdout &amp; 5-Fold CV)</h3>
                  <p className="text-xs text-[var(--ink-muted)]">
                    Winner: <strong>{perfData.churn.winner_model}</strong> · Source: {perfData.churn.dataset_source} ·
                    Holdout ROC-AUC: {String(perfData.churn.holdout_test_metrics.roc_auc)} · PR-AUC: {String(perfData.churn.holdout_test_metrics.pr_auc)} · F1: {String(perfData.churn.holdout_test_metrics.f1)}
                  </p>
                </div>
                <Badge tone="amber">Experimental Synthetic</Badge>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[var(--border)] bg-[var(--surface-muted)] text-[var(--ink-muted)]">
                    <tr>
                      <th className="px-3 py-2">Model</th>
                      <th className="px-3 py-2">CV ROC-AUC</th>
                      <th className="px-3 py-2">Val ROC-AUC</th>
                      <th className="px-3 py-2">Val PR-AUC</th>
                      <th className="px-3 py-2">Val F1</th>
                      <th className="px-3 py-2">Brier</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]">
                    {Object.entries(perfData.churn.comparison).map(([name, info]) => (
                      <tr key={name}>
                        <td className="px-3 py-2 font-medium">{name}</td>
                        <td className="px-3 py-2 font-mono">{info.cv_roc_auc}</td>
                        <td className="px-3 py-2 font-mono">{String(info.val_metrics.roc_auc)}</td>
                        <td className="px-3 py-2 font-mono">{String(info.val_metrics.pr_auc)}</td>
                        <td className="px-3 py-2 font-mono">{String(info.val_metrics.f1)}</td>
                        <td className="px-3 py-2 font-mono">{String(info.val_metrics.brier_score)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}

          {perfData?.ticket_priority && (
            <div className="grid gap-5 lg:grid-cols-2">
              <Card>
                <h3 className="mb-2 text-sm font-semibold">Ticket Priority Holdout Metrics</h3>
                <p className="mb-3 text-xs text-[var(--ink-muted)]">
                  Winner: <strong>{perfData.ticket_priority.winner_model}</strong> · Macro-F1:{" "}
                  {perfData.ticket_priority.holdout_test_metrics.macro_f1} · Critical Recall:{" "}
                  {perfData.ticket_priority.holdout_test_metrics.critical_recall}
                </p>
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[var(--border)] bg-[var(--surface-muted)] text-[var(--ink-muted)]">
                    <tr>
                      <th className="px-3 py-2">Class</th>
                      <th className="px-3 py-2">Precision</th>
                      <th className="px-3 py-2">Recall</th>
                      <th className="px-3 py-2">F1</th>
                      <th className="px-3 py-2">Support</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]">
                    {Object.entries(perfData.ticket_priority.holdout_test_metrics.per_class).map(([cls, m]) => (
                      <tr key={cls}>
                        <td className="px-3 py-2 font-medium capitalize">{cls}</td>
                        <td className="px-3 py-2 font-mono">{m.precision}</td>
                        <td className="px-3 py-2 font-mono">{m.recall}</td>
                        <td className="px-3 py-2 font-mono">{m.f1}</td>
                        <td className="px-3 py-2 font-mono">{m.support}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>

              <Card>
                <h3 className="mb-3 text-sm font-semibold">Confusion Matrix (Rows=True, Cols=Predicted)</h3>
                <table className="w-full text-center font-mono text-xs">
                  <thead>
                    <tr className="border-b border-[var(--border)] text-[var(--ink-muted)]">
                      <th className="py-2 text-left">True \ Pred</th>
                      {perfData.ticket_priority.holdout_test_metrics.confusion_matrix_labels.map((lbl) => (
                        <th key={lbl} className="py-2 capitalize">{lbl}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]">
                    {perfData.ticket_priority.holdout_test_metrics.confusion_matrix.map((row, rIdx) => (
                      <tr key={rIdx}>
                        <td className="py-2 text-left font-sans font-medium capitalize">
                          {perfData.ticket_priority?.holdout_test_metrics.confusion_matrix_labels[rIdx]}
                        </td>
                        {row.map((val, cIdx) => (
                          <td
                            key={cIdx}
                            className={`py-2 ${rIdx === cIdx ? "bg-[var(--accent-soft)] font-semibold text-[var(--accent)]" : ""}`}
                          >
                            {val}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            </div>
          )}

          {perfData?.sentiment && (
            <Card>
              <h3 className="mb-1 text-sm font-semibold">Multilingual Sentiment Evaluation ({perfData.sentiment.num_samples} samples)</h3>
              <p className="mb-3 text-xs text-[var(--ink-muted)]">
                Engine: {perfData.sentiment.engine} · Model: {perfData.sentiment.model_version} · Accuracy: {perfData.sentiment.sentiment_accuracy} · Macro-F1: {perfData.sentiment.sentiment_macro_f1}
              </p>
              <div className="grid gap-3 sm:grid-cols-3 text-xs">
                {Object.entries(perfData.sentiment.per_language).map(([bucket, stats]) => (
                  <div key={bucket} className="rounded-md border border-[var(--border)] p-3">
                    <div className="font-medium capitalize">{bucket.replace("_", " ")}</div>
                    <div className="mt-1 font-mono text-[var(--ink-muted)]">
                      n={stats.count} · acc={stats.accuracy} · F1={stats.macro_f1}
                    </div>
                  </div>
                ))}
              </div>
              <p className="mt-2 text-[11px] text-[var(--ink-muted)]">{perfData.sentiment.disclaimer}</p>
              {perfData.sentiment.engine === "transformer" && perfData.sentiment.sentiment_accuracy < 0.7 && (
                <div className="mt-2 rounded-md border border-amber-600/25 bg-amber-50 px-3 py-2 text-[11px] text-amber-800 dark:bg-amber-950/30 dark:text-amber-300">
                  Domain-shift caveat: this review-distilled zero-shot model underperforms on neutral customer-support queries. Review misclassifications or fine-tune on support tickets before relying on it for automated routing.
                </div>
              )}
            </Card>
          )}
        </div>
      )}

      {tab === "mlops" && (
        <div className="space-y-6">
          <Card>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold">Model Registry &amp; Approval Gate</h3>
                <p className="text-xs text-[var(--ink-muted)]">
                  Retrained models register as <strong>candidate</strong> and never replace production without explicit Platform Admin approval.
                </p>
              </div>
              {isAdmin && (
                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="outline"
                    className="text-xs"
                    disabled={busy}
                    onClick={() =>
                      runAction("retrain churn", async () => {
                        const r = await apiRequest<{ message: string }>("/api/v1/intelligence/retrain/churn", { method: "POST" });
                        return r.message;
                      })
                    }
                  >
                    Train Churn Candidate
                  </Button>
                  <Button
                    variant="outline"
                    className="text-xs"
                    disabled={busy}
                    onClick={() =>
                      runAction("retrain priority", async () => {
                        const r = await apiRequest<{ message: string }>("/api/v1/intelligence/retrain/ticket_priority", { method: "POST" });
                        return r.message;
                      })
                    }
                  >
                    Train Priority Candidate
                  </Button>
                </div>
              )}
            </div>
            {!registry || registry.models.length === 0 ? (
              <EmptyState title="No registered models yet" description="Platform Admin can train a candidate model to register it here." />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[var(--border)] bg-[var(--surface-muted)] text-[var(--ink-muted)]">
                    <tr>
                      <th className="px-3 py-2">Task / Model</th>
                      <th className="px-3 py-2">Version</th>
                      <th className="px-3 py-2">Status</th>
                      <th className="px-3 py-2">MLflow Run</th>
                      <th className="px-3 py-2">Approved By</th>
                      {isAdmin && <th className="px-3 py-2 text-right">Controls</th>}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]">
                    {registry.models.map((m) => (
                      <tr key={m.id}>
                        <td className="px-3 py-2 font-medium">{m.task_name} · {m.model_name}</td>
                        <td className="px-3 py-2 font-mono">{m.version}</td>
                        <td className="px-3 py-2">
                          <Badge tone={m.status === "production" ? "green" : m.status === "candidate" ? "amber" : "neutral"}>
                            {m.status}
                          </Badge>
                        </td>
                        <td className="px-3 py-2 font-mono text-[11px] text-[var(--ink-muted)]">
                          {m.mlflow_run_id ? m.mlflow_run_id.slice(0, 12) : "—"}
                        </td>
                        <td className="px-3 py-2 text-[var(--ink-muted)]">{m.approved_by || "Pending"}</td>
                        {isAdmin && (
                          <td className="px-3 py-2 text-right">
                            <div className="inline-flex gap-1.5">
                              {m.status !== "production" && (
                                <Button
                                  variant="primary"
                                  className="px-2.5 py-1 text-[11px]"
                                  disabled={busy}
                                  onClick={() =>
                                    runAction("promote model", async () => {
                                      const r = await apiRequest<{ message: string }>(`/api/v1/intelligence/models/${m.id}/promote`, {
                                        method: "POST",
                                        body: JSON.stringify({ approval_note: "Approved via Intelligence MLOps console" }),
                                      });
                                      return r.message;
                                    })
                                  }
                                >
                                  Approve &amp; Promote
                                </Button>
                              )}
                              {m.status !== "archived" && (
                                <Button
                                  variant="outline"
                                  className="px-2.5 py-1 text-[11px]"
                                  disabled={busy}
                                  onClick={() =>
                                    runAction("archive model", async () => {
                                      const r = await apiRequest<{ message: string }>(`/api/v1/intelligence/models/${m.id}/archive`, {
                                        method: "POST",
                                      });
                                      return r.message;
                                    })
                                  }
                                >
                                  Archive
                                </Button>
                              )}
                            </div>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <Card>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold">Data Drift Monitoring (PSI &amp; KS-Test)</h3>
                <p className="text-xs text-[var(--ink-muted)]">Detects distribution shift between training baseline and live predictions.</p>
              </div>
              {isAdmin && (
                <div className="flex gap-2">
                  <Button
                    variant="outline"
                    className="text-xs"
                    disabled={busy}
                    onClick={() =>
                      runAction("drift check", async () => {
                        const r = await apiRequest<{ overall_drift_detected: boolean; drift_share: number }>("/api/v1/intelligence/drift/check", {
                          method: "POST",
                          body: JSON.stringify({ simulate_shift: false }),
                        });
                        return `Drift check complete: ${r.overall_drift_detected ? "DRIFT DETECTED" : "Stable"} (${Math.round(r.drift_share * 100)}% features).`;
                      })
                    }
                  >
                    Run Live Drift Check
                  </Button>
                  <Button
                    variant="outline"
                    className="text-xs"
                    disabled={busy}
                    onClick={() =>
                      runAction("simulate drift", async () => {
                        const r = await apiRequest<{ overall_drift_detected: boolean; drift_share: number }>("/api/v1/intelligence/drift/check", {
                          method: "POST",
                          body: JSON.stringify({ simulate_shift: true }),
                        });
                        return `Simulated shift check: ${r.overall_drift_detected ? "DRIFT ALERT TRIGGERED" : "No drift"} (${Math.round(r.drift_share * 100)}% features).`;
                      })
                    }
                  >
                    Simulate Shift
                  </Button>
                </div>
              )}
            </div>
            {driftReports.length === 0 ? (
              <EmptyState title="No drift reports yet" description="Run a drift check (Platform Admin) to inspect feature PSI & KS-test scores." />
            ) : (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <Badge tone={driftReports[0].overall_drift_detected ? "red" : "green"}>
                    {driftReports[0].overall_drift_detected ? "Drift Detected" : "Healthy"}
                  </Badge>
                  <span className="text-[var(--ink-muted)]">
                    Engine: {driftReports[0].report_engine} · Drifted Share: {Math.round(driftReports[0].drift_share * 100)}%
                  </span>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-[var(--border)] bg-[var(--surface-muted)] text-[var(--ink-muted)]">
                      <tr>
                        <th className="px-3 py-2">Feature</th>
                        <th className="px-3 py-2">PSI</th>
                        <th className="px-3 py-2">KS Stat</th>
                        <th className="px-3 py-2">Ref Mean</th>
                        <th className="px-3 py-2">Cur Mean</th>
                        <th className="px-3 py-2">Severity</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border)]">
                      {Object.entries(driftReports[0].feature_drifts).map(([feat, st]) => (
                        <tr key={feat}>
                          <td className="px-3 py-2 font-mono">{feat}</td>
                          <td className="px-3 py-2 font-mono">{st.psi}</td>
                          <td className="px-3 py-2 font-mono">{st.ks_stat}</td>
                          <td className="px-3 py-2 font-mono">{st.ref_mean}</td>
                          <td className="px-3 py-2 font-mono">{st.cur_mean}</td>
                          <td className="px-3 py-2">
                            <Badge tone={st.severity === "high" ? "red" : st.severity === "moderate" ? "amber" : "green"}>
                              {st.severity}
                            </Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </Card>
        </div>
      )}

      {tab === "rag" && (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold">Advanced RAG Retrieval &amp; Grounding Evaluation</h2>
              <p className="text-xs text-[var(--ink-muted)]">
                Compares 4 retrieval pipelines across Precision@3, Recall@3, MRR, NDCG@3, Faithfulness, and Answer Relevancy (28 bilingual benchmark cases; theoretical max P@3 is 0.3333 with 1 gold doc per query).
              </p>
            </div>
            <Button
              variant="primary"
              className="text-xs"
              disabled={busy}
              onClick={() =>
                runAction("run RAG evaluation", async () => {
                  const res = await apiRequest<{ runs_recorded: number }>("/api/v1/intelligence/rag/evaluate", {
                    method: "POST",
                  });
                  return `Recorded ${res.runs_recorded} retrieval evaluation runs.`;
                })
              }
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              Run 4-Config Evaluation
            </Button>
          </div>

          {latestRagByCfg.length === 0 ? (
            <EmptyState
              title="No RAG evaluation runs stored yet"
              description="Click Run 4-Config Evaluation to compare BM25, Vector, Hybrid RRF, and Hybrid+Rerank."
            />
          ) : (
            <>
              <Card>
                <h3 className="mb-3 text-sm font-semibold">Config Comparison (Offline Deterministic RAGAS-Style Benchmark)</h3>
                <div className="h-72">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={latestRagByCfg}>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.12} vertical={false} />
                      <XAxis dataKey="config_name" tick={{ fontSize: 11 }} />
                      <YAxis domain={[0, 1]} tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Legend />
                      <Bar dataKey="recall_at_k" name="Recall@3" fill="#0f766e" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="mrr" name="MRR" fill="#0284c7" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="ndcg_at_k" name="NDCG@3" fill="#64748b" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="faithfulness" name="Faithfulness" fill="#d97706" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </Card>

              <Card className="overflow-x-auto p-0">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[var(--border)] bg-[var(--surface-muted)] text-[var(--ink-muted)]">
                    <tr>
                      <th className="px-3 py-2">Config</th>
                      <th className="px-3 py-2">P@3</th>
                      <th className="px-3 py-2">R@3</th>
                      <th className="px-3 py-2">MRR</th>
                      <th className="px-3 py-2">NDCG@3</th>
                      <th className="px-3 py-2">Ctx Prec</th>
                      <th className="px-3 py-2">Ctx Rec</th>
                      <th className="px-3 py-2">Faithfulness</th>
                      <th className="px-3 py-2">Relevancy</th>
                      <th className="px-3 py-2">Halluc. Risk</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)] font-mono">
                    {latestRagByCfg.map((r) => (
                      <tr key={r.id}>
                        <td className="px-3 py-2 font-sans font-medium">{r.config_name}</td>
                        <td className="px-3 py-2">{r.precision_at_k}</td>
                        <td className="px-3 py-2">{r.recall_at_k}</td>
                        <td className="px-3 py-2">{r.mrr}</td>
                        <td className="px-3 py-2">{r.ndcg_at_k}</td>
                        <td className="px-3 py-2">{r.context_precision}</td>
                        <td className="px-3 py-2">{r.context_recall}</td>
                        <td className="px-3 py-2">{r.faithfulness}</td>
                        <td className="px-3 py-2">{r.answer_relevancy}</td>
                        <td className="px-3 py-2">{r.hallucination_risk_rate}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            </>
          )}
        </div>
      )}

      {tab === "insights" && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-3">
            <label className="text-xs font-medium">Select Customer:</label>
            <select
              value={selectedCustId}
              onChange={(e) => setSelectedCustId(Number(e.target.value))}
              className="rounded-md border border-[var(--border-strong)] bg-[var(--surface)] px-3 py-2 text-xs"
            >
              {(churnData?.customers || []).map((c) => (
                <option key={c.customer_id} value={c.customer_id}>
                  {c.name} ({c.phone})
                </option>
              ))}
            </select>
            {unified && (
              <Link href={`/customers/${unified.customer.id}`}>
                <Button variant="outline" className="text-xs">Open Full Profile</Button>
              </Link>
            )}
          </div>

          {!unified ? (
            <EmptyState title="Select a customer" description="Unified churn, order delay, and ticket insights appear here." />
          ) : (
            <div className="grid gap-5 lg:grid-cols-3">
              <Card>
                <h3 className="text-sm font-semibold">{unified.customer.name}</h3>
                <p className="text-xs text-[var(--ink-muted)]">{unified.customer.phone} · {unified.customer.email}</p>
                <div className="mt-4 space-y-2 text-xs">
                  <div className="flex justify-between"><span>Total Orders</span><span className="font-mono font-semibold">{unified.order_summary.total_orders}</span></div>
                  <div className="flex justify-between"><span>Total Spend</span><span className="font-mono font-semibold">Rs. {unified.order_summary.total_spend.toFixed(0)}</span></div>
                  <div className="flex justify-between"><span>Delayed Shipments</span><span className="font-mono font-semibold">{unified.order_summary.delayed_shipments}</span></div>
                  <div className="flex justify-between"><span>Cancelled Orders</span><span className="font-mono font-semibold">{unified.order_summary.cancelled_orders}</span></div>
                </div>
              </Card>
              <Card>
                <h3 className="mb-2 text-sm font-semibold">Latest Churn Assessment</h3>
                {unified.latest_churn ? (
                  <div className="space-y-2 text-xs">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-2xl font-semibold">{Math.round(unified.latest_churn.churn_probability * 100)}%</span>
                      <Badge tone={riskTone(unified.latest_churn.risk_category)}>
                        {formatStatusLabel(unified.latest_churn.risk_category)} Risk
                      </Badge>
                    </div>
                    <ul className="space-y-1 text-[11px] text-[var(--ink-muted)]">
                      {unified.latest_churn.reasons.map((r, i) => (
                        <li key={i}>• {r.reason}</li>
                      ))}
                    </ul>
                    <p className="border-t border-[var(--border)] pt-2 text-[11px]">{unified.latest_churn.recommended_action}</p>
                  </div>
                ) : (
                  <p className="text-xs text-[var(--ink-muted)]">Not scored yet — visit Customer Churn tab.</p>
                )}
              </Card>
              <Card>
                <h3 className="mb-2 text-sm font-semibold">Linked Support Tickets ({unified.tickets.length})</h3>
                {unified.tickets.length === 0 ? (
                  <p className="text-xs text-[var(--ink-muted)]">No open or historical tickets.</p>
                ) : (
                  <div className="space-y-2 text-xs">
                    {unified.tickets.map((t) => (
                      <Link key={t.id} href={`/tickets/${t.id}`} className="block rounded-md border border-[var(--border)] p-2.5 hover:bg-[var(--surface-muted)]">
                        <div className="flex items-center justify-between">
                          <span className="font-mono font-medium">{t.ticket_number}</span>
                          <Badge tone={riskTone(t.priority)}>{t.priority}</Badge>
                        </div>
                        <p className="mt-1 truncate text-[11px] text-[var(--ink-muted)]">{t.subject}</p>
                      </Link>
                    ))}
                  </div>
                )}
              </Card>
            </div>
          )}
        </div>
      )}
    </SaaSShell>
  );
}
