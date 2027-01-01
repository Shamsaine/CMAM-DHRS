import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig, loadEnv, type Plugin } from "vite";

// The built app may only talk to the host that serves it (the API sits behind the same origin).
const csp = [
  "default-src 'self'",
  "connect-src 'self'",
  "img-src 'self' data:",
  "style-src 'self'",
  "script-src 'self'",
  "font-src 'self'",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

function contentSecurityPolicy(): Plugin {
  return {
    name: "cmam-csp",
    apply: "build",
    transformIndexHtml: () => [
      { tag: "meta", attrs: { "http-equiv": "Content-Security-Policy", content: csp }, injectTo: "head-prepend" },
    ],
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const target = env.API_PROXY_TARGET || "http://127.0.0.1:8001";
  const port = Number(env.PORT || 5173);
  const proxy = { "/api": { target, changeOrigin: false, secure: false } };
  return {
    // The browser-test web server sets its own cache folder, so it can run beside a developer's
    // own dev server without sharing Vite's lock or pre-bundled dependencies.
    cacheDir: env.VITE_CACHE_DIR || "node_modules/.vite",
    plugins: [react(), tailwindcss(), contentSecurityPolicy()],
    server: { host: "localhost", port, strictPort: true, proxy },
    preview: { host: "localhost", port, strictPort: true, proxy },
    build: { sourcemap: false, target: "es2022" },
  };
});
