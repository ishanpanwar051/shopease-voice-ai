"use client";

import React, { useCallback, useEffect, useState } from "react";
import { BookOpen, Search, Trash2, Upload } from "lucide-react";
import { SaaSShell } from "@/components/SaaSShell";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";
import { apiRequest, getCsrfToken } from "@/lib/api";
import { formatCategoryLabel, toFriendlyError } from "@/lib/format";

interface KnowledgeDoc {
  id: number;
  title: string;
  doc_type: string;
  filename: string;
  chunk_count: number;
  vector_indexed: boolean;
  preview: string;
  created_at: string | null;
}

interface SearchHit {
  doc_id: number;
  title: string;
  doc_type: string;
  snippet: string;
  score: number;
}

export default function KnowledgeBasePage() {
  const [docs, setDocs] = useState<KnowledgeDoc[]>([]);
  const [qdrantConfigured, setQdrantConfigured] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [title, setTitle] = useState("");
  const [docType, setDocType] = useState("policy");
  const [contentText, setContentText] = useState("");
  const [pdfFile, setPdfFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchBackend, setSearchBackend] = useState("");
  const [hits, setHits] = useState<SearchHit[]>([]);

  const loadKnowledge = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await apiRequest<{ qdrant_configured: boolean; documents: KnowledgeDoc[] }>(
        "/api/knowledge"
      );
      setDocs(data.documents);
      setQdrantConfigured(data.qdrant_configured);
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't load your policy documents. Please try again."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadKnowledge();
  }, [loadKnowledge]);

  async function handleTextIngest(e: React.FormEvent) {
    e.preventDefault();
    setUploading(true);
    setError("");
    setNotice("");
    try {
      const res = await apiRequest<{ message: string }>("/api/knowledge", {
        method: "POST",
        body: JSON.stringify({ title, doc_type: docType, content_text: contentText }),
      });
      setNotice(res.message);
      setTitle("");
      setContentText("");
      await loadKnowledge();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't save this policy document. Please try again."));
    } finally {
      setUploading(false);
    }
  }

  async function handleFileUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!pdfFile) return;
    setUploading(true);
    setError("");
    setNotice("");
    try {
      const fd = new FormData();
      fd.append("title", title || pdfFile.name);
      fd.append("doc_type", docType);
      fd.append("file", pdfFile);
      const csrf = getCsrfToken();
      const res = await fetch("/api/knowledge/upload", {
        method: "POST",
        credentials: "include",
        headers: csrf ? { "X-CSRF-Token": csrf } : {},
        body: fd,
      });
      const body = await res.json();
      if (!res.ok) throw new Error(body.detail || "Upload failed");
      setNotice(body.message);
      setPdfFile(null);
      setTitle("");
      await loadKnowledge();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't upload this file. Please try again."));
    } finally {
      setUploading(false);
    }
  }

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    if (!searchQuery.trim()) return;
    setError("");
    try {
      const res = await apiRequest<{ backend: string; hits: SearchHit[] }>("/api/knowledge/search", {
        method: "POST",
        body: JSON.stringify({ query: searchQuery, top_k: 3 }),
      });
      setSearchBackend(res.backend);
      setHits(res.hits);
    } catch (err) {
      setError(toFriendlyError(err, "Policy search did not complete. Please try again."));
    }
  }

  async function handleDelete(id: number) {
    try {
      await apiRequest(`/api/knowledge/${id}`, { method: "DELETE" });
      await loadKnowledge();
    } catch (err) {
      setError(toFriendlyError(err, "We couldn't remove this document. Please try again."));
    }
  }

  return (
    <SaaSShell
      title="Policies & FAQs"
      subtitle="Upload PDFs, shipping policies, FAQs, and guides used by your assistant to answer questions accurately."
    >
      <div className="mb-4 flex items-center justify-between">
        <Badge tone={qdrantConfigured ? "green" : "neutral"}>
          Policy Search: {qdrantConfigured ? "Enhanced Search Active" : "Built-in Store Search"}
        </Badge>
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

      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        <Card>
          <h3 className="mb-3 text-base font-semibold">Add Policy / FAQ Document</h3>
          <form onSubmit={handleTextIngest} className="space-y-3">
            <div className="grid gap-2 sm:grid-cols-3">
              <Input
                required
                className="sm:col-span-2"
                placeholder="Document Title (e.g. Warranty Guide)"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
              <select
                className="rounded-md border border-[var(--border-strong)] bg-[var(--bg)] px-3 py-2 text-sm text-[var(--ink)]"
                value={docType}
                onChange={(e) => setDocType(e.target.value)}
              >
                <option value="policy">Policy</option>
                <option value="shipping">Shipping</option>
                <option value="warranty">Warranty</option>
                <option value="manual">Manual</option>
                <option value="faq">FAQ</option>
              </select>
            </div>
            <textarea
              required
              rows={4}
              className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg)] text-[var(--ink)] p-3 text-sm  "
              placeholder="Paste exact return rules, shipping timelines, or warranty conditions..."
              value={contentText}
              onChange={(e) => setContentText(e.target.value)}
            />
            <Button type="submit" variant="primary" disabled={uploading}>
              Save Policy
            </Button>
          </form>

          <form onSubmit={handleFileUpload} className="mt-4 flex flex-wrap items-center gap-2 border-t border-[var(--border)] pt-4 ">
            <input
              type="file"
              accept=".pdf,.txt,.md"
              className="text-xs"
              onChange={(e) => setPdfFile(e.target.files?.[0] || null)}
            />
            <Button type="submit" variant="outline" disabled={!pdfFile || uploading}>
              <Upload className="h-4 w-4" />
              Upload PDF/TXT
            </Button>
          </form>
        </Card>

        <Card>
          <h3 className="mb-3 text-base font-semibold">Test Policy Lookup</h3>
          <form onSubmit={handleSearch} className="flex gap-2">
            <Input
              placeholder="Ask a policy question (e.g. damaged return window)..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
            <Button type="submit" variant="primary">
              <Search className="h-4 w-4" />
              Search
            </Button>
          </form>
          {searchBackend && (
            <p className="mt-2 text-xs text-[var(--ink-muted)]">Top matching policy answers</p>
          )}
          <div className="mt-4 space-y-2">
            {hits.map((h, i) => (
              <div key={`${h.doc_id}-${i}`} className="rounded-md border border-[var(--border)] p-3 text-sm ">
                <div className="flex items-center justify-between text-xs font-medium text-[var(--accent)]">
                  <span>
                    {h.title} ({formatCategoryLabel(h.doc_type)})
                  </span>
                  <span>Match: {Math.min(100, Math.round(h.score * 100))}%</span>
                </div>
                <p className="mt-1 text-xs text-[var(--ink-muted)] ">{h.snippet}</p>
              </div>
            ))}
          </div>
        </Card>
      </div>

      {loading ? (
        <Card className="py-10 text-center text-sm text-[var(--ink-muted)]">Loading documents...</Card>
      ) : docs.length === 0 ? (
        <EmptyState title="No Policy Documents" description="Upload store policies or FAQs so your phone assistant can answer accurately." />
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {docs.map((d) => (
            <Card key={d.id}>
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  <BookOpen className="h-4 w-4 text-[var(--accent)]" />
                  <div>
                    <h4 className="font-semibold">{d.title}</h4>
                    <p className="text-xs text-[var(--ink-muted)]">
                      {formatCategoryLabel(d.doc_type)} · {d.chunk_count} sections · {d.filename || "Saved note"}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Badge tone="green">Ready</Badge>
                  <Button variant="ghost" className="p-1.5 text-red-600" onClick={() => handleDelete(d.id)}>
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
              </div>
              <p className="mt-3 line-clamp-2 text-xs text-[var(--ink-muted)]">{d.preview}</p>
            </Card>
          ))}
        </div>
      )}
    </SaaSShell>
  );
}
