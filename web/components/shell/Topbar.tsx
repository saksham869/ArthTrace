"use client";

import { ChevronRight, Menu, Moon, RefreshCw, Sun } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, API } from "@/lib/api";
import { readTheme, writeTheme, type Theme } from "@/lib/storage";
import type { PageContext } from "./AppShell";

type Status = { state: "checking" } | { state: "up"; engine: string } | { state: "down" };

export default function Topbar({ context, onMenu }: { context: PageContext; onMenu: () => void }) {
  const [status, setStatus] = useState<Status>({ state: "checking" });
  const [theme, setTheme] = useState<Theme>("light");

  const check = useCallback(() => {
    setStatus({ state: "checking" });
    api.service().then(
      (info) => setStatus({ state: "up", engine: info.engine }),
      () => setStatus({ state: "down" }),
    );
  }, []);

  useEffect(() => {
    check();
    setTheme((document.documentElement.dataset.theme as Theme) || readTheme() || "light");
  }, [check]);

  function toggleTheme() {
    const next: Theme = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    writeTheme(next);
    setTheme(next);
  }

  return (
    <header className="topbar">
      <button type="button" className="btn ghost icon menu-button" onClick={onMenu} aria-label="Open navigation">
        <Menu size={16} aria-hidden="true" />
      </button>
      <div className="crumbs grow">
        <span className="hide-narrow">Workspace</span>
        {context.page && (
          <>
            <ChevronRight size={14} aria-hidden="true" className="hide-narrow" />
            <strong>{context.page}</strong>
          </>
        )}
      </div>
      {context.firmRef && (
        <span className="chip hide-narrow" title="Firm reference of the case on screen">
          Firm <span className="mono">{context.firmRef}</span>
        </span>
      )}
      <span
        className="chip"
        role="status"
        title={status.state === "down" ? `No answer from ${API}` : `The ArthTrace service at ${API}`}
      >
        <span className={`dot ${status.state === "up" ? "good" : status.state === "down" ? "bad" : "warn"}`} aria-hidden="true" />
        {status.state === "up" && <span>Service · engine {status.engine}</span>}
        {status.state === "checking" && <span>Checking service…</span>}
        {status.state === "down" && (
          <>
            <span>Service not reachable</span>
            <button type="button" className="btn ghost icon sm" onClick={check} aria-label="Check the service again">
              <RefreshCw size={14} aria-hidden="true" />
            </button>
          </>
        )}
      </span>
      <button
        type="button"
        className="btn ghost icon"
        onClick={toggleTheme}
        aria-label={theme === "dark" ? "Switch to the light theme" : "Switch to the dark theme"}
        title={theme === "dark" ? "Light theme" : "Dark theme"}
      >
        {theme === "dark" ? <Sun size={16} aria-hidden="true" /> : <Moon size={16} aria-hidden="true" />}
      </button>
    </header>
  );
}
