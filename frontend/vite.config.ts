// vitest.config.ts
import { defineConfig } from "vitest/config";

export default defineConfig({
  // 주의: build.rollupOptions.output.manualChunks 로 react / mui 를 따로 묶으면
  // 묶음끼리 서로 참조(순환)하면서 React 가 준비되기 전에 다른 코드가 실행돼
  // "Cannot read properties of undefined (reading 'createContext')" 로 흰 화면이 된다.
  // 페이지별 React.lazy 분할만 쓰고, 공통 라이브러리 묶음은 Vite 자동 분할에 맡긴다.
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
