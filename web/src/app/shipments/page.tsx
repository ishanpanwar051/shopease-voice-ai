"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Search, Truck, Zap } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { formatStatusLabel, toFriendlyError } from "@/lib/format";

interface ShipmentRow {
  id: number;
  tracking_number: string;
  order_number: string;
  customer_name: string;
  courier_name: string;
  status: string;
  current_location: string;
  last_location_at: string | null;
  estimated_delivery_date: string;
  is_delayed: boolean;
  delay_reason: string;
  expedited_available: boolean;
  expedited_requested: boolean;
  expedited_fee: number;
}

export default function ShipmentsPage() {
  const [shipments, setShipments] = useState<ShipmentRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [delayedOnly, setDelayedOnly] = useState(false);
  const [trackingLookup, setTrackingLookup] = useState("");
  const [lookupResult, setLookupResult] = useState<ShipmentRow | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadShipments = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await apiRequest<ShipmentRow[]>(
        `/api/shipments?delayed_only=${delayedOnly ? "true" : "false"}`
      );
      setShipments(data);
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't load shipments. Please try again."));
    } finally {
      setLoading(false);
    }
  }, [delayedOnly]);

  useEffect(() => {
    loadShipments();
  }, [loadShipments]);

  async function handleLookup(e: React.FormEvent) {
    e.preventDefault();
    if (!trackingLookup.trim()) return;
    setError("");
    setLookupResult(null);
    try {
      const data = await apiRequest<ShipmentRow>(
        `/api/shipments/${encodeURIComponent(trackingLookup.trim())}`
      );
      setLookupResult(data);
    } catch (err) {
      setError(toFriendlyError(err, "No matching shipment or order was found."));
    }
  }

  async function handleExpedite(orderNumber: string) {
    setError("");
    setNotice("");
    try {
      const res = await apiRequest<{ message: string }>(`/api/shipments/${orderNumber}/expedite`, {
        method: "POST",
      });
      setNotice(res.message);
      await loadShipments();
    } catch (err) {
      setError(toFriendlyError(err, "Express delivery upgrade could not be requested."));
    }
  }

  return (
    <SaaSShell
      title="Shipments"
      subtitle="Track packages, monitor delivery delays, and review faster delivery eligibility."
    >
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <form onSubmit={handleLookup} className="flex flex-1 flex-wrap items-center gap-2">
          <div className="relative min-w-[240px] max-w-md flex-1">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[var(--ink-muted)]" />
            <Input
              className="pl-9"
              placeholder="Lookup tracking # (TRK-...) or order # (ORD-...)"
              value={trackingLookup}
              onChange={(e) => setTrackingLookup(e.target.value)}
            />
          </div>
          <Button type="submit" variant="primary">
            Track Shipment
          </Button>
        </form>

        <label className="flex items-center gap-2 text-sm font-medium">
          <input
            type="checkbox"
            checked={delayedOnly}
            onChange={(e) => setDelayedOnly(e.target.checked)}
          />
          Show delayed shipments only
        </label>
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

      {lookupResult && (
        <Card className="mb-5 border-[var(--accent)]/40">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Truck className="h-4 w-4 text-[var(--accent)]" />
              <span className="font-semibold">
                {lookupResult.courier_name} · {lookupResult.tracking_number}
              </span>
            </div>
            <Badge tone={lookupResult.is_delayed ? "red" : "green"}>{formatStatusLabel(lookupResult.status)}</Badge>
          </div>
          <p className="mt-2 text-sm">
            Latest scan: <strong>{lookupResult.current_location}</strong>{" "}
            <span className="text-xs text-[var(--ink-muted)]">
              (Updated:{" "}
              {lookupResult.last_location_at
                ? new Date(lookupResult.last_location_at).toLocaleString()
                : "Unavailable"}
              )
            </span>
          </p>
        </Card>
      )}

      {loading ? (
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Loading courier shipments...</Card>
      ) : shipments.length === 0 ? (
        <EmptyState title="No shipments matched" description="No active shipments fit the selected filter." />
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {shipments.map((s) => (
            <Card key={s.id}>
              <div className="flex items-start justify-between gap-3">
                <div>
                  <Link href={`/orders/${s.order_number}`} className="font-semibold text-[var(--accent)]">
                    {s.order_number}
                  </Link>
                  <p className="text-xs text-[var(--ink-muted)]">
                    {s.customer_name} · {s.courier_name} ({s.tracking_number})
                  </p>
                </div>
                <Badge tone={s.is_delayed ? "red" : s.status === "delivered" ? "green" : "blue"}>
                  {s.is_delayed ? "Delayed" : formatStatusLabel(s.status)}
                </Badge>
              </div>
              <div className="mt-3 space-y-1 text-sm">
                <p>
                  <span className="text-[var(--ink-muted)]">Location:</span> {s.current_location}
                </p>
                <p className="text-xs text-[var(--ink-muted)]">
                  Last update:{" "}
                  {s.last_location_at ? new Date(s.last_location_at).toLocaleString() : "Timestamp unavailable"}
                  {" · "}ETA: {s.estimated_delivery_date}
                </p>
                {s.is_delayed && s.delay_reason && (
                  <p className="text-xs text-amber-700 dark:text-amber-400">Reason: {s.delay_reason}</p>
                )}
              </div>
              <div className="mt-4 flex items-center justify-between border-t border-[var(--border)] pt-3 ">
                <span className="text-xs text-[var(--ink-muted)]">
                  Expedited:{" "}
                  {s.expedited_available
                    ? s.expedited_requested
                      ? "Active"
                      : `Available (Rs. ${s.expedited_fee})`
                    : "Unavailable"}
                </span>
                {s.expedited_available && !s.expedited_requested && (
                  <Button
                    variant="outline"
                    className="px-3 py-1 text-xs"
                    onClick={() => handleExpedite(s.order_number)}
                  >
                    <Zap className="h-3.5 w-3.5" />
                    Expedite
                  </Button>
                )}
              </div>
            </Card>
          ))}
        </div>
      )}
    </SaaSShell>
  );
}
