"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api, problemText, type FirmRules, type Workflow } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/format";
import { confirmedCount, rulesByWorkflow, signOffKey } from "@/lib/rules";
import { firmToShow } from "@/lib/settings";
import { readRecent } from "@/lib/storage";
import { orderWorkflows } from "@/lib/workflow";
import { usePageContext, useShell } from "../shell/AppShell";
import { Badge, ErrorState, Hash, Loading, Notice, PageHeader } from "../common/ui";
import RuleCard from "./RuleCard";

type Load = { state: "loading" } | { state: "ok"; value: FirmRules } | { state: "failed"; message: string };

const DEMO_FIRM = "FIRM-DEMO";

// Every rule the engine applies, with a firm's sign-off on each (GET /firms/{firm}/rules). The firm comes from
// the address (?firm=), else it is the firm's own reference, else the firm of the most recent case in this
// browser, else the demo firm.
export default function RulesPage() {
  const router = useRouter();
  const params = useSearchParams();
  const { toast } = useShell();
  const asked = params.get("firm")?.trim() ?? "";
  const [firm, setFirm] = useState(asked);
  const [draft, setDraft] = useState(asked);
  const [data, setData] = useState<Load>({ state: "loading" });
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [attempt, setAttempt] = useState(0);
  usePageContext("Rules", firm || null);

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
    api.workflows().then((listed) => setWorkflows(orderWorkflows(listed)), () => setWorkflows([]));
  }, []);

  useEffect(() => {
    if (!firm) return;
    const controller = new AbortController();
    setData({ state: "loading" });
    api.firmRules(firm, controller.signal).then(
      (value) => setData({ state: "ok", value }),
      (problem) => {
        if (controller.signal.aborted) return;
        setData({ state: "failed", message: problemText(problem, "The rules could not be loaded.") });
      },
    );
    return () => controller.abort();
  }, [firm, attempt]);

  // A link such as /rules?firm=…#PNL-FIFO-0.1.0-af1068a9 lands on that rule once the list is shown.
  useEffect(() => {
    if (data.state !== "ok" || typeof window === "undefined" || !window.location.hash) return;
    const target = document.getElementById(decodeURIComponent(window.location.hash.slice(1)));
    target?.scrollIntoView({ block: "start" });
    target?.classList.add("flash");
  }, [data.state]);

  function show(event: FormEvent) {
    event.preventDefault();
    const next = draft.trim();
    if (!next) return;
    router.replace(`/rules?firm=${encodeURIComponent(next)}`);
    setFirm(next);
  }

  const changed = useCallback(
    (message: string, next?: FirmRules) => {
      toast("good", message);
      if (next) setData({ state: "ok", value: next });
      else setAttempt((count) => count + 1);
    },
    [toast],
  );

  const header = (
    <PageHeader
      title="Rules"
      description="Every rule the engine applies, with its basis in law or method and its exact parameters. A CA of the firm signs off a rule version once; each of the firm's cases records the sign-off from its next run, and a run made before keeps what it had."
    />
  );

  const firmForm = (
    <form className="row" onSubmit={show} aria-label="Firm" style={{ alignItems: "flex-end" }}>
      <div className="field" style={{ minWidth: 220 }}>
        <label htmlFor="rules-firm">Firm reference</label>
        <input id="rules-firm" type="text" value={draft} onChange={(event) => setDraft(event.target.value)} autoComplete="off" spellCheck={false} />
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
        <ErrorState title="The rules could not be loaded" message={data.message} onRetry={() => setAttempt((count) => count + 1)} />
      </>
    );
  }
  if (data.state === "loading" || !firm) {
    return (
      <>
        {header}
        <Loading text="Loading the rules…" />
      </>
    );
  }

  const value = data.value;
  const groups = rulesByWorkflow(value.rules, workflows);
  const confirmed = confirmedCount(value.rules);

  return (
    <>
      {header}
      <div className="stack" style={{ gap: 16 }}>
        <div className="spread" style={{ alignItems: "flex-end" }}>
          {firmForm}
          <Badge tone={confirmed === value.rules.length ? "good" : "warn"}>
            {confirmed} of {value.rules.length} rule versions confirmed for {value.firm_ref}
          </Badge>
        </div>
        <Notice tone="info">
          A sign-off names the CA by a reference, never a name, and covers one rule version and its parameter hash only: when the engine changes a rule&apos;s
          parameters, that is a new version, and it waits for a sign-off of its own. Sign-offs have no login yet, so anyone using this service on this
          computer can record or withdraw one.
        </Notice>

        {groups.map((group) => (
          <section key={group.workflow} className="section" aria-labelledby={`rules-${group.workflow}`}>
            <div className="section-head">
              <div className="stack" style={{ gap: 2 }}>
                <h2 id={`rules-${group.workflow}`} style={{ fontSize: 16 }}>
                  {group.title}
                </h2>
                <span className="mono tiny faint">{group.workflow}</span>
              </div>
              <span className="small muted">
                {confirmedCount(group.rules)} of {group.rules.length} confirmed
              </span>
            </div>
            <div className="section-body stack" style={{ gap: 12 }}>
              {group.rules.map((rule) => (
                <RuleCard key={`${group.workflow}-${rule.id}-${rule.version}-${rule.params_sha256}`} rule={rule} firm={value.firm_ref} onChanged={changed} />
              ))}
            </div>
          </section>
        ))}

        {value.confirmations.length > 0 && (
          <section className="section" aria-labelledby="sign-off-history">
            <div className="section-head">
              <div>
                <h2 id="sign-off-history" style={{ fontSize: 16 }}>
                  Every sign-off {value.firm_ref} has recorded
                </h2>
                <p>Oldest first. A withdrawn sign-off stays here; the runs that recorded it keep it.</p>
              </div>
            </div>
            <div className="section-body flush table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Rule</th>
                    <th scope="col" className="hide-small">
                      Parameter hash
                    </th>
                    <th scope="col">Confirmed</th>
                    <th scope="col" className="hide-small">
                      Recorded
                    </th>
                    <th scope="col">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {value.confirmations.map((item) => (
                    <tr key={`${signOffKey(item)}-${item.recorded_at}`}>
                      <td className="mono small">
                        {item.rule_id} {item.version}
                      </td>
                      <td className="hide-small">
                        <Hash value={item.params_sha256} short />
                      </td>
                      <td className="small">
                        <span className="stack" style={{ gap: 2 }}>
                          <span>
                            {item.confirmed_by}, {formatDate(item.confirmed_on)}
                          </span>
                          {item.note && <span className="tiny faint">{item.note}</span>}
                        </span>
                      </td>
                      <td className="small hide-small">{formatDateTime(item.recorded_at)}</td>
                      <td>
                        {item.withdrawn_at ? (
                          <span className="stack" style={{ gap: 2, alignItems: "flex-start" }}>
                            <Badge>Withdrawn</Badge>
                            <span className="tiny faint">{formatDateTime(item.withdrawn_at)}</span>
                          </span>
                        ) : item.in_catalogue === false ? (
                          <Badge tone="warn" title="The engine no longer applies this version, so this sign-off covers nothing new">
                            Version no longer applied
                          </Badge>
                        ) : (
                          <Badge tone="good">In force</Badge>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </div>
    </>
  );
}
