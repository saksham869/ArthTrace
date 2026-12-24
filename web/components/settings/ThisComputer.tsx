"use client";

import { useCallback, useEffect, useState } from "react";
import type { AboutLoad } from "@/lib/about";
import { api, problemText } from "@/lib/api";
import AboutPanel from "./AboutPanel";
import ToolsPanel from "./ToolsPanel";

// The tools on this computer and this copy's version (GET /about), asked once for both sections. Check again asks
// again, so a tool installed since shows at once, with no restart.
export default function ThisComputer() {
  const [load, setLoad] = useState<AboutLoad>({ state: "loading" });
  const [asking, setAsking] = useState(false);

  const read = useCallback((again: boolean) => {
    if (again) setAsking(true);
    else setLoad({ state: "loading" });
    api.about().then(
      (value) => setLoad({ state: "ok", value }),
      (problem) => setLoad({ state: "failed", message: problemText(problem, "The service did not say.") }),
    ).finally(() => setAsking(false));
  }, []);

  useEffect(() => {
    read(false);
  }, [read]);

  return (
    <>
      <ToolsPanel load={load} asking={asking} onCheck={() => read(true)} />
      <AboutPanel load={load} />
    </>
  );
}
