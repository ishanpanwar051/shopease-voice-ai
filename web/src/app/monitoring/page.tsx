"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw, ShieldAlert } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card } from "@/components/ui";
import { apiRequest, UserProfile } from "@/lib/api";
import { isPlatformAdminUser, toFriendlyError } from "@/lib/format";

interface InfraSnapshot {
  runtime: {
    http_requests_total: number;
    http_5xx_errors_total: number;
    http_error_rate_pct: number;
    llm_tokens_total: number;
    llm_failures_total: number;
    voice_failures_total: number;
  };
  database: {
    read_replica_configured: boolean;
    use_pgbouncer: boolean;
    pool_size: number;
    statement_timeout_ms: number;
    slow_query_threshold_ms: number;
    slow_queries_observed: number;
  };
  redis_cache: {
    backend: string;
    circuit_open: boolean;
    cache_hits: number;
    cache_misses: number;
    stampede_locks: number;
    redis_used_memory: string;
  };
  quotas: {
    tenant_ai_rpm_limit: number;
    tenant_daily_token_budget: number;
    tenant_max_concurrent_calls: number;
    tenant_active_voice_calls: number;
  };
}

export default function MonitoringPage() {
  const [data, setData] = useState<InfraSnapshot | null>(null);
  const [authorized, setAuthorized] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadMetrics = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const me = await apiRequest<UserProfile>("/auth/me");
      const allowed = isPlatformAdminUser(me.permissions, me.role);
      setAuthorized(allowed);
      if (!allowed) {
        setLoading(false);
        return;
      }
      const res = await apiRequest<InfraSnapshot>("/api/v1/infra/metrics");
      setData(res);
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't load system telemetry right now."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadMetrics();
  }, [loadMetrics]);

  useEffect(() => {
    if (authorized !== true) return;
    const timer = window.setInterval(loadMetrics, 10000);
    return () => window.clearInterval(timer);
  }, [authorized, loadMetrics]);

  return (
    <SaaSShell
      title="Platform Admin · System Telemetry"
      subtitle="Runtime HTTP latency & errors, database connection pools, cache circuit breakers, and AI quotas"
    >
      {authorized === false ? (
        <Card className="mx-auto max-w-lg py-10 text-center">
          <ShieldAlert className="mx-auto mb-3 h-8 w-8 text-amber-500" />
          <h2 className="text-base font-semibold">Platform Administrator Access Required</h2>
          <p className="mt-2 text-xs leading-relaxed text-[var(--ink-muted)]">
            Technical server health, database pools, cache statistics, and error rates are restricted to platform administrators. Store owners manage customer operations and support metrics from the Dashboard.
          </p>
          <div className="mt-5">
            <Link href="/dashboard">
              <Button variant="primary" className="text-xs">Return to Dashboard</Button>
            </Link>
          </div>
        </Card>
      ) : (
        <>
          <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
            <span className="font-mono text-xs text-[var(--ink-muted)]">
              GET /metrics · GET /health/ready · polling 10s (Platform Admin Only)
            </span>
            <Button variant="outline" className="text-xs" onClick={loadMetrics}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </Button>
          </div>

          {error && (
            <div className="mb-4 rounded-md border border-red-500/35 bg-red-500/10 p-3 text-xs text-red-600 dark:text-red-400">
              {error}
            </div>
          )}

          {!data ? (
            <Card className="py-12 text-center font-mono text-xs text-[var(--ink-muted)]">
              Loading telemetry...
            </Card>
          ) : (
            <div className="space-y-6">
              <div className="grid grid-cols-2 overflow-hidden rounded-md border border-[var(--border)] bg-[var(--surface)] md:grid-cols-4">
                <div className="border-b border-r border-[var(--border)] p-5 md:border-b-0">
                  <p className="font-mono text-[11px] uppercase tracking-wider text-[var(--ink-muted)]">
                    HTTP Requests
                  </p>
                  <p className="mt-2 font-mono text-2xl font-semibold tabular-nums">
                    {data.runtime.http_requests_total}
                  </p>
                  <p className="mt-1 font-mono text-[11px] text-[var(--ink-muted)]">
                    5xx rate {data.runtime.http_error_rate_pct}%
                  </p>
                </div>
                <div className="border-b border-[var(--border)] p-5 md:border-b-0 md:border-r">
                  <p className="font-mono text-[11px] uppercase tracking-wider text-[var(--ink-muted)]">
                    LLM Tokens
                  </p>
                  <p className="mt-2 font-mono text-2xl font-semibold tabular-nums">
                    {data.runtime.llm_tokens_total}
                  </p>
                  <p className="mt-1 font-mono text-[11px] text-[var(--ink-muted)]">
                    failures {data.runtime.llm_failures_total}
                  </p>
                </div>
                <div className="border-r border-[var(--border)] p-5">
                  <p className="font-mono text-[11px] uppercase tracking-wider text-[var(--ink-muted)]">
                    Voice Errors
                  </p>
                  <p className="mt-2 font-mono text-2xl font-semibold tabular-nums">
                    {data.runtime.voice_failures_total}
                  </p>
                  <p className="mt-1 font-mono text-[11px] text-[var(--ink-muted)]">
                    active {data.quotas.tenant_active_voice_calls} / {data.quotas.tenant_max_concurrent_calls} lines
                  </p>
                </div>
                <div className="p-5">
                  <p className="font-mono text-[11px] uppercase tracking-wider text-[var(--ink-muted)]">
                    Slow Queries
                  </p>
                  <p className="mt-2 font-mono text-2xl font-semibold tabular-nums">
                    {data.database.slow_queries_observed}
                  </p>
                  <p className="mt-1 font-mono text-[11px] text-[var(--ink-muted)]">
                    &gt;= {data.database.slow_query_threshold_ms}ms · cap {data.database.statement_timeout_ms}ms
                  </p>
                </div>
              </div>

              <div className="grid gap-5 lg:grid-cols-3">
                <Card>
                  <h3 className="font-mono text-[11px] uppercase tracking-wider text-[var(--ink-muted)]">
                    Database &amp; Replication
                  </h3>
                  <div className="mt-4 divide-y divide-[var(--border)] text-xs">
                    <div className="flex items-center justify-between py-2.5">
                      <span className="text-[var(--ink-muted)]">Read Replica</span>
                      <Badge tone={data.database.read_replica_configured ? "green" : "neutral"}>
                        {data.database.read_replica_configured ? "Dedicated Replica" : "Primary Fallback"}
                      </Badge>
                    </div>
                    <div className="flex items-center justify-between py-2.5">
                      <span className="text-[var(--ink-muted)]">PgBouncer Pool</span>
                      <Badge tone={data.database.use_pgbouncer ? "green" : "neutral"}>
                        {data.database.use_pgbouncer ? "Enabled" : "SQLAlchemy Pool"}
                      </Badge>
                    </div>
                    <div className="flex items-center justify-between py-2.5">
                      <span className="text-[var(--ink-muted)]">Pool Size</span>
                      <span className="font-mono font-medium">{data.database.pool_size}</span>
                    </div>
                  </div>
                </Card>

                <Card>
                  <h3 className="font-mono text-[11px] uppercase tracking-wider text-[var(--ink-muted)]">
                    Cache &amp; State Store
                  </h3>
                  <div className="mt-4 divide-y divide-[var(--border)] text-xs">
                    <div className="flex items-center justify-between py-2.5">
                      <span className="text-[var(--ink-muted)]">Backend</span>
                      <Badge tone={data.redis_cache.backend === "redis" ? "green" : "amber"}>
                        {data.redis_cache.backend}
                      </Badge>
                    </div>
                    <div className="flex items-center justify-between py-2.5">
                      <span className="text-[var(--ink-muted)]">Circuit Breaker</span>
                      <Badge
                        tone={
                          data.redis_cache.backend !== "redis"
                            ? "amber"
                            : data.redis_cache.circuit_open
                            ? "red"
                            : "green"
                        }
                      >
                        {data.redis_cache.backend !== "redis"
                          ? "Memory Fallback (Local Mode)"
                          : data.redis_cache.circuit_open
                          ? "Open (Cooldown)"
                          : "Closed (Healthy)"}
                      </Badge>
                    </div>
                    <div className="flex items-center justify-between py-2.5">
                      <span className="text-[var(--ink-muted)]">Hits / Misses</span>
                      <span className="font-mono font-medium">
                        {data.redis_cache.cache_hits} / {data.redis_cache.cache_misses}
                      </span>
                    </div>
                    <div className="flex items-center justify-between py-2.5">
                      <span className="text-[var(--ink-muted)]">Stampede Locks</span>
                      <span className="font-mono font-medium">{data.redis_cache.stampede_locks}</span>
                    </div>
                  </div>
                </Card>

                <Card>
                  <h3 className="font-mono text-[11px] uppercase tracking-wider text-[var(--ink-muted)]">
                    Tenant Fair-Share Quotas
                  </h3>
                  <div className="mt-4 divide-y divide-[var(--border)] text-xs">
                    <div className="flex items-center justify-between py-2.5">
                      <span className="text-[var(--ink-muted)]">AI RPM Limit</span>
                      <span className="font-mono font-medium">{data.quotas.tenant_ai_rpm_limit} req/min</span>
                    </div>
                    <div className="flex items-center justify-between py-2.5">
                      <span className="text-[var(--ink-muted)]">Daily Token Budget</span>
                      <span className="font-mono font-medium">{data.quotas.tenant_daily_token_budget}</span>
                    </div>
                    <div className="flex items-center justify-between py-2.5">
                      <span className="text-[var(--ink-muted)]">Concurrent Call Cap</span>
                      <span className="font-mono font-medium">{data.quotas.tenant_max_concurrent_calls} lines</span>
                    </div>
                  </div>
                </Card>
              </div>
            </div>
          )}
        </>
      )}
    </SaaSShell>
  );
}
