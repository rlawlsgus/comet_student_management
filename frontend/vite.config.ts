// vitest.config.ts
import { defineConfig } from "vitest/config";

export default defineConfig({
  build: {
    rollupOptions: {
      output: {
        // 자주 바뀌지 않는 큰 라이브러리를 따로 묶어서 배포 후에도 브라우저 캐시를 재사용
        manualChunks: {
          react: ["react", "react-dom", "react-router-dom"],
          mui: ["@mui/material", "@emotion/react", "@emotion/styled"],
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/setupTests.ts"],

    // 1. 스레드(Threads) 대신 포크(Forks) 사용 (윈도우에서 더 안정적일 수 있음)
    pool: "forks",

    // 2. 동시 실행 개수를 1개로 제한
    execArgv: ["--expose-gc"],
    isolate: false,
    maxWorkers: 1,
    vmMemoryLimit: "300Mb",
  },
});
