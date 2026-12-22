import { Suspense } from "react";
import CaseFlow from "@/components/cases/CaseFlow";
import { Loading } from "@/components/common/ui";

export default function NewCasePage() {
  return (
    <Suspense fallback={<Loading text="Loading…" />}>
      <CaseFlow />
    </Suspense>
  );
}
