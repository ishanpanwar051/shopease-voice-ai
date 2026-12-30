"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Send } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { formatCategoryLabel, formatStatusLabel, toFriendlyError } from "@/lib/format";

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
      setError(toFriendlyError(err, "We couldn't load this ticket conversation."));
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
      setError(toFriendlyError(err, "We couldn't send this reply. Please try again."));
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
      setError(toFriendlyError(err, "We couldn't update the ticket status."));
    }
  }

  return (
    <SaaSShell
      title={ticket ? ticket.ticket_number : "Support Ticket"}
      subtitle={ticket ? ticket.subject : "Conversation timeline & updates"}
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
              className="rounded-md border border-[var(--border-strong)] bg-[var(--bg)] text-[var(--ink)] px-3 py-1.5 text-xs  "
              value={ticket.status}
              onChange={(e) => handleStatusChange(e.target.value)}
            >
              <option value="open">Open</option>
              <option value="in_progress">In Progress</option>
              <option value="waiting_customer">Waiting Customer</option>
              <option value="resolved">Resolved</option>
              <option value="closed">Closed</option>
            </select>
            <Badge tone={ticket.status === "resolved" ? "green" : "blue"}>{formatStatusLabel(ticket.status)}</Badge>
          </div>
        )}
      </div>

      {error && (
        <Card className="mb-4 border-red-200 bg-red-50 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </Card>
      )}

      {loading ? (
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Loading ticket thread...</Card>
      ) : !ticket ? (
        <EmptyState title="Ticket not found" description="Unable to locate this support ticket." />
      ) : (
        <div className="space-y-6">
          <Card className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <p className="text-xs text-[var(--ink-muted)]">Customer</p>
              <p className="font-medium">
                {ticket.customer?.name} ({ticket.customer?.phone})
              </p>
            </div>
            <div>
              <p className="text-xs text-[var(--ink-muted)]">Category & Priority</p>
              <p className="font-medium">
                {formatCategoryLabel(ticket.category)} · {formatStatusLabel(ticket.priority)}
              </p>
            </div>
            {ticket.order_number && (
              <div>
                <p className="text-xs text-[var(--ink-muted)]">Linked Order</p>
                <Link href={`/orders/${ticket.order_number}`} className="font-semibold text-[var(--accent)]">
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
                  className={`rounded-md border p-3 ${
                    m.is_internal_note
                      ? "border-amber-200 bg-amber-50/70 dark:border-amber-900/40 dark:bg-amber-950/20"
                      : "border-[var(--border)]"
                  }`}
                >
                  <div className="flex items-center justify-between text-xs text-[var(--ink-muted)]">
                    <span className="font-semibold text-[var(--ink)]">
                      {m.sender_name} ({m.sender_type === "agent" ? "Team" : m.sender_type === "ai" ? "Assistant" : "Customer"})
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

            <form onSubmit={handleSend} className="mt-5 space-y-3 border-t border-[var(--border)] pt-4 ">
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
              <label className="flex items-center gap-2 text-xs text-[var(--ink-muted)]">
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
