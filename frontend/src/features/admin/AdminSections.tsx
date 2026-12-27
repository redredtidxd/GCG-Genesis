import { useCallback, useEffect, useState, type ReactNode } from 'react';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Database,
  HardDrive,
  KeyRound,
  Loader2,
  RefreshCw,
  Server,
  ShieldCheck,
  Users,
} from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Field, Input, Textarea } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { PageHeader } from '@/components/ui/PageHeader';
import {
  AdminApiError,
  adminApi,
  type AdminInfrastructure,
  type AdminMaintenance,
  type AdminModels,
  type AdminOverview,
  type AdminSecurity,
  type AdminSystem,
  type ConsoleUser,
  type IntegrityCheck,
  type ServiceState,
  type ServiceStatus,
} from '@/lib/adminApi';

import { CommandBlock, ReadinessBadge, READINESS_META, type BadgeTone } from './AdminReadiness';

function formatDate(value: string | null | undefined): string {
  if (!value) {
    return '—';
  }
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString();
}

function formatBytes(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return '—';
  }
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let amount = value;
  let unit = 0;
  while (amount >= 1024 && unit < units.length - 1) {
    amount /= 1024;
    unit += 1;
  }
  return `${amount >= 100 || unit === 0 ? Math.round(amount) : amount.toFixed(1)} ${units[unit]}`;
}

function formatUptime(seconds: number): string {
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if (days > 0) {
    return `${days}d ${hours}h ${minutes}m`;
  }
  if (hours > 0) {
    return `${hours}h ${minutes}m`;
  }
  return `${minutes}m`;
}

const SERVICE_TONE: Record<ServiceStatus, BadgeTone> = {
  ok: 'success',
  warning: 'warning',
  error: 'danger',
  unknown: 'neutral',
  unverifiable: 'neutral',
  not_configured: 'outline',
};

function ServiceBadge({ status }: { status: ServiceStatus }) {
  return (
    <Badge tone={SERVICE_TONE[status]} dot>
      {status.replace('_', ' ')}
    </Badge>
  );
}

function ServiceList({ services }: { services: ServiceState[] }) {
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      {services.map((service) => (
        <div key={service.name} className="rounded-md border border-line bg-canvas/60 px-3 py-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[12.5px] font-medium text-ink">{service.name}</span>
            <ServiceBadge status={service.status} />
          </div>
          <p className="mt-1 text-[12px] leading-5 text-muted">{service.detail}</p>
        </div>
      ))}
    </div>
  );
}

function StatCard({
  label,
  value,
  hint,
  icon,
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  icon?: ReactNode;
}) {
  return (
    <div className="panel px-3.5 py-3">
      <div className="flex items-center justify-between gap-2">
        <p className="eyebrow">{label}</p>
        {icon ? <span className="text-faint">{icon}</span> : null}
      </div>
      <p className="mt-1.5 text-[20px] font-semibold leading-6 tracking-[-0.02em] text-ink">{value}</p>
      {hint ? <p className="mt-1 text-[11.5px] leading-4 text-muted">{hint}</p> : null}
    </div>
  );
}

function SectionError({ message }: { message: string }) {
  return <Alert variant="error">{message}</Alert>;
}

function LoadingPanel({ label }: { label: string }) {
  return (
    <div className="panel flex items-center gap-2 p-6 text-[12.5px] text-muted" role="status">
      <Loader2 size={15} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
      {label}
    </div>
  );
}

function useLoad<T>(loader: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const reload = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await loader());
    } catch (caught) {
      setError(caught instanceof AdminApiError ? caught.message : 'No se pudo cargar la información.');
    } finally {
      setLoading(false);
    }
  }, [loader]);

  useEffect(() => {
    void reload();
  }, [reload]);

  return { data, error, loading, reload };
}

// ---------------------------------------------------------------------------
// A. Overview
// ---------------------------------------------------------------------------

export function AdminOverviewSection() {
  const loader = useCallback(() => adminApi.overview(), []);
  const { data, error, loading, reload } = useLoad<AdminOverview>(loader);

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Admin console"
        title="Descripción general"
        description="Estado general de Genesis: disponibilidad, servicios, base de datos, workers y alertas importantes."
        actions={
          <Button variant="secondary" onClick={() => void reload()} loading={loading}>
            <RefreshCw size={14} aria-hidden="true" />
            Actualizar
          </Button>
        }
      />
      {error ? <SectionError message={error} /> : null}
      {loading && !data ? <LoadingPanel label="Cargando estado general…" /> : null}
      {data ? (
        <>
          <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Versión" value={`v${data.version}`} hint={`Entorno: ${data.environment}`} />
            <StatCard
              label="Uptime del proceso API"
              value={formatUptime(data.uptime_seconds)}
              hint={`Iniciado: ${formatDate(data.started_at)}`}
            />
            <StatCard
              label="Usuarios"
              value={data.users.total}
              hint={`${data.users.active} activos · ${data.users.suspended} suspendidos · ${data.users.recent} nuevos (30 d)`}
              icon={<Users size={15} aria-hidden="true" />}
            />
            <StatCard
              label="Workers"
              value={`${data.workers.online}/${data.workers.total}`}
              hint="Online / registrados"
              icon={<Server size={15} aria-hidden="true" />}
            />
          </div>

          <div className="panel p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="eyebrow">Production Readiness</p>
                <p className="mt-1 text-[12.5px] text-muted">
                  {data.readiness.error} errores · {data.readiness.warning} advertencias · {data.readiness.not_configured} por
                  configurar · {data.readiness.manual} manuales · {data.readiness.ok} correctos
                </p>
              </div>
              <ReadinessBadge status={data.readiness.overall} />
            </div>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <div>
              <h2 className="mb-2 text-[14px] font-semibold text-ink">Servicios</h2>
              <ServiceList services={data.services} />
            </div>
            <div>
              <h2 className="mb-2 text-[14px] font-semibold text-ink">Alertas importantes</h2>
              <div className="space-y-2">
                {data.alerts.map((alert, index) => (
                  <Alert
                    key={`${alert.title}-${index}`}
                    variant={alert.severity === 'error' ? 'error' : alert.severity === 'warning' ? 'warning' : 'info'}
                  >
                    <span className="font-medium">{alert.title}:</span> {alert.detail}
                  </Alert>
                ))}
              </div>
            </div>
          </div>

          <div className="panel p-4">
            <p className="eyebrow">Entrenamientos</p>
            <div className="mt-2 flex flex-wrap gap-2 text-[12px]">
              <Badge tone="accent">{data.training.running} en ejecución</Badge>
              <Badge tone="neutral">{data.training.queued} en cola</Badge>
              <Badge tone="danger">{data.training.failed} con error</Badge>
              <Badge tone="success">{data.training.completed} completados</Badge>
            </div>
            <p className="mt-2 text-[12px] text-muted">URL pública: {data.public_app_url}</p>
          </div>
        </>
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// B. Users
// ---------------------------------------------------------------------------

export function AdminUsersSection() {
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const loader = useCallback(() => adminApi.users({ search: query, limit: 100 }), [query]);
  const { data, error, loading, reload } = useLoad(loader);
  const [target, setTarget] = useState<ConsoleUser | null>(null);
  const [action, setAction] = useState<'suspend' | 'reactivate' | 'reset'>('suspend');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [resetLink, setResetLink] = useState<string | null>(null);

  const openAction = (user: ConsoleUser, nextAction: 'suspend' | 'reactivate' | 'reset') => {
    setTarget(user);
    setAction(nextAction);
    setReason(
      nextAction === 'suspend'
        ? ''
        : nextAction === 'reactivate'
          ? 'Access restored by the owner.'
          : 'Password reset requested by the account owner.',
    );
    setActionError(null);
  };

  const confirmAction = async () => {
    if (!target) {
      return;
    }
    if (reason.trim().length < 3) {
      setActionError('Escribe un motivo de al menos 3 caracteres.');
      return;
    }
    setBusy(true);
    setActionError(null);
    try {
      if (action === 'suspend') {
        await adminApi.suspendUser(target.id, reason.trim());
        setResetLink(null);
        setNotice(`Cuenta ${target.email} suspendida. Sus sesiones se cerraron.`);
      } else if (action === 'reactivate') {
        await adminApi.reactivateUser(target.id, reason.trim());
        setResetLink(null);
        setNotice(`Cuenta ${target.email} reactivada.`);
      } else {
        const result = await adminApi.resetUserPassword(target.id, reason.trim());
        setResetLink(result.reset_link);
        setNotice(result.message);
      }
      setTarget(null);
      await reload();
    } catch (caught) {
      setActionError(caught instanceof AdminApiError ? caught.message : 'La acción no se pudo completar.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Usuarios"
        title="Usuarios"
        description="Cuentas de workspace: total, activas, últimos registros y estado. Nunca se muestran contraseñas, tokens ni datos privados innecesarios. Cada acción queda auditada."
        actions={
          <Button variant="secondary" onClick={() => void reload()} loading={loading}>
            <RefreshCw size={14} aria-hidden="true" />
            Actualizar
          </Button>
        }
      />
      {error ? <SectionError message={error} /> : null}
      {notice ? (
        <Alert variant="success" className="items-start">
          <div className="w-full space-y-2">
            <div className="flex items-start justify-between gap-2">
              <span>{notice}</span>
              <button
                type="button"
                className="text-[11px] underline"
                onClick={() => {
                  setNotice(null);
                  setResetLink(null);
                }}
              >
                Cerrar
              </button>
            </div>
            {resetLink ? (
              <div className="space-y-2 rounded-md border border-line bg-canvas/70 p-2.5">
                <p className="break-all font-mono text-[11px] text-subtle">{resetLink}</p>
                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => void navigator.clipboard?.writeText(resetLink)}
                  >
                    Copiar enlace
                  </Button>
                </div>
                <p className="text-[11px] text-faint">
                  Este enlace de un solo uso se muestra solo una vez. Entrégalo por un canal de confianza;
                  caduca automáticamente y el usuario deberá elegir otra contraseña al entrar.
                </p>
              </div>
            ) : null}
          </div>
        </Alert>
      ) : null}

      <div className="panel flex flex-wrap items-end gap-2 p-3.5">
        <Field label="Buscar por email o nombre" htmlFor="admin-user-search" className="min-w-[220px] flex-1">
          <Input
            id="admin-user-search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                setQuery(search.trim());
              }
            }}
            placeholder="ejemplo@dominio.com"
          />
        </Field>
        <Button onClick={() => setQuery(search.trim())}>Buscar</Button>
      </div>

      {loading && !data ? <LoadingPanel label="Cargando usuarios…" /> : null}
      {data ? (
        <div className="space-y-3">
          <p className="text-[12px] text-muted">
            {data.total} cuenta(s) en total{query ? ` para “${query}”` : ''}.
          </p>
          {data.items.length === 0 ? (
            <div className="panel p-5 text-[12.5px] text-muted">No hay cuentas que coincidan.</div>
          ) : (
            <div className="panel overflow-x-auto">
              <table className="w-full min-w-[820px] text-left text-[12.5px]">
                <thead className="border-b border-line text-[10.5px] uppercase tracking-[0.08em] text-faint">
                  <tr>
                    <th className="px-3.5 py-2.5 font-medium">Cuenta</th>
                    <th className="px-3.5 py-2.5 font-medium">Rol</th>
                    <th className="px-3.5 py-2.5 font-medium">Estado</th>
                    <th className="px-3.5 py-2.5 font-medium">Registro</th>
                    <th className="px-3.5 py-2.5 font-medium">Último acceso</th>
                    <th className="px-3.5 py-2.5 font-medium">Sesiones</th>
                    <th className="px-3.5 py-2.5 font-medium">Acciones</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((user) => (
                    <tr key={user.id} className="border-b border-line/60 last:border-0">
                      <td className="px-3.5 py-2.5">
                        <p className="font-medium text-ink">{user.name}</p>
                        <p className="text-[11.5px] text-muted">{user.email}</p>
                        {user.suspended_reason ? (
                          <p className="mt-0.5 text-[11px] text-warning-bright">Motivo: {user.suspended_reason}</p>
                        ) : null}
                      </td>
                      <td className="px-3.5 py-2.5">
                        <Badge tone={user.role === 'owner' ? 'accent' : user.role === 'admin' ? 'warning' : 'neutral'}>
                          {user.role}
                        </Badge>
                      </td>
                      <td className="px-3.5 py-2.5">
                        {user.suspended ? (
                          <Badge tone="danger" dot>
                            Suspendida
                          </Badge>
                        ) : (
                          <div className="flex flex-wrap gap-1">
                            <Badge tone="success" dot>
                              Activa
                            </Badge>
                            {!user.email_verified ? <Badge tone="warning">Email sin verificar</Badge> : null}
                          </div>
                        )}
                      </td>
                      <td className="px-3.5 py-2.5 text-muted">{formatDate(user.created_at)}</td>
                      <td className="px-3.5 py-2.5 text-muted">{formatDate(user.last_login_at)}</td>
                      <td className="px-3.5 py-2.5 text-muted">{user.active_sessions}</td>
                      <td className="px-3.5 py-2.5">
                        <div className="flex flex-wrap gap-1.5">
                          <Button size="sm" variant="secondary" onClick={() => openAction(user, 'reset')}>
                            Restablecer contraseña
                          </Button>
                          {user.suspended ? (
                            <Button size="sm" variant="secondary" onClick={() => openAction(user, 'reactivate')}>
                              Reactivar
                            </Button>
                          ) : (
                            <Button size="sm" variant="dangerGhost" onClick={() => openAction(user, 'suspend')}>
                              Suspender
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : null}

      <Modal
        open={target !== null}
        onClose={() => (!busy ? setTarget(null) : undefined)}
        title={
          action === 'suspend'
            ? 'Suspender cuenta'
            : action === 'reactivate'
              ? 'Reactivar cuenta'
              : 'Restablecer contraseña'
        }
        description={
          target
            ? `${target.email}. ${
                action === 'suspend'
                  ? 'Se cerrarán todas sus sesiones activas y no podrá iniciar sesión hasta reactivarla.'
                  : action === 'reactivate'
                    ? 'La cuenta podrá volver a iniciar sesión.'
                    : 'Se cerrarán sus sesiones, se generará un enlace de un solo uso y se le obligará a elegir una nueva contraseña. Nunca se muestra la contraseña actual.'
              }`
            : undefined
        }
        size="sm"
        dismissible={!busy}
        footer={
          <>
            <Button variant="ghost" onClick={() => setTarget(null)} disabled={busy}>
              Cancelar
            </Button>
            <Button
              variant={action === 'suspend' ? 'danger' : 'primary'}
              loading={busy}
              onClick={() => void confirmAction()}
            >
              {action === 'suspend'
                ? 'Confirmar suspensión'
                : action === 'reactivate'
                  ? 'Confirmar reactivación'
                  : 'Generar enlace de recuperación'}
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          {actionError ? <Alert variant="error">{actionError}</Alert> : null}
          <Field label="Motivo" htmlFor="admin-user-reason" hint="Queda registrado en la auditoría administrativa.">
            <Textarea
              id="admin-user-reason"
              rows={3}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              maxLength={300}
              disabled={busy}
            />
          </Field>
        </div>
      </Modal>
    </div>
  );
}

// ---------------------------------------------------------------------------
// C. Infrastructure
// ---------------------------------------------------------------------------

export function AdminInfrastructureSection() {
  const loader = useCallback(() => adminApi.infrastructure(), []);
  const { data, error, loading, reload } = useLoad<AdminInfrastructure>(loader);

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Infraestructura"
        title="Infraestructura"
        description="API, PostgreSQL, Caddy y conectividad HTTPS, workers, agentes, recursos del servidor y estado de tareas."
        actions={
          <Button variant="secondary" onClick={() => void reload()} loading={loading}>
            <RefreshCw size={14} aria-hidden="true" />
            Actualizar
          </Button>
        }
      />
      {error ? <SectionError message={error} /> : null}
      {loading && !data ? <LoadingPanel label="Cargando infraestructura…" /> : null}
      {data ? (
        <>
          <ServiceList services={data.services} />

          <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              label="CPU"
              value={data.resources.cpu_logical_cores ?? '—'}
              hint={`${data.resources.cpu_model} (${data.resources.architecture})`}
              icon={<Cpu size={15} aria-hidden="true" />}
            />
            <StatCard
              label="RAM"
              value={formatBytes((data.resources.ram_total_mb ?? 0) * 1024 * 1024)}
              hint={`Disponible: ${formatBytes((data.resources.ram_available_mb ?? 0) * 1024 * 1024)}`}
            />
            <StatCard
              label="Disco de artefactos"
              value={formatBytes(data.resources.disk_free_bytes)}
              hint={`Libre de ${formatBytes(data.resources.disk_total_bytes)}`}
              icon={<HardDrive size={15} aria-hidden="true" />}
            />
            <StatCard
              label="GPU"
              value={data.resources.gpus.length > 0 ? data.resources.gpus.length : data.resources.cuda_available ? 1 : 0}
              hint={
                data.resources.gpus.length > 0
                  ? data.resources.gpus.map((gpu) => gpu.name).join(', ')
                  : data.resources.torch_installed
                    ? `PyTorch ${data.resources.torch_version ?? ''} · CUDA ${data.resources.cuda_available ? 'sí' : 'no'}`
                    : 'PyTorch no instalado en la API'
              }
            />
          </div>
          {data.resources.message ? (
            <p className="text-[12px] text-muted">{data.resources.message}</p>
          ) : null}

          <div className="panel p-4">
            <p className="eyebrow">Host</p>
            <p className="mt-1 text-[12.5px] text-subtle">
              {data.resources.hostname || 'host desconocido'} · {data.resources.os_name}
            </p>
            <p className="mt-2 text-[12px] text-muted">
              Base de datos: {data.database.detail} Migraciones: {data.migrations.detail}
            </p>
          </div>

          <div className="grid gap-2.5 sm:grid-cols-5">
            {[
              ['En cola', data.tasks.queued],
              ['En ejecución', data.tasks.running],
              ['Completadas', data.tasks.completed],
              ['Con error', data.tasks.failed],
              ['Canceladas', data.tasks.cancelled],
            ].map(([label, value]) => (
              <StatCard key={String(label)} label={String(label)} value={String(value)} />
            ))}
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <div>
              <h2 className="mb-2 text-[14px] font-semibold text-ink">Workers ({data.workers.length})</h2>
              {data.workers.length === 0 ? (
                <div className="panel p-4 text-[12.5px] text-muted">No hay workers registrados.</div>
              ) : (
                <div className="panel overflow-x-auto">
                  <table className="w-full min-w-[420px] text-left text-[12px]">
                    <thead className="border-b border-line text-[10.5px] uppercase tracking-[0.08em] text-faint">
                      <tr>
                        <th className="px-3 py-2 font-medium">Worker</th>
                        <th className="px-3 py-2 font-medium">Propietario</th>
                        <th className="px-3 py-2 font-medium">Estado</th>
                        <th className="px-3 py-2 font-medium">Heartbeat</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.workers.map((worker) => (
                        <tr key={worker.id} className="border-b border-line/60 last:border-0">
                          <td className="px-3 py-2 text-ink">{worker.name}</td>
                          <td className="px-3 py-2 text-muted">{worker.owner_email ?? '—'}</td>
                          <td className="px-3 py-2">
                            <Badge
                          tone={
                            worker.connection_status === 'online'
                              ? 'success'
                              : worker.connection_status === 'stale'
                                ? 'warning'
                                : worker.enabled
                                  ? 'neutral'
                                  : 'warning'
                          }
                        >
                          {worker.connection_status ?? worker.status}
                        </Badge>
                          </td>
                          <td className="px-3 py-2 text-muted">{formatDate(worker.last_heartbeat_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
            <div>
              <h2 className="mb-2 text-[14px] font-semibold text-ink">Agentes ({data.agents.length})</h2>
              {data.agents.length === 0 ? (
                <div className="panel p-4 text-[12.5px] text-muted">No hay entornos de agente registrados.</div>
              ) : (
                <div className="panel overflow-x-auto">
                  <table className="w-full min-w-[420px] text-left text-[12px]">
                    <thead className="border-b border-line text-[10.5px] uppercase tracking-[0.08em] text-faint">
                      <tr>
                        <th className="px-3 py-2 font-medium">Agente</th>
                        <th className="px-3 py-2 font-medium">Proveedor</th>
                        <th className="px-3 py-2 font-medium">Estado</th>
                        <th className="px-3 py-2 font-medium">Heartbeat</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.agents.map((agent) => (
                        <tr key={agent.id} className="border-b border-line/60 last:border-0">
                          <td className="px-3 py-2">
                            <p className="text-ink">{agent.name}</p>
                            <p className="text-[11px] text-muted">{agent.owner_email ?? '—'}</p>
                          </td>
                          <td className="px-3 py-2 text-muted">{agent.provider}</td>
                          <td className="px-3 py-2">
                            <Badge tone={agent.status === 'connected' ? 'success' : 'neutral'}>{agent.status}</Badge>
                          </td>
                          <td className="px-3 py-2 text-muted">{formatDate(agent.last_heartbeat_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// D. Models and training
// ---------------------------------------------------------------------------

export function AdminModelsSection() {
  const loader = useCallback(() => adminApi.models(), []);
  const { data, error, loading, reload } = useLoad<AdminModels>(loader);

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Modelos y entrenamiento"
        title="Modelos y entrenamiento"
        description="Modelos registrados, entrenamientos activos, cola, errores, workers disponibles e historial de ejecuciones."
        actions={
          <Button variant="secondary" onClick={() => void reload()} loading={loading}>
            <RefreshCw size={14} aria-hidden="true" />
            Actualizar
          </Button>
        }
      />
      {error ? <SectionError message={error} /> : null}
      {loading && !data ? <LoadingPanel label="Cargando modelos y entrenamientos…" /> : null}
      {data ? (
        <>
          <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Modelos registrados" value={data.registered_models} hint={`${data.model_versions} versión(es)`} />
            <StatCard label="Entrenamientos" value={`${data.running} activos`} hint={`${data.queued} en cola · ${data.failed} con error`} />
            <StatCard label="Completados" value={data.completed} hint={`${data.cancelled} cancelados`} />
            <StatCard
              label="Workers"
              value={`${data.workers_online}/${data.workers_total}`}
              hint={`Jobs remotos: ${data.remote_jobs_running} en ejecución · ${data.remote_jobs_queued} en cola`}
            />
          </div>

          <div>
            <h2 className="mb-2 text-[14px] font-semibold text-ink">Historial reciente de entrenamientos</h2>
            {data.recent_trainings.length === 0 ? (
              <div className="panel p-4 text-[12.5px] text-muted">Todavía no hay entrenamientos.</div>
            ) : (
              <div className="panel overflow-x-auto">
                <table className="w-full min-w-[820px] text-left text-[12px]">
                  <thead className="border-b border-line text-[10.5px] uppercase tracking-[0.08em] text-faint">
                    <tr>
                      <th className="px-3 py-2.5 font-medium">Modelo</th>
                      <th className="px-3 py-2.5 font-medium">Propietario</th>
                      <th className="px-3 py-2.5 font-medium">Estado</th>
                      <th className="px-3 py-2.5 font-medium">Progreso</th>
                      <th className="px-3 py-2.5 font-medium">Loss</th>
                      <th className="px-3 py-2.5 font-medium">Creado</th>
                      <th className="px-3 py-2.5 font-medium">Error</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.recent_trainings.map((row) => (
                      <tr key={row.id} className="border-b border-line/60 last:border-0">
                        <td className="px-3 py-2.5 text-ink">
                          {row.model_name}
                          <span className="ml-1.5 text-[11px] text-muted">({row.strategy})</span>
                        </td>
                        <td className="px-3 py-2.5 text-muted">{row.owner_email ?? '—'}</td>
                        <td className="px-3 py-2.5">
                          <Badge
                            tone={
                              row.status === 'completed'
                                ? 'success'
                                : row.status === 'failed'
                                  ? 'danger'
                                  : row.status === 'running'
                                    ? 'accent'
                                    : 'neutral'
                            }
                          >
                            {row.status}
                          </Badge>
                        </td>
                        <td className="px-3 py-2.5 text-muted">
                          {row.current_step}/{row.max_steps}
                        </td>
                        <td className="px-3 py-2.5 text-muted">
                          {row.train_loss !== null ? row.train_loss.toFixed(4) : '—'}
                        </td>
                        <td className="px-3 py-2.5 text-muted">{formatDate(row.created_at)}</td>
                        <td className="max-w-[220px] truncate px-3 py-2.5 text-muted" title={row.error_message ?? undefined}>
                          {row.error_message ?? '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div>
            <h2 className="mb-2 text-[14px] font-semibold text-ink">Workers disponibles</h2>
            {data.workers.length === 0 ? (
              <div className="panel p-4 text-[12.5px] text-muted">No hay workers registrados.</div>
            ) : (
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {data.workers.map((worker) => (
                  <div key={worker.id} className="panel px-3 py-2.5 text-[12px]">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-ink">{worker.name}</span>
                      <Badge tone={worker.status === 'online' ? 'success' : 'neutral'}>{worker.status}</Badge>
                    </div>
                    <p className="mt-1 text-muted">
                      {worker.owner_email ?? '—'} · CPU {worker.cpu_count ?? '—'} · RAM{' '}
                      {worker.ram_total_mb ? `${Math.round(worker.ram_total_mb / 1024)} GB` : '—'}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// E. System
// ---------------------------------------------------------------------------

const CONFIG_LABELS: Record<string, string> = {
  environment: 'Entorno',
  public_app_url: 'URL pública',
  allowed_origins: 'Orígenes permitidos',
  allowed_hosts: 'Hosts permitidos',
  cookie_secure: 'Cookies Secure',
  allow_insecure_http: 'Permitir HTTP inseguro',
  expose_docs: 'API docs expuestas',
  registration_enabled: 'Registro abierto',
  email_delivery: 'Entrega de email',
  smtp_host: 'Host SMTP',
  smtp_port: 'Puerto SMTP',
  smtp_starttls: 'SMTP STARTTLS',
  smtp_username_configured: 'Usuario SMTP configurado',
  smtp_password_configured: 'Contraseña SMTP configurada',
  google_oauth_client_id_configured: 'Google Client ID configurado',
  google_oauth_client_secret_configured: 'Google Client Secret configurado',
  google_drive_redirect_uri: 'Callback de Google Drive',
  integration_encryption_key_configured: 'Clave de cifrado de integraciones',
  database_dialect: 'Motor de base de datos',
  database_revision: 'Revisión Alembic en base de datos',
  session_ttl_hours: 'TTL de sesión de usuario (h)',
  admin_session_idle_minutes: 'Inactividad máxima admin (min)',
  admin_session_ttl_hours: 'TTL sesión admin (h)',
  training_inline_execution: 'Entrenamiento inline en la API',
  evaluation_inline_execution: 'Evaluación inline en la API',
  pipeline_inline_execution: 'Pipeline inline en la API',
  artifact_root: 'Raíz de artefactos',
  backup_dir: 'Carpeta de backups',
  agent_dist_dir: 'Artefactos del agente',
  max_upload_bytes: 'Subida máxima (bytes)',
  max_storage_bytes: 'Almacenamiento máximo (bytes)',
  version: 'Versión',
};

function formatConfigValue(value: unknown): string {
  if (value === null || value === undefined) {
    return '—';
  }
  if (typeof value === 'boolean') {
    return value ? 'sí' : 'no';
  }
  if (Array.isArray(value)) {
    return value.length ? value.join(', ') : '—';
  }
  if (typeof value === 'object') {
    return JSON.stringify(value);
  }
  return String(value);
}

export function AdminSystemSection() {
  const loader = useCallback(() => adminApi.system(), []);
  const { data, error, loading, reload } = useLoad<AdminSystem>(loader);
  const [email, setEmail] = useState('');
  const [emailBusy, setEmailBusy] = useState(false);
  const [emailResult, setEmailResult] = useState<{ ok: boolean; message: string } | null>(null);

  const sendTestEmail = async () => {
    if (!email.trim()) {
      setEmailResult({ ok: false, message: 'Escribe un email de destino.' });
      return;
    }
    setEmailBusy(true);
    setEmailResult(null);
    try {
      const response = await adminApi.testEmail(email.trim());
      setEmailResult({ ok: true, message: response.message });
    } catch (caught) {
      setEmailResult({
        ok: false,
        message: caught instanceof AdminApiError ? caught.message : 'No se pudo enviar el email de prueba.',
      });
    } finally {
      setEmailBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Sistema"
        title="Sistema"
        description="Configuración operativa sin secretos, diagnósticos, migraciones, logs filtrados y estado de las integraciones."
        actions={
          <Button variant="secondary" onClick={() => void reload()} loading={loading}>
            <RefreshCw size={14} aria-hidden="true" />
            Actualizar
          </Button>
        }
      />
      {error ? <SectionError message={error} /> : null}
      {loading && !data ? <LoadingPanel label="Cargando estado del sistema…" /> : null}
      {data ? (
        <>
          <div>
            <h2 className="mb-2 text-[14px] font-semibold text-ink">Servicios y diagnósticos</h2>
            <ServiceList services={data.services} />
          </div>

          <div>
            <h2 className="mb-2 text-[14px] font-semibold text-ink">Integraciones</h2>
            <ServiceList services={data.integrations} />
          </div>

          <div>
            <h2 className="mb-2 text-[14px] font-semibold text-ink">Configuración operativa</h2>
            <div className="panel grid gap-x-5 gap-y-2 p-4 sm:grid-cols-2">
              {Object.entries(data.config).map(([key, value]) => (
                <div key={key} className="flex items-baseline justify-between gap-3 border-b border-line/40 pb-1.5 last:border-0">
                  <span className="text-[12px] text-muted" title={key}>
                    {CONFIG_LABELS[key] ?? key}
                  </span>
                  <span className="min-w-0 break-all text-right font-mono text-[11.5px] text-subtle">
                    {formatConfigValue(value)}
                  </span>
                </div>
              ))}
            </div>
            <p className="mt-2 text-[11.5px] text-faint">
              Los secretos nunca se envían: solo se indica si están configurados (sí/no).
            </p>
          </div>

          <div className="panel p-4">
            <h2 className="text-[14px] font-semibold text-ink">Probar envío SMTP</h2>
            <p className="mt-1 text-[12px] leading-5 text-muted">
              Envía un email real con la configuración SMTP actual. Requiere guardar los cambios en el servidor y reiniciar
              antes. El resultado solo confirma que el servidor SMTP aceptó el mensaje; comprueba la bandeja de entrada.
            </p>
            <div className="mt-3 flex flex-wrap items-end gap-2">
              <Field label="Destino" htmlFor="admin-test-email" className="min-w-[240px] flex-1">
                <Input
                  id="admin-test-email"
                  type="email"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="tu@email.com"
                  disabled={emailBusy}
                />
              </Field>
              <Button onClick={() => void sendTestEmail()} loading={emailBusy}>
                Enviar email de prueba
              </Button>
            </div>
            {emailResult ? (
              <Alert variant={emailResult.ok ? 'success' : 'error'} className="mt-3">
                {emailResult.message}
              </Alert>
            ) : null}
          </div>

          <div>
            <h2 className="mb-2 text-[14px] font-semibold text-ink">Logs filtrados (secreto redactado)</h2>
            <pre className="max-h-[420px] overflow-auto rounded-lg border border-line bg-canvas p-3 font-mono text-[11px] leading-5 text-subtle">
              {data.logs.length ? data.logs.join('\n') : 'No hay líneas de log disponibles.'}
            </pre>
          </div>
        </>
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// F. Security
// ---------------------------------------------------------------------------

export function AdminSecuritySection() {
  const loader = useCallback(() => adminApi.security(), []);
  const { data, error, loading, reload } = useLoad<AdminSecurity>(loader);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const revoke = async (sessionId: string) => {
    setBusyId(sessionId);
    setNotice(null);
    try {
      await adminApi.revokeSession(sessionId);
      setNotice('Sesión administrativa revocada.');
      await reload();
    } catch (caught) {
      setNotice(caught instanceof AdminApiError ? caught.message : 'No se pudo revocar la sesión.');
    } finally {
      setBusyId(null);
    }
  };

  const revokeOthers = async () => {
    setBusyId('others');
    setNotice(null);
    try {
      await adminApi.revokeOtherSessions();
      setNotice('Se revocaron las demás sesiones administrativas.');
      await reload();
    } catch (caught) {
      setNotice(caught instanceof AdminApiError ? caught.message : 'No se pudieron revocar las sesiones.');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Seguridad"
        title="Seguridad"
        description="Inicios de sesión administrativos, sesiones activas, intentos fallidos, alertas, eventos de auditoría y configuración de seguridad."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => void revokeOthers()} loading={busyId === 'others'}>
              Cerrar otras sesiones
            </Button>
            <Button variant="secondary" onClick={() => void reload()} loading={loading}>
              <RefreshCw size={14} aria-hidden="true" />
              Actualizar
            </Button>
          </div>
        }
      />
      {error ? <SectionError message={error} /> : null}
      {notice ? <Alert variant="info">{notice}</Alert> : null}
      {loading && !data ? <LoadingPanel label="Cargando seguridad…" /> : null}
      {data ? (
        <>
          <div className="grid gap-2.5 sm:grid-cols-3">
            <StatCard
              label="Intentos fallidos (24 h)"
              value={data.failed_attempts_recent}
              hint={`Intentos acumulados en la cuenta: ${data.account_failed_attempts}`}
              icon={<AlertTriangle size={15} aria-hidden="true" />}
            />
            <StatCard
              label="Bloqueo temporal"
              value={data.locked_until ? 'Activo' : 'No'}
              hint={data.locked_until ? `Hasta ${formatDate(data.locked_until)}` : 'Sin bloqueo activo'}
            />
            <StatCard
              label="Sesiones admin activas"
              value={data.sessions.length}
              hint="El administrador puede revocarlas en cualquier momento"
              icon={<KeyRound size={15} aria-hidden="true" />}
            />
          </div>

          <div>
            <h2 className="mb-2 text-[14px] font-semibold text-ink">Sesiones activas</h2>
            {data.sessions.length === 0 ? (
              <div className="panel p-4 text-[12.5px] text-muted">No hay sesiones activas.</div>
            ) : (
              <div className="panel overflow-x-auto">
                <table className="w-full min-w-[760px] text-left text-[12px]">
                  <thead className="border-b border-line text-[10.5px] uppercase tracking-[0.08em] text-faint">
                    <tr>
                      <th className="px-3 py-2.5 font-medium">Creada</th>
                      <th className="px-3 py-2.5 font-medium">Último uso</th>
                      <th className="px-3 py-2.5 font-medium">Expira</th>
                      <th className="px-3 py-2.5 font-medium">IP</th>
                      <th className="px-3 py-2.5 font-medium">Navegador</th>
                      <th className="px-3 py-2.5 font-medium">Acción</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.sessions.map((session) => (
                      <tr key={session.id} className="border-b border-line/60 last:border-0">
                        <td className="px-3 py-2.5 text-muted">{formatDate(session.created_at)}</td>
                        <td className="px-3 py-2.5 text-muted">{formatDate(session.last_seen_at)}</td>
                        <td className="px-3 py-2.5 text-muted">{formatDate(session.expires_at)}</td>
                        <td className="px-3 py-2.5 text-muted">{session.ip_address ?? '—'}</td>
                        <td className="max-w-[220px] truncate px-3 py-2.5 text-muted" title={session.user_agent ?? undefined}>
                          {session.user_agent ?? '—'}
                        </td>
                        <td className="px-3 py-2.5">
                          {session.current ? (
                            <Badge tone="accent" dot>
                              Sesión actual
                            </Badge>
                          ) : (
                            <Button
                              size="sm"
                              variant="dangerGhost"
                              loading={busyId === session.id}
                              onClick={() => void revoke(session.id)}
                            >
                              Revocar
                            </Button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <div>
              <h2 className="mb-2 text-[14px] font-semibold text-ink">Configuración de seguridad</h2>
              <div className="panel space-y-1.5 p-4 text-[12px]">
                {Object.entries(data.config).map(([key, value]) => (
                  <div key={key} className="flex items-baseline justify-between gap-3 border-b border-line/40 pb-1.5 last:border-0">
                    <span className="text-muted">{key.replace(/_/g, ' ')}</span>
                    <span className="min-w-0 break-all text-right font-mono text-[11.5px] text-subtle">
                      {formatConfigValue(value)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
            <div>
              <h2 className="mb-2 text-[14px] font-semibold text-ink">Eventos de auditoría</h2>
              <div className="panel max-h-[520px] space-y-2 overflow-auto p-3">
                {data.events.length === 0 ? (
                  <p className="text-[12.5px] text-muted">No hay eventos todavía.</p>
                ) : (
                  data.events.map((event) => (
                    <div key={event.id} className="rounded-md border border-line bg-canvas/60 px-3 py-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <Badge
                          tone={
                            event.kind.includes('failed') || event.kind.includes('locked') || event.kind.includes('suspend')
                              ? 'danger'
                              : event.kind.includes('login')
                                ? 'accent'
                                : 'neutral'
                          }
                        >
                          {event.kind}
                        </Badge>
                        <span className="text-[11px] text-faint">{formatDate(event.created_at)}</span>
                      </div>
                      <p className="mt-1 text-[12px] leading-5 text-subtle">{event.summary}</p>
                      <p className="mt-0.5 text-[11px] text-faint">
                        IP: {event.ip_address ?? '—'}
                        {event.user_agent ? ` · ${event.user_agent}` : ''}
                      </p>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// G. Maintenance
// ---------------------------------------------------------------------------

export function AdminMaintenanceSection() {
  const loader = useCallback(() => adminApi.maintenance(), []);
  const { data, error, loading, reload } = useLoad<AdminMaintenance>(loader);
  const [integrity, setIntegrity] = useState<IntegrityCheck | null>(null);
  const [integrityBusy, setIntegrityBusy] = useState(false);
  const [integrityError, setIntegrityError] = useState<string | null>(null);

  const runIntegrity = async () => {
    setIntegrityBusy(true);
    setIntegrityError(null);
    try {
      setIntegrity(await adminApi.integrityCheck());
    } catch (caught) {
      setIntegrityError(caught instanceof AdminApiError ? caught.message : 'La verificación de integridad falló.');
    } finally {
      setIntegrityBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Mantenimiento"
        title="Mantenimiento"
        description="Estado de actualizaciones, backups, integridad y comandos de mantenimiento. Las acciones destructivas no se ejecutan desde aquí: requieren SSH y confirmación explícita."
        actions={
          <Button variant="secondary" onClick={() => void reload()} loading={loading}>
            <RefreshCw size={14} aria-hidden="true" />
            Actualizar
          </Button>
        }
      />
      {error ? <SectionError message={error} /> : null}
      {loading && !data ? <LoadingPanel label="Cargando mantenimiento…" /> : null}
      {data ? (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="panel p-4">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-[14px] font-semibold text-ink">Actualizaciones</h2>
                <ServiceBadge status={data.update_check.status} />
              </div>
              <p className="mt-2 text-[12.5px] leading-5 text-muted">{data.update_check.detail}</p>
              <p className="mt-2 text-[11.5px] text-faint">
                La actualización no se aplica automáticamente. Revisa los cambios y despliega manualmente en el servidor.
              </p>
            </div>
            <div className="panel p-4">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-[14px] font-semibold text-ink">Backups</h2>
                <ServiceBadge status={data.backup_status.status} />
              </div>
              <p className="mt-2 text-[12.5px] leading-5 text-muted">{data.backup_status.detail}</p>
              <p className="mt-2 text-[11.5px] text-faint">
                Artefactos registrados: {data.artifacts.count} ({formatBytes(data.artifacts.total_bytes)}).
              </p>
            </div>
          </div>

          <div>
            <h2 className="mb-2 text-[14px] font-semibold text-ink">Copias disponibles</h2>
            {data.backups.length === 0 ? (
              <div className="panel p-4 text-[12.5px] text-muted">
                No se encontraron backups en la carpeta configurada. Sigue la guía de backups en Production Readiness.
              </div>
            ) : (
              <div className="panel overflow-x-auto">
                <table className="w-full min-w-[520px] text-left text-[12px]">
                  <thead className="border-b border-line text-[10.5px] uppercase tracking-[0.08em] text-faint">
                    <tr>
                      <th className="px-3 py-2.5 font-medium">Nombre</th>
                      <th className="px-3 py-2.5 font-medium">Tamaño</th>
                      <th className="px-3 py-2.5 font-medium">Fecha</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.backups.map((backup) => (
                      <tr key={backup.name} className="border-b border-line/60 last:border-0">
                        <td className="px-3 py-2.5 font-mono text-[11.5px] text-ink">{backup.name}</td>
                        <td className="px-3 py-2.5 text-muted">{formatBytes(backup.size_bytes)}</td>
                        <td className="px-3 py-2.5 text-muted">{formatDate(backup.modified_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="panel p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-[14px] font-semibold text-ink">Verificación de integridad</h2>
                <p className="mt-1 text-[12px] leading-5 text-muted">
                  Comprueba la base de datos y hasta 200 archivos de artefactos contra su SHA-256 guardado. Es una operación
                  de solo lectura.
                </p>
              </div>
              <Button onClick={() => void runIntegrity()} loading={integrityBusy}>
                <ShieldCheck size={14} aria-hidden="true" />
                Verificar integridad
              </Button>
            </div>
            {integrityError ? (
              <Alert variant="error" className="mt-3">
                {integrityError}
              </Alert>
            ) : null}
            {integrity ? (
              <Alert
                variant={integrity.db_ok && integrity.missing === 0 && integrity.mismatched === 0 ? 'success' : 'error'}
                className="mt-3"
              >
                <span className="font-medium">Resultado:</span> {integrity.detail}
                {integrity.db_ok ? ' Base de datos accesible.' : ' Base de datos no accesible.'}
              </Alert>
            ) : null}
          </div>

          <div>
            <h2 className="mb-2 text-[14px] font-semibold text-ink">Comandos de mantenimiento y recuperación</h2>
            <p className="mb-2 text-[12px] leading-5 text-muted">
              Ejecútalos por SSH como usuario genesis. Restaurar backups, reiniciar servicios o borrar datos exige
              confirmación y revisión previa; Genesis no los ejecuta automáticamente.
            </p>
            <CommandBlock commands={data.commands} />
          </div>
        </>
      ) : null}
    </div>
  );
}

// Re-export icons to avoid unused import drift in production builds.
export const ADMIN_SECTION_ICONS = {
  Activity,
  CheckCircle2,
  Database,
  READINESS_META,
  Server,
};
