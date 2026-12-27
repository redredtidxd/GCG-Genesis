import { useState, type FormEvent } from 'react';

import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Field, Input, PasswordInput } from '@/components/ui/Field';
import { LogoMark } from '@/components/ui/Logo';
import { AdminApiError, adminApi, type AdminState } from '@/lib/adminApi';

export function AdminLogin({
  state,
  onAuthenticated,
  onRefresh,
}: {
  state: AdminState;
  onAuthenticated: (csrf: string) => void;
  onRefresh: () => void;
}) {
  const [password, setPassword] = useState('');
  const [secondFactor, setSecondFactor] = useState('');
  const [mode, setMode] = useState<'totp' | 'recovery'>('totp');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const httpsBlocked = state.https_required && !state.https_active;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!password || !secondFactor.trim()) {
      setError('Enter the admin password and a TOTP code or recovery code.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const response = await adminApi.login(
        password,
        mode === 'totp' ? secondFactor.trim() : undefined,
        mode === 'recovery' ? secondFactor.trim() : undefined,
      );
      setPassword('');
      setSecondFactor('');
      onAuthenticated(response.csrf_token);
    } catch (caught) {
      if (caught instanceof AdminApiError) {
        setError(caught.message);
        if (caught.code === 'admin_not_initialized') {
          onRefresh();
        }
      } else {
        setError('Sign-in failed. Try again.');
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="auth-grid flex min-h-screen items-center justify-center bg-canvas px-5 py-10">
      <div className="w-full max-w-[440px]">
        <div className="mb-6 flex items-center gap-3">
          <LogoMark className="h-9 w-9" />
          <div>
            <p className="eyebrow">GCG Genesis</p>
            <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-ink">Owner admin console</h1>
          </div>
        </div>

        <div className="panel p-5 sm:p-6">
          {!state.initialized ? (
            <div className="space-y-4">
              <Alert variant="warning">
                The admin console is not initialized yet. No default account exists.
              </Alert>
              <div className="text-[13px] leading-5 text-muted">
                <p>Run this command on the server over SSH as the genesis user to create the private admin account:</p>
                <pre className="mt-3 overflow-x-auto rounded-md border border-line bg-canvas p-3 font-mono text-[11.5px] leading-5 text-subtle">
                  cd /opt/genesis/backend && sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env init
                </pre>
                <p className="mt-3">
                  The command asks for a strong password, shows the TOTP secret and prints 10 recovery codes once.
                  It refuses to run again once the admin exists.
                </p>
              </div>
              <Button variant="secondary" onClick={onRefresh}>
                Check again
              </Button>
            </div>
          ) : httpsBlocked ? (
            <Alert variant="error">
              The admin console requires HTTPS. Open this page through the public HTTPS domain.
            </Alert>
          ) : (
            <form onSubmit={submit} className="space-y-4" noValidate>
              <div>
                <p className="text-[13px] font-medium text-ink">Private access</p>
                <p className="mt-0.5 text-[12px] text-muted">
                  This console is separate from normal Genesis accounts. It needs the admin password and a second factor.
                </p>
              </div>
              {error ? <Alert variant="error">{error}</Alert> : null}
              <Field label="Admin password" htmlFor="admin-password">
                <PasswordInput
                  id="admin-password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="current-password"
                  disabled={busy}
                  autoFocus
                />
              </Field>
              <div className="flex items-center gap-2 text-[12px]">
                <button
                  type="button"
                  onClick={() => {
                    setMode('totp');
                    setSecondFactor('');
                  }}
                  className={`rounded px-2 py-1 font-medium transition-colors ${
                    mode === 'totp' ? 'bg-accent-soft text-accent-bright' : 'text-muted hover:text-ink'
                  }`}
                >
                  Authenticator code
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMode('recovery');
                    setSecondFactor('');
                  }}
                  className={`rounded px-2 py-1 font-medium transition-colors ${
                    mode === 'recovery' ? 'bg-accent-soft text-accent-bright' : 'text-muted hover:text-ink'
                  }`}
                >
                  Recovery code
                </button>
              </div>
              <Field
                label={mode === 'totp' ? '6-digit TOTP code' : 'Single-use recovery code'}
                htmlFor="admin-second-factor"
                hint={mode === 'totp' ? 'From your authenticator app (30 s rotation).' : 'Each code works once.'}
              >
                <Input
                  id="admin-second-factor"
                  value={secondFactor}
                  onChange={(event) => setSecondFactor(event.target.value)}
                  autoComplete="one-time-code"
                  inputMode={mode === 'totp' ? 'numeric' : 'text'}
                  maxLength={mode === 'totp' ? 6 : 16}
                  placeholder={mode === 'totp' ? '000000' : 'XXXX-XXXX-XXXX'}
                  disabled={busy}
                />
              </Field>
              <Button type="submit" loading={busy} className="w-full">
                Sign in to admin console
              </Button>
              <p className="text-[11.5px] leading-5 text-faint">
                Admin sessions expire after {state.idle_timeout_minutes} minutes of inactivity. Failed attempts lock the console temporarily.
              </p>
            </form>
          )}
        </div>
        <p className="mt-4 text-center text-[11.5px] text-faint">
          <a href="/" className="text-muted underline-offset-2 hover:text-ink hover:underline">
            Back to the normal Genesis app
          </a>
        </p>
      </div>
    </main>
  );
}
