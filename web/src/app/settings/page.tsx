"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { KeyRound, LogOut, Save, Settings, ShieldAlert, Smartphone } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, Input } from "@/components/ui";
import { apiRequest, logoutAllDevices, UserProfile } from "@/lib/api";
import { formatDeviceLabel, formatLoginReason, formatRoleLabel, toFriendlyError } from "@/lib/format";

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
      setError(toFriendlyError(err, "We couldn't load your settings. Please try again."));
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
      setError(toFriendlyError(err, "We couldn't save your store profile."));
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
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't start two-step verification setup."));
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
      setMfaCode("");
      setNotice("Two-step verification is now active on your account.");
      await loadSecurity();
    } catch (err) {
      setError(toFriendlyError(err, "That verification code didn't match. Please try again."));
    }
  }

  async function handleDisableMfa() {
    setError("");
    try {
      await apiRequest("/auth/mfa/disable", { method: "POST" });
      setNotice("Two-step verification has been turned off.");
      await loadSecurity();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't turn off two-step verification."));
    }
  }

  async function handleRevokeSession(id: string) {
    try {
      await apiRequest(`/auth/sessions/${id}`, { method: "DELETE" });
      await loadSecurity();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't sign out that device."));
    }
  }

  async function handleLogoutAll() {
    try {
      await logoutAllDevices();
      router.push("/login");
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't sign out your other devices."));
    }
  }

  return (
    <SaaSShell
      title="Store & Account Settings"
      subtitle="Manage your business profile, two-step verification, active devices, and sign-in alerts."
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
              <label className="mb-1 block text-xs font-medium">Your Access Role</label>
              <Input disabled value={profile ? formatRoleLabel(profile.role) : ""} />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" variant="primary" disabled={saving || !workspaceName}>
                <Save className="h-4 w-4" />
                {saving ? "Saving..." : "Update Business Profile"}
              </Button>
              <Link href="/voice-agent">
                <Button type="button" variant="outline">Greetings &amp; Calling Hours</Button>
              </Link>
              <Link href="/team">
                <Button type="button" variant="outline">Team Access</Button>
              </Link>
            </div>
          </form>
        </Card>

        <Card>
          <div className="mb-4 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <KeyRound className="h-5 w-5 text-[var(--accent)]" />
              <h3 className="text-base font-semibold">Two-Step Verification</h3>
            </div>
            <Badge tone={profile?.mfa_enabled ? "green" : "amber"}>
              {profile?.mfa_enabled ? "Enabled" : "Not Enabled"}
            </Badge>
          </div>
          {profile?.mfa_enabled ? (
            <div className="space-y-3 text-sm">
              <p className="text-[var(--ink-muted)] ">
                Two-step verification is active and protecting your account.
              </p>
              <Button variant="danger" onClick={handleDisableMfa}>
                Turn Off Two-Step Verification
              </Button>
            </div>
          ) : mfaSecret ? (
            <form onSubmit={handleEnableMfa} className="space-y-3 text-xs">
              <p>Enter this setup key into Google Authenticator or 1Password:</p>
              <div className="rounded bg-[var(--surface-muted)] p-2 font-mono break-all ">{mfaSecret}</div>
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
              Set Up Authenticator App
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
                    {formatDeviceLabel(s.device_label)} {s.is_current && <Badge tone="blue">Current</Badge>}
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
              <div key={h.id} className="flex items-center justify-between rounded-md bg-[var(--surface-muted)] px-3 py-2 text-xs">
                <div>
                  <span className="font-medium">{h.ip_address || "local"}</span>
                  <span className="ml-2 text-[var(--ink-muted)]">{formatLoginReason(h.reason)}</span>
                </div>
                <div className="flex items-center gap-1.5">
                  {h.suspicious && <Badge tone="red">Unfamiliar Location</Badge>}
                  <Badge tone={h.success ? "green" : "amber"}>{h.success ? "Signed In" : "Failed"}</Badge>
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </SaaSShell>
  );
}
