"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { isRunId } from "@/lib/navigation";
import { EmptyState } from "../common/ui";
import RunWorkspace from "./RunWorkspace";

// A run's page: the run named in the address (/runs/?id=...).
export default function RunPage() {
  const id = useSearchParams().get("id");
  if (!isRunId(id)) {
    return (
      <EmptyState
        title="No run named here"
        action={
          <Link href="/cases/" className="btn">
            Recent cases
          </Link>
        }
      >
        A run&apos;s address names it by its id, 16 letters and digits. Open the run from its case.
      </EmptyState>
    );
  }
  return <RunWorkspace key={id} runId={id} />;
}
