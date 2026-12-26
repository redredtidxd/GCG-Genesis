import { useEffect, useState, type FormEvent } from 'react';
import { Download, Laptop, LogOut, Trash2 } from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Field, PasswordInput } from '@/components/ui/Field';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { ApiError, authApi } from '@/lib/api';
import type { AuthSession } from '@/lib/types';

function formatDate(value: string | null): string {
  if (!value) return 'Unknown';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

function shortenAgent(agent: string | null): string {
  if (!agent) return 'Unknown browser or client';
  return agent.length > 110 ? `${agent.slice(0, 107)}…` : agent;
}

export function SessionsPanel() {
  const { push } = useToast();
  const [sessions, setSessions] = useState<AuthSession[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [revokingOthers, setRevokingOthers] = useState(false);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await authApi.sessions();
      setSessions(response.sessions);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Active sessions could not be loaded.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const revoke = async (session: AuthSession) => {
    if (session.current) {
      const confirmed = window.confirm('Sign out this current session now?');
      if (!confirmed) return;
    }
    setBusyId(session.id);
    setError(null);
    try {
      await authApi.revokeSession(session.id);
      if (session.current) {
        window.location.assign('/');
        return;
      }
      setSessions((current) => current.filter((item) => item.id !== session.id));
      push({ kind: 'success', title: 'Session signed out' });
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'The session could not be revoked.');
    } finally {
      setBusyId(null);
    }
  };

  const revokeOthers = async () => {
    setRevokingOthers(true);
    setError(null);
    try {
      const response = await authApi.revokeOtherSessions();
      setSessions(response.sessions);
      push({
        kind: 'success',
        title: 'Other sessions signed out',
        description: 'Only this session stays active.',
      });
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Other sessions could not be revoked.');
    } finally {
      setRevokingOthers(false);
    }
  };

  const otherCount = sessions.filter((session) => !session.current).length;

  return (
    <section
      className="panel grid md:grid-cols-[232px_minmax(0,1fr)]"
      aria-labelledby="sessions-heading"
    >
      <div className="border-b border-line p-5 md:border-b-0 md:border-r">
        <h2 id="sessions-heading" className="text-[13px] font-medium text-ink">
          Active sessions
        </h2>
        <p className="mt-1.5 text-[12px] leading-5 text-muted">
          Every browser or desktop client signed in to this account has its own session. Revoke
          any session you do not recognize.
        </p>
      </div>
      <div className="p-5">
        {error ? (
          <Alert variant="error" className="mb-4">
            {error}
          </Alert>
        ) : null}

        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <p className="text-[12px] text-faint">
            {loading
              ? 'Loading sessions…'
              : `${sessions.length} active session${sessions.length === 1 ? '' : 's'} · ${otherCount} other`}
          </p>
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" onClick={() => void load()} loading={loading}>
              Refresh
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void revokeOthers()}
              loading={revokingOthers}
              disabled={loading || otherCount === 0}
            >
              <LogOut size={13} aria-hidden="true" />
              Sign out other sessions
            </Button>
          </div>
        </div>

        {!loading && sessions.length === 0 ? (
          <p className="rounded-md border border-dashed border-line px-3 py-3 text-[12px] text-faint">
            No active sessions were returned.
          </p>
        ) : null}

        <ul className="divide-y divide-line rounded-md border border-line">
          {sessions.map((session) => (
            <li key={session.id} className="flex flex-col gap-2 p-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <Laptop size={14} className="shrink-0 text-faint" aria-hidden="true" />
                  <span className="truncate text-[12.5px] font-medium text-ink">
                    {shortenAgent(session.user_agent)}
                  </span>
                  {session.current ? <Badge tone="success">This session</Badge> : null}
                </div>
                <p className="mt-1 text-[11.5px] leading-5 text-faint">
                  Signed in {formatDate(session.created_at)} · expires {formatDate(session.expires_at)}
                  {session.ip_address ? ` · IP ${session.ip_address}` : ''}
                </p>
              </div>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => void revoke(session)}
                loading={busyId === session.id}
                className="self-start sm:self-auto"
              >
                Revoke
              </Button>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-[11.5px] leading-5 text-faint">
          Sessions are stored as hashed tokens with an expiry. Changing or resetting the password
          signs out other sessions automatically.
        </p>
      </div>
    </section>
  );
}

export function EmailVerificationPanel() {
  const { user, emailVerificationRequired } = useAuth();
  const { push } = useToast();
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!user) return null;

  const resend = async () => {
    setPending(true);
    setError(null);
    setMessage(null);
    try {
      const response = await authApi.resendVerification(user.email);
      setMessage(
        response.dev_token
          ? `${response.message} Local console token: ${response.dev_token}`
          : response.message,
      );
      push({ kind: 'info', title: 'Verification email requested' });
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'The email could not be requested.');
    } finally {
      setPending(false);
    }
  };

  return (
    <section
      className="panel grid md:grid-cols-[232px_minmax(0,1fr)]"
      aria-labelledby="email-heading"
    >
      <div className="border-b border-line p-5 md:border-b-0 md:border-r">
        <h2 id="email-heading" className="text-[13px] font-medium text-ink">
          Email verification
        </h2>
        <p className="mt-1.5 text-[12px] leading-5 text-muted">
          Verification is enforced only when email delivery is configured on this Genesis instance.
        </p>
      </div>
      <div className="space-y-3 p-5">
        {error ? <Alert variant="error">{error}</Alert> : null}
        {message ? <Alert variant="info">{message}</Alert> : null}
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="text-[12.5px] text-subtle">{user.email}</span>
          {user.email_verified ? (
            <Badge tone="success">Verified</Badge>
          ) : (
            <Badge tone="warning">Verification pending</Badge>
          )}
        </div>
        {!user.email_verified ? (
          <div className="max-w-[560px] space-y-2.5">
            <p className="text-[12px] leading-5 text-muted">
              {emailVerificationRequired
                ? 'Email delivery is configured, so this address must be verified. Sign in again after verifying.'
                : 'Email delivery is not configured. The account can be used directly, and verification becomes available when SMTP is set up.'}
            </p>
            <Button variant="secondary" size="sm" onClick={() => void resend()} loading={pending}>
              Send verification email
            </Button>
          </div>
        ) : (
          <p className="text-[12px] leading-5 text-faint">
            This address is verified. If you change email delivery later, no extra action is needed.
          </p>
        )}
      </div>
    </section>
  );
}

export function DataRightsPanel() {
  const { user } = useAuth();
  const { push } = useToast();
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [password, setPassword] = useState('');
  const [confirmChecked, setConfirmChecked] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  const exportData = async () => {
    setExporting(true);
    setExportError(null);
    try {
      const blob = await authApi.exportData();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `genesis-account-export-${user?.email ?? 'account'}.json`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      push({
        kind: 'success',
        title: 'Data export downloaded',
        description: 'The file contains workspace metadata, not passwords or secret tokens.',
      });
    } catch (caught) {
      setExportError(caught instanceof ApiError ? caught.message : 'The export could not be downloaded.');
    } finally {
      setExporting(false);
    }
  };

  const deleteAccount = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setDeleteError(null);
    if (!password) {
      setDeleteError('Enter your password to confirm account deletion.');
      return;
    }
    if (!confirmChecked) {
      setDeleteError('Check the confirmation box to delete the account.');
      return;
    }
    setDeleting(true);
    try {
      await authApi.deleteAccount(password, true);
      window.location.assign('/');
    } catch (caught) {
      setDeleteError(caught instanceof ApiError ? caught.message : 'The account could not be deleted.');
      setDeleting(false);
    }
  };

  return (
    <section
      className="panel grid md:grid-cols-[232px_minmax(0,1fr)]"
      aria-labelledby="data-rights-heading"
    >
      <div className="border-b border-line p-5 md:border-b-0 md:border-r">
        <h2 id="data-rights-heading" className="text-[13px] font-medium text-ink">
          Data and account
        </h2>
        <p className="mt-1.5 text-[12px] leading-5 text-muted">
          Export your personal workspace metadata or permanently delete this account and all of its
          data.
        </p>
      </div>
      <div className="space-y-6 p-5">
        <div className="max-w-[560px] space-y-2.5">
          <h3 className="text-[12.5px] font-medium text-ink">Export personal data</h3>
          <p className="text-[12px] leading-5 text-muted">
            Downloads a JSON file with your account profile, projects, models, datasets, tokenizers,
            training jobs, checkpoints, workers, compute environments, imports, artifacts metadata,
            audit events, and tutorial progress. Passwords, session tokens, CSRF tokens, and artifact
            file contents are never included.
          </p>
          {exportError ? <Alert variant="error">{exportError}</Alert> : null}
          <Button variant="secondary" size="sm" onClick={() => void exportData()} loading={exporting}>
            <Download size={13} aria-hidden="true" />
            Download data export
          </Button>
        </div>

        <div className="max-w-[560px] space-y-3 border-t border-line pt-5">
          <h3 className="flex items-center gap-2 text-[12.5px] font-medium text-danger-bright">
            <Trash2 size={14} aria-hidden="true" />
            Delete account
          </h3>
          <p className="text-[12px] leading-5 text-muted">
            Deletion is permanent. It removes your projects, models, datasets, tokenizers, pipeline
            artifacts, checkpoints, workers, compute environments, imports, and audit history owned
            by this account. If you are the workspace owner and other accounts exist, the earliest
            remaining account becomes owner. Downloaded exports are not affected.
          </p>
          {deleteError ? <Alert variant="error">{deleteError}</Alert> : null}
          <form onSubmit={(event) => void deleteAccount(event)} noValidate className="space-y-3">
            <Field label="Confirm with your password">
              <PasswordInput
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete="current-password"
                maxLength={128}
                required
              />
            </Field>
            <label className="flex cursor-pointer items-start gap-2.5 text-[12px] leading-5 text-subtle">
              <input
                type="checkbox"
                checked={confirmChecked}
                onChange={(event) => setConfirmChecked(event.target.checked)}
                className="mt-0.5 h-4 w-4 shrink-0 cursor-pointer rounded border-line bg-canvas accent-[#8492f7]"
              />
              <span>
                I understand that this account and all data owned by it will be permanently deleted.
              </span>
            </label>
            <Button
              type="submit"
              variant="secondary"
              size="sm"
              loading={deleting}
              disabled={!password || !confirmChecked}
              className="border-danger/40 text-danger-bright hover:bg-danger/10"
            >
              Delete my account permanently
            </Button>
          </form>
        </div>
      </div>
    </section>
  );
}
