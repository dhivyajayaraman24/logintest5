import { test, expect } from '@playwright/test';
import { chooseSignIn, expectHostedSignIn, expectLoginSurface, openLogin } from '../../support/authFlow';
import { getScenario } from '../../support/seed';
import { clearApplicationSession } from '../../support/session';

test('Login offers only company SSO and starts hosted sign-in', { tag: ['@FEAT-001', '@FAC-001'] }, async ({ page }) => {
  let scenario: ReturnType<typeof getScenario>;

  await test.step('Given a visitor has no application session', async () => {
    scenario = getScenario('FAC-001', 'Login offers only company SSO and starts hosted sign-in');
    expect(scenario.accounts).toEqual([]);
    await clearApplicationSession(page.context());
  });

  await test.step('When the visitor opens the login page', async () => {
    await openLogin(page);
  });

  await test.step('Then the page offers Sign in with company SSO as the only sign-in method', async () => {
    await expectLoginSurface(page);
    await expect(page.getByRole('main').getByRole('link')).toHaveCount(1);
  });

  await test.step('And the page shows no username, password, or local credential entry fields', async () => {
    await expect(page.getByLabel(/user(name)?|email/i)).toHaveCount(0);
    await expect(page.getByLabel(/password/i)).toHaveCount(0);
    await expect(page.locator('input[type="password"]')).toHaveCount(0);
    await expect(page.locator('input')).toHaveCount(0);
  });

  await test.step('When the visitor chooses Sign in with company SSO', async () => {
    await chooseSignIn(page);
  });

  await test.step('Then hosted company sign-in opens for a new sign-in attempt', async () => {
    await expectHostedSignIn(page);
    const hostedURL = new URL(page.url());
    expect(hostedURL.searchParams.get('state')).toBeTruthy();
    expect(hostedURL.searchParams.get('prompt')).toBeNull();
  });
});
