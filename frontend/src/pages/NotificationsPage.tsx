import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bell, BellRing, Check, CheckCheck, RefreshCw } from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { PageHeader } from '@/components/ui/PageHeader';
import { Skeleton } from '@/components/ui/Skeleton';
import { ContextHelp } from '@/components/tutorial/ContextHelp';
import { useToast } from '@/context/ToastContext';
import {
  ApiError,
  NOTIFICATIONS_CHANGED_EVENT,
  notificationsApi,
} from '@/lib/api';
import { formatDateTime, formatRelativeDate, pluralize } from '@/lib/format';
import type {
  AppNotification,
  NotificationPreferenceKey,
  NotificationPreferences,
} from '@/lib/types';

const PREFERENCE_ITEMS: Array<{
  key: NotificationPreferenceKey;
  label: string;
  description: string;
}> = [
  {
    key: 'gpu_available',
    label: 'GPU becomes available',
    description: 'A fresh, idle GPU is reported on a connected environment.',
  },
  {
    key: 'gpu_unavailable',
    label: 'GPU becomes unavailable',
    description: 'An available GPU turns occupied, disappears, or its status is no longer verified.',
  },
  {
    key: 'session_disconnected',
    label: 'Compute session disconnects',
    description: 'Heartbeats stop or an agent reports that it is stopping.',
  },
  {
    key: 'environment_recovered',
    label: 'Compute environment recovers',
    description: 'An environment reconnects and status is verified again.',
  },
  {
    key: 'runtime_terminated',
    label: 'Runtime terminates',
    description: 'The agent reports that its Colab or GPU runtime terminated.',
  },
  {
    key: 'job_interrupted',
    label: 'Training job interrupted',
    description: 'The session running a Genesis training job stops reporting.',
  },
  {
    key: 'job_eligible',
    label: 'Pending job becomes eligible',
    description: 'A connected environment can satisfy a queued job. Nothing starts automatically.',
  },
  {
    key: 'hardware_changed',
    label: 'Hardware changes',
    description: 'The reported GPU set for an environment changes.',
  },
];

const PREFERENCE_KEYS = PREFERENCE_ITEMS.map((item) => item.key);

const CATEGORY_LABELS: Record<string, string> = {
  gpu_available: 'GPU available',
  gpu_unavailable: 'GPU unavailable',
  session_disconnected: 'Session disconnected',
  environment_recovered: 'Environment recovered',
  runtime_terminated: 'Runtime terminated',
  job_interrupted: 'Job interrupted',
  job_eligible: 'Job eligible',
  hardware_changed: 'Hardware changed',
};

const COMPUTE_CATEGORIES = new Set([
  'gpu_available',
  'gpu_unavailable',
  'session_disconnected',
  'environment_recovered',
  'runtime_terminated',
  'job_interrupted',
  'job_eligible',
  'hardware_changed',
]);

function severityTone(severity: string) {
  if (severity === 'critical') return 'danger' as const;
  if (severity === 'warning') return 'warning' as const;
  return 'neutral' as const;
}

export function NotificationsPage() {
  const { push } = useToast();
  const [items, setItems] = useState<AppNotification[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [markingAll, setMarkingAll] = useState(false);
  const [prefs, setPrefs] = useState<NotificationPreferences | null>(null);
  const [prefsLoading, setPrefsLoading] = useState(true);
  const [prefsError, setPrefsError] = useState<string | null>(null);
  const [savingPrefs, setSavingPrefs] = useState(false);

  const loadList = useCallback(
    async (showSpinner = false) => {
      if (showSpinner) setLoading(true);
      try {
        const response = await notificationsApi.list({
          unread_only: unreadOnly,
          limit: 100,
        });
        setItems(response.items);
        setUnreadCount(response.unread_count);
        setError(null);
      } catch (caught) {
        setError(
          caught instanceof ApiError
            ? caught.message
            : 'Notifications could not be loaded. Try again.',
        );
      } finally {
        if (showSpinner) setLoading(false);
      }
    },
    [unreadOnly],
  );

  const loadPrefs = useCallback(async () => {
    setPrefsLoading(true);
    setPrefsError(null);
    try {
      setPrefs(await notificationsApi.preferences());
    } catch (caught) {
      setPrefsError(
        caught instanceof ApiError
          ? caught.message
          : 'Notification preferences could not be loaded.',
      );
    } finally {
      setPrefsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPrefs();
  }, [loadPrefs]);

  useEffect(() => {
    void loadList(true);
    const timer = window.setInterval(() => void loadList(false), 20_000);
    const handleChanged = () => void loadList(false);
    window.addEventListener(NOTIFICATIONS_CHANGED_EVENT, handleChanged);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener(NOTIFICATIONS_CHANGED_EVENT, handleChanged);
    };
  }, [loadList]);

  const handleMarkRead = async (notification: AppNotification) => {
    if (notification.read_at && notification.id) return;
    setBusyId(notification.id);
    try {
      await notificationsApi.markRead(notification.id);
    } catch (caught) {
      push({
        kind: 'error',
        title: 'Could not mark notification as read',
        description: caught instanceof ApiError ? caught.message : 'Try again.',
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleMarkAll = async () => {
    setMarkingAll(true);
    try {
      const response = await notificationsApi.markAllRead();
      await loadList(false);
      push({
        kind: 'success',
        title:
          response.updated === 0
            ? 'No unread notifications'
            : `${response.updated} ${pluralize(response.updated, 'notification')} marked as read`,
      });
    } catch (caught) {
      push({
        kind: 'error',
        title: 'Could not mark notifications as read',
        description: caught instanceof ApiError ? caught.message : 'Try again.',
      });
    } finally {
      setMarkingAll(false);
    }
  };

  const togglePreference = (key: NotificationPreferenceKey) => {
    setPrefs((current) => (current ? { ...current, [key]: !current[key] } : current));
  };

  const handleSavePrefs = async () => {
    if (!prefs) return;
    setSavingPrefs(true);
    setPrefsError(null);
    try {
      const payload: Partial<Record<NotificationPreferenceKey, boolean>> = {};
      for (const key of PREFERENCE_KEYS) {
        payload[key] = prefs[key];
      }
      const response = await notificationsApi.updatePreferences(payload);
      setPrefs(response);
      push({ kind: 'success', title: 'Notification preferences saved' });
    } catch (caught) {
      const message =
        caught instanceof ApiError ? caught.message : 'Preferences could not be saved. Try again.';
      setPrefsError(message);
      push({ kind: 'error', title: 'Could not save preferences', description: message });
    } finally {
      setSavingPrefs(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Operate · Notification Center"
        title="Notifications"
        description="Internal notifications for GPU availability, compute sessions, runtimes, pending job eligibility, and hardware changes. Each event is recorded once; preferences control new notifications only."
        actions={
          <>
            <Button variant="secondary" size="md" onClick={() => void loadList(false)}>
              <RefreshCw size={14} aria-hidden="true" />
              Refresh
            </Button>
            <Button
              size="md"
              variant="secondary"
              onClick={() => void handleMarkAll()}
              loading={markingAll}
              disabled={unreadCount === 0}
            >
              <CheckCheck size={14} aria-hidden="true" />
              Mark all read
            </Button>
          </>
        }
      />

      <ContextHelp
        lessonIds={['gcg-compute-connector', 'google-colab', 'connection-states-and-permissions']}
      />

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_320px]">
        <section className="panel min-w-0 overflow-hidden" aria-labelledby="notification-list-heading">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-3">
            <div className="flex items-center gap-2">
              <h2 id="notification-list-heading" className="text-[13px] font-medium text-ink">
                Notification center
              </h2>
              <Badge tone={unreadCount > 0 ? 'accent' : 'outline'}>
                {unreadCount} unread
              </Badge>
            </div>
            <div className="flex items-center gap-1.5" role="group" aria-label="Filter notifications">
              <button
                type="button"
                onClick={() => setUnreadOnly(false)}
                aria-pressed={!unreadOnly}
                className={
                  !unreadOnly
                    ? 'rounded-md border border-line-strong bg-raised px-2.5 py-1 text-[11.5px] font-medium text-ink'
                    : 'rounded-md border border-transparent px-2.5 py-1 text-[11.5px] text-faint transition-colors hover:text-ink'
                }
              >
                All
              </button>
              <button
                type="button"
                onClick={() => setUnreadOnly(true)}
                aria-pressed={unreadOnly}
                className={
                  unreadOnly
                    ? 'rounded-md border border-line-strong bg-raised px-2.5 py-1 text-[11.5px] font-medium text-ink'
                    : 'rounded-md border border-transparent px-2.5 py-1 text-[11.5px] text-faint transition-colors hover:text-ink'
                }
              >
                Unread only
              </button>
            </div>
          </div>

          {loading && items.length === 0 && !error ? (
            <div className="space-y-4 px-5 py-5" role="status" aria-label="Loading notifications">
              {[0, 1, 2].map((item) => (
                <div key={item} className="rounded-md border border-line px-3.5 py-3">
                  <Skeleton className="h-3.5 w-52" />
                  <Skeleton className="mt-2.5 h-3 w-full" />
                  <Skeleton className="mt-2 h-3 w-2/3" />
                </div>
              ))}
            </div>
          ) : error && items.length === 0 ? (
            <ErrorState
              title="Notifications could not be loaded"
              message={error}
              onRetry={() => void loadList(true)}
              className="border-0 bg-transparent px-5 py-8"
            />
          ) : items.length === 0 ? (
            <EmptyState
              icon={BellRing}
              title={unreadOnly ? 'No unread notifications' : 'No notifications yet'}
              description={
                unreadOnly
                  ? 'Every notification in the center has been read.'
                  : 'Connect a compute environment through GPU Watcher. GPU availability, disconnects, runtime changes, and eligible pending jobs will appear here.'
              }
              action={
                <Link
                  to="/compute"
                  className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line-strong bg-surface px-3 text-[12px] font-medium text-subtle transition-colors hover:border-line-strong hover:bg-raised hover:text-ink"
                >
                  Open GPU Watcher
                </Link>
              }
              compact
            />
          ) : (
            <ul className="divide-y divide-line">
              {items.map((notification) => {
                const unread = !notification.read_at;
                return (
                  <li
                    key={notification.id}
                    className={unread ? 'bg-accent-soft/20 px-5 py-4' : 'px-5 py-4'}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          {unread ? (
                            <span
                              className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent"
                              aria-label="Unread"
                            />
                          ) : null}
                          <p className="text-[13px] font-medium leading-5 text-ink">
                            {notification.title}
                          </p>
                          <Badge tone={severityTone(notification.severity)}>
                            {notification.severity}
                          </Badge>
                          <Badge tone="outline">
                            {CATEGORY_LABELS[notification.category] ?? notification.category}
                          </Badge>
                        </div>
                        <p className="mt-1.5 text-[12px] leading-5 text-muted">{notification.body}</p>
                        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[10px] text-faint">
                          <span title={formatDateTime(notification.created_at)}>
                            {formatRelativeDate(notification.created_at)}
                          </span>
                          {notification.resource_type ? (
                            <span>
                              {notification.resource_type}
                              {notification.resource_id ? ` · ${notification.resource_id}` : ''}
                            </span>
                          ) : null}
                          {COMPUTE_CATEGORIES.has(notification.category) ? (
                            <Link
                              to="/compute"
                              className="rounded text-accent-bright transition-colors hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                            >
                              Open GPU Watcher
                            </Link>
                          ) : null}
                        </div>
                      </div>
                      {unread ? (
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => void handleMarkRead(notification)}
                          loading={busyId === notification.id}
                        >
                          <Check size={13} aria-hidden="true" />
                          Mark read
                        </Button>
                      ) : null}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <aside className="space-y-4">
          <section className="panel p-5" aria-labelledby="notification-prefs-heading">
            <div className="flex items-start gap-2.5">
              <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-line bg-raised text-faint">
                <Bell size={14} aria-hidden="true" />
              </span>
              <div>
                <h2 id="notification-prefs-heading" className="text-[13px] font-medium text-ink">
                  Notification preferences
                </h2>
                <p className="mt-1 text-[11.5px] leading-5 text-faint">
                  Choose which events create new notifications. Existing notifications stay in the
                  center.
                </p>
              </div>
            </div>

            {prefsError ? (
              <Alert variant="error" className="mt-4">
                {prefsError}
              </Alert>
            ) : null}

            {prefsLoading && !prefs ? (
              <div className="mt-4 space-y-3.5" role="status" aria-label="Loading preferences">
                {[0, 1, 2, 3, 4].map((item) => (
                  <div key={item} className="flex items-start gap-2.5">
                    <Skeleton className="mt-0.5 h-4 w-4 rounded" />
                    <div className="flex-1 space-y-1.5">
                      <Skeleton className="h-3 w-40" />
                      <Skeleton className="h-2.5 w-full" />
                    </div>
                  </div>
                ))}
              </div>
            ) : prefs ? (
              <>
                <ul className="mt-4 space-y-3.5">
                  {PREFERENCE_ITEMS.map((item) => {
                    const inputId = `pref-${item.key}`;
                    return (
                      <li key={item.key}>
                        <label htmlFor={inputId} className="flex cursor-pointer items-start gap-2.5">
                          <input
                            id={inputId}
                            type="checkbox"
                            checked={prefs[item.key]}
                            onChange={() => togglePreference(item.key)}
                            className="mt-0.5 h-4 w-4 shrink-0 rounded border-line-strong bg-canvas accent-[#8492f7] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-surface"
                          />
                          <span className="min-w-0">
                            <span className="block text-[12.5px] font-medium leading-5 text-subtle">
                              {item.label}
                            </span>
                            <span className="mt-0.5 block text-[11.5px] leading-4 text-faint">
                              {item.description}
                            </span>
                          </span>
                        </label>
                      </li>
                    );
                  })}
                </ul>
                <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line pt-4">
                  <Button
                    size="sm"
                    onClick={() => void handleSavePrefs()}
                    loading={savingPrefs}
                  >
                    Save preferences
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => void loadPrefs()}
                    disabled={savingPrefs}
                  >
                    Reset
                  </Button>
                </div>
                {prefs.updated_at ? (
                  <p className="mt-2.5 font-mono text-[10px] text-faint">
                    Last saved {formatDateTime(prefs.updated_at)}
                  </p>
                ) : (
                  <p className="mt-2.5 font-mono text-[10px] text-faint">
                    All categories enabled by default
                  </p>
                )}
              </>
            ) : null}
          </section>

          <section className="rounded-lg border border-line bg-surface px-4 py-3.5">
            <p className="text-[11.5px] leading-5 text-faint">
              Notifications are stored for your account only and never include agent tokens or
              pairing codes. Duplicate events are suppressed by a per-event dedupe key.
            </p>
          </section>
        </aside>
      </div>
    </div>
  );
}
