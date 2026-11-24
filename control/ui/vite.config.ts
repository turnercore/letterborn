import { resolve } from "node:path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

export default defineConfig({
  base: "/static/",
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": resolve(import.meta.dirname, "./src") } },
  // Flask serves the build. Nothing is inlined, so the policy stays "only from here".
  build: { outDir: "../static", emptyOutDir: true, assetsInlineLimit: 0, license: { fileName: "licenses.md" } },
})
