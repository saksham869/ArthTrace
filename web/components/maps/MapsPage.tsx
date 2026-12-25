"use client";

import { Ban } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { api, problemText, type FirmMaps, type StoredMap } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/format";
import { describeMap, versionState } from "@/lib/maps";
import { firmToShow } from "@/lib/settings";
import { readRecent } from "@/lib/storage";
import { usePageContext, useShell } from "../shell/AppShell";
import { Badge, CopyButton, EmptyState, ErrorState, Hash, Loading, Notice, PageHeader } from "../common/ui";

type Load = { state: "loading" } | { state: "ok"; value: FirmMaps } | { state: "failed"; message: string };

const DEMO_FIRM = "FIRM-DEMO";

// The layouts a firm's CAs have mapped (GET /firms/{firm}/maps): the maps its uploads and runs read with, and
// every version recorded. A map is made from a refused upload, in a case; here it can be read and withdrawn.
export default function MapsPage() {
  const router = useRouter();
  const params = useSearchParams();
  const { toast } = useShell();
  const asked = params.get("firm")?.trim() ?? "";
  const [firm, setFirm] = useState(asked);
  const [draft, setDraft] = useState(asked);
  const [data, setData] = useState<Load>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);
  usePageContext("Maps", firm || null);

  useEffect(() => {
    if (asked) {
      setFirm(asked);
      setDraft(asked);
      return;
    }
    let live = true;
    const show = (saved: string | null) => {
      if (!live) return;
      const chosen = firmToShow(saved, readRecent()[0]?.firm_ref, DEMO_FIRM); // localStorage is read only in the browser
      setFirm(chosen);
      setDraft(chosen);
    };
    api.settings().then(({ firm_ref }) => show(firm_ref), () => show(null));
    return () => {
      live = false;
    };
  }, [asked]);

  useEffect(() => {
    if (!firm) return;
    const controller = new AbortController();
    setData({ state: "loading" });
    api.firmMaps(firm, controller.signal).then(
      (value) => setData({ state: "ok", value }),
      (problem) => {
        if (controller.signal.aborted) return;
        setData({ state: "failed", message: problemText(problem, "The maps could not be loaded.") });
      },
    );
    return () => controller.abort();
  }, [firm, attempt]);

  function show(event: FormEvent) {
    event.preventDefault();
    const next = draft.trim();
    if (!next) return;
    router.replace(`/maps?firm=${encodeURIComponent(next)}`);
    setFirm(next);
  }

  const header = (
    <PageHeader
      title="Maps"
      description="The layouts a CA of the firm has mapped: banks' downloads and statements, lists of dividends such as a broker's report, a company's payment files from its ERP and its bank, payment gateways' settlement reports, the AIS's download of a client's sales of securities, and downloads of Form 26AS's tax deducted. The firm's uploads and runs read files in these layouts, and each run records the map version that read its files. A map is never changed: a new version takes its place for new runs, and runs made before keep theirs."
    />
  );

  const firmForm = (
    <form className="row" onSubmit={show} aria-label="Firm" style={{ alignItems: "flex-end" }}>
      <div className="field" style={{ minWidth: 220 }}>
        <label htmlFor="maps-firm">Firm reference</label>
        <input id="maps-firm" type="text" value={draft} onChange={(event) => setDraft(event.target.value)} autoComplete="off" spellCheck={false} />
      </div>
      <button type="submit" className="btn" disabled={!draft.trim() || draft.trim() === firm}>
        Show
      </button>
    </form>
  );

  if (data.state === "failed") {
    return (
      <>
        {header}
        {firmForm}
        <ErrorState title="The maps could not be loaded" message={data.message} onRetry={() => setAttempt((count) => count + 1)} />
      </>
    );
  }
  if (data.state === "loading" || !firm) {
    return (
      <>
        {header}
        <Loading text="Loading the maps…" />
      </>
    );
  }

  const value = data.value;
  return (
    <>
      {header}
      <div className="stack" style={{ gap: 16 }}>
        <div className="spread" style={{ alignItems: "flex-end" }}>
          {firmForm}
          <Badge tone={value.maps.length ? "good" : "neutral"}>
            {value.maps.length} {value.maps.length === 1 ? "map" : "maps"} in use for {value.firm_ref}
          </Badge>
        </div>
        <Notice tone="info">
          A new map is made from the file it is for: when a case refuses a CSV file, a workbook or a PDF that no reader knows, the uploader offers to map
          it, and asks which kind of file it is when the case reads more than one. Maps have no login yet, so anyone using this service on this computer
          can record or withdraw one.
        </Notice>

        {value.maps.length === 0 ? (
          <EmptyState title={`No maps for ${value.firm_ref} yet`}>Each one a CA of the firm confirms is listed here.</EmptyState>
        ) : (
          value.maps.map((item) => (
            <MapCard
              key={`${item.id}-${item.version}`}
              item={item}
              firm={value.firm_ref}
              onWithdrawn={(next) => {
                setData({ state: "ok", value: next });
                toast("good", `Map ${item.id} is withdrawn for ${value.firm_ref}. Runs made before keep version ${item.version}.`);
              }}
            />
          ))
        )}

        {value.history.length > 0 && (
          <section className="section" aria-labelledby="map-history">
            <div className="section-head">
              <div>
                <h2 id="map-history" style={{ fontSize: 16 }}>
                  Every version {value.firm_ref} has recorded
                </h2>
                <p>Oldest first. A replaced or withdrawn version stays here, and the runs that used it keep it.</p>
              </div>
            </div>
            <div className="section-body flush table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Map</th>
                    <th scope="col" className="hide-small">
                      Hash
                    </th>
                    <th scope="col">Confirmed</th>
                    <th scope="col" className="hide-small">
                      Recorded
                    </th>
                    <th scope="col">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {value.history.map((item) => {
                    const state = versionState(value.history, item);
                    return (
                      <tr key={`${item.id}-${item.version}`}>
                        <td className="small">
                          <span className="stack" style={{ gap: 2 }}>
                            <span className="mono">
                              {item.id} v{item.version}
                            </span>
                            <span className="tiny faint">{item.title}</span>
                          </span>
                        </td>
                        <td className="hide-small">
                          <Hash value={item.sha256} short />
                        </td>
                        <td className="small">
                          {item.map.confirmed_by}, {formatDate(item.map.confirmed_on)}
                        </td>
                        <td className="small hide-small">{formatDateTime(item.recorded_at)}</td>
                        <td>
                          {state.state === "withdrawn" ? (
                            <span className="stack" style={{ gap: 2, alignItems: "flex-start" }}>
                              <Badge>Withdrawn</Badge>
                              <span className="tiny faint">{formatDateTime(state.at)}</span>
                            </span>
                          ) : state.state === "replaced" ? (
                            <Badge>Replaced by version {state.by}</Badge>
                          ) : (
                            <Badge tone="good">In use</Badge>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </div>
    </>
  );
}

function MapCard({ item, firm, onWithdrawn }: { item: StoredMap; firm: string; onWithdrawn: (next: FirmMaps) => void }) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  async function withdraw() {
    setBusy(true);
    setProblem("");
    try {
      onWithdrawn(await api.withdrawMap(firm, item.id));
    } catch (failure) {
      setProblem(problemText(failure, "The map was not withdrawn."));
    } finally {
      setBusy(false);
      setAsking(false);
    }
  }

  return (
    <section className="section" aria-labelledby={`map-${item.id}`}>
      <div className="section-head">
        <div className="stack" style={{ gap: 2 }}>
          <h2 id={`map-${item.id}`} style={{ fontSize: 16 }}>
            {item.title}
          </h2>
          <span className="mono tiny faint">
            {item.id} · version {item.version} · {item.kind}
          </span>
        </div>
        <div className="row">
          <CopyButton text={JSON.stringify(item.map, null, 2)} label="Copy JSON" describe={`Copy JSON of ${item.id} version ${item.version}`} />
          {asking ? (
            <>
              <button type="button" className="btn sm danger" onClick={withdraw} disabled={busy}>
                <Ban size={14} aria-hidden="true" /> {busy ? "Withdrawing…" : `Withdraw version ${item.version}`}
              </button>
              <button type="button" className="btn ghost sm" onClick={() => setAsking(false)} disabled={busy}>
                Keep it
              </button>
            </>
          ) : (
            <button type="button" className="btn ghost sm" onClick={() => setAsking(true)}>
              <Ban size={14} aria-hidden="true" /> Withdraw
            </button>
          )}
        </div>
      </div>
      <div className="section-body stack" style={{ gap: 12 }}>
        {asking && (
          <Notice tone="warn">
            From then on, {firm}&apos;s uploads refuse files in this layout and its cases holding one cannot run, until a CA records a new version. Runs made before
            keep version {item.version}.
          </Notice>
        )}
        {problem && <Notice tone="bad">{problem}</Notice>}
        <dl className="params">
          {describeMap(item.map).map(([part, said]) => (
            <div key={part}>
              <dt>{part}</dt>
              <dd className={part === "Header" ? undefined : "mono"}>{said}</dd>
            </div>
          ))}
          <div>
            <dt>Confirmed</dt>
            <dd>
              {item.map.confirmed_by}, {formatDate(item.map.confirmed_on)}
              {item.map.note ? ` · ${item.map.note}` : ""}
            </dd>
          </div>
          <div>
            <dt>Hash</dt>
            <dd>
              <Hash value={item.sha256} />
            </dd>
          </div>
        </dl>
      </div>
    </section>
  );
}
