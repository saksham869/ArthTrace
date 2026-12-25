"use client";

// Small shared pieces: amounts, badges, states, the page header and a copy button.
import { AlertCircle, AlertTriangle, Check, CheckCircle2, Copy, Info, Loader2, RefreshCw } from "lucide-react";
import { useState, type ReactNode } from "react";
import { exactTitle, formatInr, isNegative, shortHash, WAITING } from "@/lib/format";

// A rupee amount from the service: Indian grouping, the exact value in the title, and a figure that waits
// for the CA shown as such, never as ₹0.
export function Amount({ value, currency = "INR" }: { value: string | null | undefined; currency?: string }) {
  if (value === null || value === undefined) return <span className="waiting">{WAITING}</span>;
  if (currency !== "INR") {
    return (
      <span className={`amount${isNegative(value) ? " negative" : ""}`} title={exactTitle(value, currency)}>
        {currency} {value}
      </span>
    );
  }
  return (
    <span className={`amount${isNegative(value) ? " negative" : ""}`} title={exactTitle(value)}>
      {formatInr(value)}
    </span>
  );
}

export type Tone = "good" | "bad" | "warn" | "info" | "accent" | "neutral";

export function Badge({ tone = "neutral", children, title, code = false }: { tone?: Tone; children: ReactNode; title?: string; code?: boolean }) {
  return (
    <span className={`badge ${tone === "neutral" ? "" : tone}${code ? " code" : ""}`} title={title}>
      {children}
    </span>
  );
}

export function AwaitingBadge() {
  return (
    <Badge tone="warn" title="The rule behind this figure has not been confirmed by a CA yet">
      Awaiting CA confirmation
    </Badge>
  );
}

export function OriginBadge({ origin }: { origin: "real" | "synthetic" | string }) {
  return origin === "real" ? (
    <Badge tone="bad" title="Files from a real client: handle as confidential">
      Real client files
    </Badge>
  ) : (
    <Badge tone="info" title="Made-up test files">
      Synthetic test data
    </Badge>
  );
}

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      {actions && <div className="row">{actions}</div>}
    </div>
  );
}

export function Loading({ text }: { text: string }) {
  return (
    <span className="loading-line" role="status">
      <Loader2 size={16} className="spin" aria-hidden="true" />
      {text}
    </span>
  );
}

// level 2 where the empty state is the page's first section under its h1, so the headings do not skip a level.
export function EmptyState({ title, children, action, level = 3 }: { title: string; children?: ReactNode; action?: ReactNode; level?: 2 | 3 }) {
  const Heading = level === 2 ? "h2" : "h3";
  return (
    <div className="state">
      <Heading>{title}</Heading>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

export function ErrorState({ title, message, onRetry }: { title: string; message: string; onRetry?: () => void }) {
  return (
    <div className="state" role="alert">
      <AlertCircle size={20} aria-hidden="true" style={{ color: "var(--bad)" }} />
      <h3>{title}</h3>
      <p>{message}</p>
      {onRetry && (
        <button type="button" className="btn" onClick={onRetry}>
          <RefreshCw size={14} aria-hidden="true" /> Try again
        </button>
      )}
    </div>
  );
}

export function Notice({ tone = "info", children }: { tone?: "good" | "bad" | "warn" | "info"; children: ReactNode }) {
  const Icon = tone === "good" ? CheckCircle2 : tone === "bad" ? AlertCircle : tone === "warn" ? AlertTriangle : Info;
  return (
    <div className={`notice ${tone}`} role={tone === "bad" ? "alert" : undefined}>
      <Icon size={16} aria-hidden="true" />
      <div className="notice-text">{children}</div>
    </div>
  );
}

// describe: what a screen reader hears, when the text itself is too long to read out, such as a map's JSON.
export function CopyButton({ text, label = "Copy", describe }: { text: string; label?: string; describe?: string }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }
  return (
    <button type="button" className="btn sm" onClick={copy} aria-label={describe ?? `${label}: ${text}`}>
      {copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
      {copied ? "Copied" : label}
    </button>
  );
}

export function Hash({ value, short = false }: { value: string; short?: boolean }) {
  return (
    <span className="hash" title={value}>
      {short ? shortHash(value) : value}
    </span>
  );
}
