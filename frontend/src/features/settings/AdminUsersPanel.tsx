import { useEffect, useState } from 'react';

import { Badge } from '@/components/ui/Badge';
import { ErrorState } from '@/components/ui/ErrorState';
import { Skeleton } from '@/components/ui/Skeleton';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { ApiError, adminApi } from '@/lib/api';
import { formatDateTime } from '@/lib/format';
import type { AdminUser } from '@/lib/types';

const ROLE_LABELS: Record<string, string> = {
  owner: 'Workspace owner',
  admin: 'Administrator',
  user: 'User',
  member: 'User',
};

export function AdminUsersPanel() {
  const { user } = useAuth();
  const { push } = useToast();
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [updatingId, setUpdatingId] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    adminApi
      .users(controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return;
        setUsers(response.items);
        setLoading(false);
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        setError(caught instanceof ApiError ? caught.message : 'Accounts could not be loaded.');
        setLoading(false);
      });
    return () => controller.abort();
  }, [reloadKey]);

  const changeRole = async (account: AdminUser, role: 'user' | 'admin') => {
    setUpdatingId(account.id);
    try {
      const updated = await adminApi.updateRole(account.id, role);
      setUsers((items) => items.map((item) => (item.id === updated.id ? updated : item)));
      push({
        kind: 'success',
        title: 'Role updated',
        description: `${updated.email} is now ${ROLE_LABELS[updated.role] ?? updated.role}.`,
      });
    } catch (caught) {
      push({
        kind: 'error',
        title: 'Role could not be changed',
        description: caught instanceof ApiError ? caught.message : 'Try again.',
      });
    } finally {
      setUpdatingId(null);
    }
  };

  return (
    <section className="panel grid md:grid-cols-[232px_minmax(0,1fr)]" aria-labelledby="admin-users-heading">
      <div className="border-b border-line p-5 md:border-b-0 md:border-r">
        <h2 id="admin-users-heading" className="text-[13px] font-medium text-ink">
          Accounts and roles
        </h2>
        <p className="mt-1.5 text-[12px] leading-5 text-muted">
          Only the workspace owner can manage roles. Administrators can read server diagnostics and
          security audits. Users keep isolated workspace data and never see server hardware.
        </p>
      </div>
      <div className="p-5">
        {error && users.length === 0 ? (
          <ErrorState
            title="Accounts could not be loaded"
            message={error}
            onRetry={() => setReloadKey((key) => key + 1)}
            className="border-0 bg-transparent px-0 py-0"
          />
        ) : loading && users.length === 0 ? (
          <div className="space-y-2" role="status" aria-label="Loading accounts">
            {[0, 1, 2].map((item) => (
              <Skeleton key={item} className="h-12 w-full" />
            ))}
          </div>
        ) : (
          <div className="overflow-x-auto rounded-md border border-line">
            <table className="w-full min-w-[620px] text-left text-[12px]">
              <thead className="border-b border-line bg-canvas text-[10.5px] uppercase tracking-[0.08em] text-faint">
                <tr>
                  <th className="px-3 py-2 font-medium">Account</th>
                  <th className="px-3 py-2 font-medium">Role</th>
                  <th className="px-3 py-2 font-medium">Last sign-in</th>
                  <th className="px-3 py-2 text-right font-medium">Change role</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {users.map((account) => {
                  const isSelfOwner = account.id === user?.id && account.role === 'owner';
                  const normalized = account.role === 'member' ? 'user' : account.role;
                  return (
                    <tr key={account.id} className="text-subtle">
                      <td className="px-3 py-2.5">
                        <span className="block font-medium text-ink">{account.name}</span>
                        <span className="block text-[11px] text-faint">{account.email}</span>
                      </td>
                      <td className="px-3 py-2.5">
                        <Badge tone={normalized === 'owner' ? 'accent' : normalized === 'admin' ? 'warning' : 'outline'}>
                          {ROLE_LABELS[normalized] ?? normalized}
                        </Badge>
                      </td>
                      <td className="px-3 py-2.5 text-[11.5px]">
                        {account.last_login_at ? formatDateTime(account.last_login_at) : 'Never'}
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        {isSelfOwner || normalized === 'owner' ? (
                          <span className="text-[11px] text-faint">Owner</span>
                        ) : (
                          <select
                            value={normalized}
                            disabled={updatingId === account.id}
                            onChange={(event) => void changeRole(account, event.target.value as 'user' | 'admin')}
                            className="control h-8 w-[140px] text-[12px]"
                            aria-label={`Role for ${account.email}`}
                          >
                            <option value="user">User</option>
                            <option value="admin">Administrator</option>
                          </select>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
