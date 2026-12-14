"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Cpu, Database, RefreshCw, Server } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card } from "@/components/ui";
import { apiRequest } from "@/lib/api";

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
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadMetrics = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await apiRequest<InfraSnapshot>("/api/v1/infra/metrics");
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to fetch infrastructure metrics.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadMetrics();
    const timer = window.setInterval(loadMetrics, 10000);
    return () => window.clearInterval(timer);
  }, [loadMetrics]);

  return (
    <SaaSShell
      title="Infrastructure & Observability"
      subtitle="Live runtime HTTP telemetry, PostgreSQL pool & slow-query metrics, Redis circuit health, and tenant quotas."
    >
      <div className="mb-4 flex items-center justify-between">
        <span className="text-xs text-slate-500">
          Prometheus scrape endpoint: <code>/metrics</code> · Readiness probe: <code>/health/ready</code>
        </span>
        <Button variant="outline" className="px-3 py-1.5 text-xs" onClick={loadMetrics}>
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </Button>
      </div>

      {error && (
        <Card className="mb-4 border-red-200 bg-red-50 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </Card>
      )}

      {!data ? (
        <Card className="py-12 text-center text-sm text-slate-500">Loading infrastructure telemetry...</Card>
      ) : (
        <div className="space-y-6">
          <div className="grid gap-4 md:grid-cols-4">
            <Card>
              <p className="text-xs text-slate-500">HTTP Requests (Worker)</p>
              <p className="mt-1 text-2xl font-bold">{data.runtime.http_requests_total}</p>
              <p className="text-xs text-slate-500">5xx Rate: {data.runtime.http_error_rate_pct}%</p>
            </Card>
            <Card>
              <p className="text-xs text-slate-500">LLM Tokens Consumed</p>
              <p className="mt-1 text-2xl font-bold">{data.runtime.llm_tokens_total}</p>
              <p className="text-xs text-slate-500">Provider failures: {data.runtime.llm_failures_total}</p>
            </Card>
            <Card>
              <p className="text-xs text-slate-500">Voice Pipeline Failures</p>
              <p className="mt-1 text-2xl font-bold">{data.runtime.voice_failures_total}</p>
              <p className="text-xs text-slate-500">
                Active calls: {data.quotas.tenant_active_voice_calls} / {data.quotas.tenant_max_concurrent_calls}
              </p>
            </Card>
            <Card>
              <p className="text-xs text-slate-500">Slow Queries (&gt;= {data.database.slow_query_threshold_ms}ms)</p>
              <p className="mt-1 text-2xl font-bold">{data.database.slow_queries_observed}</p>
              <p className="text-xs text-slate-500">Timeout: {data.database.statement_timeout_ms}ms</p>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-3">
            <Card>
              <div className="mb-3 flex items-center gap-2">
                <Database className="h-4 w-4 text-blue-600" />
                <h3 className="text-base font-semibold">Database & Replication</h3>
              </div>
              <div className="space-y-2 text-sm">
                <div className="flex justify-between">
                  <span className="text-slate-500">Read Replica</span>
                  <Badge tone={data.database.read_replica_configured ? "green" : "neutral"}>
                    {data.database.read_replica_configured ? "Dedicated Replica" : "Primary Fallback"}
                  </Badge>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-500">PgBouncer Pool</span>
                  <Badge tone={data.database.use_pgbouncer ? "green" : "neutral"}>
                    {data.database.use_pgbouncer ? "Enabled" : "SQLAlchemy Pool"}
                  </Badge>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-500">Pool Size</span>
                  <span className="font-medium">{data.database.pool_size}</span>
                </div>
              </div>
            </Card>

            <Card>
              <div className="mb-3 flex items-center gap-2">
                <Server className="h-4 w-4 text-emerald-600" />
                <h3 className="text-base font-semibold">Redis & Stampede Cache</h3>
              </div>
              <div className="space-y-2 text-sm">
                <div className="flex justify-between">
                  <span className="text-slate-500">Backend</span>
                  <Badge tone={data.redis_cache.backend === "redis" ? "green" : "amber"}>
                    {data.redis_cache.backend}
                  </Badge>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-500">Circuit Breaker</span>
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
                <div className="flex justify-between">
                  <span className="text-slate-500">Hits / Misses</span>
                  <span className="font-medium">
                    {data.redis_cache.cache_hits} / {data.redis_cache.cache_misses}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-500">Stampede Locks</span>
                  <span className="font-medium">{data.redis_cache.stampede_locks}</span>
                </div>
              </div>
            </Card>

            <Card>
              <div className="mb-3 flex items-center gap-2">
                <Cpu className="h-4 w-4 text-purple-600" />
                <h3 className="text-base font-semibold">Tenant AI & Voice Quotas</h3>
              </div>
              <div className="space-y-2 text-sm">
                <div className="flex justify-between">
                  <span className="text-slate-500">AI RPM Limit</span>
                  <span className="font-medium">{data.quotas.tenant_ai_rpm_limit} req/min</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-500">Daily Token Budget</span>
                  <span className="font-medium">{data.quotas.tenant_daily_token_budget}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-500">Concurrent Call Cap</span>
                  <span className="font-medium">{data.quotas.tenant_max_concurrent_calls} lines</span>
                </div>
              </div>
            </Card>
          </div>
        </div>
      )}
    </SaaSShell>
  );
}
