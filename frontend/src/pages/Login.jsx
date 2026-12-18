import LoginFrame from '../components/LoginFrame.jsx';

const RECOVERY_STATES = {
  canceled: {
    title: 'Sign-in didn\u2019t complete',
    message: 'You canceled company sign-in. Start a new attempt when you\u2019re ready.',
    actionLabel: 'Retry sign-in',
    intent: 'retry',
  },
  failed: {
    title: 'Sign-in didn\u2019t complete',
    message: 'The company sign-in service couldn\u2019t complete your sign-in. Please try again.',
    actionLabel: 'Retry sign-in',
    intent: 'retry',
  },
  denied: {
    title: 'Access denied',
    message: 'This company account isn\u2019t assigned to the application. Choose a different company account to continue.',
    actionLabel: 'Try a different account',
    intent: 'different_account',
  },
};

const DEFAULT_ACTION = {
  actionLabel: 'Sign in with company SSO',
  intent: 'sign_in',
};

export function getRecoveryState(serverRecoveryOutcome) {
  return RECOVERY_STATES[serverRecoveryOutcome] ?? null;
}

export function getLoginAction(serverRecoveryOutcome) {
  return getRecoveryState(serverRecoveryOutcome) ?? DEFAULT_ACTION;
}

export function buildAuthStartHref(intent) {
  const params = new URLSearchParams({ intent });

  return `/api/auth/start?${params.toString()}`;
}

export { RECOVERY_STATES, DEFAULT_ACTION };

function getServerRecoveryOutcome() {
  const recoveryState = window.__LOGIN_RECOVERY_STATE__;

  if (!recoveryState || typeof recoveryState !== 'object') {
    return null;
  }

  return recoveryState.outcome;
}

export default function Login() {
  const recoveryState = getRecoveryState(getServerRecoveryOutcome());
  const action = recoveryState ?? DEFAULT_ACTION;

  return (
    <LoginFrame
      actionHref={buildAuthStartHref(action.intent)}
      actionLabel={action.actionLabel}
      recoveryState={recoveryState}
    />
  );
}
