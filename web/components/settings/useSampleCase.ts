"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, FNO, problemText } from "@/lib/api";
import { runPath } from "@/lib/navigation";
import { rememberCase } from "@/lib/storage";

// Opening a sample case: the service makes and runs it the first time (POST /samples/{workflow}, the F&O one
// unless another is named), and the same case after; then its run opens.
export function useSampleCase(kind: string = FNO) {
  const router = useRouter();
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState("");

  async function open() {
    if (opening) return;
    setOpening(true);
    setError("");
    try {
      const sample = await api.makeSample(kind);
      const { id, firm_ref, case_ref, tax_year, workflow } = sample.case;
      rememberCase({ case_id: id, firm_ref, case_ref, tax_year, workflow, last_run_id: sample.run_id });
      router.push(runPath(sample.run_id));
    } catch (problem) {
      setError(problemText(problem, "The service did not answer."));
      setOpening(false);
    }
  }

  return { open, opening, error };
}
