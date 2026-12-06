import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig(({ command }) => {
  const common = { plugins: [react(), tailwindcss()] };
  if (command === "build") return common;

  const target = new URL(
    process.env.NEXUS_API_TARGET ?? "http://127.0.0.1:8000",
  );
  if (
    target.protocol !== "http:" ||
    target.username ||
    target.password ||
    target.href !== `${target.origin}/`
  ) {
    throw new Error(
      "NEXUS_API_TARGET must be an HTTP origin without credentials or a path",
    );
  }
  return {
    ...common,
    server: {
      host: "127.0.0.1",
      port: 5173,
      strictPort: true,
      proxy: { "/api/": { target: target.origin } },
      watch: { usePolling: process.env.NEXUS_VITE_POLL === "1", interval: 500 },
    },
  };
});
