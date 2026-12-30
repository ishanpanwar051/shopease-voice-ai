"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Plus, Search, Star } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { toFriendlyError } from "@/lib/format";

interface ProductRow {
  id: number;
  sku: string;
  name: string;
  category: string;
  price: number;
  stock_qty: number;
  return_window_days: number;
  warranty_info: string;
  avg_rating: number;
  review_count: number;
  description: string;
}

export default function ProductsPage() {
  const [products, setProducts] = useState<ProductRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [showCreate, setShowCreate] = useState(false);

  const [sku, setSku] = useState("");
  const [name, setName] = useState("");
  const [category, setCategory] = useState("Audio");
  const [price, setPrice] = useState(1999);
  const [stockQty, setStockQty] = useState(25);
  const [warranty, setWarranty] = useState("1 Year Manufacturer Warranty");
  const [description, setDescription] = useState("");
  const [saving, setSaving] = useState(false);

  const loadProducts = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams();
      if (query.trim()) params.set("q", query.trim());
      const data = await apiRequest<ProductRow[]>(`/api/products?${params.toString()}`);
      setProducts(data);
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't load your products. Please try again."));
    } finally {
      setLoading(false);
    }
  }, [query]);

  useEffect(() => {
    loadProducts();
  }, [loadProducts]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError("");
    try {
      await apiRequest("/api/products", {
        method: "POST",
        body: JSON.stringify({
          sku,
          name,
          category,
          price: Number(price),
          stock_qty: Number(stockQty),
          warranty_info: warranty,
          description,
        }),
      });
      setSku("");
      setName("");
      setDescription("");
      setShowCreate(false);
      await loadProducts();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't add this product. Please check the details."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <SaaSShell
      title="Products & Reviews"
      subtitle="Product details, return windows, warranty coverage, and verified customer reviews."
    >
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="relative min-w-[240px] max-w-md flex-1">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[var(--ink-muted)]" />
          <Input
            className="pl-9"
            placeholder="Search products by name, code, or category..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <Button variant="primary" onClick={() => setShowCreate((v) => !v)}>
          <Plus className="h-4 w-4" />
          Add Product
        </Button>
      </div>

      {error && (
        <Card className="mb-4 border-red-200 bg-red-50 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </Card>
      )}

      {showCreate && (
        <Card className="mb-5">
          <h3 className="mb-3 text-base font-semibold">Add Product</h3>
          <form onSubmit={handleCreate} className="grid gap-3 md:grid-cols-3">
            <Input required placeholder="Product Code / SKU (e.g. SHP-109)" value={sku} onChange={(e) => setSku(e.target.value)} />
            <Input required placeholder="Product Name" value={name} onChange={(e) => setName(e.target.value)} />
            <Input required placeholder="Category" value={category} onChange={(e) => setCategory(e.target.value)} />
            <Input
              type="number"
              min={1}
              required
              placeholder="Price"
              value={price}
              onChange={(e) => setPrice(Number(e.target.value))}
            />
            <Input
              type="number"
              min={0}
              required
              placeholder="Stock Qty"
              value={stockQty}
              onChange={(e) => setStockQty(Number(e.target.value))}
            />
            <Input placeholder="Warranty Info" value={warranty} onChange={(e) => setWarranty(e.target.value)} />
            <div className="md:col-span-2">
              <Input
                placeholder="Product description & key highlights"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </div>
            <Button type="submit" variant="primary" disabled={saving}>
              {saving ? "Saving..." : "Save Product"}
            </Button>
          </form>
        </Card>
      )}

      {loading ? (
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Loading product catalog...</Card>
      ) : products.length === 0 ? (
        <EmptyState title="No products found" description="Add your first product to populate the store catalog." />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {products.map((p) => (
            <Card key={p.id} className="flex flex-col justify-between">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <Badge tone="blue">{p.category}</Badge>
                    <h3 className="mt-2 font-semibold">{p.name}</h3>
                    <p className="font-mono text-xs text-[var(--ink-muted)]">{p.sku}</p>
                  </div>
                  <div className="text-right">
                    <p className="text-base font-bold">Rs. {p.price}</p>
                    <p className="text-xs text-[var(--ink-muted)]">{p.stock_qty} in stock</p>
                  </div>
                </div>
                <p className="mt-3 line-clamp-2 text-sm text-[var(--ink-muted)] ">
                  {p.description || "Verified ShopEase catalog item."}
                </p>
              </div>
              <div className="mt-4 flex items-center justify-between border-t border-[var(--border)] pt-3 ">
                <div className="flex items-center gap-1 text-sm">
                  <Star className="h-4 w-4 fill-amber-400 text-amber-400" />
                  <span className="font-semibold">{p.avg_rating.toFixed(1)}</span>
                  <span className="text-xs text-[var(--ink-muted)]">({p.review_count} reviews)</span>
                </div>
                <Link href={`/products/${p.id}`}>
                  <Button variant="outline" className="px-3 py-1 text-xs">
                    Details &amp; Reviews
                  </Button>
                </Link>
              </div>
            </Card>
          ))}
        </div>
      )}
    </SaaSShell>
  );
}
