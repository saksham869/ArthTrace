import { Suspense } from "react";
import { Loading } from "@/components/common/ui";
import RunWorkspace from "@/components/run/RunWorkspace";

export default async function RunPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <Suspense fallback={<Loading text={`Loading run ${id}…`} />}>
      <RunWorkspace key={id} runId={id} />
    </Suspense>
  );
}
