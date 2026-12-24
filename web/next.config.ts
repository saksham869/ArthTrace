import type { NextConfig } from "next";

// ARTH_EXPORT=1 builds the screens as plain files in out/, which the service shows itself (arthtrace): one program
// on a CA firm's own computer, the API under /api on the same address. Without it, next start serves the screens
// and they call the service on port 8000, as before.
const exporting = process.env.ARTH_EXPORT === "1";

const config: NextConfig = {
  reactStrictMode: true,
  trailingSlash: true,
  env: { NEXT_PUBLIC_ARTH_API: process.env.NEXT_PUBLIC_ARTH_API ?? (exporting ? "/api" : "http://127.0.0.1:8000") },
  ...(exporting
    ? { output: "export" as const }
    : {
        // the addresses a run's or a case's page had before they carried the id in the query
        async redirects() {
          return [
            { source: "/runs/:id", destination: "/runs/?id=:id", permanent: false },
            { source: "/cases/:id", destination: "/cases/?id=:id", permanent: false },
          ];
        },
      }),
};

export default config;
