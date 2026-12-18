import { renderToStaticMarkup } from 'react-dom/server';
import LoginFrame from '../components/LoginFrame.jsx';
import Login, {
  buildAuthStartHref,
  getLoginAction,
  getRecoveryState,
} from './Login.jsx';

test('initial login action uses company SSO without local provider choices', () => {
  /**
   * feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
   * task_id: TASK-004
   * acceptance: AC-005
   * verifies: the default production sign-in slot opens company SSO only.
   */
  expect(getRecoveryState(null)).toBeNull();
  expect(getLoginAction(null).actionLabel).toBe('Sign in with company SSO');
  expect(buildAuthStartHref(getLoginAction(null).intent)).toBe(
    '/api/auth/start?intent=sign_in',
  );
  expect(getLoginAction('?outcome=denied')).toMatchObject({
    actionLabel: 'Sign in with company SSO',
    intent: 'sign_in',
  });
});

test('server-sanitized recovery outcomes map to the matching hosted initiation intent', () => {
  /**
   * feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
   * task_id: TASK-004
   * acceptance: AC-006
   * verifies: incomplete sign-in retries and denial uses account switching.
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
});

test('login frame renders accessible default and recovery actions', () => {
  /**
   * feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
   * task_id: TASK-004
   * acceptance: AC-005, AC-006
   * verifies: the app-owned login surface renders one SSO action and replaces
   * it with the recovery action when the server provides a safe outcome.
   */
  const defaultMarkup = renderToStaticMarkup(
    <LoginFrame
      actionHref="/api/auth/start?intent=sign_in"
      actionLabel="Sign in with company SSO"
    />,
  );
  const deniedMarkup = renderToStaticMarkup(
    <LoginFrame
      actionHref="/api/auth/start?intent=different_account"
      actionLabel="Try a different account"
      recoveryState={{
        title: 'Access denied',
        message: 'This company account is not assigned to the application.',
      }}
    />,
  );

  expect(defaultMarkup).toContain('One sign-in for your workplace.');
  expect(defaultMarkup).toContain('Sign in with company SSO');
  expect(defaultMarkup).toContain('href="/api/auth/start?intent=sign_in"');
  expect(defaultMarkup).not.toContain('<input');
  expect(deniedMarkup).toContain('role="alert"');
  expect(deniedMarkup).toContain('Try a different account');
  expect(deniedMarkup).toContain(
    'href="/api/auth/start?intent=different_account"',
  );
});

test('login reads recovery only from server-provided state', () => {
  /**
   * feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
   * task_id: TASK-004
   * acceptance: AC-006
   * verifies: query-string outcomes alone cannot select denial recovery UI.
   */
  global.window = {
    __LOGIN_RECOVERY_STATE__: null,
    location: { search: '?outcome=denied' },
  };
  const defaultMarkup = renderToStaticMarkup(<Login />);
  global.window = {
    __LOGIN_RECOVERY_STATE__: { outcome: 'denied' },
    location: { search: '' },
  };
  const deniedMarkup = renderToStaticMarkup(<Login />);

  expect(defaultMarkup).toContain('Sign in with company SSO');
  expect(defaultMarkup).toContain('href="/api/auth/start?intent=sign_in"');
  expect(deniedMarkup).toContain('Try a different account');
  expect(deniedMarkup).toContain(
    'href="/api/auth/start?intent=different_account"',
  );

  delete global.window;
});
