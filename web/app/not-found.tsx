import Link from "next/link";
import { EmptyState } from "@/components/common/ui";

export default function NotFound() {
  return (
    <EmptyState
      title="No such page"
      action={
        <Link href="/" className="btn">
          New case
        </Link>
      }
    >
      The address does not match a screen in ArthTrace.
    </EmptyState>
  );
}
