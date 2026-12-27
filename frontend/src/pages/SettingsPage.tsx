import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';

import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Field, Input, PasswordInput } from '@/components/ui/Field';
import { PageHeader } from '@/components/ui/PageHeader';
import { ContextHelp } from '@/components/tutorial/ContextHelp';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import {
  DataRightsPanel,
  EmailVerificationPanel,
  SessionsPanel,
} from '@/features/settings/AccountPanels';
import { AdminUsersPanel } from '@/features/settings/AdminUsersPanel';
import { AuditLogPanel } from '@/features/settings/AuditLogPanel';
import { ResourcesPanel } from '@/features/settings/ResourcesPanel';
import { ApiError, authApi } from '@/lib/api';

type PasswordField = 'current_password' | 'new_password' | 'confirm_password';
type PasswordErrors = Partial<Record<PasswordField, string>>;

export function SettingsPage() {
  const { user, updateProfile } = useAuth();
  const { push } = useToast();

  const [name, setName] = useState(user?.name ?? '');
  const [profileErrors, setProfileErrors] = useState<{ name?: string }>({});
  const [profileError, setProfileError] = useState<string | null>(null);
  const [profilePending, setProfilePending] = useState(false);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [passwordErrors, setPasswordErrors] = useState<PasswordErrors>({});
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [passwordPending, setPasswordPending] = useState(false);

  const nameDirty = name.trim() !== (user?.name ?? '');

  const handleProfileSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setProfileError(null);

    const cleanName = name.trim();
    if (cleanName.length < 2 || cleanName.length > 80) {
      setProfileErrors({ name: 'Name must be 2 to 80 characters.' });
      return;
    }
    setProfileErrors({});

    setProfilePending(true);
    try {
      const updated = await updateProfile(cleanName);
      setName(updated.name);
      push({ kind: 'success', title: 'Profile updated' });
    } catch (caught) {
      if (caught instanceof ApiError) {
        if (caught.fields.name) {
          setProfileErrors({ name: caught.fields.name });
        } else {
          setProfileError(caught.message);
        }
      } else {
        setProfileError('Your profile could not be updated. Try again.');
      }
    } finally {
      setProfilePending(false);
    }
  };

  const clearPasswordError = (field: PasswordField) => {
    setPasswordErrors((current) => (current[field] ? { ...current, [field]: undefined } : current));
    setPasswordError(null);
  };

  const handlePasswordSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setPasswordError(null);

    const next: PasswordErrors = {};
    if (!currentPassword) {
      next.current_password = 'Enter your current password.';
    }
    if (newPassword.length < 12 || newPassword.length > 128) {
      next.new_password = 'Use at least 12 characters and no more than 128.';
    } else if (newPassword === currentPassword) {
      next.new_password = 'Choose a password that differs from the current one.';
    }
    if (!confirmPassword) {
      next.confirm_password = 'Confirm your new password.';
    } else if (confirmPassword !== newPassword) {
      next.confirm_password = 'Passwords do not match.';
    }

    setPasswordErrors(next);
    if (Object.keys(next).length > 0) {
      return;
    }

    setPasswordPending(true);
    try {
      await authApi.changePassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setPasswordErrors({});
      push({
        kind: 'success',
        title: 'Password changed',
        description: 'Other sessions were signed out. This session stays active.',
      });
    } catch (caught) {
      if (caught instanceof ApiError) {
        const mapped: PasswordErrors = {};
        if (caught.fields.current_password) mapped.current_password = caught.fields.current_password;
        if (caught.fields.new_password) mapped.new_password = caught.fields.new_password;
        setPasswordErrors(mapped);
        if (Object.keys(mapped).length === 0) {
          setPasswordError(caught.message);
        }
      } else {
        setPasswordError('Your password could not be changed. Try again.');
      }
    } finally {
      setPasswordPending(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Workspace"
        title="Settings"
        description="Account and workspace controls for this GCG Genesis instance."
      />

      <ContextHelp lessonIds={['account-and-workspace-settings', 'understanding-the-workspace']} />

      <section
        className="panel grid md:grid-cols-[232px_minmax(0,1fr)]"
        aria-labelledby="settings-desktop-heading"
      >
        <div className="border-b border-line p-5 md:border-b-0 md:border-r">
          <h2 id="settings-desktop-heading" className="text-[13px] font-medium text-ink">
            Desktop app
          </h2>
          <p className="mt-1.5 text-[12px] leading-5 text-muted">
            Optional. Install Genesis Desktop on a computer you own to connect it, report its real
            hardware and manage authorized local compute.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3 p-5">
          <Link
            to="/download"
            className="inline-flex h-9 items-center justify-center rounded-md bg-accent px-3.5 text-[13px] font-semibold text-accent-ink transition-colors hover:bg-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-canvas"
          >
            Download Desktop App
          </Link>
          <Link
            to="/workers"
            className="rounded text-[12px] text-muted underline decoration-[#333b49] underline-offset-2 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            Manage connected workers
          </Link>
        </div>
      </section>

      <div className="space-y-4">
        <section
          className="panel grid md:grid-cols-[232px_minmax(0,1fr)]"
          aria-labelledby="profile-heading"
        >
          <div className="border-b border-line p-5 md:border-b-0 md:border-r">
            <h2 id="profile-heading" className="text-[13px] font-medium text-ink">
              Profile
            </h2>
            <p className="mt-1.5 text-[12px] leading-5 text-muted">
              This name appears in the workspace and on the account menu.
            </p>
          </div>
          <div className="p-5">
            <form onSubmit={(event) => void handleProfileSubmit(event)} noValidate className="max-w-[480px] space-y-4">
              {profileError ? <Alert variant="error">{profileError}</Alert> : null}

              <Field label="Name" error={profileErrors.name}>
                <Input
                  value={name}
                  onChange={(event) => {
                    setName(event.target.value);
                    if (profileErrors.name) setProfileErrors({});
                    setProfileError(null);
                  }}
                  autoComplete="name"
                  maxLength={80}
                  required
                />
              </Field>

              <Field label="Email" hint="Email is the sign-in identifier. Verification status appears below.">
                <Input value={user?.email ?? ''} readOnly disabled autoComplete="email" />
              </Field>

              <div className="flex items-center gap-3 pt-1">
                <Button type="submit" loading={profilePending} disabled={!nameDirty}>
                  Save changes
                </Button>
                {nameDirty && !profilePending ? (
                  <span className="text-[11.5px] text-faint">Unsaved change</span>
                ) : null}
              </div>
            </form>
          </div>
        </section>

        <section
          className="panel grid md:grid-cols-[232px_minmax(0,1fr)]"
          aria-labelledby="password-heading"
        >
          <div className="border-b border-line p-5 md:border-b-0 md:border-r">
            <h2 id="password-heading" className="text-[13px] font-medium text-ink">
              Password
            </h2>
            <p className="mt-1.5 text-[12px] leading-5 text-muted">
              Changing the password signs out every other session. This session stays active.
            </p>
          </div>
          <div className="p-5">
            <form onSubmit={(event) => void handlePasswordSubmit(event)} noValidate className="max-w-[480px] space-y-4">
              {passwordError ? <Alert variant="error">{passwordError}</Alert> : null}

              <Field label="Current password" error={passwordErrors.current_password}>
                <PasswordInput
                  value={currentPassword}
                  onChange={(event) => {
                    setCurrentPassword(event.target.value);
                    clearPasswordError('current_password');
                  }}
                  autoComplete="current-password"
                  maxLength={128}
                  required
                />
              </Field>

              <Field
                label="New password"
                error={passwordErrors.new_password}
                hint="Use at least 12 characters. A long passphrase works well."
              >
                <PasswordInput
                  value={newPassword}
                  onChange={(event) => {
                    setNewPassword(event.target.value);
                    clearPasswordError('new_password');
                  }}
                  autoComplete="new-password"
                  maxLength={128}
                  required
                />
              </Field>

              <Field label="Confirm new password" error={passwordErrors.confirm_password}>
                <PasswordInput
                  value={confirmPassword}
                  onChange={(event) => {
                    setConfirmPassword(event.target.value);
                    clearPasswordError('confirm_password');
                  }}
                  autoComplete="new-password"
                  maxLength={128}
                  required
                />
              </Field>

              <div className="pt-1">
                <Button type="submit" loading={passwordPending}>
                  Change password
                </Button>
              </div>
            </form>
          </div>
        </section>

        <EmailVerificationPanel />
        <SessionsPanel />
        <DataRightsPanel />
        <ResourcesPanel />
        {user?.role === 'owner' ? <AdminUsersPanel /> : null}
        <AuditLogPanel />

        <section
          className="panel grid md:grid-cols-[232px_minmax(0,1fr)]"
          aria-labelledby="workspace-heading"
        >
          <div className="border-b border-line p-5 md:border-b-0 md:border-r">
            <h2 id="workspace-heading" className="text-[13px] font-medium text-ink">
              Workspace
            </h2>
            <p className="mt-1.5 text-[12px] leading-5 text-muted">
              Read-only details about this Genesis instance and build.
            </p>
          </div>
          <div className="p-5">
            <dl className="max-w-[560px] divide-y divide-line">
              <div className="flex items-start justify-between gap-6 py-3 first:pt-0 last:pb-0">
                <dt className="text-[12px] text-faint">Organization</dt>
                <dd className="text-right text-[12.5px] text-subtle">The GCG Company</dd>
              </div>
              <div className="flex items-start justify-between gap-6 py-3 first:pt-0 last:pb-0">
                <dt className="text-[12px] text-faint">Instance</dt>
                <dd className="text-right text-[12.5px] text-subtle">GCG Genesis · v0.9.0</dd>
              </div>
              <div className="flex items-start justify-between gap-6 py-3 first:pt-0 last:pb-0">
                <dt className="text-[12px] text-faint">Build phase</dt>
                <dd className="text-right text-[12.5px] text-subtle">Usable Platform Release · v0.9.0</dd>
              </div>
              <div className="flex items-start justify-between gap-6 py-3 first:pt-0 last:pb-0">
                <dt className="text-[12px] text-faint">Access</dt>
                <dd className="text-right text-[12.5px] text-subtle">
                  {user?.role === 'owner' ? 'Workspace owner' : (user?.role ?? 'Member')}
                </dd>
              </div>
              <div className="flex items-start justify-between gap-6 py-3 first:pt-0 last:pb-0">
                <dt className="text-[12px] text-faint">API prefix</dt>
                <dd className="text-right font-mono text-[11.5px] text-subtle">/api/v1</dd>
              </div>
            </dl>
          </div>
        </section>
      </div>
    </div>
  );
}
