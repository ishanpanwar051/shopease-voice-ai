"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, ShieldCheck, Star } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import { toFriendlyError } from "@/lib/format";

interface ProductDetail {
  id: number;
  sku: string;
  name: string;
  category: string;
  price: number;
  stock_qty: number;
  description: string;
  specifications: Record<string, string>;
  return_window_days: number;
  warranty_info: string;
  avg_rating: number;
  review_count: number;
  reviews: {
    id: number;
    customer_name: string;
    rating: number;
    title: string;
    comment: string;
    reported_issue: string;
    verified_purchase: boolean;
    created_at: string | null;
  }[];
}

export default function ProductDetailPage() {
  const params = useParams<{ id: string }>();
  const [product, setProduct] = useState<ProductDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [reviewer, setReviewer] = useState("");
  const [rating, setRating] = useState(5);
  const [title, setTitle] = useState("");
  const [comment, setComment] = useState("");
  const [issue, setIssue] = useState("");
  const [saving, setSaving] = useState(false);

  const loadProduct = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await apiRequest<ProductDetail>(`/api/products/${params.id}`);
      setProduct(data);
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't load product details."));
    } finally {
      setLoading(false);
    }
  }, [params.id]);

  useEffect(() => {
    loadProduct();
  }, [loadProduct]);

  async function handleReview(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError("");
    try {
      await apiRequest(`/api/products/${params.id}/reviews`, {
        method: "POST",
        body: JSON.stringify({
          customer_name: reviewer,
          rating: Number(rating),
          title,
          comment,
          reported_issue: issue,
          verified_purchase: true,
        }),
      });
      setReviewer("");
      setTitle("");
      setComment("");
      setIssue("");
      await loadProduct();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't save this review. Please try again."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <SaaSShell
      title={product ? product.name : "Product Details"}
      subtitle={product ? `${product.sku} · ${product.category}` : "Specifications, warranty & reviews"}
    >
      <div className="mb-4">
        <Link href="/products">
          <Button variant="outline" className="px-3 py-1.5 text-xs">
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Products
          </Button>
        </Link>
      </div>

      {error && (
        <Card className="mb-4 border-red-200 bg-red-50 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300">
          {error}
        </Card>
      )}

      {loading ? (
        <Card className="py-12 text-center text-sm text-[var(--ink-muted)]">Loading product details...</Card>
      ) : !product ? (
        <EmptyState title="Product not found" description="We couldn't find this product in your store catalog." />
      ) : (
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="space-y-6 lg:col-span-2">
            <Card>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-lg font-semibold">Rs. {product.price}</h3>
                  <p className="text-xs text-[var(--ink-muted)]">
                    {product.stock_qty} units available · {product.return_window_days}-day return policy
                  </p>
                </div>
                <div className="flex items-center gap-1 rounded-md bg-amber-50 px-3 py-1.5 text-amber-700 dark:bg-amber-950/40 dark:text-amber-300">
                  <Star className="h-4 w-4 fill-amber-400 text-amber-400" />
                  <span className="font-semibold">{product.avg_rating.toFixed(1)}</span>
                  <span className="text-xs">({product.review_count} verified reviews)</span>
                </div>
              </div>
              <p className="mt-4 text-sm text-[var(--ink)]">{product.description}</p>
              <div className="mt-4 flex items-center gap-2 text-sm text-emerald-700 dark:text-emerald-400">
                <ShieldCheck className="h-4 w-4" />
                <span>{product.warranty_info}</span>
              </div>

              {Object.keys(product.specifications).length > 0 && (
                <div className="mt-5 border-t border-[var(--border)] pt-4 ">
                  <h4 className="mb-2 text-xs font-semibold uppercase text-[var(--ink-muted)]">Specifications</h4>
                  <div className="grid gap-2 sm:grid-cols-2">
                    {Object.entries(product.specifications).map(([k, v]) => (
                      <div key={k} className="rounded-md bg-[var(--surface-muted)] px-3 py-2 text-sm ">
                        <span className="text-xs text-[var(--ink-muted)]">{k}: </span>
                        <span className="font-medium">{String(v)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </Card>

            <Card>
              <h3 className="mb-4 text-base font-semibold">Verified Customer Reviews</h3>
              {product.reviews.length === 0 ? (
                <p className="text-sm text-[var(--ink-muted)]">No reviews recorded yet for this product.</p>
              ) : (
                <div className="space-y-3">
                  {product.reviews.map((r) => (
                    <div key={r.id} className="rounded-md border border-[var(--border)] p-4 ">
                      <div className="flex items-center justify-between gap-2">
                        <div className="font-medium">
                          {r.customer_name} {r.title ? `— ${r.title}` : ""}
                        </div>
                        <Badge tone={r.rating >= 4 ? "green" : r.rating === 3 ? "amber" : "red"}>
                          {r.rating} / 5
                        </Badge>
                      </div>
                      <p className="mt-2 text-sm text-[var(--ink-muted)] ">{r.comment}</p>
                      {r.reported_issue && (
                        <p className="mt-1 text-xs text-amber-600">Reported issue: {r.reported_issue}</p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>

          <Card>
            <h3 className="mb-3 text-base font-semibold">Log Verified Customer Review</h3>
            <form onSubmit={handleReview} className="space-y-3">
              <Input
                required
                placeholder="Customer Name"
                value={reviewer}
                onChange={(e) => setReviewer(e.target.value)}
              />
              <select
                className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg)] px-3 py-2 text-sm text-[var(--ink)]"
                value={rating}
                onChange={(e) => setRating(Number(e.target.value))}
              >
                {[5, 4, 3, 2, 1].map((n) => (
                  <option key={n} value={n}>
                    {n} Stars
                  </option>
                ))}
              </select>
              <Input placeholder="Headline" value={title} onChange={(e) => setTitle(e.target.value)} />
              <Input
                required
                placeholder="Review details"
                value={comment}
                onChange={(e) => setComment(e.target.value)}
              />
              <Input
                placeholder="Reported issue (optional)"
                value={issue}
                onChange={(e) => setIssue(e.target.value)}
              />
              <Button type="submit" variant="primary" className="w-full" disabled={saving}>
                {saving ? "Submitting..." : "Publish Review"}
              </Button>
            </form>
          </Card>
        </div>
      )}
    </SaaSShell>
  );
}
