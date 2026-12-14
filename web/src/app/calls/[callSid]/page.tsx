"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState } from "@/components/ui";
import { apiRequest } from "@/lib/api";

interface CallDetail {
  call_sid: string;
  direction: string;
  from_number: string;
  to_number: string;
  status: string;
  duration_seconds: number;
  resolved_by_ai: boolean;
  handoff_required: boolean;
  handoff_reason: string;
  language: string;
  summary: string;
  started_at: string | null;
  transcripts: {
    id: number;
    speaker: string;
    agent_name: string;
    text: string;
    language: string;
    confidence: number;
    created_at: string | null;
  }[];
}

export default function CallDetailPage() {
  const params = useParams<{ callSid: string }>();
  const [call, setCall] = useState<CallDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    apiRequest<CallDetail>(`/api/calls/${params.callSid}`)
      .then(setCall)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to fetch transcript."))
      .finally(() => setLoading(false));
  }, [params.callSid]);

  return (
    <SaaSShell
      title={call ? `Call ${call.call_sid}` : "Call Transcript"}
      subtitle={call ? `${call.direction} · ${call.from_number} → ${call.to_number}` : "Conversation replay"}
    >
      <div className="mb-4">
        <Link href="/calls">
          <Button variant="outline" className="px-3 py-1.5 text-xs">
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Call History
          </Button>
        </Link>
      </div>

      {loading ? (
        <Card className="py-12 text-center text-sm text-slate-500">Loading transcript...</Card>
      ) : error || !call ? (
        <EmptyState title="Call record not found" description={error || "No matching call transcript."} />
      ) : (
        <div className="space-y-6">
          <Card className="grid gap-4 md:grid-cols-4">
            <div>
              <p className="text-xs text-slate-500">Status</p>
              <div className="mt-1">
                <Badge tone={call.handoff_required ? "amber" : "green"}>{call.status}</Badge>
              </div>
            </div>
            <div>
              <p className="text-xs text-slate-500">Duration</p>
              <p className="mt-1 font-semibold">{call.duration_seconds}s</p>
            </div>
            <div>
              <p className="text-xs text-slate-500">Language</p>
              <p className="mt-1 font-semibold">{call.language}</p>
            </div>
            <div>
              <p className="text-xs text-slate-500">Resolution</p>
              <p className="mt-1 font-semibold">
                {call.handoff_required ? "Human Handoff" : "AI Resolved"}
              </p>
            </div>
          </Card>

          <Card>
            <h3 className="mb-2 text-base font-semibold">AI Post-Call Summary</h3>
            <p className="text-sm text-slate-600 dark:text-slate-300">
              {call.summary || "Summary pending completion."}
            </p>
          </Card>

          <Card>
            <h3 className="mb-4 text-base font-semibold">Turn-by-Turn Transcript</h3>
            {call.transcripts.length === 0 ? (
              <p className="text-sm text-slate-500">No speech turns recorded.</p>
            ) : (
              <div className="space-y-3">
                {call.transcripts.map((t) => (
                  <div
                    key={t.id}
                    className={`rounded-lg border p-3.5 ${
                      t.speaker === "customer"
                        ? "border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-800/40"
                        : "border-blue-200 bg-blue-50/50 dark:border-blue-900/40 dark:bg-blue-950/20"
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs text-slate-500">
                      <span className="font-semibold uppercase text-slate-700 dark:text-slate-200">
                        {t.speaker === "customer" ? "Customer" : `AI (${t.agent_name})`}
                      </span>
                      <span>
                        {t.language} · conf {(t.confidence * 100).toFixed(0)}%
                      </span>
                    </div>
                    <p className="mt-1.5 text-sm">{t.text}</p>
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
