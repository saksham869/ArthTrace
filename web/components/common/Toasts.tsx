"use client";

import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";

export type ToastKind = "good" | "bad" | "info";
export type ToastItem = { id: number; kind: ToastKind; text: string };

export default function Toasts({ items, onDismiss }: { items: ToastItem[]; onDismiss: (id: number) => void }) {
  return (
    <div className="toasts" aria-live="polite" aria-relevant="additions">
      {items.map((item) => (
        <div key={item.id} className={`toast ${item.kind}`} role={item.kind === "bad" ? "alert" : "status"}>
          {item.kind === "good" ? (
            <CheckCircle2 size={16} aria-hidden="true" />
          ) : item.kind === "bad" ? (
            <AlertCircle size={16} aria-hidden="true" />
          ) : (
            <Info size={16} aria-hidden="true" />
          )}
          <span className="grow">{item.text}</span>
          <button type="button" className="btn ghost icon sm" onClick={() => onDismiss(item.id)} aria-label="Dismiss">
            <X size={14} aria-hidden="true" />
          </button>
        </div>
      ))}
    </div>
  );
}
