import { Buffer } from "node:buffer";
import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { configDefaults, defineConfig } from "vitest/config";

const MAX_ENTRY_CHUNK_BYTES = 500 * 1024;

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    {
      name: "entry-chunk-budget",
      generateBundle(_options, bundle) {
        for (const output of Object.values(bundle)) {
          if (
            output.type === "chunk" &&
            output.isEntry &&
            Buffer.byteLength(output.code, "utf8") > MAX_ENTRY_CHUNK_BYTES
          ) {
            const entryChunkBytes = Buffer.byteLength(output.code, "utf8");
            this.error(
              `入口 chunk ${output.fileName} 为 ${entryChunkBytes} bytes，超过 500 KiB 预算；请使用真实代码分包。`,
            );
          }
        }
      },
    },
  ],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes("node_modules")) {
            return undefined;
          }
          if (
            id.includes("/react/") ||
            id.includes("/react-dom/") ||
            id.includes("/react-router") ||
            id.includes("/@tanstack/react-query/")
          ) {
            return "vendor-react";
          }
          if (
            id.includes("/node_modules/motion/") ||
            id.includes("/node_modules/framer-motion/")
          ) {
            return "vendor-motion";
          }
          if (id.includes("/lucide-react/")) {
            return "vendor-icons";
          }
          return undefined;
        },
      },
    },
  },
  test: {
    exclude: [...configDefaults.exclude, "e2e/**"],
    environment: "jsdom",
    setupFiles: ["./src/shared/test/setup.ts"],
    restoreMocks: true,
    clearMocks: true,
  },
});
