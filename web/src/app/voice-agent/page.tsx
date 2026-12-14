"use client";

import React, { useEffect, useState } from "react";
import { Bot, Play, Save } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, Input } from "@/components/ui";
import { apiRequest } from "@/lib/api";

interface AgentSettings {
  business_name: string;
  agent_name: string;
  greeting_en: string;
  greeting_hi: string;
  voice_provider: string;
  voice_id: string;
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
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load agent settings."));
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
      setError(err instanceof Error ? err.message : "Failed to save configuration.");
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
      setError(err instanceof Error ? err.message : "Simulator call failed.");
    } finally {
      setSimBusy(false);
    }
  }

  return (
    <SaaSShell
      title="AI Voice Agent Studio"
      subtitle="Configure multilingual greetings, LLM/voice providers, calling hours, and test the 7-agent workflow."
    >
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

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <div className="mb-4 flex items-center gap-2">
            <Bot className="h-5 w-5 text-blue-600" />
            <h3 className="text-base font-semibold">Tenant Agent Persona & Compliance</h3>
          </div>
          {!cfg ? (
            <p className="text-sm text-slate-500">Loading settings...</p>
          ) : (
            <form onSubmit={handleSave} className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium">Business Display Name</label>
                  <Input
                    value={cfg.business_name}
                    onChange={(e) => setCfg({ ...cfg, business_name: e.target.value })}
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Agent Name</label>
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
                  <label className="mb-1 block text-xs font-medium">Calling Window Start (IST)</label>
                  <Input
                    value={cfg.calling_hours_start}
                    onChange={(e) => setCfg({ ...cfg, calling_hours_start: e.target.value })}
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Calling Window End (IST)</label>
                  <Input
                    value={cfg.calling_hours_end}
                    onChange={(e) => setCfg({ ...cfg, calling_hours_end: e.target.value })}
                  />
                </div>
              </div>
              <label className="flex items-center gap-2 text-xs font-medium">
                <input
                  type="checkbox"
                  checked={cfg.require_recording_consent}
                  onChange={(e) => setCfg({ ...cfg, require_recording_consent: e.target.checked })}
                />
                Require call recording & AI disclosure consent
              </label>
              <Button type="submit" variant="primary" disabled={saving}>
                <Save className="h-4 w-4" />
                {saving ? "Saving..." : "Save Configuration"}
              </Button>
            </form>
          )}
        </Card>

        <Card>
          <div className="mb-4 flex items-center justify-between">
            <h3 className="text-base font-semibold">Live 7-Agent Conversation Sandbox</h3>
            <Badge tone="blue">Supervisor + 6 Specialists</Badge>
          </div>
          <form onSubmit={handleSimulate} className="space-y-3">
            <Input
              placeholder="Caller Phone (+919876543210)"
              value={simPhone}
              onChange={(e) => setSimPhone(e.target.value)}
            />
            <textarea
              rows={3}
              className="w-full rounded-lg border border-slate-300 bg-white p-3 text-sm dark:border-slate-700 dark:bg-slate-950"
              value={simMsg}
              onChange={(e) => setSimMsg(e.target.value)}
              placeholder="Try: Can you deliver ORD-1001 in 3 days? | Is SonicPods good quality? | Return ORD-1002"
            />
            <Button type="submit" variant="primary" disabled={simBusy}>
              <Play className="h-4 w-4" />
              {simBusy ? "Running LangGraph..." : "Run Multi-Agent Turn"}
            </Button>
          </form>

          {simReply && (
            <div className="mt-4 space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm dark:border-slate-800 dark:bg-slate-950/60">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="blue">Agent: {simReply.agent}</Badge>
                <Badge tone="neutral">Intent: {simReply.intent}</Badge>
                {simReply.requires_human_approval && <Badge tone="amber">HITL Approval</Badge>}
                {simReply.handoff_required && <Badge tone="red">Handoff</Badge>}
              </div>
              <p className="font-medium text-slate-900 dark:text-slate-100">{simReply.reply}</p>
              {simReply.tool_results.length > 0 && (
                <div className="border-t border-slate-200 pt-2 text-xs text-slate-500 dark:border-slate-800">
                  <strong>Verified Tool Evidence:</strong> {simReply.tool_results.join(" | ")}
                </div>
              )}
            </div>
          )}
        </Card>
      </div>
    </SaaSShell>
  );
}
