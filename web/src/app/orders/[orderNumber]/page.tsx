"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, RotateCcw, Truck, Zap } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { formatStatusLabel, toFriendlyError } from "@/lib/format";

interface OrderDetail {
  id: number;
  order_number: string;
  status: string;
  payment_status: string;
  total_amount: number;
  items_summary: string;
  delivery_date: string;
  delivery_slot: string;
  shipping_address: string;
  customer: { id: number; name: string; phone: string; email: string } | null;
  items: { id: number; product_name: string; quantity: number; unit_price: number }[];
  shipment: {
    tracking_number: string;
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
  } | null;
}

export default function OrderDetailPage() {
  const params = useParams<{ orderNumber: string }>();
  const [order, setOrder] = useState<OrderDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [newDate, setNewDate] = useState("");
  const [newSlot, setNewSlot] = useState("10:00 AM - 02:00 PM");
  const [returnReason, setReturnReason] = useState("");

  const loadOrder = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await apiRequest<OrderDetail>(`/api/orders/${params.orderNumber}`);
      setOrder(data);
      setNewDate(data.delivery_date || "");
      setNewSlot(data.delivery_slot || "10:00 AM - 02:00 PM");
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't load order details. Please try again."));
    } finally {
      setLoading(false);
    }
  }, [params.orderNumber]);

  useEffect(() => {
    loadOrder();
  }, [loadOrder]);

  async function handleReschedule(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setNotice("");
    try {
      const res = await apiRequest<{ message: string }>(`/api/orders/${params.orderNumber}/delivery`, {
        method: "PATCH",
        body: JSON.stringify({ delivery_date: newDate, delivery_slot: newSlot }),
      });
      setNotice(res.message);
      await loadOrder();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't update the delivery schedule."));
    }
  }

  async function handleExpedite() {
    setError("");
    setNotice("");
    try {
      const res = await apiRequest<{ message: string }>(`/api/shipments/${params.orderNumber}/expedite`, {
        method: "POST",
      });
      setNotice(res.message);
      await loadOrder();
    } catch (err) {
      setError(toFriendlyError(err, "Express delivery upgrade could not be requested."));
    }
  }

  async function handleCancel() {
    if (!window.confirm(`Confirm cancellation of order ${params.orderNumber}?`)) return;
    setError("");
    setNotice("");
    try {
      const res = await apiRequest<{ message: string }>(`/api/orders/${params.orderNumber}/cancel`, {
        method: "POST",
        body: JSON.stringify({ reason: "Cancelled from store dashboard" }),
      });
      setNotice(res.message);
      await loadOrder();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't cancel this order."));
    }
  }

  async function handleReturn(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setNotice("");
    try {
      const res = await apiRequest<{ message: string }>("/api/returns", {
        method: "POST",
        body: JSON.stringify({ order_number: params.orderNumber, reason: returnReason }),
      });
      setNotice(res.message);
      setReturnReason("");
      await loadOrder();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't submit this return request."));
    }
  }

  return (
    <SaaSShell
      title={order ? `Order ${order.order_number}` : "Order Details"}
      subtitle={order ? `Payment: ${formatStatusLabel(order.payment_status)} · Total: Rs. ${order.total_amount}` : "Manage order & shipment"}
    >
      <div className="mb-4">
        <Link href="/orders">
          <Button variant="outline" className="px-3 py-1.5 text-xs">
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Orders
          </Button>
        </Link>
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

      {loading ? (
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Loading order details...</Card>
      ) : !order ? (
        <EmptyState title="Order not found" description="Unable to find this order in your workspace." />
      ) : (
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="space-y-6 lg:col-span-2">
            <Card>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-base font-semibold">Ordered Items &amp; Customer</h3>
                  <p className="text-xs text-[var(--ink-muted)]">{order.shipping_address}</p>
                </div>
                <Badge tone={order.status === "delivered" ? "green" : "blue"}>{formatStatusLabel(order.status)}</Badge>
              </div>
              {order.customer && (
                <div className="mt-3 rounded-md bg-[var(--surface-muted)] p-3 text-sm">
                  Customer:{" "}
                  <Link href={`/customers/${order.customer.id}`} className="font-medium text-[var(--accent)]">
                    {order.customer.name}
                  </Link>{" "}
                  ({order.customer.phone})
                </div>
              )}
              <div className="mt-4 divide-y divide-[var(--border)]">
                {order.items.map((it) => (
                  <div key={it.id} className="flex items-center justify-between py-2.5 text-sm">
                    <span>
                      {it.product_name} × {it.quantity}
                    </span>
                    <span className="font-medium">Rs. {it.unit_price * it.quantity}</span>
                  </div>
                ))}
              </div>
            </Card>

            <Card>
              <div className="mb-3 flex items-center gap-2">
                <Truck className="h-4 w-4 text-[var(--accent)]" />
                <h3 className="text-base font-semibold">Verified Shipment Tracking</h3>
              </div>
              {!order.shipment ? (
                <p className="text-sm text-[var(--ink-muted)]">No courier tracking synced yet.</p>
              ) : (
                <div className="space-y-3 text-sm">
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div>
                      <span className="text-xs text-[var(--ink-muted)]">Courier & Tracking #</span>
                      <p className="font-medium">
                        {order.shipment.courier_name} ·{" "}
                        <span className="font-mono">{order.shipment.tracking_number}</span>
                      </p>
                    </div>
                    <div>
                      <span className="text-xs text-[var(--ink-muted)]">Latest Recorded Location</span>
                      <p className="font-medium">{order.shipment.current_location}</p>
                      <p className="text-xs text-[var(--ink-muted)]">
                        Updated:{" "}
                        {order.shipment.last_location_at
                          ? new Date(order.shipment.last_location_at).toLocaleString()
                          : "Timestamp unavailable"}
                      </p>
                    </div>
                  </div>
                  {order.shipment.is_delayed && (
                    <div className="rounded-md bg-amber-50 p-3 text-xs text-amber-800 dark:bg-amber-950/40 dark:text-amber-300">
                      Delay Alert: {order.shipment.delay_reason || "Courier transit delay reported."}
                    </div>
                  )}
                  <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] pt-3 ">
                    <div>
                      <p className="text-xs text-[var(--ink-muted)]">Expedited Delivery Eligibility</p>
                      <p className="font-medium">
                        {order.shipment.expedited_available
                          ? order.shipment.expedited_requested
                            ? `Expedited Active (ETA ${order.shipment.estimated_delivery_date})`
                            : `Available (Fee Rs. ${order.shipment.expedited_fee})`
                          : "Not supported by courier for this route"}
                      </p>
                    </div>
                    <Button
                      variant="primary"
                      disabled={!order.shipment.expedited_available || order.shipment.expedited_requested}
                      onClick={handleExpedite}
                    >
                      <Zap className="h-4 w-4" />
                      {order.shipment.expedited_requested ? "Expedited Confirmed" : "Request Expedited"}
                    </Button>
                  </div>
                </div>
              )}
            </Card>
          </div>

          <div className="space-y-6">
            <Card>
              <h3 className="mb-3 text-base font-semibold">Reschedule Delivery</h3>
              <form onSubmit={handleReschedule} className="space-y-3">
                <div>
                  <label className="mb-1 block text-xs font-medium">Delivery Date (YYYY-MM-DD)</label>
                  <Input
                    type="date"
                    value={newDate}
                    onChange={(e) => setNewDate(e.target.value)}
                    required
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Slot</label>
                  <select
                    className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg)] px-3 py-2 text-sm text-[var(--ink)]"
                    value={newSlot}
                    onChange={(e) => setNewSlot(e.target.value)}
                  >
                    <option value="09:00 AM - 12:00 PM">09:00 AM - 12:00 PM</option>
                    <option value="10:00 AM - 02:00 PM">10:00 AM - 02:00 PM</option>
                    <option value="02:00 PM - 06:00 PM">02:00 PM - 06:00 PM</option>
                    <option value="06:00 PM - 09:00 PM">06:00 PM - 09:00 PM</option>
                  </select>
                </div>
                <Button type="submit" variant="outline" className="w-full">
                  Update Delivery Window
                </Button>
              </form>
              <div className="mt-4 border-t border-[var(--border)] pt-4 ">
                <Button variant="danger" className="w-full" onClick={handleCancel}>
                  Cancel Order
                </Button>
              </div>
            </Card>

            <Card>
              <div className="mb-3 flex items-center gap-2">
                <RotateCcw className="h-4 w-4 text-[var(--ink-muted)]" />
                <h3 className="text-base font-semibold">Return & Refund Request</h3>
              </div>
              <form onSubmit={handleReturn} className="space-y-3">
                <Input
                  required
                  value={returnReason}
                  onChange={(e) => setReturnReason(e.target.value)}
                  placeholder="Reason (e.g. Defective cable)"
                />
                <Button type="submit" variant="outline" className="w-full">
                  Check Eligibility & Initiate Return
                </Button>
              </form>
            </Card>
          </div>
        </div>
      )}
    </SaaSShell>
  );
}
