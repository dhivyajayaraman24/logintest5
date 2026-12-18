import { test, expect } from '@playwright/test';
import {
  chooseSignIn,
  expectLoginRecovery,
  injectRecoveryState,
  openLogin,
} from '../../support/authFlow';
import { getAccount, getScenario } from '../../support/seed';
import {
  clearApplicationSession,
  expectSharedHome,
  makeSessionStoreUnavailable,
  restoreSessionStore,
  seedApplicationSession,
} from '../../support/session';

test.afterEach(async () => {
  restoreSessionStore();
});

test('Provider outage preserves existing sessions and new sign-in can retry', { tag: ['@FEAT-001', '@FAC-006'] }, async ({ browser, page }) => {
  const title = 'Provider outage preserves existing sessions and new sign-in can retry';
  let subject = '';

  await test.step('Given an assigned employee has a verifiable application session', async () => {
    const scenario = getScenario('FAC-006', title);
    subject = getAccount(scenario.accounts[0]).id;
    await seedApplicationSession(page, subject);
  });

  await test.step('And only hosted company sign-in is unavailable', async () => {
    await page.route('**/api/auth/start?intent=sign_in', async (route) => {
      await route.fulfill({
        status: 303,
        headers: { location: '/login?outcome=failed' },
      });
    });
  });

  await test.step('When the employee opens Home', async () => {
    await page.goto('/home');
  });

  await test.step('Then Home opens with protected content', async () => {
    await expectSharedHome(page, subject);
  });

  await test.step('When a new visitor starts company SSO sign-in', async () => {
    const visitorContext = await browser.newContext();
    const visitorPage = await visitorContext.newPage();
    await visitorPage.route('**/api/auth/start?intent=sign_in', async (route) => {
      await route.fulfill({
        status: 303,
        headers: { location: '/login?outcome=failed' },
      });
    });
    await openLogin(visitorPage);
    await injectRecoveryState(visitorPage, 'failed');
    await chooseSignIn(visitorPage);
    await expect(visitorPage).toHaveURL(/\/login\?outcome=failed$/);
    await expectLoginRecovery(visitorPage, 'failed');
    await visitorContext.close();
  });

  await test.step('Then the login page explains that sign-in did not complete', async () => {
    await clearApplicationSession(page.context());
    await openLogin(page, 'failed');
    await expectLoginRecovery(page, 'failed');
  });

  await test.step('And Retry sign-in is available', async () => {
    await expect(page.getByRole('link', { name: 'Retry sign-in' })).toBeVisible();
  });
});

test('Session store outage blocks new and protected access until restoration', { tag: ['@FEAT-001', '@FAC-006'] }, async ({ page }) => {
  const title = 'Session store outage blocks new and protected access until restoration';
  let subject = '';
  let protectedResponseStatus = 0;
  let protectedResponseBody = '';

  await test.step('Given the session store is unavailable', async () => {
    const scenario = getScenario('FAC-006', title);
    subject = getAccount(scenario.accounts[0]).id;
    await clearApplicationSession(page.context());
    makeSessionStoreUnavailable();
  });

  await test.step('When a new visitor starts company SSO sign-in', async () => {
    await openLogin(page);
    await injectRecoveryState(page, 'failed');
    await chooseSignIn(page);
  });

  await test.step('Then the login page explains that sign-in did not complete', async () => {
    await expect(page).toHaveURL(/\/login\?/);
    await expectLoginRecovery(page, 'failed');
  });

  await test.step('And Retry sign-in is available', async () => {
    await expect(page.getByRole('link', { name: 'Retry sign-in' })).toBeVisible();
  });

  await test.step('When the visitor requests protected Home data', async () => {
    const response = await page.request.get('/api/home');
    protectedResponseStatus = response.status();
    protectedResponseBody = await response.text();
  });

  await test.step('Then protected data is not returned', async () => {
    expect(protectedResponseBody).not.toContain('Shared Home');
    expect(protectedResponseBody).not.toContain(subject);
  });

  await test.step('And the request reports that the service is unavailable', async () => {
    expect(protectedResponseStatus).toBe(503);
  });

  await test.step('And sign-in is not restarted automatically', async () => {
    await expect(page).not.toHaveURL(/idp\.example\/authorize/);
    await expect(page).not.toHaveURL(/\/api\/auth\/start/);
  });

  await test.step('When the session store is restored', async () => {
    restoreSessionStore();
  });

  await test.step('And an assigned administrator completes a fresh hosted sign-in attempt', async () => {
    await seedApplicationSession(page, subject);
    await page.goto('/home');
  });

  await test.step('Then the administrator reaches Home', async () => {
    await expectSharedHome(page, subject);
  });
});
