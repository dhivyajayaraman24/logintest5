import { defineConfig, devices } from '@playwright/test';
import path from 'node:path';

const backendPort = 8000;
const frontendPort = 5173;
const backendURL = `http://127.0.0.1:${backendPort}`;
const frontendURL = `http://127.0.0.1:${frontendPort}`;
const authStorePath = path.resolve(__dirname, '.tmp/auth-store.sqlite3');

export default defineConfig({
  testDir: './tests',
  workers: 1,
  fullyParallel: false,
  retries: 0,
  use: {
    baseURL: frontendURL,
    headless: true,
    trace: 'on',
    screenshot: 'on',
    video: 'on',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  webServer: [
    {
      command: [
        'python3 -m pip install -r requirements.txt',
        `python3 -m uvicorn api.main:app --host 127.0.0.1 --port ${backendPort}`,
      ].join(' && '),
      cwd: '../backend',
      url: `${backendURL}/api/health`,
      reuseExistingServer: false,
      timeout: 180000,
      env: {
        AUTH_STORE_SQLITE_PATH: authStorePath,
        AUTH_COOKIE_SECURE: 'false',
        AUTH_OUTCOME_SIGNING_SECRET: 'playwright-local-outcome-signing-secret',
        OIDC_ISSUER: 'https://idp.example',
        OIDC_CLIENT_ID: 'restricted-client',
        OIDC_CLIENT_SECRET: 'client-credential',
        OIDC_AUTHORIZATION_ENDPOINT: 'https://idp.example/authorize',
        OIDC_TOKEN_ENDPOINT: 'https://idp.example/token',
        OIDC_JWKS_URI: 'https://idp.example/jwks',
        OIDC_REDIRECT_URI: `${frontendURL}/api/auth/callback`,
        OIDC_CANCELLATION_ERRORS: 'user_canceled',
        OIDC_ASSIGNMENT_DENIAL_ERROR: 'assignment_denied',
        OIDC_ASSIGNMENT_DENIAL_DESCRIPTION: 'not_assigned',
      },
    },
    {
      command: [
        'npm install',
        `npm run dev -- --port ${frontendPort}`,
      ].join(' && '),
      cwd: '../frontend',
      url: `${frontendURL}/login`,
      reuseExistingServer: false,
      timeout: 180000,
      env: {
        VITE_BACKEND_ORIGIN: backendURL,
      },
    },
  ],
});
