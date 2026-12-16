import { defineConfig } from "vite";

// Two builds: one self-contained file for a script tag, and an ES module for npm (the host app supplies lit).
export default defineConfig(({ mode }) =>
  mode === "embed"
    ? { build: { emptyOutDir: false, lib: { entry: "src/embed.ts", formats: ["iife"], name: "AuSaathi", fileName: () => "au-saathi.js" } } }
    : {
        build: {
          lib: { entry: "src/index.ts", formats: ["es"], fileName: () => "index.js" },
          rollupOptions: { external: [/^lit/] },
        },
        test: { environment: "happy-dom" },
      },
);
