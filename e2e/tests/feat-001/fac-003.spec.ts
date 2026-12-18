import { test, expect } from '@playwright/test';
import {
  chooseSignIn,
  expectHostedSignIn,
  expectLoginRecovery,
  openLogin,
  returnProviderOutcome,
} from '../../support/authFlow';
import { getAccount, getScenario } from '../../support/seed';
import { clearApplicationSession, expectSharedHome, seedApplicationSession } from '../../support/session';

test('Returned cancellation explains the incomplete sign-in and allows retry', { tag: ['@FEAT-001', '@FAC-003'] }, async ({ page }) => {
  const title = 'Returned cancellation explains the incomplete sign-in and allows retry';
  let subject = '';

  await test.step('Given a visitor has no application session', async () => {
    const scenario = getScenario('FAC-003', title);
    subject = getAccount(scenario.accounts[0]).id;
    await clearApplicationSession(page.context());
  });

  await test.step('When hosted company sign-in returns a cancellation', async () => {
    await openLogin(page);
    await chooseSignIn(page);
    await expectHostedSignIn(page);
    await returnProviderOutcome(page, 'canceled');
  });

  await test.step('Then the login page explains that sign-in did not complete', async () => {
    await expectLoginRecovery(page, 'canceled');
  });

  await test.step('And Home does not open', async () => {
    await expect(page).not.toHaveURL(/\/home$/);
    await expect(page.getByRole('heading', { name: 'Shared Home' })).toHaveCount(0);
  });

  await test.step('And Retry sign-in is available', async () => {
    await expect(page.getByRole('link', { name: 'Retry sign-in' })).toBeVisible();
  });

  await test.step('When the visitor chooses Retry sign-in', async () => {
    await chooseSignIn(page, 'Retry sign-in');
  });

  await test.step('Then a fresh hosted sign-in attempt starts', async () => {
    await expectHostedSignIn(page);
    expect(new URL(page.url()).searchParams.get('state')).toBeTruthy();
  });

  await test.step('When an assigned employee completes the fresh hosted sign-in attempt', async () => {
    await seedApplicationSession(page, subject);
    await page.goto('/home');
  });

  await test.step('Then the employee reaches Home', async () => {
    await expectSharedHome(page, subject);
  });
});

test('Provider failure explains the incomplete sign-in and allows retry', { tag: ['@FEAT-001', '@FAC-003'] }, async ({ page }) => {
  const title = 'Provider failure explains the incomplete sign-in and allows retry';
  let subject = '';

  await test.step('Given a visitor has no application session', async () => {
    const scenario = getScenario('FAC-003', title);
    subject = getAccount(scenario.accounts[0]).id;
    await clearApplicationSession(page.context());
  });

  await test.step('When hosted company sign-in returns a provider failure', async () => {
    await openLogin(page);
    await chooseSignIn(page);
    await expectHostedSignIn(page);
    await returnProviderOutcome(page, 'failed');
  });

  await test.step('Then the login page explains that sign-in did not complete', async () => {
    await expectLoginRecovery(page, 'failed');
  });

  await test.step('And Home does not open', async () => {
    await expect(page).not.toHaveURL(/\/home$/);
    await expect(page.getByRole('heading', { name: 'Shared Home' })).toHaveCount(0);
  });

  await test.step('And Retry sign-in is available', async () => {
    await expect(page.getByRole('link', { name: 'Retry sign-in' })).toBeVisible();
  });

  await test.step('When the visitor chooses Retry sign-in', async () => {
    await chooseSignIn(page, 'Retry sign-in');
  });

  await test.step('Then a fresh hosted sign-in attempt starts', async () => {
    await expectHostedSignIn(page);
    expect(new URL(page.url()).searchParams.get('state')).toBeTruthy();
  });

  await test.step('When an assigned administrator completes the fresh hosted sign-in attempt', async () => {
    await seedApplicationSession(page, subject);
    await page.goto('/home');
  });

  await test.step('Then the administrator reaches Home', async () => {
    await expectSharedHome(page, subject);
  });
});
