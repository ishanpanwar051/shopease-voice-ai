"use client";

import React, { useEffect, useState } from "react";
import { Plug } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Card } from "@/components/ui";
import { apiRequest } from "@/lib/api";

interface ProviderStatus {
  id: string;
  name: string;
  category: string;
  configured: boolean;
  mode: string;
  detail: string;
}

export default function IntegrationsPage() {
  const [providers, setProviders] = useState<ProviderStatus[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    apiRequest<{ providers: ProviderStatus[] }>("/api/integrations")
      .then((res) => setProviders(res.providers))
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to inspect integrations."))
      .finally(() => setLoading(false));
  }, []);

  return (
    <SaaSShell
      title="Integrations & Providers"
      subtitle="Modular telephony, STT, TTS, LLM, LiveKit WebRTC, Qdrant vector search, and Redis queue status."
    >
      {error && (
        <Card className="mb-4 border-red-200 bg-red-50 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </Card>
      )}

      {loading ? (
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Checking integration health...</Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {providers.map((p) => (
            <Card key={p.id}>
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Plug className="h-4 w-4 text-[var(--accent)]" />
                  <div>
                    <h3 className="font-semibold">{p.name}</h3>
                    <p className="text-xs text-[var(--ink-muted)]">{p.category}</p>
                  </div>
                </div>
                <Badge tone={p.configured ? "green" : "amber"}>
                  {p.configured ? "Connected" : "Fallback / Demo"}
                </Badge>
              </div>
              <p className="mt-3 text-sm font-medium">{p.mode}</p>
              <p className="mt-1 text-xs text-[var(--ink-muted)]">{p.detail}</p>
            </Card>
          ))}
        </div>
      )}
    </SaaSShell>
  );
}
