"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { KeyRound, LogOut, Save, Settings, ShieldAlert, Smartphone } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, Input } from "@/components/ui";
import { apiRequest, logoutAllDevices, UserProfile } from "@/lib/api";

interface SessionItem {
  id: string;
  device_label: string;
  ip_address: string;
  is_current: boolean;
  is_revoked: boolean;
  last_seen_at: string | null;
}

interface LoginHistoryItem {
  id: number;
  ip_address: string;
  user_agent: string;
  success: boolean;
  suspicious: boolean;
  reason: string;
  created_at: string | null;
}

export default function SettingsPage() {
  const router = useRouter();
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [workspaceName, setWorkspaceName] = useState("");
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [history, setHistory] = useState<LoginHistoryItem[]>([]);
  const [mfaSecret, setMfaSecret] = useState("");
  const [mfaUri, setMfaUri] = useState("");
  const [mfaCode, setMfaCode] = useState("");
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const loadSecurity = useCallback(async () => {
    try {
      const [u, s, h] = await Promise.all([
        apiRequest<UserProfile>("/auth/me"),
        apiRequest<SessionItem[]>("/auth/sessions"),
        apiRequest<LoginHistoryItem[]>("/auth/login-history"),
      ]);
      setProfile(u);
      setWorkspaceName(u.tenant_name);
      setSessions(s);
      setHistory(h);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load settings.");
    }
  }, []);

  useEffect(() => {
    loadSecurity();
  }, [loadSecurity]);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setNotice("");
    setError("");
    try {
      const res = await apiRequest<{ message: string }>("/api/workspace", {
        method: "PATCH",
        body: JSON.stringify({ name: workspaceName }),
      });
      setNotice(res.message);
      await loadSecurity();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save workspace settings.");
    } finally {
      setSaving(false);
    }
  }

  async function handleSetupMfa() {
    setError("");
    try {
      const res = await apiRequest<{ secret: string; otpauth_uri: string }>("/auth/mfa/setup", {
        method: "POST",
      });
      setMfaSecret(res.secret);
      setMfaUri(res.otpauth_uri);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to setup MFA.");
    }
  }

  async function handleEnableMfa(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await apiRequest("/auth/mfa/verify", {
        method: "POST",
        body: JSON.stringify({ code: mfaCode }),
      });
      setMfaSecret("");
      setMfaUri("");
      setMfaCode("");
      setNotice("Two-Factor Authentication (TOTP) enabled.");
      await loadSecurity();
    } catch (err) {
      setError(err instanceof Error ? err.message : "MFA code invalid.");
    }
  }

  async function handleDisableMfa() {
    setError("");
    try {
      await apiRequest("/auth/mfa/disable", { method: "POST" });
      setNotice("MFA disabled.");
      await loadSecurity();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to disable MFA.");
    }
  }

  async function handleRevokeSession(id: string) {
    try {
      await apiRequest(`/auth/sessions/${id}`, { method: "DELETE" });
      await loadSecurity();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to revoke session.");
    }
  }

  async function handleLogoutAll() {
    try {
      await logoutAllDevices();
      router.push("/login");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to sign out all devices.");
    }
  }

  return (
    <SaaSShell
      title="Workspace & Security Settings"
      subtitle="Manage business profile, TOTP MFA, active device sessions, and login security alerts."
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

      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        <Card>
          <div className="mb-4 flex items-center gap-2">
            <Settings className="h-5 w-5 text-[var(--accent)]" />
            <h3 className="text-base font-semibold">Workspace Profile & Access</h3>
          </div>
          <form onSubmit={handleSave} className="space-y-3">
            <div>
              <label className="mb-1 block text-xs font-medium">Business Workspace Name</label>
              <Input required value={workspaceName} onChange={(e) => setWorkspaceName(e.target.value)} />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Tenant Workspace ID & Enterprise Role</label>
              <Input disabled value={profile ? `${profile.tenant_id} (${profile.role})` : ""} />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" variant="primary" disabled={saving || !workspaceName}>
                <Save className="h-4 w-4" />
                {saving ? "Saving..." : "Update Business Profile"}
              </Button>
              <Link href="/voice-agent">
                <Button type="button" variant="outline">AI Greetings & Hours</Button>
              </Link>
              <Link href="/team">
                <Button type="button" variant="outline">Team & Permissions</Button>
              </Link>
            </div>
          </form>
        </Card>

        <Card>
          <div className="mb-4 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <KeyRound className="h-5 w-5 text-[var(--accent)]" />
              <h3 className="text-base font-semibold">Multi-Factor Authentication (TOTP)</h3>
            </div>
            <Badge tone={profile?.mfa_enabled ? "green" : "amber"}>
              {profile?.mfa_enabled ? "MFA Enabled" : "Not Enabled"}
            </Badge>
          </div>
          {profile?.mfa_enabled ? (
            <div className="space-y-3 text-sm">
              <p className="text-[var(--ink-muted)] ">
                Authenticator TOTP protection is active on your account.
              </p>
              <Button variant="danger" onClick={handleDisableMfa}>
                Disable MFA
              </Button>
            </div>
          ) : mfaSecret ? (
            <form onSubmit={handleEnableMfa} className="space-y-3 text-xs">
              <p>Add this secret to Google Authenticator / 1Password:</p>
              <div className="rounded bg-[var(--surface-muted)] p-2 font-mono break-all ">{mfaSecret}</div>
              <p className="truncate text-[var(--ink-muted)]">{mfaUri}</p>
              <div className="flex gap-2">
                <Input
                  placeholder="Enter 6-digit code"
                  maxLength={6}
                  required
                  value={mfaCode}
                  onChange={(e) => setMfaCode(e.target.value)}
                />
                <Button type="submit" variant="primary">Verify</Button>
              </div>
            </form>
          ) : (
            <Button variant="outline" onClick={handleSetupMfa}>
              Setup Authenticator MFA
            </Button>
          )}
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <div className="mb-4 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Smartphone className="h-4 w-4 text-[var(--accent)]" />
              <h3 className="text-base font-semibold">Active Device Sessions ({sessions.length})</h3>
            </div>
            <Button variant="danger" className="px-3 py-1 text-xs" onClick={handleLogoutAll}>
              <LogOut className="h-3.5 w-3.5" />
              Sign Out All Devices
            </Button>
          </div>
          <div className="space-y-2.5">
            {sessions.map((s) => (
              <div key={s.id} className="flex items-center justify-between rounded-md border border-[var(--border)] p-3 text-xs ">
                <div>
                  <div className="font-semibold">
                    {s.device_label} {s.is_current && <Badge tone="blue">Current</Badge>}
                  </div>
                  <div className="text-[var(--ink-muted)]">IP: {s.ip_address || "local"}</div>
                </div>
                {s.is_revoked ? (
                  <Badge tone="red">Revoked</Badge>
                ) : (
                  <Button variant="outline" className="px-2.5 py-1 text-xs" onClick={() => handleRevokeSession(s.id)}>
                    Revoke
                  </Button>
                )}
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <div className="mb-4 flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-amber-600" />
            <h3 className="text-base font-semibold">Recent Login History</h3>
          </div>
          <div className="space-y-2 max-h-72 overflow-y-auto">
            {history.map((h) => (
              <div key={h.id} className="flex items-center justify-between rounded-md bg-[var(--surface-muted)] px-3 py-2 text-xs /50">
                <div>
                  <span className="font-medium">{h.ip_address || "local"}</span>
                  <span className="ml-2 text-[var(--ink-muted)]">{h.reason}</span>
                </div>
                <div className="flex items-center gap-1.5">
                  {h.suspicious && <Badge tone="red">Suspicious IP</Badge>}
                  <Badge tone={h.success ? "green" : "amber"}>{h.success ? "Success" : "Failed"}</Badge>
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </SaaSShell>
  );
}
