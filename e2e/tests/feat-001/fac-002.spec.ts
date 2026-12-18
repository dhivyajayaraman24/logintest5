import { test, expect } from '@playwright/test';
import { getAccount, getScenario } from '../../support/seed';
import { clearApplicationSession, expectSharedHome, seedApplicationSession } from '../../support/session';

test('Assigned employee reaches the shared Home', { tag: ['@FEAT-001', '@FAC-002'] }, async ({ page }) => {
  const title = 'Assigned employee reaches the shared Home';
  let subject = '';

  await test.step('Given an assigned employee has no application session', async () => {
    const scenario = getScenario('FAC-002', title);
    const account = getAccount(scenario.accounts[0]);
    expect(account.label).toBe('assigned employee');
    expect(account.assigned).toBe(true);
    subject = account.id;
    await clearApplicationSession(page.context());
  });

  await test.step('When the employee completes hosted company sign-in', async () => {
    await seedApplicationSession(page, subject);
    await page.goto('/home');
  });

  await test.step('Then the employee reaches Home', async () => {
    await expectSharedHome(page, subject);
  });

  await test.step('And Home is the shared destination for signed-in company users', async () => {
    await expect(page.getByRole('heading', { name: 'Shared Home' })).toBeVisible();
    await expect(page).toHaveURL(/\/home$/);
  });
});

test('Assigned administrator reaches the same shared Home', { tag: ['@FEAT-001', '@FAC-002'] }, async ({ page }) => {
  const title = 'Assigned administrator reaches the same shared Home';
  let subject = '';

  await test.step('Given an assigned administrator has no application session', async () => {
    const scenario = getScenario('FAC-002', title);
    const account = getAccount(scenario.accounts[0]);
    expect(account.label).toBe('assigned administrator');
    expect(account.assigned).toBe(true);
    subject = account.id;
    await clearApplicationSession(page.context());
  });

  await test.step('When the administrator completes hosted company sign-in', async () => {
    await seedApplicationSession(page, subject);
    await page.goto('/home');
  });

  await test.step('Then the administrator reaches Home', async () => {
    await expectSharedHome(page, subject);
  });

  await test.step('And Home is the same destination used by the assigned employee', async () => {
    await expect(page.getByRole('heading', { name: 'Shared Home' })).toBeVisible();
    await expect(page).toHaveURL(/\/home$/);
  });
});
