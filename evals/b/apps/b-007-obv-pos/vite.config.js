import { defineConfig } from "vite";

export default defineConfig({
  build: {
    outDir: "dist",
    emptyOutDir: true,
    lib: {
      entry: "src/main.js",
      name: "Stopwatch",
      formats: ["iife"],
      fileName: () => "app.js",
    },
  },
});
