import { useEffect, useId, useState } from 'react';

function ShieldIcon() {
  return (
    <svg aria-hidden="true" focusable="false" viewBox="0 0 32 32">
      <path d="M16 3.5 26 7v7.6c0 6.3-4 11.7-10 13.9-6-2.2-10-7.6-10-13.9V7l10-3.5Z" />
      <path d="M11.6 15.8 14.7 19l6-7" />
    </svg>
  );
}

function LockIcon() {
  return (
    <svg aria-hidden="true" focusable="false" viewBox="0 0 24 24">
      <path d="M7 10V8a5 5 0 0 1 10 0v2" />
      <rect x="5" y="10" width="14" height="10" rx="2" />
      <path d="M12 14v2.5" />
    </svg>
  );
}

function BuildingIcon() {
  return (
    <svg aria-hidden="true" focusable="false" viewBox="0 0 24 24">
      <path d="M5 20V5.8c0-.5.3-.8.8-.8h8.4c.5 0 .8.3.8.8V20" />
      <path d="M15 10h3.2c.5 0 .8.3.8.8V20" />
      <path d="M8 9h1.5M11.5 9H13M8 13h1.5M11.5 13H13M8 17h1.5M11.5 17H13" />
    </svg>
  );
}

function ArrowIcon() {
  return (
    <svg aria-hidden="true" focusable="false" viewBox="0 0 24 24">
      <path d="M5 12h13" />
      <path d="m13 6 6 6-6 6" />
    </svg>
  );
}

function AlertIcon() {
  return (
    <svg aria-hidden="true" focusable="false" viewBox="0 0 24 24">
      <path d="M12 4 3.5 19h17L12 4Z" />
      <path d="M12 9v4" />
      <path d="M12 16.8v.2" />
    </svg>
  );
}

function MoonIcon() {
  return (
    <svg aria-hidden="true" focusable="false" viewBox="0 0 24 24">
      <path d="M20 14.8A7.5 7.5 0 0 1 9.2 4a7.5 7.5 0 1 0 10.8 10.8Z" />
    </svg>
  );
}

function SunIcon() {
  return (
    <svg aria-hidden="true" focusable="false" viewBox="0 0 24 24">
      <circle cx="12" cy="12" r="3.6" />
      <path d="M12 2.8v2M12 19.2v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4" />
      <path d="M2.8 12h2M19.2 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4" />
    </svg>
  );
}

function AccountArtwork() {
  return (
    <div className="login-artwork" aria-hidden="true">
      <div className="account-card account-card-primary">
        <div className="account-avatar" />
        <div>
          <span />
          <strong />
        </div>
      </div>
      <div className="account-card account-card-secondary">
        <span />
        <strong />
      </div>
      <div className="account-card account-card-tertiary">
        <span />
        <strong />
      </div>
    </div>
  );
}

function ThemeToggle({ theme, onToggle }) {
  const nextTheme = theme === 'dark' ? 'light' : 'dark';

  return (
    <button
      aria-label={`Switch to ${nextTheme} presentation`}
      className="theme-toggle"
      type="button"
      onClick={onToggle}
    >
      {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
    </button>
  );
}

export default function LoginFrame({
  actionHref,
  actionLabel,
  recoveryState = null,
}) {
  const [theme, setTheme] = useState('light');
  const [announceRecovery, setAnnounceRecovery] = useState(false);
  const headingId = useId();
  const feedbackTitleId = useId();
  const feedbackMessageId = useId();

  useEffect(() => {
    setAnnounceRecovery(Boolean(recoveryState));
  }, [recoveryState]);

  const toggleTheme = () => {
    setTheme((currentTheme) => (currentTheme === 'dark' ? 'light' : 'dark'));
  };

  return (
    <div className="login-page" data-theme={theme}>
      <a className="skip-link" href="#login-entry">Skip to sign in</a>
      <header className="login-header" aria-label="Application">
        <a className="wordmark" href="/login" aria-label="Internal application sign in">
          <span className="wordmark-icon">
            <ShieldIcon />
          </span>
          <span>Internal application</span>
        </a>
        <ThemeToggle theme={theme} onToggle={toggleTheme} />
      </header>

      <main className="login-main" aria-labelledby={headingId}>
        <section className="login-frame" id="login-entry">
          <div className="login-hero" aria-label="Company access">
            <div>
              <p className="hero-eyebrow">Company access</p>
              <h2>One sign-in for your workplace.</h2>
            </div>
            <AccountArtwork />
          </div>

          <section className="entry-panel" aria-labelledby={headingId}>
            <div className="entry-lock">
              <LockIcon />
            </div>
            <p className="entry-eyebrow">Internal application</p>
            <h1 id={headingId}>Sign in</h1>
            <p className="entry-copy">
              Continue with your company account to open the application.
            </p>

            <div
              aria-describedby={feedbackMessageId}
              aria-labelledby={feedbackTitleId}
              className="recovery-announcer"
              role="alert"
            >
              {announceRecovery && recoveryState ? (
                <div className="recovery-card">
                  <div className="recovery-icon">
                    <AlertIcon />
                  </div>
                  <div>
                    <h2 id={feedbackTitleId}>{recoveryState.title}</h2>
                    <p id={feedbackMessageId}>{recoveryState.message}</p>
                  </div>
                </div>
              ) : null}
            </div>

            <a className="sso-action" href={actionHref}>
              <BuildingIcon />
              <span>{actionLabel}</span>
              <ArrowIcon />
            </a>

            <div className="entry-divider" aria-hidden="true" />
            <p className="access-note">
              Access is limited to employees and administrators assigned to this
              application.
            </p>
          </section>
        </section>
      </main>

      <footer className="login-footer">
        <span>Internal application</span>
        <span>Company single sign-on</span>
      </footer>
    </div>
  );
}
