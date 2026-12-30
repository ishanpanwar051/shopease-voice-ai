"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus, UserCheck } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { formatRoleLabel, toFriendlyError } from "@/lib/format";

interface TeamMember {
  member_id: number;
  user_id: string;
  username: string;
  full_name: string;
  email: string;
  role: string;
  is_available: boolean;
  is_active: boolean;
}

export default function TeamPage() {
  const [members, setMembers] = useState<TeamMember[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showAdd, setShowAdd] = useState(false);

  const [fullName, setFullName] = useState("");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("support_agent");
  const [saving, setSaving] = useState(false);

  const loadTeam = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await apiRequest<TeamMember[]>("/api/team");
      setMembers(data);
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't load your team list. Please try again."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadTeam();
  }, [loadTeam]);

  async function handleAdd(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError("");
    try {
      await apiRequest("/api/team", {
        method: "POST",
        body: JSON.stringify({
          full_name: fullName,
          username,
          email,
          password,
          role,
        }),
      });
      setFullName("");
      setUsername("");
      setEmail("");
      setPassword("");
      setShowAdd(false);
      await loadTeam();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't add that team member. Please review the details."));
    } finally {
      setSaving(false);
    }
  }

  async function toggleAvailability(member: TeamMember) {
    setError("");
    try {
      await apiRequest(`/api/team/${member.member_id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_available: !member.is_available }),
      });
      await loadTeam();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't update team availability."));
    }
  }

  return (
    <SaaSShell
      title="Team & Access"
      subtitle="Invite support staff, assign workspace permissions, and control call transfer availability."
    >
      <div className="mb-5 flex justify-end">
        <Button variant="primary" onClick={() => setShowAdd((v) => !v)}>
          <Plus className="h-4 w-4" />
          Invite Team Member
        </Button>
      </div>

      {error && (
        <Card className="mb-4 border-red-200 bg-red-50 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </Card>
      )}

      {showAdd && (
        <Card className="mb-5">
          <h3 className="mb-3 text-base font-semibold">Add Workspace Member</h3>
          <form onSubmit={handleAdd} className="grid gap-3 md:grid-cols-3">
            <Input required placeholder="Full Name" value={fullName} onChange={(e) => setFullName(e.target.value)} />
            <Input required placeholder="Username" value={username} onChange={(e) => setUsername(e.target.value)} />
            <Input required type="email" placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} />
            <Input
              required
              type="password"
              minLength={8}
              placeholder="Temporary Password (8+ chars)"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <select
              className="rounded-md border border-[var(--border-strong)] bg-[var(--bg)] px-3 py-2 text-sm text-[var(--ink)]"
              value={role}
              onChange={(e) => setRole(e.target.value)}
            >
              <option value="support_agent">Support Agent</option>
              <option value="manager">Manager</option>
              <option value="org_admin">Store Administrator</option>
              <option value="analyst">Analytics Viewer</option>
              <option value="read_only">Read-only Viewer</option>
            </select>
            <Button type="submit" variant="primary" disabled={saving}>
              {saving ? "Adding..." : "Create Member"}
            </Button>
          </form>
        </Card>
      )}

      {loading ? (
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Loading workspace team...</Card>
      ) : members.length === 0 ? (
        <EmptyState title="No members found" description="Add support agents to handle escalated calls." />
      ) : (
        <Card className="overflow-x-auto p-0">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-[var(--border)] bg-[var(--surface-muted)] text-xs uppercase text-[var(--ink-muted)]">
              <tr>
                <th className="px-4 py-3">Member</th>
                <th className="px-4 py-3">Email</th>
                <th className="px-4 py-3">Role</th>
                <th className="px-4 py-3">Call Transfer Status</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {members.map((m) => (
                <tr key={m.member_id}>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2 font-medium">
                      <UserCheck className="h-4 w-4 text-[var(--accent)]" />
                      <span>{m.full_name || m.username}</span>
                    </div>
                    <p className="text-xs text-[var(--ink-muted)]">@{m.username}</p>
                  </td>
                  <td className="px-4 py-3 text-xs">{m.email}</td>
                  <td className="px-4 py-3">
                    <Badge tone={m.role === "owner" || m.role === "business_owner" || m.role === "super_admin" ? "blue" : m.role === "admin" || m.role === "org_admin" ? "green" : "neutral"}>
                      {formatRoleLabel(m.role)}
                    </Badge>
                  </td>
                  <td className="px-4 py-3">
                    <Badge tone={m.is_available ? "green" : "amber"}>
                      {m.is_available ? "Available for Calls" : "Offline"}
                    </Badge>
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Button
                      variant="outline"
                      className="px-3 py-1 text-xs"
                      onClick={() => toggleAvailability(m)}
                    >
                      Toggle Status
                    </Button>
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
