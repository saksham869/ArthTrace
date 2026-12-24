"use client";

import { useSearchParams } from "next/navigation";
import CaseView from "./CaseView";
import RecentCases from "./RecentCases";

// The case named in the address (/cases/?id=...), or the recent cases when none is.
export default function CasesPage() {
  const id = useSearchParams().get("id");
  return id ? <CaseView key={id} caseId={id} /> : <RecentCases />;
}
