import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

// Unit tests for the screens' logic: parsing the service's answers, formatting, storage and navigation.
// They run in Node, without a browser or the service.
export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL("./", import.meta.url)) } },
  test: { include: ["tests/**/*.test.ts"], environment: "node" },
});
