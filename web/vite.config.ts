import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, type ProxyOptions } from "vite";

const rootDir = path.dirname(fileURLToPath(import.meta.url));

function localApiKey(): string {
  const envPath = path.resolve(rootDir, "..", ".env");
  if (!fs.existsSync(envPath)) {
    return "";
  }
  for (const raw of fs.readFileSync(envPath, "utf8").split(/\r?\n/)) {
    const line = raw.trim();
    if (line.startsWith("AML_API_KEYS=")) {
      return line.slice("AML_API_KEYS=".length).split(",")[0]?.trim() ?? "";
    }
  }
  return "";
}

const apiProxy: Record<string, ProxyOptions> = {
  "/api": {
    target: "http://127.0.0.1:8000",
    changeOrigin: true,
    rewrite: (value) => value.replace(/^\/api/, ""),
    configure(proxy) {
      proxy.on("proxyReq", (proxyReq) => {
        const key = localApiKey();
        if (key) {
          proxyReq.setHeader("X-API-Key", key);
        }
      });
    },
  },
};

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: apiProxy,
  },
  preview: {
    host: "127.0.0.1",
    port: 4173,
    proxy: apiProxy,
  },
});
