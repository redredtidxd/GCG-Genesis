import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { Bell, ChevronDown, ChevronRight, Cpu, LogOut, Menu, Settings, UserRound } from 'lucide-react';

import { LogoMark } from '@/components/ui/Logo';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import {
  ApiError,
  COMPUTE_CHANGED_EVENT,
  NOTIFICATIONS_CHANGED_EVENT,
  computeApi,
  notificationsApi,
} from '@/lib/api';
import { cn } from '@/lib/cn';
import { getInitials } from '@/lib/format';
import type { ComputeSummary } from '@/lib/types';

const MODULE_LABELS: Record<string, string> = {
  '/model-studio': 'Model Studio',
  '/datasets': 'Dataset Manager',
  '/tokenizers': 'Tokenizers',
  '/training': 'Training Center',
  '/imports': 'Import Manager',
  '/unexus': 'uNexus Project',
  '/experiments': 'Experiments',
  '/evaluations': 'Evaluations',
  '/workers': 'Workers',
  '/scheduler': 'Scheduler',
  '/checkpoints': 'Checkpoints',
  '/compute': 'GPU Watcher',
  '/system': 'Setup & System',
  '/onboarding': 'Setup & System',
  '/notifications': 'Notifications',
  '/tutorial': 'Tutorial',
  '/help': 'Help Center',
  '/settings': 'Settings',
};

interface Crumb {
  label: string;
  to?: string;
}

function getBreadcrumbs(pathname: string): Crumb[] {
  if (pathname === '/') {
    return [{ label: 'Workspace' }, { label: 'Overview' }];
  }
  if (pathname === '/projects') {
    return [{ label: 'Workspace', to: '/' }, { label: 'Projects' }];
  }
  if (pathname.startsWith('/projects/')) {
    return [
      { label: 'Workspace', to: '/' },
      { label: 'Projects', to: '/projects' },
      { label: 'Project' },
    ];
  }
  if (pathname === '/model-studio') {
    return [{ label: 'Workspace', to: '/' }, { label: 'Model Studio' }];
  }
  if (pathname.startsWith('/model-studio/')) {
    return [
      { label: 'Workspace', to: '/' },
      { label: 'Model Studio', to: '/model-studio' },
      { label: 'Model' },
    ];
  }
  if (pathname === '/datasets') {
    return [{ label: 'Workspace', to: '/' }, { label: 'Dataset Manager' }];
  }
  if (pathname.startsWith('/datasets/')) {
    return [
      { label: 'Workspace', to: '/' },
      { label: 'Dataset Manager', to: '/datasets' },
      { label: 'Dataset' },
    ];
  }
  if (pathname === '/tokenizers') {
    return [{ label: 'Workspace', to: '/' }, { label: 'Tokenizers' }];
  }
  if (pathname.startsWith('/tokenizers/')) {
    return [
      { label: 'Workspace', to: '/' },
      { label: 'Tokenizers', to: '/tokenizers' },
      { label: 'Tokenizer' },
    ];
  }
  if (pathname === '/tutorial') {
    return [{ label: 'Workspace', to: '/' }, { label: 'Tutorial' }];
  }
  if (pathname.startsWith('/tutorial/')) {
    return [
      { label: 'Workspace', to: '/' },
      { label: 'Tutorial', to: '/tutorial' },
      { label: 'Lesson' },
    ];
  }
  const label = MODULE_LABELS[pathname];
  if (label) {
    return [{ label: 'Workspace', to: '/' }, { label }];
  }
  return [{ label: 'Workspace', to: '/' }, { label: 'Page not found' }];
}

export function Topbar({ onOpenMenu }: { onOpenMenu: () => void }) {
  const { user, logout } = useAuth();
  const { push } = useToast();
  const location = useLocation();
  const navigate = useNavigate();
  const [menuOpen, setMenuOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const breadcrumbs = getBreadcrumbs(location.pathname);
  const [unreadCount, setUnreadCount] = useState(0);
  const [computeSummary, setComputeSummary] = useState<ComputeSummary | null>(null);

  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    let active = true;
    const loadUnread = async () => {
      try {
        const response = await notificationsApi.list({ limit: 1 });
        if (active) setUnreadCount(response.unread_count);
      } catch {
        // Keep the last known count; auth and offline states are handled elsewhere.
      }
    };
    const loadCompute = async () => {
      try {
        const response = await computeApi.summary();
        if (active) setComputeSummary(response);
      } catch {
        if (active) setComputeSummary(null);
      }
    };
    const refresh = () => {
      void loadUnread();
      void loadCompute();
    };
    refresh();
    const timer = window.setInterval(refresh, 25_000);
    window.addEventListener(COMPUTE_CHANGED_EVENT, refresh);
    window.addEventListener(NOTIFICATIONS_CHANGED_EVENT, refresh);
    return () => {
      active = false;
      window.clearInterval(timer);
      window.removeEventListener(COMPUTE_CHANGED_EVENT, refresh);
      window.removeEventListener(NOTIFICATIONS_CHANGED_EVENT, refresh);
    };
  }, []);

  const computeLabel =
    computeSummary === null
      ? 'Compute unknown'
      : computeSummary.environments_connected === 0
        ? 'No connected compute'
        : computeSummary.gpus_available > 0
          ? `${computeSummary.gpus_available} GPU${computeSummary.gpus_available === 1 ? '' : 's'} available`
          : `${computeSummary.environments_connected} connected · no GPU free`;
  const computeDotClass =
    computeSummary === null || computeSummary.environments_connected === 0
      ? 'bg-line-strong'
      : computeSummary.gpus_available > 0
        ? 'bg-success'
        : 'bg-warning';

  useEffect(() => {
    if (!menuOpen) {
      return;
    }
    const handlePointerDown = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setMenuOpen(false);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [menuOpen]);

  const handleSignOut = async () => {
    setSigningOut(true);
    try {
      await logout();
      navigate('/', { replace: true });
      push({ kind: 'info', title: 'Signed out', description: 'Your session has ended.' });
    } catch (error) {
      push({
        kind: 'error',
        title: 'Could not sign out',
        description: error instanceof ApiError ? error.message : 'Try again.',
      });
    } finally {
      setSigningOut(false);
      setMenuOpen(false);
    }
  };

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-4 border-b border-line bg-canvas px-4 sm:px-6 lg:px-8">
      <div className="flex min-w-0 items-center gap-3">
        <button
          type="button"
          onClick={onOpenMenu}
          aria-label="Open navigation"
          className="-ml-1 inline-flex h-9 w-9 items-center justify-center rounded-md text-muted transition-colors hover:bg-raised hover:text-ink lg:hidden"
        >
          <Menu size={19} aria-hidden="true" />
        </button>

        <Link
          to="/"
          className="flex items-center gap-2 rounded-md lg:hidden"
          aria-label="GCG Genesis overview"
        >
          <LogoMark className="h-6 w-6" />
          <span className="text-[13px] font-semibold tracking-[0.01em] text-ink">GCG Genesis</span>
        </Link>

        <nav aria-label="Breadcrumb" className="hidden min-w-0 items-center gap-1.5 lg:flex">
          {breadcrumbs.map((crumb, index) => {
            const isLast = index === breadcrumbs.length - 1;
            return (
              <span key={`${crumb.label}-${index}`} className="flex min-w-0 items-center gap-1.5">
                {index > 0 ? <ChevronRight size={13} className="shrink-0 text-faint" aria-hidden="true" /> : null}
                {crumb.to && !isLast ? (
                  <Link
                    to={crumb.to}
                    className="rounded px-1 py-0.5 text-[12.5px] text-muted transition-colors hover:text-ink"
                  >
                    {crumb.label}
                  </Link>
                ) : (
                  <span
                    className={cn(
                      'truncate px-1 py-0.5 text-[12.5px]',
                      isLast ? 'font-medium text-ink' : 'text-muted',
                    )}
                    aria-current={isLast ? 'page' : undefined}
                  >
                    {crumb.label}
                  </span>
                )}
              </span>
            );
          })}
        </nav>
      </div>

      <div className="relative flex shrink-0 items-center gap-2" ref={menuRef}>
        <Link
          to="/compute"
          aria-label={`Compute status: ${computeLabel}`}
          title={computeLabel}
          className="hidden h-8 items-center gap-1.5 rounded-md border border-line px-2.5 text-[11.5px] text-subtle transition-colors hover:border-line-strong hover:bg-raised hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent sm:inline-flex"
        >
          <span className={cn('h-1.5 w-1.5 shrink-0 rounded-full', computeDotClass)} aria-hidden="true" />
          <Cpu size={13} className="shrink-0 text-faint" aria-hidden="true" />
          <span className="max-w-[180px] truncate">{computeLabel}</span>
        </Link>
        <Link
          to="/notifications"
          aria-label={unreadCount > 0 ? `Notifications, ${unreadCount} unread` : 'Notifications'}
          title="Notifications"
          className="relative inline-flex h-8 w-8 items-center justify-center rounded-md text-muted transition-colors hover:bg-raised hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <Bell size={16} aria-hidden="true" />
          {unreadCount > 0 ? (
            <span
              className="absolute -right-0.5 -top-0.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-accent px-1 font-mono text-[9px] font-medium leading-none text-canvas"
              aria-hidden="true"
            >
              {unreadCount > 99 ? '99+' : unreadCount}
            </span>
          ) : null}
        </Link>
        <button
          type="button"
          onClick={() => setMenuOpen((current) => !current)}
          aria-haspopup="menu"
          aria-expanded={menuOpen}
          aria-label="Account menu"
          className="flex items-center gap-2 rounded-md py-1 pl-1 pr-1.5 transition-colors hover:bg-raised focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <span className="flex h-7 w-7 items-center justify-center rounded-full border border-line-strong bg-raised font-mono text-[10px] font-medium text-subtle">
            {user ? getInitials(user.name) : '?'}
          </span>
          <span className="hidden max-w-[150px] truncate text-[12.5px] font-medium text-subtle md:block">
            {user?.name ?? 'Account'}
          </span>
          <ChevronDown
            size={14}
            aria-hidden="true"
            className={cn('text-faint transition-transform duration-150', menuOpen && 'rotate-180')}
          />
        </button>

        {menuOpen ? (
          <div
            role="menu"
            aria-label="Account"
            className="absolute right-0 top-[calc(100%+8px)] w-[244px] overflow-hidden rounded-lg border border-line-strong bg-overlay shadow-popover"
          >
            <div className="border-b border-line px-3.5 py-3">
              <div className="flex items-start gap-2.5">
                <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-line-strong bg-raised text-faint">
                  <UserRound size={14} aria-hidden="true" />
                </span>
                <div className="min-w-0">
                  <p className="truncate text-[12.5px] font-medium text-ink">{user?.name}</p>
                  <p className="mt-0.5 truncate text-[11.5px] text-faint">{user?.email}</p>
                </div>
              </div>
            </div>
            <div className="p-1.5">
              <Link
                to="/help"
                role="menuitem"
                onClick={() => setMenuOpen(false)}
                className="flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[12.5px] text-subtle transition-colors hover:bg-raised hover:text-ink"
              >
                <Settings size={15} aria-hidden="true" className="text-faint" />
                Help Center
              </Link>
              <Link
                to="/settings"
                role="menuitem"
                onClick={() => setMenuOpen(false)}
                className="flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[12.5px] text-subtle transition-colors hover:bg-raised hover:text-ink"
              >
                <Settings size={15} aria-hidden="true" className="text-faint" />
                Settings
              </Link>
              <button
                type="button"
                role="menuitem"
                onClick={() => void handleSignOut()}
                disabled={signingOut}
                className="flex h-8 w-full items-center gap-2.5 rounded-md px-2.5 text-left text-[12.5px] text-subtle transition-colors hover:bg-raised hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
              >
                <LogOut size={15} aria-hidden="true" className="text-faint" />
                {signingOut ? 'Signing out…' : 'Sign out'}
              </button>
            </div>
          </div>
        ) : null}
      </div>
    </header>
  );
}
