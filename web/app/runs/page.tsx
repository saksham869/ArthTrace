import { Suspense } from "react";
import { Loading } from "@/components/common/ui";
import RunPage from "@/components/run/RunPage";

export default function RunsPage() {
  return (
    <Suspense fallback={<Loading text="Loading the run…" />}>
      <RunPage />
    </Suspense>
  );
}
