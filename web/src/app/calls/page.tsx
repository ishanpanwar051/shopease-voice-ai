"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { PhoneCall } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState } from "@/components/ui";
import { apiRequest } from "@/lib/api";

interface CallRow {
  id: number;
  call_sid: string;
  direction: string;
  from_number: string;
  to_number: string;
  status: string;
  duration_seconds: number;
  resolved_by_ai: boolean;
  handoff_required: boolean;
  language: string;
  summary: string;
  started_at: string | null;
}

export default function CallsHistoryPage() {
  const [calls, setCalls] = useState<CallRow[]>([]);
  const [direction, setDirection] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadCalls = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = direction ? `?direction=${direction}` : "";
      const data = await apiRequest<CallRow[]>(`/api/calls${qs}`);
      setCalls(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load call history.");
    } finally {
      setLoading(false);
    }
  }, [direction]);

  useEffect(() => {
    loadCalls();
  }, [loadCalls]);

  return (
    <SaaSShell
      title="Call History & Logs"
      subtitle="Search inbound/outbound customer calls, AI resolution outcomes, durations, and transcripts."
    >
      <div className="mb-5 flex items-center justify-between gap-3">
        <select
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900"
          value={direction}
          onChange={(e) => setDirection(e.target.value)}
        >
          <option value="">All directions</option>
          <option value="inbound">Inbound</option>
          <option value="outbound">Outbound</option>
        </select>
        <Link href="/live-calls">
          <Button variant="primary">Open Live Monitor</Button>
        </Link>
      </div>

      {error && (
        <Card className="mb-4 border-red-200 bg-red-50 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </Card>
      )}

      {loading ? (
        <Card className="py-12 text-center text-sm text-slate-500">Loading call history...</Card>
      ) : calls.length === 0 ? (
        <EmptyState
          title="No recorded calls yet"
          description="Incoming Twilio calls or simulator runs appear here with transcripts and AI summaries."
        />
      ) : (
        <Card className="overflow-x-auto p-0">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950/60">
              <tr>
                <th className="px-4 py-3">Call SID</th>
                <th className="px-4 py-3">Direction & Numbers</th>
                <th className="px-4 py-3">Duration</th>
                <th className="px-4 py-3">Resolution</th>
                <th className="px-4 py-3">Summary</th>
                <th className="px-4 py-3 text-right">Transcript</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {calls.map((c) => (
                <tr key={c.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                  <td className="px-4 py-3 font-mono text-xs text-blue-600">
                    <Link href={`/calls/${c.call_sid}`} className="inline-flex items-center gap-1.5">
                      <PhoneCall className="h-3.5 w-3.5" />
                      {c.call_sid}
                    </Link>
                  </td>
                  <td className="px-4 py-3">
                    <Badge tone="blue">{c.direction}</Badge>
                    <p className="mt-1 text-xs text-slate-500">
                      {c.from_number} → {c.to_number}
                    </p>
                  </td>
                  <td className="px-4 py-3">{c.duration_seconds}s</td>
                  <td className="px-4 py-3">
                    <Badge tone={c.handoff_required ? "amber" : "green"}>
                      {c.handoff_required ? "Escalated" : c.status}
                    </Badge>
                  </td>
                  <td className="px-4 py-3 max-w-xs truncate text-xs text-slate-600 dark:text-slate-300">
                    {c.summary || "Transcript stored"}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Link href={`/calls/${c.call_sid}`}>
                      <Button variant="outline" className="px-3 py-1 text-xs">
                        Transcript
                      </Button>
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </SaaSShell>
  );
}
