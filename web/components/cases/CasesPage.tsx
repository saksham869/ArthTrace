"use client";

import { useSearchParams } from "next/navigation";
import CaseList from "./CaseList";
import CaseView from "./CaseView";

// The case named in the address (/cases/?id=...), or every case in the data folder when none is.
export default function CasesPage() {
  const id = useSearchParams().get("id");
  return id ? <CaseView key={id} caseId={id} /> : <CaseList />;
}
