import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  Circle,
  Cpu,
  HardDrive,
  Info,
  Lock,
  MemoryStick,
  RefreshCw,
  Server,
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
import { ApiError, systemApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { formatNumber } from '@/lib/format';
import type {
  DiagnosticCheck,
  DiagnosticsResponse,
  HardwareResponse,
  PublicStatusResponse,
  SecurityAuditResponse,
} from '@/lib/types';

const ONBOARDING_KEY = 'genesis.setup.v09.complete';

function formatBytes(value: number | null): string {
  if (value === null) return 'Unavailable';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let amount = value;
  let index = 0;
  while (amount >= 1024 && index < units.length - 1) {
    amount /= 1024;
    index += 1;
  }
  return `${amount >= 10 || index === 0 ? amount.toFixed(0) : amount.toFixed(1)} ${units[index]}`;
}

function formatMb(value: number | null): string {
  if (value === null) return 'Unavailable';
  if (value >= 1024) return `${(value / 1024).toFixed(1)} GB`;
  return `${formatNumber(value)} MB`;
}

function formatBool(value: boolean | null | undefined): string {
  if (value === null || value === undefined) return 'Unknown';
  return value ? 'Yes' : 'No';
}

const CHECK_META: Record<
  DiagnosticCheck['status'],
  { label: string; icon: typeof CheckCircle2; className: string; tone: 'success' | 'warning' | 'danger' | 'accent' | 'outline' }
> = {
  ok: { label: 'OK', icon: CheckCircle2, className: 'text-success', tone: 'success' },
  warning: { label: 'Needs attention', icon: AlertTriangle, className: 'text-warning', tone: 'warning' },
  error: { label: 'Error', icon: XCircle, className: 'text-danger-bright', tone: 'danger' },
  info: { label: 'Info', icon: Info, className: 'text-accent', tone: 'accent' },
};

interface OnboardingStep {
  key: string;
  title: string;
  description: string;
  required: boolean;
  verified: boolean;
  detail: string;
  link?: { to: string; label: string };
}

function buildOnboardingSteps(
  diagnostics: DiagnosticsResponse | null,
  hardware: HardwareResponse | null,
): OnboardingStep[] {
  const check = (key: string) => diagnostics?.checks.find((item) => item.key === key) ?? null;
  const database = check('database');
  const storage = check('storage');
  const localHardware = check('local_hardware');
  const email = check('email');
  const workers = check('workers');
  const compute = check('compute');
  const security = check('security');
  const hasDiagnostics = diagnostics !== null;
  const production = hasDiagnostics && diagnostics.environment === 'production';

  return [
    {
      key: 'account',
      title: 'Account created and signed in',
      description: 'Your account is active and isolated from other accounts.',
      required: true,
      verified: true,
      detail: 'You are signed in to Genesis.',
      link: { to: '/settings', label: 'Account settings' },
    },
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
      description: 'Datasets, tokenizers, checkpoints, and imports need persistent writable storage.',
      required: true,
      verified: storage?.status === 'ok',
      detail: storage?.detail ?? 'Waiting for diagnostics.',
      link: { to: '/settings', label: 'Resources' },
    },
    {
      key: 'hardware',
      title: 'Local hardware detected',
      description: 'Real CPU, RAM, disk, PyTorch, and GPU detection is verified before training.',
      required: true,
      verified: Boolean(hardware) && (localHardware?.status === 'ok' || localHardware?.status === 'info'),
      detail: localHardware?.detail ?? 'Waiting for hardware detection.',
      link: { to: '/system', label: 'Hardware details' },
    },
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
    {
      key: 'workers',
      title: 'Training worker registered and online (recommended)',
      description: 'Workers isolate training from the API and allow durable execution.',
      required: false,
      verified: workers?.status === 'ok',
      detail: workers?.detail ?? 'Waiting for diagnostics.',
      link: { to: '/workers', label: 'Workers' },
    },
    {
      key: 'compute',
      title: 'External compute connected (optional)',
      description: 'Connect Google Colab or another GPU environment for monitoring, or use local hardware.',
      required: false,
      verified: compute?.status === 'ok',
      detail: compute?.detail ?? 'Waiting for diagnostics.',
      link: { to: '/compute', label: 'GPU Watcher' },
    },
    {
      key: 'diagnostics',
      title: 'Diagnostics completed without errors',
      description: 'All required checks passed. Warnings are optional improvements.',
      required: true,
      verified: hasDiagnostics && diagnostics.overall !== 'error',
      detail: diagnostics
        ? `Overall diagnostics status: ${diagnostics.overall}.`
        : 'Waiting for diagnostics.',
      link: { to: '/system', label: 'Diagnostics' },
    },
  ];
}

export function SystemPage() {
  const { user } = useAuth();
  const normalizedRole = user?.role === 'member' ? 'user' : user?.role;
  const isAdmin = normalizedRole === 'admin' || normalizedRole === 'owner';

  const [hardware, setHardware] = useState<HardwareResponse | null>(null);
  const [diagnostics, setDiagnostics] = useState<DiagnosticsResponse | null>(null);
  const [security, setSecurity] = useState<SecurityAuditResponse | null>(null);
  const [publicStatus, setPublicStatus] = useState<PublicStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [setupComplete, setSetupComplete] = useState(
    () => window.localStorage.getItem(ONBOARDING_KEY) === 'true',
  );

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    const statusRequest = systemApi
      .status()
      .then((response) => {
        if (!controller.signal.aborted) setPublicStatus(response);
      })
      .catch(() => undefined);

    const adminRequest = isAdmin
      ? Promise.all([
          systemApi.hardware(controller.signal),
          systemApi.diagnostics(controller.signal),
          systemApi.security(controller.signal),
        ]).then(([hardwareResponse, diagnosticsResponse, securityResponse]) => {
          if (controller.signal.aborted) return;
          setHardware(hardwareResponse);
          setDiagnostics(diagnosticsResponse);
          setSecurity(securityResponse);
        })
      : Promise.resolve();

    Promise.all([statusRequest, adminRequest])
      .then(() => {
        if (!controller.signal.aborted) setLoading(false);
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        setError(
          caught instanceof ApiError
            ? caught.message
            : 'System information could not be loaded. Try again.',
        );
        setLoading(false);
      });
    return () => controller.abort();
  }, [reloadKey, isAdmin]);

  const steps = buildOnboardingSteps(diagnostics, hardware);
  const requiredDone = steps.filter((step) => step.required).every((step) => step.verified);

  const completeSetup = () => {
    window.localStorage.setItem(ONBOARDING_KEY, 'true');
    setSetupComplete(true);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Operate"
        title="Setup, hardware, and diagnostics"
        description="First-run checklist, real local hardware detection, and configuration checks. A step is never marked verified unless the backend reports real data."
        actions={
          <Button variant="secondary" onClick={() => setReloadKey((key) => key + 1)} loading={loading}>
            <RefreshCw size={14} aria-hidden="true" />
            Run checks again
          </Button>
        }
      />

      {!isAdmin ? (
        <div className="space-y-4">
          <Alert variant="info">
            <p className="flex items-start gap-2 text-[12px] leading-5">
              <Lock size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
              Server hardware, operating system, GPU, storage and diagnostic details are restricted
              to administrators and the workspace owner. Regular accounts can use the workspace
              normally and see only public service status.
            </p>
          </Alert>
          <section className="panel overflow-hidden" aria-labelledby="public-status-heading">
            <div className="border-b border-line px-5 py-4">
              <h2 id="public-status-heading" className="text-[13px] font-medium text-ink">
                Public service status
              </h2>
              <p className="mt-1 text-[12px] leading-5 text-muted">
                Availability and public application version only. No VPS or configuration details.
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
      ) : error ? (
        <ErrorState
          title="System checks failed to load"
          message={error}
          onRetry={() => setReloadKey((key) => key + 1)}
        />
      ) : loading && !diagnostics ? (
        <div className="space-y-4" role="status" aria-label="Loading system information">
          <Skeleton className="h-48 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      ) : diagnostics && hardware ? (
        <>
          <section className="panel overflow-hidden" aria-labelledby="onboarding-heading">
            <div className="flex flex-col gap-2 border-b border-line px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 id="onboarding-heading" className="text-[13px] font-medium text-ink">
                  First-run setup and diagnostics
                </h2>
                <p className="mt-1 text-[12px] leading-5 text-muted">
                  Required steps must be verified by real backend checks. Optional steps improve
                  recovery and isolation but do not block local use.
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
                <li key={step.key} className="flex flex-col gap-2 px-5 py-3 sm:flex-row sm:items-start sm:gap-4">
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
                    {step.verified ? <CheckCircle2 size={14} /> : step.required ? index + 1 : <Circle size={11} />}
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
                    : 'Resolve required checks (database, storage, hardware, security, diagnostics) before finishing.'}
              </p>
              <Button onClick={completeSetup} disabled={!requiredDone} size="sm">
                {setupComplete ? 'Setup complete' : 'Mark setup complete'}
              </Button>
            </div>
          </section>

          <section className="panel overflow-hidden" aria-labelledby="diagnostics-heading">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-4">
              <div>
                <h2 id="diagnostics-heading" className="text-[13px] font-medium text-ink">
                  Instance diagnostics
                </h2>
                <p className="mt-1 text-[12px] leading-5 text-muted">
                  Version {diagnostics.version} · environment {diagnostics.environment}. Generated{' '}
                  {new Date(diagnostics.generated_at).toLocaleString()}.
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
              {diagnostics.checks.map((check) => {
                const meta = CHECK_META[check.status];
                const Icon = meta.icon;
                return (
                  <li key={check.key} className="flex flex-col gap-1.5 px-5 py-3.5 sm:flex-row sm:items-start sm:gap-3">
                    <Icon size={16} className={cn('mt-0.5 shrink-0', meta.className)} aria-hidden="true" />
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

          {security ? (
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
                <Badge tone={security.secure ? 'success' : security.overall === 'error' ? 'danger' : 'warning'}>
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
                        Use a VPN now, or add a domain and TLS certificate, then set{' '}
                        <code className="font-mono text-[11px]">GENESIS_COOKIE_SECURE=true</code>,{' '}
                        <code className="font-mono text-[11px]">GENESIS_ALLOW_INSECURE_HTTP=false</code>{' '}
                        and an HTTPS <code className="font-mono text-[11px]">GENESIS_PUBLIC_APP_URL</code>.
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
                    <li key={check.key} className="flex flex-col gap-1.5 px-5 py-3.5 sm:flex-row sm:items-start sm:gap-3">
                      <Icon size={16} className={cn('mt-0.5 shrink-0', meta.className)} aria-hidden="true" />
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

          <section className="panel overflow-hidden" aria-labelledby="hardware-heading">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-4">
              <div>
                <h2 id="hardware-heading" className="text-[13px] font-medium text-ink">
                  Local hardware detected on this backend host
                </h2>
                <p className="mt-1 text-[12px] leading-5 text-muted">
                  {hardware.hostname || 'Unknown host'} · {hardware.os_name} · {hardware.architecture}.
                  Values come from the operating system, PyTorch, and nvidia-smi when available.
                </p>
              </div>
              <Button variant="secondary" size="sm" onClick={() => setReloadKey((key) => key + 1)}>
                <RefreshCw size={13} aria-hidden="true" />
                Refresh
              </Button>
            </div>

            <div className="grid gap-3 p-5 sm:grid-cols-2 xl:grid-cols-4">
              <div className="rounded-md border border-line bg-canvas p-4">
                <div className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.1em] text-faint">
                  <Cpu size={14} aria-hidden="true" /> CPU
                </div>
                <p className="mt-2 break-words text-[15px] font-medium text-ink">
                  {hardware.cpu_logical_cores ?? 'Unknown'} logical cores
                </p>
                <p className="mt-1 break-words text-[11.5px] leading-5 text-muted">
                  {hardware.cpu_model || 'Unknown CPU'}
                  {hardware.cpu_physical_cores ? ` · ${hardware.cpu_physical_cores} physical cores` : ''}
                </p>
              </div>
              <div className="rounded-md border border-line bg-canvas p-4">
                <div className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.1em] text-faint">
                  <MemoryStick size={14} aria-hidden="true" /> RAM
                </div>
                <p className="mt-2 text-[15px] font-medium text-ink">
                  {formatMb(hardware.ram_total_mb)} total
                </p>
                <p className="mt-1 text-[11.5px] leading-5 text-muted">
                  {formatMb(hardware.ram_available_mb)} currently available
                </p>
              </div>
              <div className="rounded-md border border-line bg-canvas p-4">
                <div className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.1em] text-faint">
                  <HardDrive size={14} aria-hidden="true" /> Storage
                </div>
                <p className="mt-2 text-[15px] font-medium text-ink">
                  {formatBytes(hardware.disk_free_bytes)} free
                </p>
                <p className="mt-1 text-[11.5px] leading-5 text-muted">
                  {formatBytes(hardware.disk_total_bytes)} total volume · workspace uses{' '}
                  {formatBytes(hardware.storage_used_bytes)} of {formatBytes(hardware.storage_limit_bytes)}
                </p>
              </div>
              <div className="rounded-md border border-line bg-canvas p-4">
                <div className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.1em] text-faint">
                  <Server size={14} aria-hidden="true" /> Runtime
                </div>
                <p className="mt-2 text-[15px] font-medium text-ink">
                  {hardware.torch_installed ? `PyTorch ${hardware.torch_version}` : 'PyTorch not installed'}
                </p>
                <p className="mt-1 text-[11.5px] leading-5 text-muted">
                  CUDA: {hardware.cuda_available ? `available (${hardware.cuda_version ?? 'version unknown'}, ${hardware.cuda_device_count} GPU)` : hardware.torch_installed ? 'not available' : 'unknown without PyTorch'}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 border-t border-line px-5 py-3">
              <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-faint">Capabilities</span>
              <Badge tone={hardware.capabilities.fp32 ? 'success' : 'outline'}>FP32 {formatBool(hardware.capabilities.fp32)}</Badge>
              <Badge tone={hardware.capabilities.fp16 ? 'success' : 'outline'}>FP16 {formatBool(hardware.capabilities.fp16)}</Badge>
              <Badge tone={hardware.capabilities.bf16 ? 'success' : 'outline'}>BF16 {formatBool(hardware.capabilities.bf16)}</Badge>
              <span className="text-[11.5px] text-faint">
                Detected {new Date(hardware.detected_at).toLocaleString()}
              </span>
            </div>
            {hardware.message ? (
              <div className="border-t border-line px-5 py-3 text-[12px] leading-5 text-muted">
                {hardware.message}
              </div>
            ) : null}

            <div className="border-t border-line px-5 py-4">
              <h3 className="text-[12.5px] font-medium text-ink">Detected GPUs</h3>
              {hardware.gpus.length === 0 ? (
                <div className="mt-2 flex items-start gap-2.5 rounded-md border border-dashed border-line px-3.5 py-3 text-[12px] leading-5 text-muted">
                  <AlertTriangle size={14} className="mt-0.5 shrink-0 text-warning" aria-hidden="true" />
                  No GPU was detected on this backend host. CPU is available when PyTorch is
                  installed. Genesis does not simulate a GPU or invent VRAM.
                </div>
              ) : (
                <div className="mt-2 overflow-x-auto rounded-md border border-line">
                  <table className="w-full min-w-[720px] text-left text-[12px]">
                    <thead className="border-b border-line bg-canvas text-[10.5px] uppercase tracking-[0.08em] text-faint">
                      <tr>
                        <th className="px-3 py-2 font-medium">Device</th>
                        <th className="px-3 py-2 font-medium">Name</th>
                        <th className="px-3 py-2 font-medium">VRAM</th>
                        <th className="px-3 py-2 font-medium">Usage</th>
                        <th className="px-3 py-2 font-medium">Driver</th>
                        <th className="px-3 py-2 font-medium">CC</th>
                        <th className="px-3 py-2 font-medium">FP16 / BF16</th>
                        <th className="px-3 py-2 font-medium">Source</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {hardware.gpus.map((gpu) => (
                        <tr key={`${gpu.source}-${gpu.index}`} className="text-subtle">
                          <td className="px-3 py-2 font-mono">cuda:{gpu.index}</td>
                          <td className="px-3 py-2 text-ink">{gpu.name}</td>
                          <td className="px-3 py-2">
                            {formatMb(gpu.memory_total_mb)} total
                            <span className="block text-[11px] text-faint">
                              {formatMb(gpu.memory_used_mb)} used · {formatMb(gpu.memory_free_mb)} free
                            </span>
                          </td>
                          <td className="px-3 py-2">
                            {gpu.utilization_percent === null
                              ? 'Unknown'
                              : `${gpu.utilization_percent.toFixed(0)}%`}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px]">{gpu.driver_version ?? 'Unknown'}</td>
                          <td className="px-3 py-2 font-mono text-[11px]">{gpu.compute_capability ?? 'Unknown'}</td>
                          <td className="px-3 py-2">
                            {formatBool(gpu.fp16_supported)} / {formatBool(gpu.bf16_supported)}
                          </td>
                          <td className="px-3 py-2 font-mono text-[10.5px] text-faint">{gpu.source}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <div className="mt-3 flex flex-wrap gap-2 text-[11.5px]">
                <Link to="/compute" className="rounded underline decoration-[#333b49] underline-offset-2 text-muted hover:text-ink">
                  GPU Watcher (Colab and remote agents)
                </Link>
                <Link to="/workers" className="rounded underline decoration-[#333b49] underline-offset-2 text-muted hover:text-ink">
                  Workers
                </Link>
                <Link to="/training" className="rounded underline decoration-[#333b49] underline-offset-2 text-muted hover:text-ink">
                  Training Center
                </Link>
              </div>
            </div>
          </section>

          <Alert variant="info">
            <p className="flex items-start gap-2 text-[12px] leading-5">
              <ShieldCheck size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
              Remote and desktop clients report their own hardware through authorized workers or the
              official GPU Watcher agent. Hardware on this page is the backend host only.
            </p>
          </Alert>
        </>
      ) : null}
    </div>
  );
}
