import { defineConfig } from "vite";
import tailwind from "@tailwindcss/vite";
const proxy = { "/api": { target: "http://127.0.0.1:8432", timeout: 600000 } };
export default defineConfig({
  plugins: [tailwind()],
  server: { proxy },
  preview: { proxy },
});
