"use client";

import React, { useEffect, useState } from "react";
import { Play, Save } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, Input } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { formatIntentLabel, formatSpecialistLabel, toFriendlyError } from "@/lib/format";

interface AgentSettings {
  business_name: string;
  agent_name: string;
  greeting_en: string;
  greeting_hi: string;
  voice_provider: string;
  voice_id: string;
  inbound_phone_number?: string;
  llm_provider: string;
  llm_model: string;
  supported_languages: string;
  calling_hours_start: string;
  calling_hours_end: string;
  timezone: string;
  require_recording_consent: boolean;
}

interface SimulatorResult {
  call_sid: string;
  agent: string;
  intent: string;
  language: string;
  reply: string;
  requires_human_approval: boolean;
  handoff_required: boolean;
  tool_results: string[];
  confidence?: number;
  latency_ms?: number;
}

export default function VoiceAgentPage() {
  const [cfg, setCfg] = useState<AgentSettings | null>(null);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const [simPhone, setSimPhone] = useState("+919876543210");
  const [simMsg, setSimMsg] = useState("Where is my product right now for ORD-1001?");
  const [simSid, setSimSid] = useState("");
  const [simReply, setSimReply] = useState<SimulatorResult | null>(null);
  const [simBusy, setSimBusy] = useState(false);

  useEffect(() => {
    apiRequest<AgentSettings>("/api/settings/agent")
      .then(setCfg)
      .catch((err) => setError(toFriendlyError(err, "We couldn't load your assistant settings.")));
  }, []);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!cfg) return;
    setSaving(true);
    setNotice("");
    setError("");
    try {
      const res = await apiRequest<{ message: string }>("/api/settings/agent", {
        method: "PUT",
        body: JSON.stringify(cfg),
      });
      setNotice(res.message);
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't save your assistant settings."));
    } finally {
      setSaving(false);
    }
  }

  async function handleSimulate(e: React.FormEvent) {
    e.preventDefault();
    setSimBusy(true);
    setError("");
    try {
      const res = await apiRequest<SimulatorResult>("/api/simulator/turn", {
        method: "POST",
        body: JSON.stringify({ call_sid: simSid, caller_phone: simPhone, message: simMsg }),
      });
      setSimSid(res.call_sid);
      setSimReply(res);
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't complete this test conversation. Please try again."));
    } finally {
      setSimBusy(false);
    }
  }

  return (
    <SaaSShell
      title="Phone Assistant Setup"
      subtitle="Customize greetings, business calling hours, phone numbers, and preview customer replies."
    >
      {notice && (
        <div className="mb-4 rounded-md border border-emerald-600/30 bg-emerald-500/10 p-3 text-xs text-emerald-700 dark:text-emerald-300">
          {notice}
        </div>
      )}
      {error && (
        <div className="mb-4 rounded-md border border-red-500/35 bg-red-500/10 p-3 text-xs text-red-600 dark:text-red-400">
          {error}
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <div className="mb-4 border-b border-[var(--border)] pb-3">
            <h3 className="text-sm font-semibold">Greetings &amp; Calling Rules</h3>
            <p className="text-xs text-[var(--ink-muted)]">Store greetings, phone line, and business calling window</p>
          </div>
          {!cfg ? (
            <p className="text-xs text-[var(--ink-muted)]">Loading assistant settings...</p>
          ) : (
            <form onSubmit={handleSave} className="space-y-3.5">
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium">Business Display Name</label>
                  <Input
                    value={cfg.business_name}
                    onChange={(e) => setCfg({ ...cfg, business_name: e.target.value })}
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Assistant Name</label>
                  <Input
                    value={cfg.agent_name}
                    onChange={(e) => setCfg({ ...cfg, agent_name: e.target.value })}
                  />
                </div>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">English Greeting</label>
                <Input
                  value={cfg.greeting_en}
                  onChange={(e) => setCfg({ ...cfg, greeting_en: e.target.value })}
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Hindi / Hinglish Greeting</label>
                <Input
                  value={cfg.greeting_hi}
                  onChange={(e) => setCfg({ ...cfg, greeting_hi: e.target.value })}
                />
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium">Support Phone Number</label>
                  <Input
                    placeholder="+15551234567"
                    className="font-mono text-xs"
                    value={cfg.inbound_phone_number ?? ""}
                    onChange={(e) => setCfg({ ...cfg, inbound_phone_number: e.target.value })}
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Voice Style ID</label>
                  <Input
                    className="font-mono text-xs"
                    value={cfg.voice_id}
                    onChange={(e) => setCfg({ ...cfg, voice_id: e.target.value })}
                  />
                </div>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium">Calling Hours Start (IST)</label>
                  <Input
                    value={cfg.calling_hours_start}
                    onChange={(e) => setCfg({ ...cfg, calling_hours_start: e.target.value })}
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Calling Hours End (IST)</label>
                  <Input
                    value={cfg.calling_hours_end}
                    onChange={(e) => setCfg({ ...cfg, calling_hours_end: e.target.value })}
                  />
                </div>
              </div>
              <label className="flex items-center gap-2 text-xs text-[var(--ink-muted)]">
                <input
                  type="checkbox"
                  checked={cfg.require_recording_consent}
                  onChange={(e) => setCfg({ ...cfg, require_recording_consent: e.target.checked })}
                />
                Announce call recording &amp; AI assistance at the start of each call
              </label>
              <Button type="submit" variant="primary" disabled={saving}>
                <Save className="h-3.5 w-3.5" />
                {saving ? "Saving..." : "Save Settings"}
              </Button>
            </form>
          )}
        </Card>

        <Card>
            <div className="mb-4 flex items-center justify-between border-b border-[var(--border)] pb-3">
              <div>
                <h3 className="text-sm font-semibold">Test Assistant Replies</h3>
                <p className="text-xs text-[var(--ink-muted)]">Preview how your assistant answers using real store records</p>
              </div>
              <Badge tone="neutral">Live Store Data</Badge>
            </div>
          <form onSubmit={handleSimulate} className="space-y-3">
            <Input
              placeholder="Customer Phone (+919876543210)"
              value={simPhone}
              onChange={(e) => setSimPhone(e.target.value)}
              className="font-mono text-xs"
            />
            <textarea
              rows={3}
              className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg)] p-3 text-sm text-[var(--ink)] placeholder:text-[var(--ink-muted)] focus:border-[var(--accent)] focus:outline-none"
              value={simMsg}
              onChange={(e) => setSimMsg(e.target.value)}
              placeholder="Try: Can you deliver ORD-1001 in 3 days? | Is SonicPods good quality? | Return ORD-1002"
            />
            <Button type="submit" variant="default" disabled={simBusy}>
              <Play className="h-3.5 w-3.5" />
              {simBusy ? "Testing reply..." : "Test Customer Question"}
            </Button>
          </form>

          {simReply && (
            <div className="mt-4 space-y-3 rounded-md border border-[var(--border)] bg-[var(--bg)] p-4 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="blue">{formatSpecialistLabel(simReply.agent)}</Badge>
                <Badge tone="neutral">{formatIntentLabel(simReply.intent)}</Badge>
                {simReply.requires_human_approval && <Badge tone="amber">Manager Approval Needed</Badge>}
                {simReply.handoff_required && <Badge tone="red">Transferred to Team</Badge>}
              </div>
              <p className="text-xs leading-relaxed text-[var(--ink)]">{simReply.reply}</p>
              {simReply.tool_results.length > 0 && (
                <div className="border-t border-[var(--border)] pt-2 text-[11px] text-[var(--ink-muted)]">
                  <span className="font-medium text-[var(--ink)]">Store records checked:</span>{" "}
                  {simReply.tool_results.join(" | ")}
                </div>
              )}
            </div>
          )}
        </Card>
      </div>
    </SaaSShell>
  );
}
