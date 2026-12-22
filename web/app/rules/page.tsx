import { Suspense } from "react";
import { Loading } from "@/components/common/ui";
import RulesPage from "@/components/rules/RulesPage";

export default function Rules() {
  return (
    <Suspense fallback={<Loading text="Loading the rules…" />}>
      <RulesPage />
    </Suspense>
  );
}
