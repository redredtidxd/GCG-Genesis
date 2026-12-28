import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  Cpu,
  Download,
  KeyRound,
  Laptop,
  RefreshCw,
  Wifi,
  XCircle,
} from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Field, Input, Select, Textarea } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { useToast } from '@/context/ToastContext';
import { ApiError, workersApi } from '@/lib/api';
import { formatDateTime, formatNumber } from '@/lib/format';
import type {
  RemoteJobResponse,
  WorkerEnvironment,
  WorkerResponse,
} from '@/lib/types';

const STEPS = [
  { number: 1, label: 'Worker identity' },
  { number: 2, label: 'Pairing code' },
  { number: 3, label: 'Device pairing' },
  { number: 4, label: 'Hardware verification' },
] as const;

const ENVIRONMENTS: Array<{ value: WorkerEnvironment; label: string }> = [
  { value: 'local', label: 'Local computer' },
  { value: 'remote', label: 'Remote computer' },
  { value: 'external', label: 'External computer' },
  { value: 'server', label: 'Server computer' },
];

function friendly(caught: unknown, fallback: string): string {
  if (caught instanceof ApiError) {
    const base = caught.message;
    return caught.code ? `${base} (${caught.code})` : base;
  }
  if (caught instanceof Error) return caught.message;
  return fallback;
}

function formatRemaining(milliseconds: number): string {
  if (milliseconds <= 0) return 'expired';
  const totalSeconds = Math.floor(milliseconds / 1000);
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
}

function formatMb(value: number | null | undefined): string {
  if (value === null || value === undefined) return 'Not reported';
  if (value >= 1024) return `${(value / 1024).toFixed(1)} GB (${formatNumber(value)} MB)`;
  return `${formatNumber(value)} MB`;
}

function VerificationRow({
  ok,
  label,
  value,
}: {
  ok: boolean;
  label: string;
  value: string;
}) {
  return (
    <div className="flex items-start justify-between gap-3 border-b border-line/70 py-2 last:border-b-0">
      <div className="min-w-0">
        <dt className="text-[11px] text-faint">{label}</dt>
        <dd className="mt-0.5 break-words text-[12px] leading-5 text-subtle">{value}</dd>
      </div>
      {ok ? (
        <CheckCircle2 size={15} className="mt-1 shrink-0 text-success-bright" aria-label="Verified" />
      ) : (
        <AlertTriangle size={15} className="mt-1 shrink-0 text-warning-bright" aria-label="Not verified" />
      )}
    </div>
  );
}

export function AddWorkerWizard({
  open,
  onClose,
  onChanged,
  onOpenDownload,
}: {
  open: boolean;
  onClose: () => void;
  onChanged: (workerId?: string) => void;
  onOpenDownload?: () => void;
}) {
  const { push } = useToast();
  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [name, setName] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [description, setDescription] = useState('');
  const [environment, setEnvironment] = useState<WorkerEnvironment>('local');
  const [tagsInput, setTagsInput] = useState('');
  const [formError, setFormError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [workerId, setWorkerId] = useState<string | null>(null);
  const [workerName, setWorkerName] = useState('');
  const [pairing, setPairing] = useState<{ code: string; expiresAt: string } | null>(null);
  const [pairingError, setPairingError] = useState<string | null>(null);
  const [regenerating, setRegenerating] = useState(false);
  const [copied, setCopied] = useState(false);
  const [commandCopied, setCommandCopied] = useState(false);
  const [worker, setWorker] = useState<WorkerResponse | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [verificationJob, setVerificationJob] = useState<RemoteJobResponse | null>(null);
  const [verificationError, setVerificationError] = useState<string | null>(null);
  const [startingTest, setStartingTest] = useState(false);
  const wasOpen = useRef(false);

  useEffect(() => {
    if (open && !wasOpen.current) {
      setStep(1);
      setName('');
      setDisplayName('');
      setDescription('');
      setEnvironment('local');
      setTagsInput('');
      setFormError(null);
      setCreating(false);
      setWorkerId(null);
      setWorkerName('');
      setPairing(null);
      setPairingError(null);
      setRegenerating(false);
      setCopied(false);
      setCommandCopied(false);
      setWorker(null);
      setPollError(null);
      setVerificationJob(null);
      setVerificationError(null);
      setStartingTest(false);
    }
    wasOpen.current = open;
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [open]);

  const expiresAtMs = pairing ? new Date(pairing.expiresAt).getTime() : 0;
  const remainingMs = expiresAtMs - now;
  const codeExpired = Boolean(pairing) && remainingMs <= 0;

  const refreshWorker = useCallback(async () => {
    if (!workerId) return;
    try {
      const data = await workersApi.get(workerId);
      setWorker(data);
      setPollError(null);
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === 'AbortError') return;
      setPollError(friendly(caught, 'The worker status could not be refreshed.'));
    }
  }, [workerId]);

  useEffect(() => {
    if (!open || !workerId || (step !== 3 && step !== 4)) return;
    const controller = new AbortController();
    void refreshWorker();
    const timer = window.setInterval(() => {
      if (!controller.signal.aborted) void refreshWorker();
    }, step === 3 ? 2000 : 3000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [open, step, workerId, refreshWorker]);

  useEffect(() => {
    if (!verificationJob || (verificationJob.status !== 'queued' && verificationJob.status !== 'running')) {
      return;
    }
    if (!workerId) return;
    let cancelled = false;
    const timer = window.setInterval(() => {
      workersApi
        .getRemoteJob(workerId, verificationJob.id)
        .then((job) => {
          if (!cancelled) setVerificationJob(job);
        })
        .catch(() => {
          if (!cancelled) setVerificationError('The verification job status could not be refreshed.');
        });
    }, 1500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [verificationJob, workerId]);

  const copyCode = async () => {
    if (!pairing) return;
    try {
      await navigator.clipboard.writeText(pairing.code);
      setCopied(true);
      push({ kind: 'success', title: 'Pairing code copied' });
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      push({
        kind: 'error',
        title: 'Copy failed',
        description: 'Select the code and copy it manually.',
      });
    }
  };

  const linuxCommand = pairing
    ? `curl -fsSL '${window.location.origin}/api/v1/agent/download/linux-amd64-tar' -o genesis-agent.tar.gz && tar -xzf genesis-agent.tar.gz && ./GenesisComputeAgent/GenesisComputeAgent --run --api-url '${window.location.origin}' --pairing-code '${pairing.code}'`
    : '';

  const copyLinuxCommand = async () => {
    if (!linuxCommand) return;
    try {
      await navigator.clipboard.writeText(linuxCommand);
      setCommandCopied(true);
      push({ kind: 'success', title: 'Linux command copied' });
      window.setTimeout(() => setCommandCopied(false), 2000);
    } catch {
      push({
        kind: 'error',
        title: 'Copy failed',
        description: 'Select the command and copy it manually.',
      });
    }
  };

  const submitIdentity = async () => {
    setFormError(null);
    const cleanedName = name.trim().toLowerCase();
    if (!/^[a-z0-9_-]{2,80}$/.test(cleanedName)) {
      setFormError('Worker name must be 2-80 characters using letters, digits, "-" or "_".');
      return;
    }
    const tags = Array.from(
      new Set(
        tagsInput
          .split(/[,\n]/)
          .map((tag) => tag.trim())
          .filter(Boolean),
      ),
    );
    if (tags.length > 10) {
      setFormError('Add at most 10 tags.');
      return;
    }
    if (tags.some((tag) => tag.length > 24 || !/^[A-Za-z0-9_.-]+$/.test(tag))) {
      setFormError('Each tag must be 1-24 characters: letters, digits, "_", "-" or ".".');
      return;
    }
    setCreating(true);
    try {
      const created = await workersApi.create({
        name: cleanedName,
        display_name: displayName.trim() || cleanedName,
        environment,
        description: description.trim(),
        tags,
      });
      setWorkerId(created.worker_id);
      setWorkerName(created.name);
      setPairing({ code: created.enrollment_token, expiresAt: created.enrollment_expires_at });
      setPairingError(null);
      setWorker(null);
      setStep(2);
      onChanged(created.worker_id);
      push({ kind: 'success', title: 'Worker created. Pairing code issued.' });
    } catch (caught) {
      setFormError(friendly(caught, 'Could not create the worker.'));
    } finally {
      setCreating(false);
    }
  };

  const regenerateCode = async () => {
    if (!workerId) return;
    setRegenerating(true);
    setPairingError(null);
    try {
      const response = await workersApi.pairingCode(workerId);
      setPairing({ code: response.enrollment_token, expiresAt: response.enrollment_expires_at });
      setCopied(false);
      setStep(2);
      push({ kind: 'success', title: 'New pairing code issued. Older codes are invalid.' });
    } catch (caught) {
      setPairingError(friendly(caught, 'Could not generate a new pairing code.'));
      void refreshWorker();
    } finally {
      setRegenerating(false);
    }
  };

  const startVerificationTest = async () => {
    if (!workerId) return;
    setStartingTest(true);
    setVerificationError(null);
    try {
      const job = await workersApi.createRemoteJob(workerId, {
        kind: 'hardware_test',
        duration_seconds: 5,
        device: 'auto',
      });
      setVerificationJob(job);
    } catch (caught) {
      setVerificationError(friendly(caught, 'Could not send the hardware test.'));
    } finally {
      setStartingTest(false);
    }
  };

  const handleClose = () => {
    onChanged(workerId ?? undefined);
    onClose();
  };

  const workerOnline = Boolean(worker && worker.status === 'online' && worker.heartbeat_fresh);
  const workerRevoked = worker?.status === 'revoked';
  const pairedOnce = Boolean(worker && worker.status !== 'pending' && worker.status !== 'revoked');
  const statusLabel = worker ? worker.connection_status : 'pending';
  const hardware = worker?.hardware ?? null;
  const hasGpu = (hardware?.gpus.length ?? 0) > 0;

  const parsedTags = useMemo(
    () =>
      tagsInput
        .split(/[,\n]/)
        .map((tag) => tag.trim())
        .filter(Boolean),
    [tagsInput],
  );

  return (
    <Modal
      open={open}
      onClose={() => {
        if (!creating && !regenerating) handleClose();
      }}
      title="Add worker"
      description="Connect a computer by pairing it with Genesis Compute Agent. Pairing uses a temporary single-use code that expires; no permanent token is shown."
      size="lg"
      dismissible={!creating && !regenerating}
    >
      <ol className="grid grid-cols-2 gap-2 sm:grid-cols-4" aria-label="Add worker steps">
        {STEPS.map((item) => {
          const active = item.number === step;
          const complete = item.number < step;
          return (
            <li
              key={item.number}
              aria-current={active ? 'step' : undefined}
              className={
                active
                  ? 'rounded-md border border-accent/40 bg-accent-soft px-2.5 py-2'
                  : complete
                    ? 'rounded-md border border-success/30 bg-success-soft px-2.5 py-2'
                    : 'rounded-md border border-line bg-canvas px-2.5 py-2'
              }
            >
              <span
                className={
                  active
                    ? 'font-mono text-[9.5px] uppercase tracking-[0.08em] text-accent-bright'
                    : complete
                      ? 'font-mono text-[9.5px] uppercase tracking-[0.08em] text-success-bright'
                      : 'font-mono text-[9.5px] uppercase tracking-[0.08em] text-faint'
                }
              >
                Step {item.number}
              </span>
              <p className="mt-0.5 truncate text-[11.5px] font-medium text-subtle">{item.label}</p>
            </li>
          );
        })}
      </ol>

      <div className="mt-4 space-y-4">
        {step === 1 ? (
          <>
            <Field
              label="Worker name"
              hint="Lowercase letters, digits, '-' and '_'. Unique in your workspace (for example study-pc or gpu-desktop)."
            >
              <Input
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="gpu-desktop"
                autoFocus
                disabled={creating}
              />
            </Field>
            <Field label="Display name" optional>
              <Input
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
                placeholder="Upstairs gaming PC"
                disabled={creating}
              />
            </Field>
            <Field
              label="Description"
              optional
              hint="What this computer is and when it is usually available."
            >
              <Textarea
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                placeholder="Office desktop with an RTX GPU, available in the evenings."
                rows={2}
                maxLength={300}
                disabled={creating}
              />
            </Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Worker type" hint="Describes which kind of computer this is.">
                <Select
                  value={environment}
                  onChange={(event) => setEnvironment(event.target.value as WorkerEnvironment)}
                  disabled={creating}
                >
                  {ENVIRONMENTS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field
                label="Tags"
                optional
                hint="Comma separated, up to 10 tags (for example office, rtx-4060, evening)."
              >
                <Input
                  value={tagsInput}
                  onChange={(event) => setTagsInput(event.target.value)}
                  placeholder="office, rtx-4060"
                  disabled={creating}
                />
              </Field>
            </div>
            {parsedTags.length > 0 ? (
              <div className="flex flex-wrap gap-1.5">
                {parsedTags.map((tag) => (
                  <Badge key={tag} tone="outline">
                    {tag}
                  </Badge>
                ))}
              </div>
            ) : null}
            {formError ? <Alert variant="error">{formError}</Alert> : null}
            <div className="flex flex-wrap justify-between gap-2 border-t border-line pt-4">
              <Button variant="secondary" onClick={handleClose} disabled={creating}>
                Cancel
              </Button>
              <Button onClick={() => void submitIdentity()} loading={creating}>
                Create worker and generate code
              </Button>
            </div>
          </>
        ) : null}

        {step === 2 ? (
          <>
            <div>
              <p className="eyebrow">Step 2 of 4</p>
              <h3 className="mt-1 text-[14px] font-semibold text-ink">
                Pair device {workerName || workerId?.slice(0, 8)}
              </h3>
              <p className="mt-1 text-[12px] leading-5 text-muted">
                This pairing code is temporary, works once, and expires on its own. Genesis does not
                display permanent worker credentials.
              </p>
            </div>

            <div className="rounded-lg border border-line bg-canvas p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0">
                  <p className="font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">
                    Single-use pairing code
                  </p>
                  <code className="mt-1 block break-all font-mono text-[15px] font-semibold text-accent-bright">
                    {pairing?.code ?? 'Unavailable'}
                  </code>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button variant="secondary" size="sm" onClick={() => void copyCode()} disabled={!pairing}>
                    {copied ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
                    {copied ? 'Copied' : 'Copy code'}
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => void regenerateCode()}
                    loading={regenerating}
                  >
                    <RefreshCw size={13} aria-hidden="true" />
                    Regenerate
                  </Button>
                </div>
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                {pairing ? (
                  codeExpired ? (
                    <Badge tone="danger" dot>
                      Expired - regenerate the code
                    </Badge>
                  ) : (
                    <Badge tone="warning" dot>
                      <Clock size={11} aria-hidden="true" />
                      Expires in {formatRemaining(remainingMs)}
                    </Badge>
                  )
                ) : (
                  <Badge tone="danger">No active code</Badge>
                )}
                <span className="font-mono text-[10.5px] text-faint">
                  {pairing ? `Expires ${formatDateTime(pairing.expiresAt)}` : ''}
                </span>
              </div>
              <p className="mt-2 text-[11.5px] leading-5 text-faint">
                For your security the code is shown only in this wizard. If it expires or is exposed,
                regenerate it; any older code is cancelled immediately.
              </p>
              <p className="mt-2 text-[11.5px] leading-5 text-warning-bright">
                Use this Workers code only in Genesis Compute Agent. A GPU Watcher code
                (gcg_pair_...) is different and is rejected here.
              </p>
            </div>

            <div>
              <p className="text-[12px] font-medium text-ink">What to do on the other computer</p>
              <ol className="mt-2 space-y-2 text-[12px] leading-5 text-muted">
                <li className="flex gap-2">
                  <span className="font-mono text-accent-bright">1.</span>
                  <span>
                    Download and install the official Genesis Compute Agent for that computer from the
                    Download Official Agent section on this page.
                    {onOpenDownload ? (
                      <>
                        {' '}
                        <button
                          type="button"
                          onClick={() => {
                            handleClose();
                            onOpenDownload();
                          }}
                          className="inline-flex items-center gap-1 font-medium text-accent-bright hover:underline"
                        >
                          <Download size={12} aria-hidden="true" />
                          Go to downloads
                        </button>
                      </>
                    ) : null}
                  </span>
                </li>
                <li className="flex gap-2">
                  <span className="font-mono text-accent-bright">2.</span>
                  <span>Open Genesis Compute Agent and enter your Genesis URL in the server field.</span>
                </li>
                <li className="flex gap-2">
                  <span className="font-mono text-accent-bright">3.</span>
                  <span>
                    Paste this single-use pairing code into the agent and click <strong>Connect</strong>.
                    The code is consumed by that single pairing.
                  </span>
                </li>
                <li className="flex gap-2">
                  <span className="font-mono text-accent-bright">4.</span>
                  <span>
                    Come back here and continue to the pairing check. The wizard waits until the agent
                    registers and sends a fresh heartbeat.
                  </span>
                </li>
              </ol>
            </div>

            {pairing ? (
              <div className="rounded-lg border border-line bg-canvas p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-[12px] font-medium text-ink">
                    Linux GPU server (rented or cloud)
                  </p>
                  <Button variant="secondary" size="sm" onClick={() => void copyLinuxCommand()}>
                    {commandCopied ? (
                      <Check size={12} aria-hidden="true" />
                    ) : (
                      <Copy size={12} aria-hidden="true" />
                    )}
                    {commandCopied ? 'Copied' : 'Copy Linux command'}
                  </Button>
                </div>
                <pre className="mt-2 overflow-x-auto whitespace-pre-wrap break-all font-mono text-[10.5px] leading-4 text-subtle">
                  {linuxCommand}
                </pre>
                <p className="mt-2 text-[11px] leading-4 text-faint">
                  Run it in the server terminal over SSH. Works on RunPod, Vast.ai, Lambda, Paperspace,
                  or any custom Linux GPU server. NVIDIA drivers must be installed by the provider.
                </p>
              </div>
            ) : null}

            {pairingError ? <Alert variant="error">{pairingError}</Alert> : null}
            {codeExpired ? (
              <Alert variant="warning">
                This code has expired and can no longer be used. Generate a new code to continue.
              </Alert>
            ) : null}

            <div className="flex flex-wrap justify-between gap-2 border-t border-line pt-4">
              <Button variant="secondary" onClick={handleClose} disabled={regenerating}>
                Close
              </Button>
              <Button
                onClick={() => setStep(3)}
                disabled={!pairing || codeExpired || regenerating}
              >
                Continue to pairing check
              </Button>
            </div>
          </>
        ) : null}

        {step === 3 ? (
          <>
            <div>
              <p className="eyebrow">Step 3 of 4</p>
              <h3 className="mt-1 text-[14px] font-semibold text-ink">Validate pairing</h3>
              <p className="mt-1 text-[12px] leading-5 text-muted">
                Waiting for the agent to use the pairing code once and register this device.
              </p>
            </div>

            <div className="rounded-lg border border-line bg-canvas p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  {workerRevoked ? (
                    <XCircle size={16} className="text-danger-bright" aria-hidden="true" />
                  ) : workerOnline ? (
                    <CheckCircle2 size={16} className="text-success-bright" aria-hidden="true" />
                  ) : (
                    <KeyRound size={16} className="text-accent-bright" aria-hidden="true" />
                  )}
                  <span className="text-[12.5px] font-medium text-ink">
                    {workerRevoked
                      ? 'Worker was revoked'
                      : workerOnline
                        ? 'Device paired and online'
                        : pairedOnce
                          ? 'Device paired - waiting for a fresh heartbeat'
                          : 'Waiting for the agent to pair'}
                  </span>
                </div>
                <Badge
                  tone={
                    workerRevoked ? 'danger' : workerOnline ? 'success' : pairedOnce ? 'warning' : 'outline'
                  }
                  dot
                >
                  {statusLabel}
                </Badge>
              </div>

              <dl className="mt-3 grid gap-x-4 gap-y-2 text-[11.5px] sm:grid-cols-2">
                <div>
                  <dt className="text-faint">Pairing code state</dt>
                  <dd className="mt-0.5 text-subtle">
                    {pairedOnce
                      ? 'Consumed - a pairing code cannot be reused after registration'
                      : codeExpired
                        ? 'Expired'
                        : pairing
                          ? `Unused - expires in ${formatRemaining(remainingMs)}`
                          : 'No active code'}
                  </dd>
                </div>
                <div>
                  <dt className="text-faint">Code expiry</dt>
                  <dd className="mt-0.5 font-mono text-[10.5px] text-subtle">
                    {pairing ? formatDateTime(pairing.expiresAt) : '-'}
                  </dd>
                </div>
                <div>
                  <dt className="text-faint">Worker identity</dt>
                  <dd className="mt-0.5 break-all font-mono text-[10.5px] text-subtle">
                    {worker?.id ?? workerId ?? '-'}
                  </dd>
                </div>
                <div>
                  <dt className="text-faint">Last heartbeat</dt>
                  <dd className="mt-0.5 text-subtle">
                    {worker?.last_heartbeat_at ? formatDateTime(worker.last_heartbeat_at) : 'Never'}
                  </dd>
                </div>
              </dl>
            </div>

            {workerRevoked ? (
              <Alert variant="error">
                This worker has been revoked. Pairing codes are rejected for revoked workers. Close
                this wizard and create a new worker.
              </Alert>
            ) : pairedOnce && !workerOnline ? (
              <Alert variant="warning">
                The device registered, but its heartbeat is not fresh right now. Make sure the Compute
                Agent is still running on that computer and connected to the same Genesis URL.
              </Alert>
            ) : !pairedOnce && codeExpired ? (
              <Alert variant="warning">
                The pairing code expired before the device paired. Generate a new code and enter it in
                the agent.
              </Alert>
            ) : !pairedOnce ? (
              <Alert variant="info">
                Pairing codes are single-use. If the agent says the code expired or is invalid
                immediately, make sure you pasted a Workers code (gcg_wkr_enroll_...), not a GPU
                Watcher code (gcg_pair_...). Check that the Genesis URL is correct, then generate a
                new Workers code if needed.
              </Alert>
            ) : null}

            {pollError ? <Alert variant="error">{pollError}</Alert> : null}
            {pairingError ? <Alert variant="error">{pairingError}</Alert> : null}

            {!workerOnline ? (
              <div className="flex flex-wrap items-center gap-2 rounded-md border border-line bg-canvas px-3 py-2.5">
                {pairing && !pairedOnce ? (
                  <>
                    <code className="break-all font-mono text-[12px] font-medium text-accent-bright">
                      {pairing.code}
                    </code>
                    <Button variant="secondary" size="sm" onClick={() => void copyCode()}>
                      {copied ? <Check size={12} aria-hidden="true" /> : <Copy size={12} aria-hidden="true" />}
                      {copied ? 'Copied' : 'Copy'}
                    </Button>
                  </>
                ) : (
                  <span className="text-[11.5px] text-muted">
                    {workerRevoked
                      ? 'Pairing is unavailable for a revoked worker.'
                      : 'A new pairing code can be generated while this worker is pending or offline.'}
                  </span>
                )}
                {!workerRevoked ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => void regenerateCode()}
                    loading={regenerating}
                  >
                    <RefreshCw size={12} aria-hidden="true" />
                    New code
                  </Button>
                ) : null}
              </div>
            ) : null}

            <div className="flex flex-wrap justify-between gap-2 border-t border-line pt-4">
              <div className="flex flex-wrap gap-2">
                <Button variant="secondary" onClick={() => setStep(2)} disabled={regenerating}>
                  Back to code
                </Button>
                <Button variant="ghost" onClick={() => void refreshWorker()}>
                  <RefreshCw size={13} aria-hidden="true" />
                  Refresh status
                </Button>
              </div>
              <Button onClick={() => setStep(4)} disabled={!workerOnline}>
                Continue to verification
              </Button>
            </div>
          </>
        ) : null}

        {step === 4 ? (
          <>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <p className="eyebrow">Step 4 of 4</p>
                <h3 className="mt-1 text-[14px] font-semibold text-ink">
                  Hardware, software, and connection verification
                </h3>
                <p className="mt-1 text-[12px] leading-5 text-muted">
                  These values are reported by the agent on the other computer. Nothing is invented;
                  unavailable values stay marked as not reported.
                </p>
              </div>
              <Button variant="secondary" size="sm" onClick={() => void refreshWorker()}>
                <RefreshCw size={13} aria-hidden="true" />
                Refresh
              </Button>
            </div>

            {workerRevoked ? (
              <Alert variant="error">
                This worker was revoked, so verification cannot continue. Close the wizard and create a
                new worker.
              </Alert>
            ) : null}

            {!worker ? (
              <p className="text-[12px] text-faint">Loading reported hardware...</p>
            ) : (
              <div className="space-y-3">
                <div className="rounded-lg border border-line bg-canvas p-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <Wifi size={15} className={workerOnline ? 'text-success-bright' : 'text-warning-bright'} aria-hidden="true" />
                    <h4 className="text-[12.5px] font-medium text-ink">Connection</h4>
                    <Badge tone={workerOnline ? 'success' : 'warning'} dot>
                      {worker.connection_status}
                    </Badge>
                    {worker.heartbeat_fresh ? (
                      <Badge tone="success">fresh heartbeat</Badge>
                    ) : (
                      <Badge tone="warning">stale heartbeat</Badge>
                    )}
                  </div>
                  <dl className="mt-2 grid gap-x-4 gap-y-2 sm:grid-cols-2">
                    <VerificationRow
                      ok={workerOnline}
                      label="Agent connected"
                      value={workerOnline ? 'Connected and sending heartbeats' : 'Not currently connected'}
                    />
                    <VerificationRow
                      ok={Boolean(worker.last_heartbeat_at)}
                      label="Last heartbeat"
                      value={worker.last_heartbeat_at ? formatDateTime(worker.last_heartbeat_at) : 'Never'}
                    />
                  </dl>
                </div>

                <div className="grid gap-3 lg:grid-cols-2">
                  <div className="rounded-lg border border-line bg-canvas p-4">
                    <div className="flex items-center gap-2">
                      <Cpu size={15} className="text-accent-bright" aria-hidden="true" />
                      <h4 className="text-[12.5px] font-medium text-ink">CPU, RAM, and operating system</h4>
                    </div>
                    <dl className="mt-2">
                      <VerificationRow
                        ok={Boolean(hardware?.cpu_model)}
                        label="CPU"
                        value={
                          hardware?.cpu_model
                            ? `${hardware.cpu_model} (${hardware.cpu_count ?? '?'} logical threads)`
                            : 'Not reported'
                        }
                      />
                      <VerificationRow
                        ok={Boolean(hardware?.ram_total_mb)}
                        label="Memory"
                        value={formatMb(hardware?.ram_total_mb)}
                      />
                      <VerificationRow
                        ok={Boolean(hardware?.os_name)}
                        label="Operating system"
                        value={
                          hardware?.os_name
                            ? `${hardware.os_name} ${hardware.os_version ?? ''} - ${hardware.architecture ?? 'unknown architecture'}`
                            : 'Not reported'
                        }
                      />
                      <VerificationRow
                        ok={Boolean(worker.capabilities.worker_version)}
                        label="Agent version"
                        value={worker.capabilities.worker_version ?? 'Not reported'}
                      />
                    </dl>
                  </div>

                  <div className="rounded-lg border border-line bg-canvas p-4">
                    <div className="flex items-center gap-2">
                      <Laptop size={15} className="text-accent-bright" aria-hidden="true" />
                      <h4 className="text-[12.5px] font-medium text-ink">GPU, CUDA, and PyTorch</h4>
                    </div>
                    <dl className="mt-2">
                      <VerificationRow
                        ok={hasGpu}
                        label="GPU detection"
                        value={
                          hasGpu
                            ? (hardware?.gpus ?? [])
                                .map(
                                  (gpu) =>
                                    `#${gpu.index} ${gpu.name} - ${formatMb(gpu.memory_total_mb)}${
                                      gpu.driver_version ? ` - driver ${gpu.driver_version}` : ''
                                    }`,
                                )
                                .join('; ')
                            : 'No GPU reported (CPU-only detected)'
                        }
                      />
                      <VerificationRow
                        ok={Boolean(hardware?.cuda_available)}
                        label="CUDA verification"
                        value={
                          hardware?.cuda_available
                            ? `Available${hardware.cuda_version ? ` - CUDA ${hardware.cuda_version}` : ''}`
                            : 'Not verified / unavailable'
                        }
                      />
                      <VerificationRow
                        ok={Boolean(hardware?.torch_installed)}
                        label="PyTorch"
                        value={
                          hardware?.torch_installed
                            ? hardware.torch_version ?? 'Installed'
                            : 'Not detected'
                        }
                      />
                    </dl>
                  </div>
                </div>

                <div className="rounded-lg border border-line bg-canvas p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h4 className="text-[12.5px] font-medium text-ink">Send a quick isolated hardware test</h4>
                      <p className="mt-0.5 text-[11.5px] leading-4 text-faint">
                        Optional. The agent runs an allowlisted hardware test inside its isolated job
                        workspace and reports the verified result.
                      </p>
                    </div>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => void startVerificationTest()}
                      loading={startingTest}
                      disabled={!workerOnline || workerRevoked}
                    >
                      Run hardware test
                    </Button>
                  </div>
                  {verificationError ? (
                    <Alert variant="error" className="mt-3">
                      {verificationError}
                    </Alert>
                  ) : null}
                  {verificationJob ? (
                    <div className="mt-3 rounded-md border border-line bg-surface px-3 py-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-[12px] text-subtle">
                          {verificationJob.kind.replace('_', ' ')} - step {verificationJob.progress}%
                        </span>
                        <Badge
                          tone={
                            verificationJob.status === 'completed'
                              ? 'success'
                              : verificationJob.status === 'failed'
                                ? 'danger'
                                : verificationJob.status === 'cancelled'
                                  ? 'warning'
                                  : 'accent'
                          }
                          dot
                        >
                          {verificationJob.status}
                        </Badge>
                      </div>
                      <p className="mt-1 text-[11.5px] text-muted">
                        {verificationJob.error_message ??
                          verificationJob.progress_message ??
                          (verificationJob.status === 'queued'
                            ? 'Waiting for the agent to pick up the job.'
                            : '')}
                      </p>
                      {verificationJob.result ? (
                        <pre className="mt-2 max-h-[180px] overflow-auto rounded border border-line bg-canvas px-2.5 py-2 font-mono text-[10.5px] text-muted">
                          {JSON.stringify(verificationJob.result, null, 2)}
                        </pre>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              </div>
            )}

            {pollError ? <Alert variant="error">{pollError}</Alert> : null}

            <div className="flex flex-wrap justify-between gap-2 border-t border-line pt-4">
              <Button variant="secondary" onClick={() => setStep(3)}>
                Back
              </Button>
              <Button onClick={handleClose}>
                {workerOnline ? 'Done - worker ready' : 'Finish later'}
              </Button>
            </div>
          </>
        ) : null}
      </div>
    </Modal>
  );
}
