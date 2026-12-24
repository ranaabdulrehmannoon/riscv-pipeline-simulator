import { defineConfig, mergeConfig } from 'vitest/config';

import viteConfig from './vite.config.ts';

export default defineConfig((configEnv) =>
  mergeConfig(
    viteConfig(configEnv),
    defineConfig({
      test: {
        environment: 'jsdom',
        setupFiles: ['./src/test/setup.ts'],
        include: ['src/**/*.test.{ts,tsx}'],
        restoreMocks: true,
        unstubGlobals: true,
        // `npm run test:coverage`: unit/integration coverage of the application code.
        coverage: {
          provider: 'v8',
          include: ['src/**'],
          exclude: ['src/test/**', 'src/**/*.test.{ts,tsx}'],
          reporter: ['text-summary', 'text'],
        },
      },
    }),
  ),
);
