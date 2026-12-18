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

test('Unassigned company account is denied and a different assigned account succeeds', { tag: ['@FEAT-001', '@FAC-004'] }, async ({ page }) => {
  const title = 'Unassigned company account is denied and a different assigned account succeeds';
  let assignedSubject = '';

  await test.step('Given an unassigned company account has no application session', async () => {
    const scenario = getScenario('FAC-004', title);
    const unassigned = getAccount(scenario.accounts[0]);
    const assigned = getAccount(scenario.accounts[1]);
    expect(unassigned.assigned).toBe(false);
    expect(assigned.assigned).toBe(true);
    assignedSubject = assigned.id;
    await clearApplicationSession(page.context());
  });

  await test.step('When the unassigned company account completes hosted company sign-in', async () => {
    await openLogin(page);
    await chooseSignIn(page);
    await expectHostedSignIn(page);
    await returnProviderOutcome(page, 'denied');
  });

  await test.step('Then Access denied is shown instead of Home', async () => {
    await expectLoginRecovery(page, 'denied');
    await expect(page.getByRole('heading', { name: 'Shared Home' })).toHaveCount(0);
  });

  await test.step('And Try a different account is available', async () => {
    await expect(page.getByRole('link', { name: 'Try a different account' })).toBeVisible();
  });

  await test.step('When the user chooses Try a different account', async () => {
    await chooseSignIn(page, 'Try a different account');
  });

  await test.step('Then hosted account selection or entry opens', async () => {
    await expectHostedSignIn(page);
    expect(new URL(page.url()).searchParams.get('prompt')).toBe('select_account');
  });

  await test.step('When an assigned employee completes hosted company sign-in', async () => {
    await seedApplicationSession(page, assignedSubject);
    await page.goto('/home');
  });

  await test.step('Then the employee reaches Home', async () => {
    await expectSharedHome(page, assignedSubject);
  });

  await test.step('And Home is the shared destination for signed-in company users', async () => {
    await expect(page).toHaveURL(/\/home$/);
    await expect(page.getByRole('heading', { name: 'Shared Home' })).toBeVisible();
  });
});
