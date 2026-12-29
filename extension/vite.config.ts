import { fileURLToPath, URL } from "node:url";

import { defineConfig } from "vite";

const root = fileURLToPath(new URL("./src", import.meta.url));
const publicDir = fileURLToPath(new URL("./public", import.meta.url));
const outDir = fileURLToPath(new URL("./dist", import.meta.url));

export default defineConfig({
  root,
  publicDir,
  build: {
    outDir,
    emptyOutDir: true,
    target: "chrome110",
    rollupOptions: {
      input: {
        popup: fileURLToPath(new URL("./src/popup/index.html", import.meta.url)),
        options: fileURLToPath(new URL("./src/options/index.html", import.meta.url)),
        background: fileURLToPath(new URL("./src/background/index.ts", import.meta.url)),
      },
      output: {
        // service worker 必须是固定文件名；页面脚本带 hash 便于缓存
        entryFileNames: (chunk) => (chunk.name === "background" ? "background.js" : "assets/[name]-[hash].js"),
        chunkFileNames: "assets/[name]-[hash].js",
        assetFileNames: "assets/[name]-[hash][extname]",
      },
    },
  },
});
