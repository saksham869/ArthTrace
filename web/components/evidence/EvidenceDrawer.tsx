"use client";

import { ArrowLeft, ChevronRight, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { api, ApiError, problemText } from "@/lib/api";
import { classify, type Evidence } from "@/lib/evidence";
import Drawer from "../common/Drawer";
import { Loading, Notice } from "../common/ui";
import { RateLine, SourceLine } from "./Source";
import {
  ConversionView,
  CreditView,
  DividendsView,
  EntryView,
  FigureView,
  LedgerView,
  LineView,
  MatchView,
  ReconView,
  TaxView,
  type Open,
  type RateItem,
  type SourceItem,
} from "./views";

type Step =
  | { level: "figure" | "record"; id: string; label: string }
  | { level: "source"; label: string; lines: SourceItem[]; rate?: RateItem; note?: string };

type Loaded = { state: "loading" } | { state: "ok"; evidence: Evidence } | { state: "missing"; message: string } | { state: "failed"; message: string };

const LEVEL_WORD = { figure: "Figure", record: "Record", source: "Source" } as const;

// Figure → record → source, one level at a time, with the way back always shown.
export default function EvidenceDrawer({ start, onClose }: { start: { id: string; label: string } | null; onClose: () => void }) {
  const [trail, setTrail] = useState<Step[]>([]);
  const [loaded, setLoaded] = useState<Record<string, Loaded>>({});
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    setTrail(start ? [{ level: "figure", id: start.id, label: start.label }] : []);
  }, [start]);

  const current = trail[trail.length - 1];
  const currentId = current && current.level !== "source" ? current.id : null;

  useEffect(() => {
    if (!currentId) return;
    const known = loaded[currentId];
    if (known && known.state !== "failed") return;
    const controller = new AbortController();
    setLoaded((all) => ({ ...all, [currentId]: { state: "loading" } }));
    api.evidence<unknown>(currentId, controller.signal).then(
      (body) => setLoaded((all) => ({ ...all, [currentId]: { state: "ok", evidence: classify(body) } })),
      (problem) => {
        if (controller.signal.aborted) return;
        const message = problemText(problem, "The evidence could not be loaded.");
        setLoaded((all) => ({
          ...all,
          [currentId]: problem instanceof ApiError && problem.status === 404 ? { state: "missing", message } : { state: "failed", message },
        }));
      },
    );
    return () => controller.abort();
    // `loaded` is read, not watched: a fetch starts only when the step or a retry changes.
  }, [currentId, attempt]);

  // A new level replaces what had focus, so focus moves to the panel, where Tab starts again.
  useEffect(() => {
    if (trail.length) (document.querySelector(".drawer") as HTMLElement | null)?.focus();
  }, [trail.length]);

  const open: Open = (next) => setTrail((steps) => [...steps, next]);
  const back = () => setTrail((steps) => steps.slice(0, -1));

  if (!start || !current) return null;
  const state = currentId ? loaded[currentId] : undefined;

  return (
    <Drawer
      open
      onClose={onClose}
      label="Evidence"
      title={current.label}
      subtitle={
        <nav aria-label="Evidence trail" className="breadcrumb">
          {trail.map((step, index) => {
            const last = index === trail.length - 1;
            return (
              <span key={`${index}-${step.label}`} className="row" style={{ gap: 4 }}>
                {index > 0 && <ChevronRight size={12} aria-hidden="true" />}
                {last ? (
                  <span aria-current="step">{LEVEL_WORD[step.level]}</span>
                ) : (
                  <button type="button" onClick={() => setTrail(trail.slice(0, index + 1))} title={step.label}>
                    {LEVEL_WORD[step.level]}
                  </button>
                )}
              </span>
            );
          })}
        </nav>
      }
      footer={
        <div className="spread">
          {trail.length > 1 ? (
            <button type="button" className="btn" onClick={back} data-autofocus>
              <ArrowLeft size={14} aria-hidden="true" /> Back to {LEVEL_WORD[trail[trail.length - 2].level].toLowerCase()}
            </button>
          ) : (
            <span className="tiny faint">
              <kbd>Esc</kbd> closes
            </span>
          )}
          <button type="button" className="btn ghost" onClick={onClose}>
            Close
          </button>
        </div>
      }
    >
      {current.level === "source" ? (
        <>
          {current.note && <p className="small muted">{current.note}</p>}
          {current.lines.map((line) => (
            <SourceLine key={`${line.source.file}-${line.source.page}-${line.source.row}`} title={line.title} source={line.source} />
          ))}
          {current.rate && <RateLine rate={current.rate} />}
          <p className="tiny faint">Every cell is shown as the file wrote it. The highlighted cells carry the values the engine read.</p>
        </>
      ) : !state || state.state === "loading" ? (
        <Loading text="Loading the evidence…" />
      ) : state.state === "missing" ? (
        <Notice tone="warn">Not found: {state.message}. The run may be from before this evidence was kept.</Notice>
      ) : state.state === "failed" ? (
        <div className="stack">
          <Notice tone="bad">{state.message}</Notice>
          <div>
            <button type="button" className="btn" onClick={() => setAttempt((count) => count + 1)}>
              <RefreshCw size={14} aria-hidden="true" /> Try again
            </button>
          </div>
        </div>
      ) : (
        <EvidenceView evidence={state.evidence} open={open} />
      )}
    </Drawer>
  );
}

function EvidenceView({ evidence, open }: { evidence: Evidence; open: Open }) {
  switch (evidence.kind) {
    case "figure":
      return <FigureView body={evidence.body} open={open} />;
    case "match":
      return <MatchView body={evidence.body} open={open} />;
    case "dividends":
      return <DividendsView body={evidence.body} open={open} />;
    case "conversion":
      return <ConversionView body={evidence.body} open={open} />;
    case "credit":
      return <CreditView body={evidence.body} open={open} />;
    case "tax":
      return <TaxView body={evidence.body} open={open} />;
    case "ledger":
      return <LedgerView body={evidence.body} open={open} />;
    case "entry":
      return <EntryView body={evidence.body} open={open} />;
    case "recon":
      return <ReconView body={evidence.body} open={open} />;
    case "line":
      return <LineView body={evidence.body} open={open} />;
    default:
      return <Notice tone="warn">The service answered in a shape this screen does not know, so nothing is shown rather than guessed.</Notice>;
  }
}
