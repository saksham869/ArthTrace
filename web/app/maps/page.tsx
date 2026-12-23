import { Suspense } from "react";
import { Loading } from "@/components/common/ui";
import MapsPage from "@/components/maps/MapsPage";

export default function Maps() {
  return (
    <Suspense fallback={<Loading text="Loading the maps…" />}>
      <MapsPage />
    </Suspense>
  );
}
