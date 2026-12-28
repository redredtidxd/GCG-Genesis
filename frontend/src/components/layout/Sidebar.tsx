import { NavLink, Link } from 'react-router-dom';
import {
  Activity,
  Bell,
  Blocks,
  Braces,
  CircleHelp,
  Cloud,
  Compass,
  Cpu,
  Database,
  Download,
  FlaskConical,
  FolderKanban,
  HardDrive,
  History,
  Layers,
  LayoutDashboard,
  ListChecks,
  MonitorDown,
  Rocket,
  Server,
  Workflow,
  X,
  type LucideIcon,
} from 'lucide-react';

import { Logo } from '@/components/ui/Logo';
import { cn } from '@/lib/cn';

export type ApiStatus = 'checking' | 'online' | 'offline';

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  phase?: string;
  end?: boolean;
}

const NAV_GROUPS: Array<{ label: string; items: NavItem[] }> = [
  {
    label: 'Workspace',
    items: [
      { to: '/', label: 'Overview', icon: LayoutDashboard, end: true },
      { to: '/projects', label: 'Projects', icon: FolderKanban },
      { to: '/download', label: 'Download Agent', icon: MonitorDown },
    ],
  },
  {
    label: 'Develop',
    items: [
      { to: '/model-studio', label: 'Model Studio', icon: Blocks },
      { to: '/datasets', label: 'Dataset Manager', icon: Database },
      { to: '/tokenizers', label: 'Tokenizers', icon: Braces },
      { to: '/training', label: 'Training Center', icon: Workflow },
      { to: '/imports', label: 'Import Manager', icon: Download },
      { to: '/google-drive', label: 'Google Drive', icon: Cloud },
      { to: '/unexus', label: 'uNexus Project', icon: Layers },
    ],
  },
  {
    label: 'Operate',
    items: [
      { to: '/experiments', label: 'Experiments', icon: FlaskConical },
      { to: '/evaluations', label: 'Evaluations', icon: Activity },
      { to: '/checkpoints', label: 'Checkpoints', icon: History },
      { to: '/workers', label: 'Workers', icon: Server },
      { to: '/scheduler', label: 'Scheduler', icon: ListChecks },
      { to: '/compute', label: 'GPU Watcher', icon: Cpu },
      { to: '/notifications', label: 'Notifications', icon: Bell },
      { to: '/system', label: 'Setup & System', icon: HardDrive },
    ],
  },
  {
    label: 'Learn',
    items: [
      { to: '/tutorial', label: 'Guided Tutorial', icon: Compass },
      { to: '/help', label: 'Help Center', icon: CircleHelp },
    ],
  },
];

const API_STATUS_META: Record<ApiStatus, { label: string; dot: string; text: string }> = {
  checking: { label: 'Checking', dot: 'bg-warning', text: 'text-muted' },
  online: { label: 'Online', dot: 'bg-success', text: 'text-success-bright' },
  offline: { label: 'Offline', dot: 'bg-danger', text: 'text-danger-bright' },
};

function SidebarContent({
  apiStatus,
  onNavigate,
  showClose = false,
}: {
  apiStatus: ApiStatus;
  onNavigate?: () => void;
  showClose?: boolean;
}) {
  const status = API_STATUS_META[apiStatus];

  return (
    <>
      <div className="flex h-16 shrink-0 items-center justify-between gap-3 border-b border-line px-5">
        <Link
          to="/"
          onClick={onNavigate}
          className="rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-4 focus-visible:ring-offset-[#0e1115]"
          aria-label="GCG Genesis overview"
        >
          <Logo />
        </Link>
        {showClose ? (
          <button
            type="button"
            onClick={onNavigate}
            aria-label="Close navigation"
            className="-mr-2 inline-flex h-8 w-8 items-center justify-center rounded-md text-muted transition-colors hover:bg-raised hover:text-ink"
          >
            <X size={17} aria-hidden="true" />
          </button>
        ) : null}
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-4" aria-label="Main navigation">
        <Link
          to="/tutorial/start-from-the-beginning?guide=1"
          onClick={onNavigate}
          className="group mb-5 flex items-center gap-2.5 rounded-lg border border-accent/35 bg-accent-soft/40 px-2.5 py-2.5 transition-colors hover:border-accent/60 hover:bg-accent-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <span className="tutorial-pulse-ring flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-accent/45 bg-accent-soft text-accent-bright">
            <Rocket size={14} aria-hidden="true" />
          </span>
          <span className="min-w-0">
            <span className="block font-mono text-[8.5px] uppercase tracking-[0.12em] text-accent-bright">
              Onboarding
            </span>
            <span className="block truncate text-[12px] font-medium text-ink">
              Start from the beginning
            </span>
          </span>
        </Link>
        {NAV_GROUPS.map((group, groupIndex) => (
          <div key={group.label} className={groupIndex === 0 ? '' : 'mt-6'}>
            <p className="px-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.15em] text-faint">
              {group.label}
            </p>
            <div className="mt-2 space-y-0.5">
              {group.items.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    onClick={onNavigate}
                    className={({ isActive }) =>
                      cn(
                        'flex h-9 items-center gap-2.5 rounded-md px-2.5 text-[13px] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent',
                        isActive
                          ? 'bg-raised text-ink shadow-[inset_2px_0_0_0_#8492f7]'
                          : 'text-muted hover:bg-raised/60 hover:text-subtle',
                      )
                    }
                  >
                    {({ isActive }) => (
                      <>
                        <Icon
                          size={16}
                          strokeWidth={1.8}
                          aria-hidden="true"
                          className={isActive ? 'text-accent' : 'text-faint'}
                        />
                        <span className="truncate">{item.label}</span>
                        {item.phase ? (
                          <span
                            className="ml-auto rounded border border-line px-1.5 py-px font-mono text-[9px] leading-4 tracking-[0.08em] text-faint"
                            title={`Planned for Phase ${item.phase.slice(1)}`}
                          >
                            {item.phase}
                          </span>
                        ) : null}
                      </>
                    )}
                  </NavLink>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      <div className="shrink-0 border-t border-line px-5 py-4">
        <div className="flex items-center justify-between gap-3 text-[11.5px]">
          <span className="flex items-center gap-2 text-muted">
            <span
              className={cn(
                'h-1.5 w-1.5 rounded-full',
                status.dot,
                apiStatus === 'checking' && 'animate-pulse motion-reduce:animate-none',
              )}
              aria-hidden="true"
            />
            Core API
          </span>
          <span className={cn('font-medium', status.text)}>{status.label}</span>
        </div>
        <div className="mt-2.5 flex items-center justify-between font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">
          <span>Usable Platform</span>
          <span>v0.9.1</span>
        </div>
        <div className="mt-2 flex items-center gap-3 text-[10.5px] text-faint">
          <Link to="/privacy" className="underline-offset-2 hover:text-subtle hover:underline">
            Privacy
          </Link>
          <Link to="/terms" className="underline-offset-2 hover:text-subtle hover:underline">
            Terms
          </Link>
        </div>
      </div>
    </>
  );
}

export function Sidebar({
  mobileOpen,
  onClose,
  apiStatus,
}: {
  mobileOpen: boolean;
  onClose: () => void;
  apiStatus: ApiStatus;
}) {
  return (
    <>
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[252px] flex-col border-r border-line bg-[#0e1115] lg:flex">
        <SidebarContent apiStatus={apiStatus} />
      </aside>

      <div
        className={cn(
          'fixed inset-0 z-40 lg:hidden',
          mobileOpen ? 'visible' : 'invisible',
        )}
        aria-hidden={!mobileOpen}
      >
        <div
          className={cn(
            'absolute inset-0 bg-black/65 transition-opacity duration-200 motion-reduce:transition-none',
            mobileOpen ? 'opacity-100' : 'opacity-0',
          )}
          onClick={onClose}
          aria-hidden="true"
        />
        <aside
          className={cn(
            'absolute inset-y-0 left-0 flex w-[272px] max-w-[86vw] flex-col border-r border-line bg-[#0e1115] shadow-popover transition-transform duration-200 motion-reduce:transition-none',
            mobileOpen ? 'translate-x-0' : '-translate-x-full',
          )}
          aria-label="Mobile navigation"
        >
          <SidebarContent apiStatus={apiStatus} onNavigate={onClose} showClose />
        </aside>
      </div>
    </>
  );
}
