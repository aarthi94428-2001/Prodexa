import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig } from '@playwright/test';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const e2eRoot = path.join(os.tmpdir(), 'prodexa_playwright_e2e');
const dbFile = path.join(e2eRoot, 'e2e.db');
const uploadDir = path.join(e2eRoot, 'uploads');

// Recreate clean isolated temp directory on config load (never touches backend/prodexa_dev.db or backend/uploads)
if (!process.env.PRODEXA_E2E_DIR) {
  fs.rmSync(e2eRoot, { recursive: true, force: true });
  fs.mkdirSync(uploadDir, { recursive: true });
  process.env.PRODEXA_E2E_DIR = e2eRoot;
}

const activeRoot = process.env.PRODEXA_E2E_DIR;
const activeDbUrl = `sqlite:///${path.join(activeRoot, 'e2e.db').replace(/\\/g, '/')}`;
const activeUploadDir = path.join(activeRoot, 'uploads');
const backendPython = path.resolve(__dirname, '../backend/.venv/Scripts/python.exe');

export default defineConfig({
  testDir: './tests/e2e',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 45_000,
  expect: {
    timeout: 10_000,
  },
  reporter: [['list']],
  use: {
    baseURL: 'http://127.0.0.1:5179',
    channel: 'chrome',
    headless: true,
    acceptDownloads: true,
    trace: 'off',
    screenshot: 'off',
    video: 'off',
  },
  webServer: [
    {
      command: `"${backendPython}" -m uvicorn app.main:app --host 127.0.0.1 --port 8019`,
      cwd: path.resolve(__dirname, '../backend'),
      url: 'http://127.0.0.1:8019/health',
      reuseExistingServer: false,
      timeout: 30_000,
      env: {
        ...process.env,
        APP_ENV: 'development',
        DATABASE_URL: activeDbUrl,
        LOCAL_UPLOAD_DIR: activeUploadDir,
        SECRET_KEY: 'playwright-e2e-isolated-secret-key-min-32-chars',
        CORS_ORIGINS: 'http://127.0.0.1:5179,http://localhost:5179',
        SEED_DEMO_DATA: 'false',
        GEMINI_API_KEY: '',
        RECALL_API_URL: '',
        ENABLE_EASYOCR: 'false',
        CLOUDINARY_CLOUD_NAME: '',
        CLOUDINARY_API_KEY: '',
        CLOUDINARY_API_SECRET: '',
      },
    },
    {
      command: 'npx vite --host 127.0.0.1 --port 5179 --strictPort',
      cwd: __dirname,
      url: 'http://127.0.0.1:5179',
      reuseExistingServer: false,
      timeout: 30_000,
      env: {
        ...process.env,
        VITE_API_BASE_URL: 'http://127.0.0.1:8019/api/v1',
      },
    },
  ],
});
