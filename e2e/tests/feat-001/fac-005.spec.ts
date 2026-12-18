import { test, expect } from '@playwright/test';
import {
  chooseSignIn,
  expectHostedSignIn,
  expectLoginRecovery,
  openLogin,
  returnProviderOutcome,
} from '../../support/authFlow';
import { getScenario } from '../../support/seed';
import { clearApplicationSession } from '../../support/session';

test('Direct Home access before login does not return protected content', { tag: ['@FEAT-001', '@FAC-005'] }, async ({ page }) => {
  await test.step('Given a visitor has no application session', async () => {
    const scenario = getScenario('FAC-005', 'Direct Home access before login does not return protected content');
    expect(scenario.accounts).toEqual([]);
    await clearApplicationSession(page.context());
  });

  await test.step('When the visitor opens Home directly', async () => {
    await page.goto('/home');
  });

  await test.step('Then protected Home content is not returned', async () => {
    await expect(page.getByRole('heading', { name: 'Shared Home' })).toHaveCount(0);
    await expect(page.getByText(/Signed in as/)).toHaveCount(0);
  });

  await test.step('And the visitor is sent to the login page', async () => {
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  });

  await test.step('When the visitor requests protected Home data', async () => {
    const response = await page.request.get('/api/home');
    expect(response.status()).toBe(401);
    expect(await response.text()).not.toContain('Shared Home');
  });

  await test.step('Then protected data is not returned', async () => {
    const response = await page.request.get('/api/home');
    expect(await response.text()).not.toContain('Shared Home');
  });

  await test.step('And the request is rejected as unauthenticated', async () => {
    const response = await page.request.get('/api/home');
    expect(response.status()).toBe(401);
  });
});

test('Direct Home access after denial still does not return protected content', { tag: ['@FEAT-001', '@FAC-005'] }, async ({ page }) => {
  await test.step('Given an unassigned company account was denied access', async () => {
    getScenario('FAC-005', 'Direct Home access after denial still does not return protected content');
    await clearApplicationSession(page.context());
    await openLogin(page);
    await chooseSignIn(page);
    await expectHostedSignIn(page);
    await returnProviderOutcome(page, 'denied');
    await expectLoginRecovery(page, 'denied');
  });

  await test.step('When the denied user opens Home directly', async () => {
    await page.goto('/home');
  });

  await test.step('Then protected Home content is not returned', async () => {
    await expect(page.getByRole('heading', { name: 'Shared Home' })).toHaveCount(0);
    await expect(page.getByText(/Signed in as/)).toHaveCount(0);
  });

  await test.step('And the denied user remains outside the application session', async () => {
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  });

  await test.step('When the denied user requests protected Home data', async () => {
    const response = await page.request.get('/api/home');
    expect(response.status()).toBe(401);
    expect(await response.text()).not.toContain('Shared Home');
  });

  await test.step('Then protected data is not returned', async () => {
    const response = await page.request.get('/api/home');
    expect(await response.text()).not.toContain('Shared Home');
  });

  await test.step('And the request is rejected as unauthenticated', async () => {
    const response = await page.request.get('/api/home');
    expect(response.status()).toBe(401);
  });
});
