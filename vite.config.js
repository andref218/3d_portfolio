import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: "/3d_portfolio",
  optimizeDeps: {
    include: ["stats.js", "use-sync-external-store/shim/with-selector.js"],
    exclude: ["@react-three/drei"],
  },
});
