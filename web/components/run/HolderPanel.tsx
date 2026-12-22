"use client";

import type { HolderCheck } from "@/lib/api";
import { holderLine, holderPlaces } from "@/lib/holders";
import { Badge } from "../common/ui";

// Whether the case's files are one person's: the holder check's verdict, and where each file prints its holder.
// No value is shown, because the engine keeps none: the CA reads it in the file, at the place given.
export default function HolderPanel({ check, fileNames }: { check: HolderCheck | null | undefined; fileNames: Record<string, string> }) {
  const line = holderLine(check);
  if (!line || !check) return null;
  const tone = line.tone === "neutral" ? undefined : line.tone;
  return (
    <div className="stack" style={{ gap: 6 }} aria-label="Holder check">
      <span className="row" style={{ gap: 8 }}>
        <Badge tone={tone}>Holder</Badge>
        <strong className="small">{line.title}</strong>
      </span>
      <span className="small muted">{line.detail}</span>
      {check.documents.some((item) => item.marks.length > 0) && (
        <details className="small">
          <summary className="muted">Where each file names its holder</summary>
          <ul className="plain-list">
            {holderPlaces(check, fileNames).map((item) => (
              <li key={item.file}>
                <span className="mono tiny wrap-anywhere">{item.file}</span>: <span className="muted">{item.where}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
