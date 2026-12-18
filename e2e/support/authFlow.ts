import { Page, expect } from '@playwright/test';

type RecoveryOutcome = 'canceled' | 'failed' | 'denied';

declare global {
  interface Window {
    __LOGIN_RECOVERY_STATE__?: { outcome: string };
  }
}

const recoveryStateByOutcome: Record<RecoveryOutcome, { title: string; message: string }> = {
  canceled: {
    title: "Sign-in didn't complete",
    message: "You canceled company sign-in. Start a new attempt when you're ready.",
  },
  failed: {
    title: "Sign-in didn't complete",
    message: "The company sign-in service couldn't complete your sign-in. Please try again.",
  },
  denied: {
    title: 'Access denied',
    message: "This company account isn't assigned to the application. Choose a different company account to continue.",
  },
};

export async function prepareHostedSignIn(page: Page) {
  await page.route('https://idp.example/authorize**', async (route) => {
    const requestURL = route.request().url();
    await route.fulfill({
      status: 200,
      contentType: 'text/html',
      body: `
<!doctype html>
<html lang="en">
  <head><title>Hosted company sign-in</title></head>
  <body>
    <main>
      <h1>Hosted company sign-in</h1>
      <p>Company account sign-in is hosted by Company IT.</p>
      <p>${requestURL}</p>
    </main>
  </body>
</html>
`,
    });
  });
}

export async function injectRecoveryState(page: Page, outcome: RecoveryOutcome) {
  await page.addInitScript((value) => {
    window.__LOGIN_RECOVERY_STATE__ = { outcome: value };
  }, outcome);
}

export async function openLogin(page: Page, outcome?: RecoveryOutcome) {
  await prepareHostedSignIn(page);
  if (outcome) {
    await injectRecoveryState(page, outcome);
  }
  await page.goto('/login');
}

export async function expectLoginRecovery(page: Page, outcome: RecoveryOutcome) {
  const recovery = recoveryStateByOutcome[outcome];
  await expect(page.getByRole('heading', { name: recovery.title })).toBeVisible();
  await expect(page.getByText(recovery.message)).toBeVisible();
}

export async function expectLoginSurface(page: Page) {
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await expect(
    page.getByRole('link', { name: 'Sign in with company SSO' }),
  ).toBeVisible();
}

export async function chooseSignIn(page: Page, label = 'Sign in with company SSO') {
  await prepareHostedSignIn(page);
  await page.getByRole('link', { name: label }).click();
}

export async function expectHostedSignIn(page: Page) {
  await expect(page).toHaveURL(/https:\/\/idp\.example\/authorize/);
}

export function hostedStateFromURL(page: Page) {
  const url = new URL(page.url());
  const state = url.searchParams.get('state');
  if (!state) {
    throw new Error(`Hosted authorization URL did not include state: ${page.url()}`);
  }
  return state;
}

export async function returnProviderOutcome(
  page: Page,
  outcome: RecoveryOutcome,
) {
  const state = hostedStateFromURL(page);
  await injectRecoveryState(page, outcome);

  if (outcome === 'canceled') {
    await page.goto(`/api/auth/callback?state=${state}&error=user_canceled`);
    return;
  }

  if (outcome === 'denied') {
    await page.goto(
      `/api/auth/callback?state=${state}&error=assignment_denied&error_description=not_assigned`,
    );
    return;
  }

  await page.goto(`/api/auth/callback?state=${state}&error=server_error`);
}
