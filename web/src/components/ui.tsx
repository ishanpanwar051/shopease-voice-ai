"use client";

import React from "react";
import { clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: (string | undefined | null | false)[]) {
  return twMerge(clsx(inputs));
}

export function Card({
  className,
  children,
}: {
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <div
      className={cn(
        "rounded-lg border border-[var(--border)] bg-[var(--surface)] p-5 text-[var(--ink)] shadow-[0_1px_2px_rgba(16,24,40,0.04)]",
        className
      )}
    >
      {children}
    </div>
  );
}

export function Button({
  variant = "default",
  className,
  children,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "default" | "primary" | "outline" | "ghost" | "danger";
}) {
  const variants: Record<string, string> = {
    default:
      "bg-[var(--ink)] text-[var(--bg)] hover:opacity-90 shadow-[0_1px_2px_rgba(16,24,40,0.08)]",
    primary:
      "bg-[var(--accent)] text-white hover:opacity-90 shadow-[0_1px_2px_rgba(16,24,40,0.08)]",
    outline:
      "border border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink)] hover:bg-[var(--surface-muted)]",
    ghost:
      "text-[var(--ink-muted)] hover:bg-[var(--surface-muted)] hover:text-[var(--ink)]",
    danger:
      "bg-red-600 text-white hover:bg-red-700",
  };
  return (
    <button
      className={cn(
        "inline-flex items-center justify-center gap-2 rounded-md px-3.5 py-2 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-45",
        variants[variant],
        className
      )}
      {...props}
    >
      {children}
    </button>
  );
}

export function Input({
  className,
  ...props
}: React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "w-full rounded-md border border-[var(--border-strong)] bg-[var(--surface)] px-3 py-2 text-sm text-[var(--ink)] placeholder:text-[var(--ink-muted)]/70 focus:border-[var(--accent)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/15",
        className
      )}
      {...props}
    />
  );
}

export function Badge({
  tone = "neutral",
  children,
}: {
  tone?: "neutral" | "green" | "amber" | "red" | "blue";
  children: React.ReactNode;
}) {
  const tones: Record<string, string> = {
    neutral:
      "border border-[var(--border)] bg-[var(--surface-muted)] text-[var(--ink-muted)]",
    green:
      "border border-emerald-600/20 bg-emerald-50 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-400",
    amber:
      "border border-amber-600/20 bg-amber-50 text-amber-700 dark:bg-amber-950/50 dark:text-amber-400",
    red:
      "border border-red-600/20 bg-red-50 text-red-700 dark:bg-red-950/50 dark:text-red-400",
    blue:
      "border border-teal-600/20 bg-teal-50 text-teal-700 dark:bg-teal-950/50 dark:text-teal-300",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium",
        tones[tone]
      )}
    >
      {children}
    </span>
  );
}

export function EmptyState({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <div className="rounded-lg border border-dashed border-[var(--border-strong)] bg-[var(--bg)] p-8 text-center">
      <p className="text-sm font-medium text-[var(--ink)]">{title}</p>
      <p className="mt-1 text-xs text-[var(--ink-muted)]">{description}</p>
    </div>
  );
}
