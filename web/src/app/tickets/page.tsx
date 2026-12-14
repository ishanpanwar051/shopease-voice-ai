"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { LifeBuoy, Plus } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";
import { apiRequest } from "@/lib/api";

interface TicketRow {
  id: number;
  ticket_number: string;
  customer_name: string;
  customer_phone: string;
  subject: string;
  category: string;
  priority: string;
  status: string;
  created_at: string | null;
}

interface CustomerOpt {
  id: number;
  name: string;
}

export default function TicketsPage() {
  const [tickets, setTickets] = useState<TicketRow[]>([]);
  const [customers, setCustomers] = useState<CustomerOpt[]>([]);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState("");
  const [priority, setPriority] = useState("");
  const [error, setError] = useState("");
  const [showCreate, setShowCreate] = useState(false);

  const [customerId, setCustomerId] = useState<number>(0);
  const [subject, setSubject] = useState("");
  const [category, setCategory] = useState("delivery_delay");
  const [newPriority, setNewPriority] = useState("medium");
  const [orderNumber, setOrderNumber] = useState("");
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);

  const loadTickets = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams();
      if (status) params.set("status", status);
      if (priority) params.set("priority", priority);
      const data = await apiRequest<TicketRow[]>(`/api/tickets?${params.toString()}`);
      setTickets(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load tickets.");
    } finally {
      setLoading(false);
    }
  }, [status, priority]);

  useEffect(() => {
    loadTickets();
  }, [loadTickets]);

  useEffect(() => {
    if (!showCreate) return;
    apiRequest<CustomerOpt[]>("/api/customers")
      .then((data) => {
        setCustomers(data);
        if (data.length > 0 && !customerId) setCustomerId(data[0].id);
      })
      .catch(() => {});
  }, [showCreate, customerId]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError("");
    try {
      await apiRequest("/api/tickets", {
        method: "POST",
        body: JSON.stringify({
          customer_id: customerId,
          subject,
          category,
          priority: newPriority,
          order_number: orderNumber,
          message,
        }),
      });
      setSubject("");
      setOrderNumber("");
      setMessage("");
      setShowCreate(false);
      await loadTickets();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create ticket.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <SaaSShell
      title="Support Tickets"
      subtitle="Human & AI-generated tickets, SLA priorities, internal notes, and resolution tracking."
    >
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          <select
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
          >
            <option value="">All statuses</option>
            <option value="open">Open</option>
            <option value="in_progress">In Progress</option>
            <option value="waiting_customer">Waiting Customer</option>
            <option value="resolved">Resolved</option>
          </select>
          <select
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900"
            value={priority}
            onChange={(e) => setPriority(e.target.value)}
          >
            <option value="">All priorities</option>
            <option value="urgent">Urgent</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
        </div>

        <Button variant="primary" onClick={() => setShowCreate((v) => !v)}>
          <Plus className="h-4 w-4" />
          New Ticket
        </Button>
      </div>

      {error && (
        <Card className="mb-4 border-red-200 bg-red-50 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </Card>
      )}

      {showCreate && (
        <Card className="mb-5">
          <h3 className="mb-3 text-base font-semibold">Open Support Ticket</h3>
          <form onSubmit={handleCreate} className="grid gap-3 md:grid-cols-3">
            <select
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
              value={customerId}
              onChange={(e) => setCustomerId(Number(e.target.value))}
            >
              {customers.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <Input required placeholder="Ticket Subject" value={subject} onChange={(e) => setSubject(e.target.value)} />
            <Input placeholder="Order # (optional)" value={orderNumber} onChange={(e) => setOrderNumber(e.target.value)} />
            <select
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              <option value="delivery_delay">Delivery Delay</option>
              <option value="refund">Refund / Return</option>
              <option value="product_issue">Product Quality</option>
              <option value="general">General</option>
            </select>
            <select
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
              value={newPriority}
              onChange={(e) => setNewPriority(e.target.value)}
            >
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
              <option value="urgent">Urgent</option>
            </select>
            <Input required placeholder="Initial issue note" value={message} onChange={(e) => setMessage(e.target.value)} />
            <div className="md:col-span-3 flex justify-end">
              <Button type="submit" variant="primary" disabled={saving}>
                {saving ? "Creating..." : "Create Ticket"}
              </Button>
            </div>
          </form>
        </Card>
      )}

      {loading ? (
        <Card className="py-12 text-center text-sm text-slate-500">Loading support tickets...</Card>
      ) : tickets.length === 0 ? (
        <EmptyState
          title="No support tickets yet"
          description="Delayed deliveries or escalated AI calls create tickets here automatically."
        />
      ) : (
        <Card className="overflow-x-auto p-0">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-950/60">
              <tr>
                <th className="px-4 py-3">Ticket #</th>
                <th className="px-4 py-3">Customer</th>
                <th className="px-4 py-3">Subject</th>
                <th className="px-4 py-3">Priority</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Open</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {tickets.map((t) => (
                <tr key={t.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                  <td className="px-4 py-3 font-medium text-blue-600">
                    <Link href={`/tickets/${t.id}`} className="inline-flex items-center gap-1.5">
                      <LifeBuoy className="h-4 w-4" />
                      {t.ticket_number}
                    </Link>
                  </td>
                  <td className="px-4 py-3">
                    <div>{t.customer_name}</div>
                    <div className="text-xs text-slate-500">{t.customer_phone}</div>
                  </td>
                  <td className="px-4 py-3">
                    <div>{t.subject}</div>
                    <div className="text-xs text-slate-500">{t.category}</div>
                  </td>
                  <td className="px-4 py-3">
                    <Badge tone={t.priority === "urgent" || t.priority === "high" ? "red" : "amber"}>
                      {t.priority}
                    </Badge>
                  </td>
                  <td className="px-4 py-3">
                    <Badge tone={t.status === "resolved" ? "green" : "blue"}>{t.status}</Badge>
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Link href={`/tickets/${t.id}`}>
                      <Button variant="outline" className="px-3 py-1 text-xs">
                        Thread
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
