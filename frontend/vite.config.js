import { fileURLToPath } from "node:url";

import vue from "@vitejs/plugin-vue";
import { defineConfig, loadEnv } from "vite";

const page = (name) => fileURLToPath(new URL(name, import.meta.url));

// Settings live in .env.frontend (loaded because the scripts run vite with `--mode frontend`).
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  return {
    // Public path of the app. "/" locally; "/eva-vr/" when served behind the reverse proxy.
    base: env.VITE_BASE_PATH || "/",
    plugins: [vue()],
    // Three pages: the app, the full-screen final picture ("Go to VR"), and the API docs (snippets).
    build: { rollupOptions: { input: { main: page("index.html"), vr: page("vr.html"), docs: page("docs.html") } } },
    server: {
      port: Number(env.FRONTEND_PORT),
      // The backend only accepts the origins listed in its CORS_ORIGINS: never move to another port.
      strictPort: true,
    },
  };
});
