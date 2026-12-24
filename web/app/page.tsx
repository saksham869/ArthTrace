import { Suspense } from "react";
import CaseFlow from "@/components/cases/CaseFlow";
import { Loading } from "@/components/common/ui";
import FirstStart from "@/components/settings/FirstStart";

export default function NewCasePage() {
  return (
    <Suspense fallback={<Loading text="Loading…" />}>
      <FirstStart>
        <CaseFlow />
      </FirstStart>
    </Suspense>
  );
}
