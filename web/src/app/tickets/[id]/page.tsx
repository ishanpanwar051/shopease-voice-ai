"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Send } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";
import { apiRequest } from "@/lib/api";

interface TicketDetail {
  id: number;
  ticket_number: string;
  subject: string;
  category: string;
  priority: string;
  status: string;
  order_number: string;
  customer: { id: number; name: string; phone: string; email: string } | null;
  messages: {
    id: number;
    sender_type: string;
    sender_name: string;
    message: string;
    is_internal_note: boolean;
    created_at: string | null;
  }[];
}

export default function TicketDetailPage() {
  const params = useParams<{ id: string }>();
  const [ticket, setTicket] = useState<TicketDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [replyText, setReplyText] = useState("");
  const [internalNote, setInternalNote] = useState(false);
  const [sending, setSending] = useState(false);

  const loadTicket = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await apiRequest<TicketDetail>(`/api/tickets/${params.id}`);
      setTicket(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load ticket.");
    } finally {
      setLoading(false);
    }
  }, [params.id]);

  useEffect(() => {
    loadTicket();
  }, [loadTicket]);

  async function handleSend(e: React.FormEvent) {
    e.preventDefault();
    if (!replyText.trim()) return;
    setSending(true);
    setError("");
    try {
      await apiRequest(`/api/tickets/${params.id}/messages`, {
        method: "POST",
        body: JSON.stringify({ message: replyText, is_internal_note: internalNote }),
      });
      setReplyText("");
      await loadTicket();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to post reply.");
    } finally {
      setSending(false);
    }
  }

  async function handleStatusChange(nextStatus: string) {
    try {
      await apiRequest(`/api/tickets/${params.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: nextStatus }),
      });
      await loadTicket();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update status.");
    }
  }

  return (
    <SaaSShell
      title={ticket ? ticket.ticket_number : "Ticket Thread"}
      subtitle={ticket ? ticket.subject : "Conversation timeline & resolution controls"}
    >
      <div className="mb-4 flex items-center justify-between gap-3">
        <Link href="/tickets">
          <Button variant="outline" className="px-3 py-1.5 text-xs">
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Tickets
          </Button>
        </Link>
        {ticket && (
          <div className="flex items-center gap-2">
            <select
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-900"
              value={ticket.status}
              onChange={(e) => handleStatusChange(e.target.value)}
            >
              <option value="open">Open</option>
              <option value="in_progress">In Progress</option>
              <option value="waiting_customer">Waiting Customer</option>
              <option value="resolved">Resolved</option>
              <option value="closed">Closed</option>
            </select>
            <Badge tone={ticket.status === "resolved" ? "green" : "blue"}>{ticket.status}</Badge>
          </div>
        )}
      </div>

      {error && (
        <Card className="mb-4 border-red-200 bg-red-50 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </Card>
      )}

      {loading ? (
        <Card className="py-12 text-center text-sm text-slate-500">Loading ticket thread...</Card>
      ) : !ticket ? (
        <EmptyState title="Ticket not found" description="Unable to locate this support ticket." />
      ) : (
        <div className="space-y-6">
          <Card className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <p className="text-xs text-slate-500">Customer</p>
              <p className="font-medium">
                {ticket.customer?.name} ({ticket.customer?.phone})
              </p>
            </div>
            <div>
              <p className="text-xs text-slate-500">Category & Priority</p>
              <p className="font-medium">
                {ticket.category} · {ticket.priority}
              </p>
            </div>
            {ticket.order_number && (
              <div>
                <p className="text-xs text-slate-500">Linked Order</p>
                <Link href={`/orders/${ticket.order_number}`} className="font-semibold text-blue-600">
                  {ticket.order_number}
                </Link>
              </div>
            )}
          </Card>

          <Card>
            <h3 className="mb-4 text-base font-semibold">Timeline</h3>
            <div className="space-y-3">
              {ticket.messages.map((m) => (
                <div
                  key={m.id}
                  className={`rounded-lg border p-3 ${
                    m.is_internal_note
                      ? "border-amber-200 bg-amber-50/70 dark:border-amber-900/40 dark:bg-amber-950/20"
                      : "border-slate-200 dark:border-slate-800"
                  }`}
                >
                  <div className="flex items-center justify-between text-xs text-slate-500">
                    <span className="font-semibold text-slate-700 dark:text-slate-200">
                      {m.sender_name} ({m.sender_type})
                    </span>
                    <div className="flex items-center gap-2">
                      {m.is_internal_note && <Badge tone="amber">Internal Note</Badge>}
                      <span>{m.created_at ? new Date(m.created_at).toLocaleString() : ""}</span>
                    </div>
                  </div>
                  <p className="mt-1.5 text-sm">{m.message}</p>
                </div>
              ))}
            </div>

            <form onSubmit={handleSend} className="mt-5 space-y-3 border-t border-slate-200 pt-4 dark:border-slate-800">
              <div className="flex gap-2">
                <Input
                  placeholder="Write an agent response or internal escalation note..."
                  value={replyText}
                  onChange={(e) => setReplyText(e.target.value)}
                />
                <Button type="submit" variant="primary" disabled={sending}>
                  <Send className="h-4 w-4" />
                  Post
                </Button>
              </div>
              <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-400">
                <input
                  type="checkbox"
                  checked={internalNote}
                  onChange={(e) => setInternalNote(e.target.checked)}
                />
                Save as internal team note (not shared with customer)
              </label>
            </form>
          </Card>
        </div>
      )}
    </SaaSShell>
  );
}
