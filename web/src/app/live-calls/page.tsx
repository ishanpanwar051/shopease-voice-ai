"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { PhoneOutgoing, Radio, RefreshCw, UserCheck } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { formatRoleLabel, formatStatusLabel, formatLanguageLabel, toFriendlyError } from "@/lib/format";

interface LiveState {
  active_calls: {
    call_sid: string;
    direction: string;
    from_number: string;
    to_number: string;
    status: string;
    language: string;
    handoff_required: boolean;
    handoff_reason: string;
    summary: string;
    started_at: string | null;
  }[];
  agents: {
    member_id: number;
    user_id: string;
    name: string;
    role: string;
    is_available: boolean;
  }[];
}

interface LiveKitTokenRes {
  livekit_configured: boolean;
  mode: string;
  livekit_url: string;
  room_name: string;
  token: string;
  note: string;
}

export default function LiveCallsPage() {
  const [live, setLive] = useState<LiveState | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [phone, setPhone] = useState("+91");
  const [calling, setCalling] = useState(false);

  const [roomName, setRoomName] = useState("");
  const [lkResult, setLkResult] = useState<LiveKitTokenRes | null>(null);

  const loadLive = useCallback(async () => {
    setError("");
    try {
      const data = await apiRequest<LiveState>("/api/calls/live");
      setLive(data);
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't refresh live calls right now. Please try again."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadLive();
    const timer = window.setInterval(loadLive, 8000);
    return () => window.clearInterval(timer);
  }, [loadLive]);

  async function handleOutbound(e: React.FormEvent) {
    e.preventDefault();
    setCalling(true);
    setError("");
    setNotice("");
    try {
      const res = await apiRequest<{ call_sid?: string; message?: string }>("/voice/outgoing", {
        method: "POST",
        body: JSON.stringify({ to_number: phone }),
      });
      setNotice(`Outbound call started. Reference: ${res.call_sid || "queued"}`);
      await loadLive();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't place this call. Please check your phone connection and try again."));
    } finally {
      setCalling(false);
    }
  }

  async function handleLiveKitToken() {
    setError("");
    try {
      const res = await apiRequest<LiveKitTokenRes>("/api/voice/livekit-token", {
        method: "POST",
        body: JSON.stringify({ room_name: roomName }),
      });
      setLkResult(res);
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't open a browser voice session. Please try again."));
    }
  }

  return (
    <SaaSShell
      title="Live Calls"
      subtitle="Monitor ongoing customer calls, team transfers, agent availability, and browser calling."
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-xs text-[var(--ink-muted)]">
          <Radio className="h-4 w-4 text-emerald-500" />
          Updates automatically every 8 seconds
        </div>
        <Button variant="outline" className="px-3 py-1.5 text-xs" onClick={loadLive}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh Now
        </Button>
      </div>

      {notice && (
        <Card className="mb-4 border-emerald-200 bg-emerald-50 text-sm text-emerald-700 dark:border-emerald-900/50 dark:bg-emerald-950/30 dark:text-emerald-300">
          {notice}
        </Card>
      )}
      {error && (
        <Card className="mb-4 border-red-200 bg-red-50 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </Card>
      )}

      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        <Card>
          <div className="mb-3 flex items-center gap-2">
            <PhoneOutgoing className="h-4 w-4 text-[var(--accent)]" />
            <h3 className="text-base font-semibold">Place Outbound Support Call</h3>
          </div>
          <form onSubmit={handleOutbound} className="flex flex-wrap gap-2">
            <Input
              className="flex-1"
              required
              placeholder="+919876543210"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
            />
            <Button type="submit" variant="primary" disabled={calling}>
              {calling ? "Dialing..." : "Start Call"}
            </Button>
          </form>
        </Card>

        <Card>
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-base font-semibold">Browser Voice Session</h3>
            <Badge tone={lkResult?.livekit_configured ? "green" : "amber"}>
              {lkResult ? (lkResult.livekit_configured ? "Connected" : "Demo Mode") : "Web Calling"}
            </Badge>
          </div>
          <div className="flex flex-wrap gap-2">
            <Input
              className="flex-1"
              placeholder="Session name (optional)"
              value={roomName}
              onChange={(e) => setRoomName(e.target.value)}
            />
            <Button variant="outline" onClick={handleLiveKitToken}>
              Start Web Call
            </Button>
          </div>
          {lkResult && (
            <div className="mt-3 rounded-md bg-[var(--surface-muted)] p-3 text-xs">
              <p className="font-medium">
                {lkResult.livekit_configured
                  ? lkResult.note
                  : "Demo Mode – Browser voice calling is not enabled yet. Complete setup in Connected Services to start live web calls."}
              </p>
              <p className="mt-1 text-[var(--ink-muted)]">
                Session: {lkResult.room_name}
              </p>
            </div>
          )}
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <h3 className="mb-3 text-base font-semibold">Active &amp; Transferred Calls</h3>
          {loading ? (
            <p className="py-8 text-center text-sm text-[var(--ink-muted)]">Loading live calls...</p>
          ) : !live || live.active_calls.length === 0 ? (
            <EmptyState
              title="No active calls right now"
              description="Live incoming/outgoing calls and team transfers appear here in real time."
            />
          ) : (
            <div className="space-y-3">
              {live.active_calls.map((c) => (
                <div key={c.call_sid} className="rounded-md border border-[var(--border)] p-4 ">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <Link href={`/calls/${c.call_sid}`} className="font-mono text-sm font-semibold text-[var(--accent)]">
                      {c.call_sid}
                    </Link>
                    <div className="flex items-center gap-2">
                      <Badge tone={c.handoff_required ? "red" : "green"}>
                        {c.handoff_required ? "Needs Team Follow-Up" : formatStatusLabel(c.status)}
                      </Badge>
                      <Badge>{formatStatusLabel(c.direction)}</Badge>
                    </div>
                  </div>
                  <p className="mt-1 text-xs text-[var(--ink-muted)]">
                    From {c.from_number} to {c.to_number} · {formatLanguageLabel(c.language)}
                  </p>
                  {c.handoff_reason && (
                    <p className="mt-1 text-xs text-amber-700 dark:text-amber-400">{c.handoff_reason}</p>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card>
          <div className="mb-3 flex items-center gap-2">
            <UserCheck className="h-4 w-4 text-emerald-600" />
            <h3 className="text-base font-semibold">Support Team Availability</h3>
          </div>
          {!live || live.agents.length === 0 ? (
            <p className="text-sm text-[var(--ink-muted)]">No team members added yet.</p>
          ) : (
            <div className="space-y-2.5">
              {live.agents.map((a) => (
                <div
                  key={a.member_id}
                  className="flex items-center justify-between rounded-md border border-[var(--border)] px-3 py-2 text-sm "
                >
                  <div>
                    <p className="font-medium">{a.name}</p>
                    <p className="text-xs text-[var(--ink-muted)]">{formatRoleLabel(a.role)}</p>
                  </div>
                  <Badge tone={a.is_available ? "green" : "neutral"}>
                    {a.is_available ? "Available" : "Away"}
                  </Badge>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </SaaSShell>
  );
}
