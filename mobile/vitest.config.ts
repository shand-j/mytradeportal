import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    include: ["src/**/*.test.ts", "src/**/*.test.tsx"],
    environment: "jsdom",
    globals: true,
    setupFiles: ["src/vitest.setup.ts"],
  },
  resolve: {
    alias: {
      "react-native": "react-native-web",
    },
  },
});
