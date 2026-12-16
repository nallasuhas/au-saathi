import { defineConfig } from "vite";

// The dashboard runs on its own port and passes /admin/v1 calls to the API, so the API needs no extra CORS rule.
const server = {
  port: 5174, strictPort: true,
  proxy: { "/admin/v1": process.env.API_URL ?? "http://127.0.0.1:8000" },
};
export default defineConfig({ server, preview: server });
