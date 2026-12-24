"use client";

import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { api, problemText, type Settings } from "@/lib/api";
import { ErrorState, Loading } from "../common/ui";
import Welcome from "./Welcome";

type Load = { state: "loading" } | { state: "ok"; value: Settings } | { state: "failed"; message: string };

// The new case page shows the first start until the firm's reference is saved. A link that resumes a case
// (?case=) opens it as it is.
export default function FirstStart({ children }: { children: ReactNode }) {
  const resuming = useSearchParams().has("case");
  const [load, setLoad] = useState<Load>({ state: "loading" });

  const read = useCallback(() => {
    setLoad({ state: "loading" });
    api.settings().then(
      (value) => setLoad({ state: "ok", value }),
      (problem) => setLoad({ state: "failed", message: problemText(problem, "The settings could not be read.") }),
    );
  }, []);

  useEffect(() => {
    if (!resuming) read();
  }, [resuming, read]);

  function saved(value: Settings) {
    setLoad({ state: "ok", value });
    requestAnimationFrame(() => document.getElementById("main")?.focus()); // the new case page takes its place
  }

  if (resuming) return children;
  if (load.state === "loading") return <Loading text="Loading…" />;
  if (load.state === "failed") return <ErrorState title="The service did not answer" message={load.message} onRetry={read} />;
  return load.value.firm_ref ? children : <Welcome settings={load.value} onSaved={saved} />;
}
