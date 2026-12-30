"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Plus, Search } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { formatStatusLabel, toFriendlyError } from "@/lib/format";

interface OrderRow {
  id: number;
  order_number: string;
  customer_id: number;
  customer_name: string;
  customer_phone: string;
  status: string;
  payment_status: string;
  total_amount: number;
  items_summary: string;
  delivery_date: string;
  tracking_number: string;
  courier_name: string;
  is_delayed: boolean;
  expedited_available: boolean;
}

interface SelectOption {
  id: number;
  name: string;
}

export default function OrdersPage() {
  const [orders, setOrders] = useState<OrderRow[]>([]);
  const [customers, setCustomers] = useState<SelectOption[]>([]);
  const [products, setProducts] = useState<SelectOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [showCreate, setShowCreate] = useState(false);

  const [customerId, setCustomerId] = useState<number>(0);
  const [productId, setProductId] = useState<number>(0);
  const [quantity, setQuantity] = useState(1);
  const [address, setAddress] = useState("");
  const [expeditedAvailable, setExpeditedAvailable] = useState(false);
  const [saving, setSaving] = useState(false);

  const loadOrders = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams();
      if (query.trim()) params.set("q", query.trim());
      if (status) params.set("status", status);
      const data = await apiRequest<OrderRow[]>(`/api/orders?${params.toString()}`);
      setOrders(data);
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't load orders. Please try again."));
    } finally {
      setLoading(false);
    }
  }, [query, status]);

  useEffect(() => {
    loadOrders();
  }, [loadOrders]);

  useEffect(() => {
    if (!showCreate) return;
    Promise.all([
      apiRequest<SelectOption[]>("/api/customers"),
      apiRequest<SelectOption[]>("/api/products"),
    ])
      .then(([custs, prods]) => {
        setCustomers(custs);
        setProducts(prods);
        if (custs.length > 0 && !customerId) setCustomerId(custs[0].id);
        if (prods.length > 0 && !productId) setProductId(prods[0].id);
      })
      .catch(() => {});
  }, [showCreate, customerId, productId]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError("");
    try {
      await apiRequest("/api/orders", {
        method: "POST",
        body: JSON.stringify({
          customer_id: customerId,
          product_id: productId,
          quantity,
          shipping_address: address,
          expedited_available: expeditedAvailable,
        }),
      });
      setAddress("");
      setShowCreate(false);
      await loadOrders();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't create that order. Please try again."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <SaaSShell
      title="Orders"
      subtitle="Search customer orders, payment status, courier tracking numbers, and delivery schedules."
    >
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-1 flex-wrap items-center gap-2">
          <div className="relative min-w-[240px] max-w-md flex-1">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[var(--ink-muted)]" />
            <Input
              className="pl-9"
              placeholder="Search order #, item, customer name, or phone..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <select
            className="rounded-md border border-[var(--border-strong)] bg-[var(--bg)] text-[var(--ink)] px-3 py-2 text-sm  "
            value={status}
            onChange={(e) => setStatus(e.target.value)}
          >
            <option value="">All statuses</option>
            <option value="processing">Processing</option>
            <option value="in_transit">In Transit</option>
            <option value="delivered">Delivered</option>
            <option value="cancelled">Cancelled</option>
            <option value="refunded">Refunded</option>
          </select>
        </div>

        <Button variant="primary" onClick={() => setShowCreate((v) => !v)}>
          <Plus className="h-4 w-4" />
          New Order
        </Button>
      </div>

      {error && (
        <Card className="mb-4 border-red-200 bg-red-50 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </Card>
      )}

      {showCreate && (
        <Card className="mb-5">
          <h3 className="mb-3 text-base font-semibold">Create Order</h3>
          <form onSubmit={handleCreate} className="grid gap-3 md:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium">Customer</label>
              <select
                className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg)] px-3 py-2 text-sm text-[var(--ink)]"
                value={customerId}
                onChange={(e) => setCustomerId(Number(e.target.value))}
              >
                {customers.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Product</label>
              <select
                className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg)] px-3 py-2 text-sm text-[var(--ink)]"
                value={productId}
                onChange={(e) => setProductId(Number(e.target.value))}
              >
                {products.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Quantity</label>
              <Input
                type="number"
                min={1}
                max={20}
                value={quantity}
                onChange={(e) => setQuantity(Number(e.target.value))}
              />
            </div>
            <div className="md:col-span-2">
              <label className="mb-1 block text-xs font-medium">Shipping Address</label>
              <Input
                required
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                placeholder="42 MG Road, Bengaluru, KA 560001"
              />
            </div>
            <div className="flex items-end justify-between gap-2">
              <label className="flex items-center gap-2 text-xs">
                <input
                  type="checkbox"
                  checked={expeditedAvailable}
                  onChange={(e) => setExpeditedAvailable(e.target.checked)}
                />
                Express Shipping Eligible
              </label>
              <Button type="submit" variant="primary" disabled={saving}>
                {saving ? "Creating..." : "Create"}
              </Button>
            </div>
          </form>
        </Card>
      )}

      {loading ? (
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Loading orders...</Card>
      ) : orders.length === 0 ? (
        <EmptyState title="No orders found" description="No orders matched the active filters." />
      ) : (
        <Card className="overflow-x-auto p-0">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-[var(--border)] bg-[var(--surface-muted)] text-xs uppercase text-[var(--ink-muted)]">
              <tr>
                <th className="px-4 py-3">Order #</th>
                <th className="px-4 py-3">Customer</th>
                <th className="px-4 py-3">Products</th>
                <th className="px-4 py-3">Amount</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Courier Tracking</th>
                <th className="px-4 py-3 text-right">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {orders.map((o) => (
                <tr key={o.id} className="hover:bg-[var(--surface-muted)]/60">
                  <td className="px-4 py-3 font-semibold text-[var(--accent)]">
                    <Link href={`/orders/${o.order_number}`}>{o.order_number}</Link>
                  </td>
                  <td className="px-4 py-3">
                    <div>{o.customer_name}</div>
                    <div className="text-xs text-[var(--ink-muted)]">{o.customer_phone}</div>
                  </td>
                  <td className="px-4 py-3">{o.items_summary}</td>
                  <td className="px-4 py-3 font-medium">Rs. {o.total_amount}</td>
                  <td className="px-4 py-3">
                    <Badge
                      tone={
                        o.status === "delivered"
                          ? "green"
                          : o.status === "cancelled" || o.is_delayed
                            ? "red"
                            : "blue"
                      }
                    >
                      {o.is_delayed ? `${formatStatusLabel(o.status)} (Delayed)` : formatStatusLabel(o.status)}
                    </Badge>
                  </td>
                  <td className="px-4 py-3">
                    <div className="font-mono text-xs">{o.tracking_number || "Pending"}</div>
                    <div className="text-xs text-[var(--ink-muted)]">{o.courier_name || o.delivery_date}</div>
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Link href={`/orders/${o.order_number}`}>
                      <Button variant="outline" className="px-3 py-1 text-xs">
                        Manage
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
