"use client";

import React, { useEffect, useState } from "react";
import { Plug, ShieldCheck } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Card } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { toFriendlyError } from "@/lib/format";

interface ProviderStatus {
  id: string;
  audience?: "merchant" | "admin";
  name: string;
  category: string;
  configured: boolean;
  mode: string;
  detail: string;
}

interface IntegrationsResponse {
  is_platform_admin?: boolean;
  providers: ProviderStatus[];
}

export default function IntegrationsPage() {
  const [providers, setProviders] = useState<ProviderStatus[]>([]);
  const [isPlatformAdmin, setIsPlatformAdmin] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    apiRequest<IntegrationsResponse>("/api/integrations")
      .then((res) => {
        setProviders(res.providers);
        setIsPlatformAdmin(Boolean(res.is_platform_admin));
      })
      .catch((err) => setError(toFriendlyError(err, "We couldn't check connected services right now.")))
      .finally(() => setLoading(false));
  }, []);

  const merchantServices = providers.filter((p) => (p.audience || "merchant") === "merchant");
  const adminServices = providers.filter((p) => p.audience === "admin");
  const coreUnconfigured = merchantServices.some(
    (p) => (p.id === "twilio" || p.id === "llm") && !p.configured
  );
  const optionalUnconfigured = merchantServices.some(
    (p) => p.id !== "twilio" && p.id !== "llm" && !p.configured
  );

  return (
    <SaaSShell
      title="Connected Services"
      subtitle="See which calling, voice, and store assistant connections are active for your workspace."
    >
      {error && (
        <Card className="mb-4 border-red-200 bg-red-50 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </Card>
      )}

      {!loading && coreUnconfigured && (
        <Card className="mb-5 border-amber-500/30 bg-amber-500/10 text-xs text-amber-800 dark:text-amber-300">
          Demo Mode – Your phone calling or AI assistant is currently running in demonstration mode. Complete setup on unconfigured channels to accept live phone calls.
        </Card>
      )}

      {!loading && !coreUnconfigured && optionalUnconfigured && (
        <Card className="mb-5 border-[var(--border)] bg-[var(--surface-muted)] text-xs text-[var(--ink-muted)]">
          Live phone calling is active. Optional channels marked Standard or Setup Required can be connected anytime for studio voice, streaming accuracy, or browser calling.
        </Card>
      )}

      {loading ? (
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Checking service status...</Card>
      ) : (
        <div className="space-y-8">
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {merchantServices.map((p) => (
              <Card key={p.id}>
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Plug className="h-4 w-4 text-[var(--accent)]" />
                    <div>
                      <h3 className="font-semibold">{p.name}</h3>
                      <p className="text-xs text-[var(--ink-muted)]">{p.category}</p>
                    </div>
                  </div>
                  <Badge tone={p.configured ? "green" : p.mode === "Setup Required" ? "amber" : "neutral"}>
                    {p.mode}
                  </Badge>
                </div>
                <p className="mt-3 text-xs leading-relaxed text-[var(--ink-muted)]">{p.detail}</p>
              </Card>
            ))}
          </div>

          {isPlatformAdmin && adminServices.length > 0 && (
            <div>
              <div className="mb-3 flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-[var(--accent)]" />
                <h2 className="text-sm font-semibold">Platform Backend Infrastructure (Admin Only)</h2>
              </div>
              <div className="grid gap-4 md:grid-cols-2">
                {adminServices.map((p) => (
                  <Card key={p.id}>
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <h3 className="font-semibold">{p.name}</h3>
                        <p className="text-xs text-[var(--ink-muted)]">{p.category}</p>
                      </div>
                      <Badge tone={p.configured ? "green" : "amber"}>{p.mode}</Badge>
                    </div>
                    <p className="mt-2 font-mono text-xs text-[var(--ink-muted)]">{p.detail}</p>
                  </Card>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </SaaSShell>
  );
}
