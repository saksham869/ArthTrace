"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, FNO, problemText } from "@/lib/api";
import { runPath } from "@/lib/navigation";
import { rememberCase } from "@/lib/storage";

// Opening the sample case: the service makes and runs it the first time (POST /samples/itr3_fno), and the same
// case after; then its run opens.
export function useSampleCase() {
  const router = useRouter();
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState("");

  async function open() {
    if (opening) return;
    setOpening(true);
    setError("");
    try {
      const sample = await api.makeSample(FNO);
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
