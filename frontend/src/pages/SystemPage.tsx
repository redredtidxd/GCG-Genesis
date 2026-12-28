import { useEffect, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  Circle,
  Cpu,
  Info,
  Laptop,
  Lock,
  Monitor,
  RefreshCw,
  ShieldCheck,
  Wrench,
  XCircle,
} from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { ErrorState } from '@/components/ui/ErrorState';
import { PageHeader } from '@/components/ui/PageHeader';
import { Skeleton } from '@/components/ui/Skeleton';
import { useAuth } from '@/context/AuthContext';
import { ApiError, computeApi, systemApi, workersApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { detectBrowserDevice, describeBrowserDevice, type BrowserDeviceInfo } from '@/lib/device';
import { formatDateTime, formatNumber, formatRelativeDate, pluralize } from '@/lib/format';
import type {
  ComputeEnvironment,
  ComputeProvider,
  DiagnosticCheck,
  DiagnosticsResponse,
  PublicStatusResponse,
  SecurityAuditResponse,
  WorkerResponse,
} from '@/lib/types';

const ONBOARDING_KEY = 'genesis.setup.v09.complete';

type BadgeTone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'outline';

function formatMb(value: number | null | undefined): string {
  if (value === null || value === undefined) return 'Not reported';
  if (value >= 1024) return `${(value / 1024).toFixed(1)} GB`;
  return `${formatNumber(value)} MB`;
}

const CHECK_META: Record<
  DiagnosticCheck['status'],
  { label: string; icon: typeof CheckCircle2; className: string; tone: BadgeTone }
> = {
  ok: { label: 'OK', icon: CheckCircle2, className: 'text-success', tone: 'success' },
  warning: { label: 'Needs attention', icon: AlertTriangle, className: 'text-warning', tone: 'warning' },
  error: { label: 'Error', icon: XCircle, className: 'text-danger-bright', tone: 'danger' },
  info: { label: 'Info', icon: Info, className: 'text-accent', tone: 'accent' },
};

function workerStatusTone(status: WorkerResponse['status']): BadgeTone {
  if (status === 'online') return 'success';
  if (status === 'pending' || status === 'draining') return 'warning';
  if (status === 'revoked') return 'danger';
  return 'neutral';
}

function providerLabel(provider: ComputeProvider): string {
  if (provider === 'colab') return 'Google Colab';
  if (provider === 'local') return 'Local GPU agent';
  if (provider === 'remote_linux') return 'Remote Linux agent';
  return provider;
}

function computeStatusTone(status: ComputeEnvironment['status']): BadgeTone {
  if (status === 'connected') return 'success';
  if (status === 'pending') return 'warning';
  if (status === 'revoked') return 'danger';
  return 'neutral';
}

function computeStatusLabel(status: ComputeEnvironment['status']): string {
  if (status === 'pending') return 'Pending pairing';
  if (status === 'connected') return 'Connected';
  if (status === 'revoked') return 'Revoked';
  return 'Disconnected';
}

function gpuStatusLabel(status: ComputeEnvironment['gpus'][number]['status']): string {
  if (status === 'available') return 'available';
  if (status === 'occupied') return 'occupied';
  return 'status unknown';
}

/**
 * Keep the backend runtime check visible to administrators without showing the
 * hosting machine's CPU, RAM, GPU, or PyTorch details as the user's hardware.
 */
function sanitizeDiagnosticCheck(check: DiagnosticCheck): DiagnosticCheck {
  if (check.key !== 'local_hardware') return check;
  const backendHealthy = check.status === 'ok' || check.status === 'info';
  return {
    ...check,
    label: 'Backend runtime',
    detail: backendHealthy
      ? 'The backend runtime answered diagnostics. Hardware for your training comes from connected workers, not from this server check.'
      : 'The backend runtime reported a warning. Training hardware is reported only by connected workers.',
    action: backendHealthy
      ? null
      : 'Connect a worker to run training on hardware you control.',
    action_path: backendHealthy ? null : '/workers',
  };
}

interface OnboardingStep {
  key: string;
  title: string;
  description: string;
  required: boolean;
  verified: boolean;
  detail: string;
  link?: { to: string; label: string };
}

function buildOnboardingSteps({
  diagnostics,
  browserDevice,
  workers,
  workersLoading,
  workersError,
  environments,
  environmentsLoading,
  environmentsError,
  isAdmin,
}: {
  diagnostics: DiagnosticsResponse | null;
  browserDevice: BrowserDeviceInfo;
  workers: WorkerResponse[];
  workersLoading: boolean;
  workersError: string | null;
  environments: ComputeEnvironment[];
  environmentsLoading: boolean;
  environmentsError: string | null;
  isAdmin: boolean;
}): OnboardingStep[] {
  const check = (key: string) => diagnostics?.checks.find((item) => item.key === key) ?? null;
  const database = check('database');
  const storage = check('storage');
  const email = check('email');
  const security = check('security');
  const hasDiagnostics = diagnostics !== null;
  const production = hasDiagnostics && diagnostics.environment === 'production';
  const onlineWorkers = workers.filter((worker) => worker.status === 'online');
  const connectedEnvironments = environments.filter(
    (environment) => environment.status === 'connected',
  );
  const browserVerified = Boolean(
    browserDevice.platform || browserDevice.logicalCores !== null || browserDevice.memoryGb !== null,
  );

  const steps: OnboardingStep[] = [
    {
      key: 'account',
      title: 'Account created and signed in',
      description: 'Your account is active and isolated from other accounts.',
      required: true,
      verified: true,
      detail: 'You are signed in to Genesis.',
      link: { to: '/settings', label: 'Account settings' },
    },
  ];

  if (isAdmin) {
    steps.push(
      {
        key: 'connectivity',
        title: 'Backend and database reachable',
        description: 'The API answered and the database accepted a real query.',
        required: true,
        verified: database?.status === 'ok',
        detail: database?.detail ?? 'Waiting for diagnostics.',
        link: { to: '/system', label: 'Diagnostics' },
      },
      {
        key: 'storage',
        title: 'Artifact storage writable with free space',
        description:
          'Datasets, tokenizers, checkpoints, and imports need persistent writable storage.',
        required: true,
        verified: storage?.status === 'ok',
        detail: storage?.detail ?? 'Waiting for diagnostics.',
        link: { to: '/settings', label: 'Resources' },
      },
    );
  }

  steps.push({
    key: 'device',
    title: 'Browser device hints reviewed',
    description:
      'This browser reports its platform, logical CPU threads, and (where supported) an approximate memory figure the browser may round or cap. GPU, disk, PyTorch, and CUDA require a connected agent.',
    required: false,
    verified: browserVerified,
    detail: describeBrowserDevice(browserDevice),
    link: { to: '/workers', label: 'Connect hardware' },
  });

  if (isAdmin) {
    steps.push(
      {
        key: 'security',
        title: 'Security posture checked',
        description: production
          ? 'Production mode uses secure cookies and hides API docs.'
          : 'Local development mode is detected. Use production mode with HTTPS for remote access.',
        required: true,
        verified:
          security?.status === 'ok' ||
          (!production && security?.status === 'info' && hasDiagnostics),
        detail: security?.detail ?? 'Waiting for diagnostics.',
        link: { to: '/help?article=deployment', label: 'Deployment guide' },
      },
      {
        key: 'email',
        title: 'Email delivery configured (recommended)',
        description: 'Needed for password recovery and email verification.',
        required: false,
        verified: email?.status === 'ok',
        detail: email?.detail ?? 'Waiting for diagnostics.',
        link: { to: '/help?article=security', label: 'Configure SMTP' },
      },
    );
  }

  steps.push(
    {
      key: 'workers',
      title: 'Training worker online (recommended)',
      description:
        'Workers run isolated training on hardware you own and report real CPU, RAM, GPU, CUDA, and PyTorch.',
      required: false,
      verified: onlineWorkers.length > 0,
      detail: workersLoading
        ? 'Checking your workers...'
        : workersError
          ? `Workers unavailable: ${workersError}`
          : workers.length === 0
            ? 'No workers registered yet.'
            : onlineWorkers.length > 0
              ? `${onlineWorkers.length} of ${workers.length} registered ${pluralize(workers.length, 'worker')} online.`
              : `${workers.length} registered ${pluralize(workers.length, 'worker')}, none online.`,
      link: { to: '/workers', label: 'Workers' },
    },
    {
      key: 'compute',
      title: 'GPU Watcher environment connected (optional)',
      description:
        'Connect Google Colab, a local GPU, or a remote Linux environment to monitor its GPU hardware. GPU Watcher is monitoring-only; jobs run on Workers.',
      required: false,
      verified: connectedEnvironments.length > 0,
      detail: environmentsLoading
        ? 'Checking your compute environments...'
        : environmentsError
          ? `Compute environments unavailable: ${environmentsError}`
          : environments.length === 0
            ? 'No compute environment connected yet.'
            : connectedEnvironments.length > 0
              ? `${connectedEnvironments.length} of ${environments.length} connected ${pluralize(environments.length, 'environment')}.`
              : `${environments.length} registered ${pluralize(environments.length, 'environment')}, none connected.`,
      link: { to: '/compute', label: 'GPU Watcher' },
    },
  );

  if (isAdmin) {
    steps.push({
      key: 'diagnostics',
      title: 'Diagnostics completed without errors',
      description: 'All required checks passed. Warnings are optional improvements.',
      required: true,
      verified: hasDiagnostics && diagnostics.overall !== 'error',
      detail: diagnostics
        ? `Overall diagnostics status: ${diagnostics.overall}.`
        : 'Waiting for diagnostics.',
      link: { to: '/system', label: 'Diagnostics' },
    });
  }

  return steps;
}

function HardwareRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-3 border-b border-line/60 py-2 last:border-b-0">
      <dt className="shrink-0 text-[11px] text-faint">{label}</dt>
      <dd className="min-w-0 break-words text-right text-[11.5px] leading-4 text-subtle">
        {children}
      </dd>
    </div>
  );
}

function BrowserHardwareColumn({ device }: { device: BrowserDeviceInfo }) {
  return (
    <section className="p-5" aria-labelledby="browser-hardware-heading">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3
          id="browser-hardware-heading"
          className="flex items-center gap-2 text-[13px] font-medium text-ink"
        >
          <Laptop size={14} className="text-accent" aria-hidden="true" />
          This browser
        </h3>
        <Badge tone="outline">Client-reported</Badge>
      </div>
      <p className="mt-1.5 text-[11.5px] leading-5 text-muted">
        Read locally from this browser. Web browsers deliberately expose only limited hardware
        details.
      </p>
      <dl className="mt-3">
        <HardwareRow label="Platform">{device.platform ?? 'Not exposed by this browser'}</HardwareRow>
        <HardwareRow label="Logical CPU threads">
          {device.logicalCores !== null
            ? formatNumber(device.logicalCores)
            : 'Not exposed by this browser'}
        </HardwareRow>
        <HardwareRow label="Approx. memory">
          {device.memoryGb !== null
            ? `${device.memoryGb} GB (browser estimate, may be rounded or capped)`
            : 'Not exposed by this browser'}
        </HardwareRow>
      </dl>
      <p className="mt-3 rounded-md border border-dashed border-line px-3 py-2.5 text-[11.5px] leading-5 text-faint">
        Browser figures can be rounded or capped. A web page cannot reliably read GPU, VRAM, disk,
        PyTorch, or CUDA from this computer. Pair the official Genesis agent to report real hardware.
      </p>
    </section>
  );
}

function WorkerHardwareColumn({
  workers,
  loading,
  error,
}: {
  workers: WorkerResponse[];
  loading: boolean;
  error: string | null;
}) {
  const onlineCount = workers.filter((worker) => worker.status === 'online').length;
  return (
    <section className="p-5" aria-labelledby="worker-hardware-heading">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3
          id="worker-hardware-heading"
          className="flex items-center gap-2 text-[13px] font-medium text-ink"
        >
          <Cpu size={14} className="text-accent" aria-hidden="true" />
          Connected workers
        </h3>
        <Badge tone={onlineCount > 0 ? 'success' : 'outline'}>
          {onlineCount}/{workers.length} online
        </Badge>
      </div>
      <p className="mt-1.5 text-[11.5px] leading-5 text-muted">
        Genesis Compute Agent on computers you own reports CPU, RAM, GPUs, CUDA, and PyTorch, and
        runs isolated jobs you explicitly start.
      </p>

      {loading && workers.length === 0 ? (
        <div className="mt-3 space-y-2" role="status" aria-label="Loading connected workers">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-16 w-full" />
        </div>
      ) : error && workers.length === 0 ? (
        <p className="mt-3 rounded-md border border-dashed border-line px-3 py-2.5 text-[11.5px] leading-5 text-warning-bright">
          {error}
        </p>
      ) : workers.length === 0 ? (
        <div className="mt-3 rounded-md border border-dashed border-line px-3 py-2.5 text-[11.5px] leading-5 text-faint">
          No worker is connected to your account yet. Pair a computer in Workers to report its real
          CPU, RAM, GPU, CUDA, and PyTorch.
        </div>
      ) : (
        <ul className="mt-3 space-y-2">
          {workers.map((worker) => (
            <li key={worker.id} className="rounded-md border border-line bg-canvas p-3">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="break-words text-[12px] font-medium text-ink">
                    {worker.display_name || worker.name}
                  </p>
                  <p className="mt-0.5 font-mono text-[10px] uppercase tracking-[0.08em] text-faint">
                    {worker.environment}
                  </p>
                </div>
                <Badge tone={workerStatusTone(worker.status)} dot>
                  {worker.status}
                </Badge>
              </div>
              <dl className="mt-2">
                <HardwareRow label="CPU">
                  {worker.hardware.cpu_count !== null
                    ? `${worker.hardware.cpu_count} threads`
                    : 'Not reported'}
                  {worker.hardware.cpu_model ? ` · ${worker.hardware.cpu_model}` : ''}
                </HardwareRow>
                <HardwareRow label="RAM">{formatMb(worker.hardware.ram_total_mb)}</HardwareRow>
                <HardwareRow label="GPU">
                  {worker.hardware.gpus.length === 0
                    ? 'No GPU reported'
                    : worker.hardware.gpus
                        .map((gpu) => `${gpu.name} (${formatMb(gpu.memory_total_mb)})`)
                        .join(', ')}
                </HardwareRow>
                <HardwareRow label="Runtime">
                  CUDA{' '}
                  {worker.hardware.cuda_available
                    ? worker.hardware.cuda_version ?? 'available'
                    : 'not verified'}{' '}
                  · PyTorch{' '}
                  {worker.hardware.torch_installed
                    ? worker.hardware.torch_version ?? 'installed'
                    : 'not installed'}
                </HardwareRow>
              </dl>
              <p className="mt-2 text-[10.5px] text-faint">
                {worker.last_heartbeat_at
                  ? `Last heartbeat ${formatRelativeDate(worker.last_heartbeat_at)}`
                  : 'No heartbeat received yet'}
              </p>
            </li>
          ))}
        </ul>
      )}

      {error && workers.length > 0 ? (
        <p className="mt-2 text-[11px] leading-4 text-warning-bright">{error}</p>
      ) : null}

      <div className="mt-3 flex flex-wrap gap-2 text-[11.5px]">
        <Link
          to="/workers"
          className="rounded underline decoration-[#333b49] underline-offset-2 text-muted hover:text-ink"
        >
          Open Workers
        </Link>
        <Link
          to="/training"
          className="rounded underline decoration-[#333b49] underline-offset-2 text-muted hover:text-ink"
        >
          Training Center
        </Link>
      </div>
    </section>
  );
}

function ComputeHardwareColumn({
  environments,
  loading,
  error,
}: {
  environments: ComputeEnvironment[];
  loading: boolean;
  error: string | null;
}) {
  const connectedCount = environments.filter(
    (environment) => environment.status === 'connected',
  ).length;
  return (
    <section className="p-5" aria-labelledby="compute-hardware-heading">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3
          id="compute-hardware-heading"
          className="flex items-center gap-2 text-[13px] font-medium text-ink"
        >
          <Monitor size={14} className="text-accent" aria-hidden="true" />
          GPU Watcher environments
        </h3>
        <Badge tone={connectedCount > 0 ? 'success' : 'outline'}>
          {connectedCount}/{environments.length} connected
        </Badge>
      </div>
      <p className="mt-1.5 text-[11.5px] leading-5 text-muted">
        Google Colab, local GPU, and remote Linux monitoring agents report GPU hardware through
        heartbeats. Monitoring only; real isolated jobs run on Workers.
      </p>

      {loading && environments.length === 0 ? (
        <div className="mt-3 space-y-2" role="status" aria-label="Loading compute environments">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-16 w-full" />
        </div>
      ) : error && environments.length === 0 ? (
        <p className="mt-3 rounded-md border border-dashed border-line px-3 py-2.5 text-[11.5px] leading-5 text-warning-bright">
          {error}
        </p>
      ) : environments.length === 0 ? (
        <div className="mt-3 rounded-md border border-dashed border-line px-3 py-2.5 text-[11.5px] leading-5 text-faint">
          No GPU Watcher environment is connected yet. Add Google Colab or another agent in GPU
          Watcher to see its reported GPU hardware.
        </div>
      ) : (
        <ul className="mt-3 space-y-2">
          {environments.map((environment) => (
            <li key={environment.id} className="rounded-md border border-line bg-canvas p-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="break-words text-[12px] font-medium text-ink">
                    {environment.name}
                  </p>
                  <p className="mt-0.5 font-mono text-[10px] uppercase tracking-[0.08em] text-faint">
                    {providerLabel(environment.provider)}
                  </p>
                </div>
                <Badge tone={computeStatusTone(environment.status)} dot>
                  {computeStatusLabel(environment.status)}
                </Badge>
              </div>
              {environment.gpus.length === 0 ? (
                <p className="mt-2 text-[11.5px] leading-4 text-faint">
                  {environment.status === 'connected'
                    ? 'No GPU has been reported by this environment.'
                    : 'No verified GPU hardware while not connected.'}
                </p>
              ) : (
                <>
                  {environment.status !== 'connected' || environment.stale ? (
                    <p className="mt-2 text-[11px] leading-4 text-warning-bright">
                      Last reported GPU data is not live
                      {environment.status === 'connected' ? ' (heartbeat stale).' : '.'}
                    </p>
                  ) : null}
                  <ul className="mt-2 space-y-1">
                    {environment.gpus.map((gpu) => (
                      <li
                        key={gpu.device_index}
                        className="text-[11.5px] leading-4 text-subtle"
                      >
                        GPU {gpu.device_index}: {gpu.name}
                        {gpu.memory_total_mb ? ` · ${formatMb(gpu.memory_total_mb)} total` : ''}
                        {gpu.present && gpu.status !== 'unknown'
                          ? ` · ${formatMb(gpu.free_memory_mb)} free`
                          : ''}{' '}
                        · {gpuStatusLabel(gpu.status)}
                      </li>
                    ))}
                  </ul>
                </>
              )}
              <p className="mt-2 text-[10.5px] text-faint">
                {environment.last_heartbeat_at
                  ? `Last heartbeat ${formatRelativeDate(environment.last_heartbeat_at)}`
                  : 'No heartbeat received yet'}
              </p>
            </li>
          ))}
        </ul>
      )}

      {error && environments.length > 0 ? (
        <p className="mt-2 text-[11px] leading-4 text-warning-bright">{error}</p>
      ) : null}

      <div className="mt-3 flex flex-wrap gap-2 text-[11.5px]">
        <Link
          to="/compute"
          className="rounded underline decoration-[#333b49] underline-offset-2 text-muted hover:text-ink"
        >
          Open GPU Watcher
        </Link>
        <Link
          to="/help?article=colab"
          className="rounded underline decoration-[#333b49] underline-offset-2 text-muted hover:text-ink"
        >
          Colab guide
        </Link>
      </div>
    </section>
  );
}

export function SystemPage() {
  const { user } = useAuth();
  const normalizedRole = user?.role === 'member' ? 'user' : user?.role;
  const isAdmin = normalizedRole === 'admin' || normalizedRole === 'owner';

  const [browserDevice] = useState<BrowserDeviceInfo>(() => detectBrowserDevice());
  const [workers, setWorkers] = useState<WorkerResponse[]>([]);
  const [workersLoading, setWorkersLoading] = useState(true);
  const [workersError, setWorkersError] = useState<string | null>(null);
  const [environments, setEnvironments] = useState<ComputeEnvironment[]>([]);
  const [environmentsLoading, setEnvironmentsLoading] = useState(true);
  const [environmentsError, setEnvironmentsError] = useState<string | null>(null);
  const [diagnostics, setDiagnostics] = useState<DiagnosticsResponse | null>(null);
  const [security, setSecurity] = useState<SecurityAuditResponse | null>(null);
  const [publicStatus, setPublicStatus] = useState<PublicStatusResponse | null>(null);
  const [loading, setLoading] = useState(isAdmin);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [setupComplete, setSetupComplete] = useState(
    () => window.localStorage.getItem(ONBOARDING_KEY) === 'true',
  );

  useEffect(() => {
    const controller = new AbortController();

    void systemApi
      .status()
      .then((response) => {
        if (!controller.signal.aborted) setPublicStatus(response);
      })
      .catch(() => undefined);

    setWorkersLoading(true);
    setWorkersError(null);
    workersApi
      .list({ limit: 100, signal: controller.signal })
      .then((response) => {
        if (controller.signal.aborted) return;
        setWorkers(response.items);
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        setWorkersError(
          caught instanceof ApiError ? caught.message : 'Workers could not be loaded.',
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setWorkersLoading(false);
      });

    setEnvironmentsLoading(true);
    setEnvironmentsError(null);
    computeApi
      .list(controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return;
        setEnvironments(response.items);
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        setEnvironmentsError(
          caught instanceof ApiError
            ? caught.message
            : 'Compute environments could not be loaded.',
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setEnvironmentsLoading(false);
      });

    if (isAdmin) {
      setLoading(true);
      setError(null);
      Promise.all([
        systemApi.diagnostics(controller.signal),
        systemApi.security(controller.signal),
      ])
        .then(([diagnosticsResponse, securityResponse]) => {
          if (controller.signal.aborted) return;
          setDiagnostics(diagnosticsResponse);
          setSecurity(securityResponse);
        })
        .catch((caught: unknown) => {
          if (controller.signal.aborted) return;
          if (caught instanceof DOMException && caught.name === 'AbortError') return;
          setError(
            caught instanceof ApiError
              ? caught.message
              : 'Instance diagnostics could not be loaded. Try again.',
          );
        })
        .finally(() => {
          if (!controller.signal.aborted) setLoading(false);
        });
    } else {
      setLoading(false);
      setError(null);
      setDiagnostics(null);
      setSecurity(null);
    }

    return () => controller.abort();
  }, [reloadKey, isAdmin]);

  const steps = buildOnboardingSteps({
    diagnostics,
    browserDevice,
    workers,
    workersLoading,
    workersError,
    environments,
    environmentsLoading,
    environmentsError,
    isAdmin,
  });
  const requiredDone = steps.filter((step) => step.required).every((step) => step.verified);
  const refreshing = loading || workersLoading || environmentsLoading;

  const completeSetup = () => {
    window.localStorage.setItem(ONBOARDING_KEY, 'true');
    setSetupComplete(true);
  };

  const displayedDiagnosticChecks = diagnostics
    ? diagnostics.checks.map(sanitizeDiagnosticCheck)
    : [];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Operate"
        title="Setup, device, and diagnostics"
        description="Hardware shown here is reported by this browser or by compute you connected to your account. The hosted Genesis server's hardware is never presented as your device."
        actions={
          <Button
            variant="secondary"
            onClick={() => setReloadKey((key) => key + 1)}
            loading={refreshing}
          >
            <RefreshCw size={14} aria-hidden="true" />
            Run checks again
          </Button>
        }
      />

      <section
        id="your-hardware"
        className="panel overflow-hidden"
        aria-labelledby="your-hardware-heading"
      >
        <div className="border-b border-line px-5 py-4">
          <h2 id="your-hardware-heading" className="text-[13px] font-medium text-ink">
            Your device and connected compute
          </h2>
          <p className="mt-1 text-[12px] leading-5 text-muted">
            Only this browser and compute you paired to your own account. Missing values are shown
            as not reported or not exposed; no GPU, VRAM, or runtime detail is invented.
          </p>
        </div>
        <div className="grid divide-y divide-line lg:grid-cols-3 lg:divide-x lg:divide-y-0">
          <BrowserHardwareColumn device={browserDevice} />
          <WorkerHardwareColumn
            workers={workers}
            loading={workersLoading}
            error={workersError}
          />
          <ComputeHardwareColumn
            environments={environments}
            loading={environmentsLoading}
            error={environmentsError}
          />
        </div>
      </section>

      {isAdmin && error ? (
        <ErrorState
          title="Instance diagnostics failed to load"
          message={error}
          onRetry={() => setReloadKey((key) => key + 1)}
        />
      ) : null}

      {isAdmin && loading && !diagnostics ? (
        <div className="space-y-4" role="status" aria-label="Loading instance diagnostics">
          <Skeleton className="h-48 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      ) : null}

      {!isAdmin || diagnostics ? (
        <>
          <section className="panel overflow-hidden" aria-labelledby="onboarding-heading">
            <div className="flex flex-col gap-2 border-b border-line px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 id="onboarding-heading" className="text-[13px] font-medium text-ink">
                  First-run setup and checklist
                </h2>
                <p className="mt-1 text-[12px] leading-5 text-muted">
                  Required steps must be verified by real browser or backend facts. Optional steps
                  connect your own compute and improve recovery. No hardware is inferred from the
                  hosting server.
                </p>
              </div>
              {setupComplete ? (
                <Badge tone="success">Setup marked complete</Badge>
              ) : requiredDone ? (
                <Badge tone="success">All required checks verified</Badge>
              ) : (
                <Badge tone="warning">Required checks pending</Badge>
              )}
            </div>
            <ol className="divide-y divide-line">
              {steps.map((step, index) => (
                <li
                  key={step.key}
                  className="flex flex-col gap-2 px-5 py-3 sm:flex-row sm:items-start sm:gap-4"
                >
                  <span
                    className={cn(
                      'flex h-7 w-7 shrink-0 items-center justify-center rounded-full border font-mono text-[11px]',
                      step.verified
                        ? 'border-success/35 bg-success-soft text-success-bright'
                        : step.required
                          ? 'border-warning/35 bg-warning-soft text-warning'
                          : 'border-line bg-canvas text-faint',
                    )}
                    aria-hidden="true"
                  >
                    {step.verified ? (
                      <CheckCircle2 size={14} />
                    ) : step.required ? (
                      index + 1
                    ) : (
                      <Circle size={11} />
                    )}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[13px] font-medium text-ink">{step.title}</span>
                      {step.verified ? (
                        <Badge tone="success">Verified</Badge>
                      ) : step.required ? (
                        <Badge tone="warning">Needs attention</Badge>
                      ) : (
                        <Badge tone="outline">Optional</Badge>
                      )}
                    </div>
                    <p className="mt-0.5 text-[12px] leading-5 text-muted">{step.description}</p>
                    <p className="mt-0.5 text-[11.5px] leading-5 text-faint">{step.detail}</p>
                  </div>
                  {step.link ? (
                    <Link
                      to={step.link.to}
                      className="inline-flex shrink-0 items-center gap-1 self-start rounded px-1 py-0.5 text-[11.5px] text-muted transition-colors hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                    >
                      {step.link.label}
                    </Link>
                  ) : null}
                </li>
              ))}
            </ol>
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line bg-canvas/40 px-5 py-4">
              <p className="text-[12px] leading-5 text-muted">
                {setupComplete
                  ? 'Setup was marked complete on this browser. Re-run checks any time or reopen this page after changes.'
                  : requiredDone
                    ? 'All required steps are verified. Mark setup complete to finish onboarding.'
                    : 'Resolve required checks before finishing onboarding.'}
              </p>
              <Button onClick={completeSetup} disabled={!requiredDone} size="sm">
                {setupComplete ? 'Setup complete' : 'Mark setup complete'}
              </Button>
            </div>
          </section>

          {isAdmin && diagnostics ? (
            <section className="panel overflow-hidden" aria-labelledby="diagnostics-heading">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-4">
                <div>
                  <h2 id="diagnostics-heading" className="text-[13px] font-medium text-ink">
                    Workspace and instance diagnostics (administrator)
                  </h2>
                  <p className="mt-1 text-[12px] leading-5 text-muted">
                    Version {diagnostics.version} · environment {diagnostics.environment}. Generated{' '}
                    {formatDateTime(diagnostics.generated_at)}. These checks describe the workspace
                    service, not your local device.
                  </p>
                </div>
                <Badge
                  tone={
                    diagnostics.overall === 'ok'
                      ? 'success'
                      : diagnostics.overall === 'warning'
                        ? 'warning'
                        : 'danger'
                  }
                >
                  Overall: {diagnostics.overall}
                </Badge>
              </div>
              <ul className="divide-y divide-line">
                {displayedDiagnosticChecks.map((check) => {
                  const meta = CHECK_META[check.status];
                  const Icon = meta.icon;
                  return (
                    <li
                      key={check.key}
                      className="flex flex-col gap-1.5 px-5 py-3.5 sm:flex-row sm:items-start sm:gap-3"
                    >
                      <Icon
                        size={16}
                        className={cn('mt-0.5 shrink-0', meta.className)}
                        aria-hidden="true"
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-[12.5px] font-medium text-ink">{check.label}</span>
                          <Badge tone={meta.tone}>{meta.label}</Badge>
                        </div>
                        <p className="mt-0.5 text-[12px] leading-5 text-muted">{check.detail}</p>
                        {check.action ? (
                          <p className="mt-1 flex items-start gap-1.5 text-[11.5px] leading-5 text-faint">
                            <Wrench size={12} className="mt-0.5 shrink-0" aria-hidden="true" />
                            {check.action}
                            {check.action_path ? (
                              <Link
                                to={check.action_path}
                                className="ml-1 rounded underline decoration-[#333b49] underline-offset-2 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                              >
                                Open related section
                              </Link>
                            ) : null}
                          </p>
                        ) : null}
                      </div>
                    </li>
                  );
                })}
              </ul>
            </section>
          ) : null}

          {isAdmin && security ? (
            <section className="panel overflow-hidden" aria-labelledby="security-heading">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-4">
                <div>
                  <h2 id="security-heading" className="text-[13px] font-medium text-ink">
                    Production security diagnosis
                  </h2>
                  <p className="mt-1 text-[12px] leading-5 text-muted">
                    Checks HTTPS, secure cookies, API docs exposure, admin endpoint protection, and
                    production configuration. A deployment is never marked fully secure while it
                    uses HTTP.
                  </p>
                </div>
                <Badge
                  tone={
                    security.secure
                      ? 'success'
                      : security.overall === 'error'
                        ? 'danger'
                        : 'warning'
                  }
                >
                  {security.secure ? 'Fully secure' : 'Not fully secure'}
                </Badge>
              </div>
              <div className="flex flex-wrap gap-2 border-b border-line px-5 py-3">
                <Badge tone={security.https_enabled ? 'success' : 'warning'}>
                  HTTPS {security.https_enabled ? 'active' : 'not active'}
                </Badge>
                <Badge tone={security.cookie_secure ? 'success' : 'outline'}>
                  Secure cookies {security.cookie_secure ? 'on' : 'off'}
                </Badge>
                <Badge tone={security.docs_exposed ? 'danger' : 'success'}>
                  API docs {security.docs_exposed ? 'exposed' : 'hidden'}
                </Badge>
                <Badge tone="outline">Environment: {security.environment}</Badge>
              </div>
              {security.warnings.length > 0 ? (
                <div className="space-y-2 border-b border-line px-5 py-4">
                  {!security.https_enabled ? (
                    <Alert variant="warning">
                      <p className="font-medium">
                        HTTP is not adequate for entering credentials on a public network.
                      </p>
                      <p className="mt-1">
                        Use a private network now, or ask the workspace administrator to add a domain
                        and TLS certificate, then enable secure session cookies and an HTTPS public
                        address for Genesis.
                      </p>
                    </Alert>
                  ) : null}
                  {security.warnings.map((warning) => (
                    <p key={warning} className="text-[11.5px] leading-5 text-muted">
                      {warning}
                    </p>
                  ))}
                </div>
              ) : null}
              <ul className="divide-y divide-line">
                {security.checks.map((check) => {
                  const meta = CHECK_META[check.status];
                  const Icon = meta.icon;
                  return (
                    <li
                      key={check.key}
                      className="flex flex-col gap-1.5 px-5 py-3.5 sm:flex-row sm:items-start sm:gap-3"
                    >
                      <Icon
                        size={16}
                        className={cn('mt-0.5 shrink-0', meta.className)}
                        aria-hidden="true"
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-[12.5px] font-medium text-ink">{check.label}</span>
                          <Badge tone={meta.tone}>{meta.label}</Badge>
                        </div>
                        <p className="mt-0.5 text-[12px] leading-5 text-muted">{check.detail}</p>
                        {check.action ? (
                          <p className="mt-1 text-[11.5px] leading-5 text-faint">{check.action}</p>
                        ) : null}
                      </div>
                    </li>
                  );
                })}
              </ul>
            </section>
          ) : null}

          {!isAdmin ? (
            <div className="space-y-4">
              <Alert variant="info">
                <p className="flex items-start gap-2 text-[12px] leading-5">
                  <Lock size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
                  Instance diagnostics, security audits, and account management are restricted to
                  administrators and the workspace owner. The hardware above comes only from this
                  browser and compute connected to your own account.
                </p>
              </Alert>
              <section className="panel overflow-hidden" aria-labelledby="public-status-heading">
                <div className="border-b border-line px-5 py-4">
                  <h2 id="public-status-heading" className="text-[13px] font-medium text-ink">
                    Public service status
                  </h2>
                  <p className="mt-1 text-[12px] leading-5 text-muted">
                    Availability and public application version only. No host or configuration
                    details.
                  </p>
                </div>
                <dl className="divide-y divide-line px-5">
                  <div className="flex items-center justify-between gap-4 py-3">
                    <dt className="text-[12px] text-faint">Availability</dt>
                    <dd>
                      {publicStatus ? (
                        <Badge tone={publicStatus.available ? 'success' : 'danger'}>
                          {publicStatus.available ? 'Available' : 'Unavailable'}
                        </Badge>
                      ) : (
                        <Badge tone="outline">Unknown</Badge>
                      )}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between gap-4 py-3">
                    <dt className="text-[12px] text-faint">Service</dt>
                    <dd className="font-mono text-[11.5px] text-subtle">
                      {publicStatus?.service ?? 'gcg-genesis-api'}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between gap-4 py-3">
                    <dt className="text-[12px] text-faint">Public version</dt>
                    <dd className="font-mono text-[11.5px] text-subtle">
                      {publicStatus?.version ?? '—'}
                    </dd>
                  </div>
                </dl>
              </section>
            </div>
          ) : null}
        </>
      ) : null}

      <Alert variant="info">
        <p className="flex items-start gap-2 text-[12px] leading-5">
          <ShieldCheck size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
          Hardware on this page comes only from this browser or from compute you connected to your
          account. GPU Watcher environments are monitoring-only; pair a Worker to run isolated
          training jobs on hardware you own.{' '}
          <Link
            to="/download"
            className="rounded font-medium text-accent-bright underline underline-offset-2 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            Download Compute Agent
          </Link>
        </p>
      </Alert>
    </div>
  );
}
