"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { formatLanguageLabel, formatSpecialistLabel, formatStatusLabel, toFriendlyError } from "@/lib/format";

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
      .catch((err) => setError(toFriendlyError(err, "We couldn't load this conversation. Please try again.")))
      .finally(() => setLoading(false));
  }, [params.callSid]);

  return (
    <SaaSShell
      title={call ? `Call ${call.call_sid}` : "Call Transcript"}
      subtitle={call ? `${formatStatusLabel(call.direction)} · ${call.from_number} → ${call.to_number}` : "Conversation replay"}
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
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Loading transcript...</Card>
      ) : error || !call ? (
        <EmptyState title="Call record not found" description={error || "No matching call transcript."} />
      ) : (
        <div className="space-y-6">
          <Card className="grid gap-4 md:grid-cols-4">
            <div>
              <p className="text-xs text-[var(--ink-muted)]">Outcome</p>
              <div className="mt-1">
                <Badge tone={call.handoff_required ? "amber" : "green"}>{formatStatusLabel(call.status)}</Badge>
              </div>
            </div>
            <div>
              <p className="text-xs text-[var(--ink-muted)]">Call Length</p>
              <p className="mt-1 font-semibold">{call.duration_seconds}s</p>
            </div>
            <div>
              <p className="text-xs text-[var(--ink-muted)]">Language</p>
              <p className="mt-1 font-semibold">{formatLanguageLabel(call.language)}</p>
            </div>
            <div>
              <p className="text-xs text-[var(--ink-muted)]">Handled By</p>
              <p className="mt-1 font-semibold">
                {call.handoff_required ? "Transferred to Team" : "Resolved by Assistant"}
              </p>
            </div>
          </Card>

          <Card>
            <h3 className="mb-2 text-base font-semibold">Call Summary</h3>
            <p className="text-sm text-[var(--ink-muted)] ">
              {call.summary || "Summary will appear once the call finishes."}
            </p>
          </Card>

          <Card>
            <h3 className="mb-4 text-base font-semibold">Conversation Transcript</h3>
            {call.transcripts.length === 0 ? (
              <p className="text-sm text-[var(--ink-muted)]">No conversation messages recorded.</p>
            ) : (
              <div className="space-y-3">
                {call.transcripts.map((t) => (
                  <div
                    key={t.id}
                    className={`rounded-md border p-3.5 ${
                      t.speaker === "customer"
                        ? "border-[var(--border)] bg-[var(--surface-muted)]  "
                        : "border-[var(--accent)]/30 bg-[var(--accent)]/5"
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs text-[var(--ink-muted)]">
                      <span className="font-semibold text-[var(--ink)]">
                        {t.speaker === "customer" ? "Customer" : formatSpecialistLabel(t.agent_name)}
                      </span>
                      <span>
                        {formatLanguageLabel(t.language)}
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
