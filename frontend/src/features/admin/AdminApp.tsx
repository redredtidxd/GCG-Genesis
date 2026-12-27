import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Database,
  HardDrive,
  LayoutDashboard,
  ListChecks,
  LogOut,
  Server,
  ShieldCheck,
  Users,
  Workflow,
  Wrench,
  type LucideIcon,
} from 'lucide-react';

import { LogoMark } from '@/components/ui/Logo';
import { Logo } from '@/components/ui/Logo';
import {
  ADMIN_EXPIRED_EVENT,
  AdminApiError,
  adminApi,
  setAdminCsrfToken,
  type AdminState,
} from '@/lib/adminApi';
import { cn } from '@/lib/cn';

import { AdminLogin } from './AdminLogin';
import { AdminReadinessSection } from './AdminReadiness';
import {
  AdminInfrastructureSection,
  AdminMaintenanceSection,
  AdminModelsSection,
  AdminOverviewSection,
  AdminSecuritySection,
  AdminSystemSection,
  AdminUsersSection,
} from './AdminSections';

type SectionKey =
  | 'overview'
  | 'readiness'
  | 'users'
  | 'infrastructure'
  | 'models'
  | 'system'
  | 'security'
  | 'maintenance';

const NAV: Array<{ key: SectionKey; label: string; icon: LucideIcon; hint: string }> = [
  { key: 'overview', label: 'Overview', icon: LayoutDashboard, hint: 'Estado general' },
  { key: 'readiness', label: 'Production Readiness', icon: ListChecks, hint: 'Diagnóstico y asistente' },
  { key: 'users', label: 'Usuarios', icon: Users, hint: 'Cuentas y suspensiones' },
  { key: 'infrastructure', label: 'Infraestructura', icon: Server, hint: 'API, DB, Caddy, workers' },
  { key: 'models', label: 'Modelos y entrenamiento', icon: Workflow, hint: 'Jobs y recursos' },
  { key: 'system', label: 'Sistema', icon: Database, hint: 'Configuración y logs' },
  { key: 'security', label: 'Seguridad', icon: ShieldCheck, hint: 'Sesiones y auditoría' },
  { key: 'maintenance', label: 'Mantenimiento', icon: Wrench, hint: 'Backups e integridad' },
];

function AdminBoot() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-6 text-center">
      <div>
        <LogoMark className="mx-auto h-9 w-9" />
        <p className="mt-4 font-mono text-[10px] font-medium uppercase tracking-[0.2em] text-faint">
          GCG Genesis admin
        </p>
        <p className="mt-4 text-[12.5px] text-muted" role="status">
          Comprobando acceso administrativo…
        </p>
      </div>
    </div>
  );
}

function AdminSection({ section }: { section: SectionKey }) {
  switch (section) {
    case 'overview':
      return <AdminOverviewSection />;
    case 'readiness':
      return <AdminReadinessSection />;
    case 'users':
      return <AdminUsersSection />;
    case 'infrastructure':
      return <AdminInfrastructureSection />;
    case 'models':
      return <AdminModelsSection />;
    case 'system':
      return <AdminSystemSection />;
    case 'security':
      return <AdminSecuritySection />;
    case 'maintenance':
      return <AdminMaintenanceSection />;
  }
}

export function AdminApp() {
  const [state, setState] = useState<AdminState | null>(null);
  const [bootError, setBootError] = useState<string | null>(null);
  const [section, setSection] = useState<SectionKey>('overview');
  const [loggingOut, setLoggingOut] = useState(false);

  const loadState = useCallback(async () => {
    setBootError(null);
    try {
      const next = await adminApi.state();
      setAdminCsrfToken(next.authenticated ? next.csrf_token : null);
      setState(next);
    } catch (caught) {
      if (caught instanceof AdminApiError) {
        setBootError(caught.message);
      } else {
        setBootError('No se pudo contactar con la API de Genesis.');
      }
    }
  }, []);

  useEffect(() => {
    document.title = 'Genesis Admin Console';
    void loadState();
  }, [loadState]);

  useEffect(() => {
    const handleExpired = () => {
      setAdminCsrfToken(null);
      setState((current) =>
        current ? { ...current, authenticated: false, csrf_token: null } : current,
      );
      setSection('overview');
    };
    window.addEventListener(ADMIN_EXPIRED_EVENT, handleExpired);
    return () => window.removeEventListener(ADMIN_EXPIRED_EVENT, handleExpired);
  }, []);

  const handleAuthenticated = useCallback((csrf: string) => {
    setAdminCsrfToken(csrf);
    setState((current) =>
      current
        ? { ...current, authenticated: true, initialized: true, csrf_token: csrf }
        : current,
    );
  }, []);

  const logout = async () => {
    setLoggingOut(true);
    try {
      await adminApi.logout();
    } catch {
      // The session may already be gone; clear the local state either way.
    } finally {
      setAdminCsrfToken(null);
      setState((current) =>
        current ? { ...current, authenticated: false, csrf_token: null } : current,
      );
      setSection('overview');
      setLoggingOut(false);
    }
  };

  if (bootError) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-canvas px-5 py-10">
        <div className="panel w-full max-w-[520px] p-5">
          <LogoMark className="h-8 w-8" />
          <h1 className="mt-4 text-[18px] font-semibold text-ink">No se pudo abrir la consola administrativa</h1>
          <p className="mt-2 text-[13px] leading-5 text-muted">{bootError}</p>
          <button
            type="button"
            onClick={() => void loadState()}
            className="mt-4 rounded-md border border-line bg-raised px-3 py-2 text-[12.5px] font-medium text-ink hover:bg-overlay"
          >
            Reintentar
          </button>
        </div>
      </main>
    );
  }

  if (!state) {
    return <AdminBoot />;
  }

  if (!state.authenticated) {
    return <AdminLogin state={state} onAuthenticated={handleAuthenticated} onRefresh={() => void loadState()} />;
  }

  return (
    <div className="min-h-screen bg-canvas">
      <a
        href="#admin-main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[80] focus:rounded-md focus:bg-accent focus:px-3 focus:py-2 focus:text-[13px] focus:font-semibold focus:text-accent-ink"
      >
        Saltar al contenido
      </a>

      <aside className="hidden lg:fixed lg:inset-y-0 lg:left-0 lg:z-30 lg:flex lg:w-[252px] lg:flex-col lg:border-r lg:border-line lg:bg-[#0e1115]">
        <div className="flex h-16 items-center gap-2 border-b border-line px-5">
          <Logo />
          <span className="rounded border border-accent/30 bg-accent-soft px-1.5 py-0.5 font-mono text-[9.5px] font-semibold uppercase tracking-[0.1em] text-accent-bright">
            Admin
          </span>
        </div>
        <nav className="flex-1 space-y-0.5 overflow-y-auto px-3 py-4" aria-label="Navegación administrativa">
          {NAV.map((item) => {
            const Icon = item.icon;
            const active = section === item.key;
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => setSection(item.key)}
                aria-current={active ? 'page' : undefined}
                className={cn(
                  'flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-[12.5px] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
                  active ? 'bg-accent-soft text-accent-bright' : 'text-subtle hover:bg-raised hover:text-ink',
                )}
              >
                <Icon size={15} className="shrink-0" aria-hidden="true" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{item.label}</span>
                  <span className="block truncate text-[10.5px] text-faint">{item.hint}</span>
                </span>
              </button>
            );
          })}
        </nav>
        <div className="space-y-2 border-t border-line px-3 py-3">
          <a
            href="/"
            className="flex items-center gap-2 rounded-md px-2.5 py-2 text-[12px] text-muted transition-colors hover:bg-raised hover:text-ink"
          >
            <Activity size={14} aria-hidden="true" />
            Ir a la app normal
          </a>
          <button
            type="button"
            onClick={() => void logout()}
            disabled={loggingOut}
            className="flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-[12px] text-muted transition-colors hover:bg-raised hover:text-ink disabled:opacity-50"
          >
            <LogOut size={14} aria-hidden="true" />
            {loggingOut ? 'Cerrando sesión…' : 'Cerrar sesión admin'}
          </button>
          <p className="px-2.5 text-[10.5px] leading-4 text-faint">
            Sesión separada de las cuentas normales. Expira tras {state.idle_timeout_minutes} min de inactividad.
          </p>
        </div>
      </aside>

      <div className="min-h-screen lg:pl-[252px]">
        <header className="sticky top-0 z-20 border-b border-line bg-[#0e1115]/95 backdrop-blur">
          <div className="flex h-16 items-center justify-between gap-3 px-4 sm:px-6">
            <div className="flex min-w-0 items-center gap-2 lg:hidden">
              <LogoMark className="h-7 w-7" />
              <span className="truncate text-[13px] font-semibold text-ink">Admin console</span>
            </div>
            <div className="hidden min-w-0 lg:block">
              <p className="eyebrow">Owner admin console</p>
              <p className="truncate text-[13px] font-medium text-ink">
                {NAV.find((item) => item.key === section)?.label}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <span className="hidden items-center gap-1.5 rounded border border-line bg-raised px-2 py-1 font-mono text-[10px] uppercase tracking-[0.08em] text-muted sm:inline-flex">
                <HardDrive size={11} aria-hidden="true" />
                Acceso privado
              </span>
              <button
                type="button"
                onClick={() => void logout()}
                disabled={loggingOut}
                className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line bg-raised px-2.5 text-[12px] font-medium text-subtle transition-colors hover:bg-overlay hover:text-ink disabled:opacity-50 lg:hidden"
              >
                <LogOut size={13} aria-hidden="true" />
                Salir
              </button>
            </div>
          </div>
          <nav
            className="flex gap-1 overflow-x-auto border-t border-line px-3 py-2 lg:hidden"
            aria-label="Secciones administrativas"
          >
            {NAV.map((item) => {
              const Icon = item.icon;
              const active = section === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => setSection(item.key)}
                  className={cn(
                    'inline-flex shrink-0 items-center gap-1.5 rounded-md px-2.5 py-1.5 text-[11.5px] font-medium transition-colors',
                    active ? 'bg-accent-soft text-accent-bright' : 'text-muted hover:bg-raised hover:text-ink',
                  )}
                >
                  <Icon size={13} aria-hidden="true" />
                  {item.label}
                </button>
              );
            })}
          </nav>
        </header>

        <main id="admin-main" className="mx-auto w-full max-w-[1440px] px-4 py-5 sm:px-6 lg:px-8 lg:py-7">
          <AdminSection section={section} />
        </main>
      </div>
    </div>
  );
}
