import { Suspense } from "react";
import CasesPage from "@/components/cases/CasesPage";
import { Loading } from "@/components/common/ui";

export default function Cases() {
  return (
    <Suspense fallback={<Loading text="Loading…" />}>
      <CasesPage />
    </Suspense>
  );
}
