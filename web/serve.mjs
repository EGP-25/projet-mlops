/** Sert la console React et relaie /api vers FastAPI sans exposer la clé au navigateur. */

import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

const rootDir = path.dirname(fileURLToPath(import.meta.url));
const distDir = path.join(rootDir, "dist");
const port = Number(process.env.AML_UI_PORT || "8080");
const apiUrl = process.env.AML_API_URL || "http://127.0.0.1:8000";

function localApiKeys() {
  if (process.env.AML_API_KEYS) {
    return process.env.AML_API_KEYS;
  }
  const envPath = path.resolve(rootDir, "..", ".env");
  if (!fs.existsSync(envPath)) {
    return "";
  }
  for (const raw of fs.readFileSync(envPath, "utf8").split(/\r?\n/)) {
    const line = raw.trim();
    if (line.startsWith("AML_API_KEYS=")) {
      return line.slice("AML_API_KEYS=".length);
    }
  }
  return "";
}

const apiKey = localApiKeys().split(",")[0]?.trim() || "";

const MIME = {
  ".css": "text/css; charset=utf-8",
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".woff2": "font/woff2",
};

function send(res, status, body, headers = {}) {
  res.writeHead(status, headers);
  res.end(body);
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    req.on("data", (chunk) => chunks.push(chunk));
    req.on("end", () => resolve(Buffer.concat(chunks)));
    req.on("error", reject);
  });
}

async function proxyApi(req, res) {
  const incoming = new URL(req.url || "/", "http://ui.local");
  const target = new URL(incoming.pathname.replace(/^\/api/, "") + incoming.search, apiUrl);
  const headers = { accept: req.headers.accept || "application/json" };
  if (req.headers["content-type"]) {
    headers["content-type"] = req.headers["content-type"];
  }
  if (apiKey) {
    headers["x-api-key"] = apiKey;
  }
  const body = req.method === "GET" || req.method === "HEAD" ? undefined : await readBody(req);
  const response = await fetch(target, { method: req.method, headers, body });
  const payload = Buffer.from(await response.arrayBuffer());
  send(res, response.status, payload, {
    "content-type": response.headers.get("content-type") || "application/json",
  });
}

function safeFile(urlPath) {
  const decoded = decodeURIComponent(urlPath.split("?")[0] || "/");
  const relative = decoded === "/" ? "index.html" : decoded.replace(/^\/+/, "");
  const resolved = path.resolve(distDir, relative);
  if (!resolved.startsWith(distDir)) {
    return null;
  }
  return resolved;
}

const server = http.createServer(async (req, res) => {
  try {
    if ((req.url || "").startsWith("/api")) {
      await proxyApi(req, res);
      return;
    }
    const filePath = safeFile(req.url || "/");
    const chosen = filePath && fs.existsSync(filePath) && fs.statSync(filePath).isFile()
      ? filePath
      : path.join(distDir, "index.html");
    const ext = path.extname(chosen);
    send(res, 200, fs.readFileSync(chosen), { "content-type": MIME[ext] || "application/octet-stream" });
  } catch {
    send(res, 502, JSON.stringify({ detail: "La console n'a pas pu joindre le service." }), {
      "content-type": "application/json; charset=utf-8",
    });
  }
});

server.listen(port, "0.0.0.0", () => {
  console.log(`Console AML sur http://127.0.0.1:${port}`);
});
