"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Plus, Search, User } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { formatLanguageLabel, toFriendlyError } from "@/lib/format";

interface CustomerRow {
  id: number;
  external_customer_id: string;
  name: string;
  phone: string;
  email: string;
  preferred_language: string;
  marketing_opt_out: boolean;
  order_count: number;
  created_at: string | null;
}

export default function CustomersPage() {
  const [rows, setRows] = useState<CustomerRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [language, setLanguage] = useState("");
  const [showCreate, setShowCreate] = useState(false);

  const [name, setName] = useState("");
  const [phone, setPhone] = useState("+91");
  const [email, setEmail] = useState("");
  const [prefLang, setPrefLang] = useState("en-IN");
  const [optOut, setOptOut] = useState(false);
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);

  const loadCustomers = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams();
      if (query.trim()) params.set("q", query.trim());
      if (language) params.set("language", language);
      const data = await apiRequest<CustomerRow[]>(`/api/customers?${params.toString()}`);
      setRows(data);
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't load customer profiles. Please try again."));
    } finally {
      setLoading(false);
    }
  }, [query, language]);

  useEffect(() => {
    loadCustomers();
  }, [loadCustomers]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError("");
    try {
      await apiRequest("/api/customers", {
        method: "POST",
        body: JSON.stringify({
          name,
          phone,
          email,
          preferred_language: prefLang,
          marketing_opt_out: optOut,
          notes,
        }),
      });
      setName("");
      setPhone("+91");
      setEmail("");
      setNotes("");
      setShowCreate(false);
      await loadCustomers();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't add this customer. Please check the details and try again."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <SaaSShell
      title="Customers"
      subtitle="Customer profiles, language preferences, calling consent, and order history."
    >
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-1 flex-wrap items-center gap-2">
          <div className="relative min-w-[240px] max-w-md flex-1">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[var(--ink-muted)]" />
            <Input
              className="pl-9"
              placeholder="Search by name, phone, email, or customer ID..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <select
            className="rounded-md border border-[var(--border-strong)] bg-[var(--bg)] text-[var(--ink)] px-3 py-2 text-sm  "
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
          >
            <option value="">All languages</option>
            <option value="en-IN">English (India)</option>
            <option value="hi-IN">Hindi / Hinglish</option>
          </select>
        </div>

        <Button variant="primary" onClick={() => setShowCreate((v) => !v)}>
          <Plus className="h-4 w-4" />
          Add Customer
        </Button>
      </div>

      {error && (
        <Card className="mb-4 border-red-200 bg-red-50 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </Card>
      )}

      {showCreate && (
        <Card className="mb-5">
          <h3 className="mb-3 text-base font-semibold">New Customer Record</h3>
          <form onSubmit={handleCreate} className="grid gap-3 md:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium">Full Name</label>
              <Input required value={name} onChange={(e) => setName(e.target.value)} placeholder="Aarav Verma" />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Phone Number</label>
              <Input required value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+919876543210" />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Email</label>
              <Input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="aarav@example.com" />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Preferred Language</label>
              <select
                className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg)] px-3 py-2 text-sm text-[var(--ink)]"
                value={prefLang}
                onChange={(e) => setPrefLang(e.target.value)}
              >
                <option value="en-IN">English (India)</option>
                <option value="hi-IN">Hindi / Hinglish</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Notes</label>
              <Input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="VIP / delivery preferences" />
            </div>
            <div className="flex items-end gap-4">
              <label className="flex items-center gap-2 text-xs font-medium">
                <input
                  type="checkbox"
                  checked={optOut}
                  onChange={(e) => setOptOut(e.target.checked)}
                />
                Do not call for follow-up campaigns
              </label>
              <Button type="submit" variant="primary" disabled={saving}>
                {saving ? "Saving..." : "Create"}
              </Button>
            </div>
          </form>
        </Card>
      )}

      {loading ? (
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Loading CRM customers...</Card>
      ) : rows.length === 0 ? (
        <EmptyState
          title="No customers found"
          description="Try clearing your search filter or add a customer profile."
        />
      ) : (
        <Card className="overflow-x-auto p-0">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-[var(--border)] bg-[var(--surface-muted)] text-xs uppercase text-[var(--ink-muted)]">
              <tr>
                <th className="px-4 py-3">Customer</th>
                <th className="px-4 py-3">Phone & Email</th>
                <th className="px-4 py-3">Language</th>
                <th className="px-4 py-3">Orders</th>
                <th className="px-4 py-3">Outbound Consent</th>
                <th className="px-4 py-3 text-right">Profile</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {rows.map((c) => (
                <tr key={c.id} className="hover:bg-[var(--surface-muted)]/60">
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2 font-medium">
                      <User className="h-4 w-4 text-[var(--ink-muted)]" />
                      <span>{c.name}</span>
                    </div>
                    <p className="text-xs text-[var(--ink-muted)]">{c.external_customer_id}</p>
                  </td>
                  <td className="px-4 py-3">
                    <div>{c.phone}</div>
                    <div className="text-xs text-[var(--ink-muted)]">{c.email || "No email"}</div>
                  </td>
                  <td className="px-4 py-3">
                    <Badge tone="blue">{formatLanguageLabel(c.preferred_language)}</Badge>
                  </td>
                  <td className="px-4 py-3 font-medium">{c.order_count}</td>
                  <td className="px-4 py-3">
                    <Badge tone={c.marketing_opt_out ? "amber" : "green"}>
                      {c.marketing_opt_out ? "Do Not Call" : "Allowed"}
                    </Badge>
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Link href={`/customers/${c.id}`}>
                      <Button variant="outline" className="px-3 py-1 text-xs">
                        View Profile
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
