"use client";

import { ErrorState } from "@/components/common/ui";

// A screen that fails to draw shows this inside the app, instead of a blank page. No internal details:
// the error itself goes to the browser console only.
export default function PageError({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return <ErrorState title="This screen could not be shown" message="Something on this screen failed. Your case and its runs are unchanged in the service." onRetry={reset} />;
}
