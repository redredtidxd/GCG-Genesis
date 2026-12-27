import { useState, type FormEvent } from 'react';

import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Field, PasswordInput } from '@/components/ui/Field';
import { LogoMark } from '@/components/ui/Logo';
import { useAuth } from '@/context/AuthContext';
import { ApiError } from '@/lib/api';

export function ForcedCredentialChange() {
  const { user, changePassword, logout } = useAuth();
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (newPassword.length < 12 || newPassword.length > 128) {
      setError('Use a new password between 12 and 128 characters.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('The new passwords do not match.');
      return;
    }
    if (newPassword === currentPassword) {
      setError('Choose a password that differs from the current one.');
      return;
    }
    setPending(true);
    try {
      await changePassword({ current_password: currentPassword, new_password: newPassword });
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'The password could not be changed.');
    } finally {
      setPending(false);
    }
  };

  return (
    <main className="flex min-h-screen items-center justify-center bg-canvas px-5 py-10">
      <div className="panel w-full max-w-[440px] p-6">
        <LogoMark className="h-8 w-8" />
        <h1 className="mt-4 text-[20px] font-semibold text-ink">Choose a new password</h1>
        <p className="mt-2 text-[13px] leading-5 text-muted">
          Your account was reset. For security, choose a new password now before continuing
          {user ? ` as ${user.email}` : ''}. All other sessions were signed out.
        </p>
        {error ? (
          <Alert variant="error" className="mt-4">
            {error}
          </Alert>
        ) : null}
        <form onSubmit={(event) => void submit(event)} className="mt-5 space-y-4" noValidate>
          <Field label="Current password" htmlFor="force-current-password">
            <PasswordInput
              id="force-current-password"
              value={currentPassword}
              onChange={(event) => setCurrentPassword(event.target.value)}
              autoComplete="current-password"
              maxLength={128}
              required
            />
          </Field>
          <Field
            label="New password"
            htmlFor="force-new-password"
            hint="At least 12 characters. A long passphrase works well."
          >
            <PasswordInput
              id="force-new-password"
              value={newPassword}
              onChange={(event) => setNewPassword(event.target.value)}
              autoComplete="new-password"
              maxLength={128}
              required
            />
          </Field>
          <Field label="Confirm new password" htmlFor="force-confirm-password">
            <PasswordInput
              id="force-confirm-password"
              value={confirmPassword}
              onChange={(event) => setConfirmPassword(event.target.value)}
              autoComplete="new-password"
              maxLength={128}
              required
            />
          </Field>
          <Button type="submit" size="lg" className="w-full" loading={pending}>
            Save new password
          </Button>
        </form>
        <button
          type="button"
          onClick={() => void logout()}
          className="mt-4 text-[12px] text-muted underline underline-offset-2 hover:text-ink"
        >
          Sign out
        </button>
      </div>
    </main>
  );
}
