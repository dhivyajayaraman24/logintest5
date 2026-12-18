import { BrowserContext, Page, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import path from 'node:path';

export const authStorePath = path.resolve(
  __dirname,
  '../.tmp/auth-store.sqlite3',
);

const sessionCookieName = 'internal_app_session';

function runPython(script: string, args: string[] = []) {
  execFileSync('python3', ['-c', script, ...args], {
    stdio: 'pipe',
  });
}

export async function clearApplicationSession(context: BrowserContext) {
  await context.clearCookies();
}

export async function seedApplicationSession(
  page: Page,
  subject: string,
  sessionId = `session-${subject}`,
) {
  runPython(
    `
import os
import sqlite3
import sys
import time

db_path, session_id, subject = sys.argv[1:4]
os.makedirs(os.path.dirname(db_path), exist_ok=True)
now = time.time()
connection = sqlite3.connect(db_path)
try:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS auth_session (
            session_id TEXT PRIMARY KEY,
            issuer TEXT NOT NULL,
            subject TEXT NOT NULL,
            created_at REAL NOT NULL,
            idle_expires_at REAL NOT NULL,
            absolute_expires_at REAL NOT NULL,
            last_seen_at REAL NOT NULL
        )
    """)
    connection.execute("""
        INSERT OR REPLACE INTO auth_session (
            session_id,
            issuer,
            subject,
            created_at,
            idle_expires_at,
            absolute_expires_at,
            last_seen_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        session_id,
        "https://issuer.example",
        subject,
        now,
        now + 1800,
        now + 28800,
        now,
    ))
    connection.commit()
finally:
    connection.close()
`,
    [authStorePath, sessionId, subject],
  );

  await page.context().addCookies([
    {
      name: sessionCookieName,
      value: sessionId,
      domain: '127.0.0.1',
      path: '/',
      httpOnly: true,
      secure: false,
      sameSite: 'Lax',
    },
  ]);
}

export function makeSessionStoreUnavailable() {
  runPython(
    `
import os
import shutil
import sys

db_path = sys.argv[1]
if os.path.isdir(db_path):
    shutil.rmtree(db_path)
elif os.path.exists(db_path):
    os.remove(db_path)
os.makedirs(os.path.dirname(db_path), exist_ok=True)
os.makedirs(db_path)
`,
    [authStorePath],
  );
}

export function restoreSessionStore() {
  runPython(
    `
import os
import shutil
import sys

db_path = sys.argv[1]
if os.path.isdir(db_path):
    shutil.rmtree(db_path)
elif os.path.exists(db_path):
    os.remove(db_path)
os.makedirs(os.path.dirname(db_path), exist_ok=True)
`,
    [authStorePath],
  );
}

export async function expectSharedHome(page: Page, subject?: string) {
  await expect(page).toHaveURL(/\/home$/);
  await expect(page.getByRole('heading', { name: 'Shared Home' })).toBeVisible();
  if (subject) {
    await expect(page.getByText(`Signed in as ${subject}`)).toBeVisible();
  }
}
