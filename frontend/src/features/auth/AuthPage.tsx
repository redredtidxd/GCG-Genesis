import { useMemo, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { Check, ShieldCheck } from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Field, Input, PasswordInput } from '@/components/ui/Field';
import { Logo, LogoMark } from '@/components/ui/Logo';
import { useAuth } from '@/context/AuthContext';
import { ApiError } from '@/lib/api';
import { isValidEmail } from '@/lib/project';

type Mode = 'login' | 'register' | 'forgot' | 'reset' | 'verify';
type FieldName = 'name' | 'email' | 'password' | 'token' | 'new_password' | 'confirm_password';
type FieldErrors = Partial<Record<FieldName, string>>;

const PLATFORM_ITEMS = [
  'Accounts with session management, password recovery, and data export or deletion',
  'Model Studio with immutable architecture versions and initialization provenance',
  'Dataset Manager and tokenizer tools with real counts, splits, and pipeline artifacts',
  'Real PyTorch training with checkpoints, resume, evaluations, and live metrics',
  'Connected local hardware, GPU Watcher, Colab agent, workers, and schedulers',
  'Import Manager, uNexus project view, and a built-in Help Center',
];

function readInitialMode(): { mode: Mode; token: string } {
  const params = new URLSearchParams(window.location.search);
  const resetToken = params.get('reset_token');
  if (resetToken) return { mode: 'reset', token: resetToken };
  const verifyToken = params.get('verify_token');
  if (verifyToken) return { mode: 'verify', token: verifyToken };
  return { mode: 'login', token: '' };
}

const COPY: Record<Mode, { title: string; description: string; submit: string; pending: string }> = {
  login: {
    title: 'Sign in to GCG Genesis',
    description: 'Use your account email and password to continue.',
    submit: 'Sign in',
    pending: 'Signing in…',
  },
  register: {
    title: 'Create your account',
    description: 'Each account has its own isolated projects, models, datasets, and jobs.',
    submit: 'Create account',
    pending: 'Creating account…',
  },
  forgot: {
    title: 'Recover your password',
    description: 'Enter your email and we will send a one-time recovery link if the account exists.',
    submit: 'Send recovery link',
    pending: 'Sending…',
  },
  reset: {
    title: 'Choose a new password',
    description: 'Use the one-time token from your recovery link. All active sessions will be signed out.',
    submit: 'Set new password',
    pending: 'Saving password…',
  },
  verify: {
    title: 'Verify your email',
    description: 'Enter the one-time token from the verification email. You will be signed in after verification.',
    submit: 'Verify email',
    pending: 'Verifying…',
  },
};

export function AuthPage() {
  const {
    setupRequired,
    registrationEnabled,
    setup,
    register,
    login,
    verifyEmail,
    forgotPassword,
    resetPassword,
    resendVerification,
  } = useAuth();

  const initial = useMemo(readInitialMode, []);
  const [mode, setMode] = useState<Mode>(setupRequired ? 'login' : initial.mode);
  const [token, setToken] = useState(initial.token);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [errors, setErrors] = useState<FieldErrors>({});
  const [generalError, setGeneralError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const isSetup = setupRequired;
  const effectiveMode: Mode = isSetup ? 'register' : mode;
  const copy = COPY[effectiveMode];
  const needsName = isSetup || effectiveMode === 'register';
  const needsEmail =
    effectiveMode === 'login' ||
    effectiveMode === 'register' ||
    effectiveMode === 'forgot' ||
    effectiveMode === 'verify';
  const needsPassword = effectiveMode === 'login' || effectiveMode === 'register';
  const needsNewPassword = effectiveMode === 'reset';
  const needsToken = effectiveMode === 'reset' || effectiveMode === 'verify';

  const switchMode = (next: Mode) => {
    setMode(next);
    setErrors({});
    setGeneralError(null);
    setNotice(null);
    setPassword('');
    setConfirmPassword('');
    if (next !== 'reset' && next !== 'verify') {
      setToken('');
    }
  };

  const clearFieldError = (field: FieldName) => {
    setErrors((current) => (current[field] ? { ...current, [field]: undefined } : current));
    setGeneralError(null);
  };

  const validate = (): boolean => {
    const next: FieldErrors = {};
    if (needsName) {
      const cleanName = name.trim();
      if (cleanName.length < 2 || cleanName.length > 80) {
        next.name = 'Enter a name between 2 and 80 characters.';
      }
    }
    if (needsEmail) {
      const cleanEmail = email.trim();
      if (!cleanEmail) {
        next.email = 'Enter your email address.';
      } else if (!isValidEmail(cleanEmail)) {
        next.email = 'Enter a valid email address, such as name@company.com.';
      }
    }
    if (needsPassword) {
      if (!password) {
        next.password = 'Enter your password.';
      } else if (effectiveMode === 'register' && password.length < 12) {
        next.password = 'Use at least 12 characters. A long passphrase works well.';
      }
    }
    if (needsNewPassword) {
      if (!token.trim()) {
        next.token = 'Paste the token from your recovery link.';
      } else if (token.trim().length < 20) {
        next.token = 'This token is too short. Paste the full token from the email.';
      }
      if (password.length < 12 || password.length > 128) {
        next.new_password = 'Use at least 12 characters and no more than 128.';
      }
      if (!confirmPassword) {
        next.confirm_password = 'Confirm your new password.';
      } else if (confirmPassword !== password) {
        next.confirm_password = 'Passwords do not match.';
      }
    }
    if (effectiveMode === 'verify' && !token.trim()) {
      next.token = 'Enter the verification token from your email.';
    }
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const applyApiError = (caught: unknown) => {
    if (caught instanceof ApiError) {
      const mapped: FieldErrors = {};
      for (const field of [
        'name',
        'email',
        'password',
        'token',
        'new_password',
        'confirm_password',
      ] as FieldName[]) {
        if (caught.fields[field]) mapped[field] = caught.fields[field];
      }
      if (caught.code === 'invalid_credentials') mapped.password = caught.message;
      if (caught.code === 'email_registered') mapped.email = caught.message;
      if (caught.code === 'invalid_reset_token' || caught.code === 'invalid_verification_token') {
        mapped.token = caught.message;
      }
      setErrors(mapped);

      const needsBanner =
        Object.keys(mapped).length === 0 ||
        caught.code === 'email_not_verified' ||
        caught.code === 'email_delivery_not_configured' ||
        caught.code === 'rate_limited' ||
        caught.status === 0 ||
        caught.status >= 500;
      if (needsBanner) {
        setGeneralError(caught.message);
      }
    } else {
      setGeneralError('Something went wrong. Try again.');
    }
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setGeneralError(null);
    setNotice(null);
    if (!validate()) {
      return;
    }

    setPending(true);
    try {
      if (isSetup) {
        await setup({ name: name.trim(), email: email.trim(), password });
      } else if (effectiveMode === 'login') {
        await login({ email: email.trim(), password });
      } else if (effectiveMode === 'register') {
        const response = await register({ name: name.trim(), email: email.trim(), password });
        if (response.verification_required) {
          setEmail(response.email);
          setToken(response.dev_verification_token ?? '');
          setMode('verify');
          setPassword('');
          setNotice(
            response.dev_verification_token
              ? `${response.message} Email delivery is in local console mode, so the development token is filled in below.`
              : response.message,
          );
        }
      } else if (effectiveMode === 'forgot') {
        const response = await forgotPassword(email.trim());
        if (response.dev_token) {
          setToken(response.dev_token);
          setMode('reset');
          setPassword('');
          setConfirmPassword('');
          setNotice(
            'Email delivery is in local console mode. The development reset token is filled in below.',
          );
        } else {
          setNotice(response.message);
        }
      } else if (effectiveMode === 'reset') {
        await resetPassword(token.trim(), password);
        switchMode('login');
        setNotice('Password updated. Sign in with your new password.');
      } else if (effectiveMode === 'verify') {
        await verifyEmail(token.trim());
      }
    } catch (caught) {
      applyApiError(caught);
    } finally {
      setPending(false);
    }
  };

  const handleResend = async () => {
    setGeneralError(null);
    setNotice(null);
    const cleanEmail = email.trim();
    if (!isValidEmail(cleanEmail)) {
      setErrors((current) => ({ ...current, email: 'Enter the email you registered with.' }));
      return;
    }
    setPending(true);
    try {
      const response = await resendVerification(cleanEmail);
      if (response.dev_token) {
        setToken(response.dev_token);
        setNotice('Local console mode: a new development verification token is filled in below.');
      } else {
        setNotice(response.message);
      }
    } catch (caught) {
      applyApiError(caught);
    } finally {
      setPending(false);
    }
  };

  return (
    <div className="grid min-h-screen bg-canvas lg:grid-cols-[minmax(0,1.02fr)_minmax(0,0.98fr)]">
      <aside className="relative hidden flex-col justify-between overflow-hidden border-r border-line bg-[#0d1014] p-10 lg:flex xl:p-14">
        <div className="auth-grid pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="relative">
          <Logo />
        </div>

        <div className="relative max-w-[540px] py-10">
          <p className="eyebrow">AI Development &amp; Model Training Studio</p>
          <h1 className="mt-5 text-[46px] font-semibold leading-[1.04] tracking-[-0.038em] text-ink xl:text-[54px]">
            Build.
            <br />
            Train.
            <br />
            <span className="text-accent">Evolve.</span>
          </h1>
          <p className="mt-6 max-w-[440px] text-[14px] leading-6 text-muted">
            One engineering workspace for model architecture, datasets, training, evaluation,
            and compute.
          </p>

          <div className="mt-10 max-w-[440px] border-t border-line pt-6">
            <p className="flex items-center gap-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.15em] text-muted">
              <span className="h-1.5 w-1.5 rounded-full bg-success" aria-hidden="true" />
              Usable platform release · v0.9.1
            </p>
            <ul className="mt-4 space-y-2.5">
              {PLATFORM_ITEMS.map((item) => (
                <li key={item} className="flex items-start gap-2.5 text-[12.5px] leading-5 text-muted">
                  <Check size={14} className="mt-0.5 shrink-0 text-success" aria-hidden="true" />
                  {item}
                </li>
              ))}
            </ul>
          </div>
        </div>

        <div className="relative flex items-center justify-between gap-4 font-mono text-[9.5px] uppercase tracking-[0.14em] text-faint">
          <span>© 2026 The GCG Company</span>
          <span>v0.9.1</span>
        </div>
      </aside>

      <main className="flex min-h-screen flex-col px-5 py-6 sm:px-8 lg:px-12">
        <div className="lg:hidden">
          <Logo />
        </div>

        <div className="flex flex-1 items-center justify-center py-10">
          <div className="w-full max-w-[400px]">
            <div className="flex items-center gap-2">
              <LogoMark className="h-5 w-5 lg:hidden" />
              <p className="eyebrow">
                {isSetup ? 'First-run setup' : effectiveMode === 'register' ? 'Create account' : 'Workspace access'}
              </p>
            </div>
            <h2 className="mt-3 text-[26px] font-semibold leading-tight tracking-[-0.025em] text-ink">
              {isSetup ? 'Set up your workspace' : copy.title}
            </h2>
            <p className="mt-2.5 text-[13px] leading-5 text-muted">
              {isSetup
                ? 'Create the owner account for this Genesis instance. You can add project details right after.'
                : copy.description}
            </p>

            {generalError ? (
              <Alert variant="error" className="mt-5">
                {generalError}
              </Alert>
            ) : null}
            {notice ? (
              <Alert variant="info" className="mt-5">
                {notice}
              </Alert>
            ) : null}

            <form onSubmit={(event) => void handleSubmit(event)} noValidate className="mt-6 space-y-4">
              {needsName ? (
                <Field label="Name" error={errors.name}>
                  <Input
                    value={name}
                    onChange={(event) => {
                      setName(event.target.value);
                      clearFieldError('name');
                    }}
                    placeholder="Ada Lovelace"
                    autoComplete="name"
                    maxLength={80}
                    required
                    autoFocus={isSetup}
                  />
                </Field>
              ) : null}

              {needsEmail ? (
                <Field label="Email" error={errors.email}>
                  <Input
                    type="email"
                    value={email}
                    onChange={(event) => {
                      setEmail(event.target.value);
                      clearFieldError('email');
                    }}
                    placeholder="you@company.com"
                    autoComplete="email"
                    inputMode="email"
                    maxLength={320}
                    required
                    autoFocus={effectiveMode === 'login' || effectiveMode === 'forgot'}
                  />
                </Field>
              ) : null}

              {needsPassword ? (
                <Field
                  label="Password"
                  error={errors.password}
                  hint={
                    effectiveMode === 'register'
                      ? 'Use at least 12 characters. A long passphrase works well.'
                      : undefined
                  }
                >
                  <PasswordInput
                    value={password}
                    onChange={(event) => {
                      setPassword(event.target.value);
                      clearFieldError('password');
                    }}
                    placeholder={
                      effectiveMode === 'register' ? 'Choose a strong passphrase' : 'Enter your password'
                    }
                    autoComplete={effectiveMode === 'register' ? 'new-password' : 'current-password'}
                    maxLength={128}
                    required
                  />
                </Field>
              ) : null}

              {needsToken ? (
                <Field
                  label={effectiveMode === 'reset' ? 'Recovery token' : 'Verification token'}
                  error={errors.token}
                  hint="Paste the single-use token from the email link. It expires automatically."
                >
                  <Input
                    value={token}
                    onChange={(event) => {
                      setToken(event.target.value);
                      clearFieldError('token');
                    }}
                    placeholder="Paste your one-time token"
                    autoComplete="one-time-code"
                    maxLength={512}
                    required
                    className="font-mono text-[11.5px]"
                  />
                </Field>
              ) : null}

              {needsNewPassword ? (
                <>
                  <Field
                    label="New password"
                    error={errors.new_password}
                    hint="Use at least 12 characters. A long passphrase works well."
                  >
                    <PasswordInput
                      value={password}
                      onChange={(event) => {
                        setPassword(event.target.value);
                        clearFieldError('new_password');
                      }}
                      placeholder="Choose a new passphrase"
                      autoComplete="new-password"
                      maxLength={128}
                      required
                    />
                  </Field>
                  <Field label="Confirm new password" error={errors.confirm_password}>
                    <PasswordInput
                      value={confirmPassword}
                      onChange={(event) => {
                        setConfirmPassword(event.target.value);
                        clearFieldError('confirm_password');
                      }}
                      placeholder="Repeat the new passphrase"
                      autoComplete="new-password"
                      maxLength={128}
                      required
                    />
                  </Field>
                </>
              ) : null}

              <Button type="submit" size="lg" className="mt-1 w-full" loading={pending}>
                {pending ? copy.pending : isSetup ? 'Create owner account' : copy.submit}
              </Button>
            </form>

            {!isSetup ? (
              <div className="mt-5 space-y-2.5 text-[12.5px] text-muted">
                {effectiveMode === 'login' ? (
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    {registrationEnabled ? (
                      <button
                        type="button"
                        onClick={() => switchMode('register')}
                        className="rounded text-accent-bright underline decoration-[#3a4260] underline-offset-2 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                      >
                        Create an account
                      </button>
                    ) : (
                      <span className="text-faint">Registration is disabled on this instance.</span>
                    )}
                    <button
                      type="button"
                      onClick={() => switchMode('forgot')}
                      className="rounded text-muted underline decoration-[#333b49] underline-offset-2 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                    >
                      Forgot password?
                    </button>
                  </div>
                ) : null}

                {effectiveMode === 'register' || effectiveMode === 'forgot' || effectiveMode === 'reset' ? (
                  <button
                    type="button"
                    onClick={() => switchMode('login')}
                    className="rounded text-[12px] text-muted underline decoration-[#333b49] underline-offset-2 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  >
                    Back to sign in
                  </button>
                ) : null}

                {effectiveMode === 'verify' ? (
                  <div className="flex flex-wrap items-center gap-3">
                    <button
                      type="button"
                      onClick={() => void handleResend()}
                      disabled={pending}
                      className="rounded text-accent-bright underline decoration-[#3a4260] underline-offset-2 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
                    >
                      Send a new verification email
                    </button>
                    <button
                      type="button"
                      onClick={() => switchMode('login')}
                      className="rounded text-muted underline decoration-[#333b49] underline-offset-2 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                    >
                      Back to sign in
                    </button>
                  </div>
                ) : null}
              </div>
            ) : null}

            <div className="mt-5 flex items-start gap-2.5 text-[11.5px] leading-5 text-faint">
              <ShieldCheck size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
              <p>
                Passwords are hashed with Argon2id. Sessions use an HttpOnly cookie, and data
                changes require a per-session security token. Recovery tokens are single-use and
                stored only as hashes.
              </p>
            </div>
            <p className="mt-3 text-[11px] leading-5 text-faint">
              By continuing you can review the{' '}
              <Link to="/privacy" className="underline decoration-[#333b49] underline-offset-2 hover:text-subtle">
                Privacy Policy
              </Link>{' '}
              and the{' '}
              <Link to="/terms" className="underline decoration-[#333b49] underline-offset-2 hover:text-subtle">
                Terms of Service
              </Link>
              .
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 text-[10px] uppercase tracking-[0.12em] text-faint lg:hidden">
          <span>© 2026 The GCG Company</span>
          <span className="flex items-center gap-3">
            <Link to="/privacy" className="hover:text-subtle">Privacy</Link>
            <Link to="/terms" className="hover:text-subtle">Terms</Link>
            <span className="font-mono">v0.9.1</span>
          </span>
        </div>
      </main>
    </div>
  );
}
