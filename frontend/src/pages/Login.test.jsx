import { renderToStaticMarkup } from 'react-dom/server';
import LoginFrame from '../components/LoginFrame.jsx';
import Login, {
  buildAuthStartHref,
  getLoginAction,
  getRecoveryState,
} from './Login.jsx';

test('launch gate maps only server-owned outcomes to safe login actions', () => {
  /**
   * feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
   * task_id: TASK-006
   * acceptance: AC-008
   * verifies: incomplete, denied, and ambiguous login states render only
   * safe app-owned recovery actions.
   */
  expect(getLoginAction('canceled')).toMatchObject({
    actionLabel: 'Retry sign-in',
    intent: 'retry',
  });
  expect(getLoginAction('failed')).toMatchObject({
    actionLabel: 'Retry sign-in',
    intent: 'retry',
  });
  expect(getLoginAction('denied')).toMatchObject({
    actionLabel: 'Try a different account',
    intent: 'different_account',
  });
  expect(getRecoveryState('access_denied')).toBeNull();
  expect(getLoginAction('access_denied')).toMatchObject({
    actionLabel: 'Sign in with company SSO',
    intent: 'sign_in',
  });
});

test('launch gate keeps provider contract behind same-origin start route', () => {
  /**
   * feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
   * task_id: TASK-006
   * acceptance: AC-008
   * verifies: login rendering sends sign-in, retry, and account switching
   * through the FastAPI auth-start contract rather than provider URLs.
   */
  expect(buildAuthStartHref('sign_in')).toBe(
    '/api/auth/start?intent=sign_in',
  );
  expect(buildAuthStartHref('retry')).toBe(
    '/api/auth/start?intent=retry',
  );
  expect(buildAuthStartHref('different_account')).toBe(
    '/api/auth/start?intent=different_account',
  );
});

test('launch gate login surface is keyboard reachable and identified', () => {
  /**
   * feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
   * task_id: TASK-006
   * acceptance: AC-008
   * verifies: the sign-in action, skip link, visible app identity, and
   * recovery announcer are present for accessibility launch checks.
   */
  const markup = renderToStaticMarkup(
    <LoginFrame
      actionHref="/api/auth/start?intent=sign_in"
      actionLabel="Sign in with company SSO"
    />,
  );

  expect(markup).toContain('Skip to sign in');
  expect(markup).toContain('href="#login-entry"');
  expect(markup).toContain('aria-label="Internal application sign in"');
  expect(markup).toContain('role="alert"');
  expect(markup).toContain('href="/api/auth/start?intent=sign_in"');
  expect(markup).toContain('Sign in with company SSO');
  expect(markup).not.toContain('<input');
});

test('launch gate ignores client query spoofing for denied recovery UI', () => {
  /**
   * feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
   * task_id: TASK-006
   * acceptance: AC-008
   * verifies: denied and incomplete messages come from server-provided state,
   * not from local query strings or simulated provider data.
   */
  global.window = {
    __LOGIN_RECOVERY_STATE__: null,
    location: { search: '?outcome=denied' },
  };
  const spoofedMarkup = renderToStaticMarkup(<Login />);

  global.window = {
    __LOGIN_RECOVERY_STATE__: { outcome: 'denied' },
    location: { search: '' },
  };
  const deniedMarkup = renderToStaticMarkup(<Login />);

  global.window = {
    __LOGIN_RECOVERY_STATE__: { outcome: 'failed' },
    location: { search: '' },
  };
  const failedMarkup = renderToStaticMarkup(<Login />);

  expect(spoofedMarkup).toContain('Sign in with company SSO');
  expect(spoofedMarkup).not.toContain('Try a different account');
  expect(deniedMarkup).toContain('Try a different account');
  expect(failedMarkup).toContain('Retry sign-in');

  delete global.window;
});
