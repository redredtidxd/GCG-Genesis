import type { ReactNode } from 'react';
import {
  Check,
  CheckCircle2,
  Clock,
  Copy,
  Cpu,
  Download,
  FileText,
  KeyRound,
  Lock,
  Monitor,
  RefreshCw,
  Send,
  ShieldCheck,
  Square,
  Wifi,
  WifiOff,
} from 'lucide-react';

import { cn } from '@/lib/cn';
import type { TutorialVisualKey } from '@/lib/tutorial';

function VisualFrame({
  title,
  children,
  note,
}: {
  title: string;
  children: ReactNode;
  note?: string;
}) {
  return (
    <figure className="rounded-lg border border-line bg-canvas p-4">
      <figcaption className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">
        Visual guide - {title}
      </figcaption>
      <div className="mt-3">{children}</div>
      {note ? (
        <p className="mt-3 flex items-start gap-1.5 border-t border-line pt-2.5 text-[11.5px] leading-4 text-muted">
          <ShieldCheck size={13} className="mt-0.5 shrink-0 text-success-bright" aria-hidden="true" />
          <span>{note}</span>
        </p>
      ) : null}
    </figure>
  );
}

function MockChip({
  children,
  highlight = false,
  tone = 'neutral',
}: {
  children: ReactNode;
  highlight?: boolean;
  tone?: 'neutral' | 'accent' | 'success' | 'warning' | 'danger';
}) {
  const tones = {
    neutral: 'border-line bg-surface text-muted',
    accent: 'border-accent/50 bg-accent-soft text-accent-bright',
    success: 'border-success/40 bg-success-soft text-success-bright',
    warning: 'border-warning/40 bg-warning-soft text-warning-bright',
    danger: 'border-danger/40 bg-danger-soft text-danger-bright',
  } as const;
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-[11px] font-medium',
        tones[tone],
        highlight && 'ring-2 ring-accent/50 ring-offset-2 ring-offset-canvas',
      )}
    >
      {children}
    </span>
  );
}

function StepBubble({ n }: { n: number }) {
  return (
    <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-accent text-[10px] font-semibold text-accent-ink">
      {n}
    </span>
  );
}

function Arrow({ label }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-accent-bright" aria-hidden={!label}>
      <svg width="42" height="16" viewBox="0 0 42 16" fill="none" aria-hidden="true">
        <path
          d="M2 8h34M30 3l6 5-6 5"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeDasharray="3 3"
        />
      </svg>
      {label ? <span className="text-[10.5px] italic text-muted">{label}</span> : null}
    </span>
  );
}

function Callout({
  n,
  title,
  children,
}: {
  n: number;
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="flex items-start gap-2 rounded-md border border-line bg-surface px-3 py-2">
      <StepBubble n={n} />
      <div className="min-w-0">
        <p className="text-[11.5px] font-medium text-ink">{title}</p>
        {children ? <p className="mt-0.5 text-[11px] leading-4 text-muted">{children}</p> : null}
      </div>
    </div>
  );
}

function WorkersOverviewVisual() {
  return (
    <VisualFrame title="Workers page" note="Everything for your computers lives on one page: Add Worker, compatibility checks, and official downloads.">
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2 rounded-md border border-line bg-surface px-3 py-2">
          <span className="rounded bg-raised px-2 py-1 text-[10.5px] font-medium text-subtle">Workers</span>
          <Arrow label="open" />
          <MockChip highlight>
            <Monitor size={12} aria-hidden="true" />
            Add Worker
          </MockChip>
          <MockChip>
            <Download size={12} aria-hidden="true" />
            Download agent
          </MockChip>
          <MockChip>
            <ShieldCheck size={12} aria-hidden="true" />
            Compatibility
          </MockChip>
        </div>
        <div className="grid gap-2 sm:grid-cols-3">
          <Callout n={1} title="Add Worker">
            Creates the worker and shows a temporary single-use pairing code.
          </Callout>
          <Callout n={2} title="Workers list">
            Shows each computer, its heartbeat, CPU, RAM, GPU, and current task.
          </Callout>
          <Callout n={3} title="Compatibility">
            Checks RAM, VRAM, PyTorch, and CUDA before training.
          </Callout>
        </div>
      </div>
    </VisualFrame>
  );
}

function SharedInfoVisual() {
  return (
    <VisualFrame
      title="What your computer shares"
      note="The agent only sends the hardware, runtime, heartbeat, and job data listed here. It has no shell, file browser, or access to your personal files."
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-md border border-success/30 bg-success-soft/40 p-3">
          <p className="flex items-center gap-1.5 text-[11.5px] font-semibold text-success-bright">
            <CheckCircle2 size={13} aria-hidden="true" />
            Shared with your Genesis workspace
          </p>
          <ul className="mt-2 space-y-1 text-[11px] leading-4 text-subtle">
            <li>CPU model, logical thread count, and architecture</li>
            <li>Total and available RAM and disk space</li>
            <li>GPU name, VRAM, driver, CUDA capability, and utilization</li>
            <li>Python, PyTorch, and CUDA verification status</li>
            <li>Agent version, connection heartbeat, and job progress/results</li>
          </ul>
        </div>
        <div className="rounded-md border border-line bg-surface p-3">
          <p className="flex items-center gap-1.5 text-[11.5px] font-semibold text-ink">
            <Lock size={13} className="text-muted" aria-hidden="true" />
            Never shared or allowed
          </p>
          <ul className="mt-2 space-y-1 text-[11px] leading-4 text-muted">
            <li>Personal files, documents, photos, or browser data</li>
            <li>Passwords, saved secrets, or other accounts</li>
            <li>Arbitrary shell commands or remote desktop control</li>
            <li>Any job you did not explicitly authorize from your workspace</li>
            <li>Other users&apos; workspaces, jobs, or worker settings</li>
          </ul>
        </div>
      </div>
    </VisualFrame>
  );
}

function DownloadAgentVisual() {
  return (
    <VisualFrame title="Download Official Agent" note="Only download the agent from your own Genesis page or the official GitHub Release page listed there.">
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <MockChip highlight>
            <Monitor size={12} aria-hidden="true" />
            Windows 10/11 x64
          </MockChip>
          <MockChip>
            <Monitor size={12} aria-hidden="true" />
            Linux x86_64
          </MockChip>
          <Arrow label="choose your OS" />
        </div>
        <div className="rounded-md border border-line bg-surface p-3">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p className="text-[11.5px] font-medium text-ink">Windows installer (.exe)</p>
              <p className="mt-0.5 font-mono text-[10px] text-faint">
                GenesisComputeAgent-1.0.0-windows-x64-setup.exe
              </p>
            </div>
            <MockChip tone="accent" highlight>
              <Download size={12} aria-hidden="true" />
              Download
            </MockChip>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <MockChip tone="success">
              <Check size={11} aria-hidden="true" />
              SHA-256 checksum shown
            </MockChip>
            <Arrow />
            <span className="text-[11px] text-muted">Requirements and install steps are listed under the download.</span>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Callout n={1} title="Choose Windows or Linux">
            Pick the computer type you are connecting.
          </Callout>
          <Callout n={2} title="Download and verify">
            Copy the SHA-256 checksum and compare it with the downloaded file.
          </Callout>
          <Callout n={3} title="Install normally">
            Run the installer or extract the portable ZIP. The agent does not enable Windows auto-start.
          </Callout>
        </div>
      </div>
    </VisualFrame>
  );
}

function AddWorkerVisual() {
  return (
    <VisualFrame title="Add Worker wizard" note="Step 1 only creates the worker identity. Your computer is not connected until the pairing code is used.">
      <div className="space-y-3">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <MockChip tone="accent" highlight>
            1. Worker identity
          </MockChip>
          <MockChip>2. Pairing code</MockChip>
          <MockChip>3. Device pairing</MockChip>
          <MockChip>4. Verification</MockChip>
        </div>
        <div className="grid gap-2 sm:grid-cols-3">
          <div className="rounded-md border border-accent/40 bg-surface px-3 py-2">
            <p className="text-[10px] uppercase tracking-[0.08em] text-faint">Worker name</p>
            <p className="mt-1 font-mono text-[11.5px] text-ink">office-pc</p>
          </div>
          <div className="rounded-md border border-line bg-surface px-3 py-2">
            <p className="text-[10px] uppercase tracking-[0.08em] text-faint">Description (optional)</p>
            <p className="mt-1 text-[11px] text-muted">Office desktop, RTX GPU</p>
          </div>
          <div className="rounded-md border border-line bg-surface px-3 py-2">
            <p className="text-[10px] uppercase tracking-[0.08em] text-faint">Type &amp; tags</p>
            <p className="mt-1 text-[11px] text-muted">Local computer · rtx-4060</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Arrow label="then click" />
          <MockChip tone="accent" highlight>
            Create worker and generate code
          </MockChip>
          <Arrow label="opens" />
          <MockChip>
            <KeyRound size={12} aria-hidden="true" />
            Step 2: temporary code
          </MockChip>
        </div>
      </div>
    </VisualFrame>
  );
}

function PairingCodeVisual() {
  return (
    <VisualFrame title="Step 2 - single-use pairing code" note="The code is shown only once and expires automatically. No permanent worker credential is ever shown in Genesis.">
      <div className="space-y-3">
        <div className="rounded-md border border-accent/40 bg-surface p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p className="font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">
                Single-use pairing code
              </p>
              <p className="mt-1 font-mono text-[15px] font-semibold tracking-[0.06em] text-accent-bright">
                GEN-7K2P-9QMX
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <MockChip highlight>
                <Copy size={12} aria-hidden="true" />
                Copy code
              </MockChip>
              <MockChip>
                <RefreshCw size={12} aria-hidden="true" />
                Regenerate
              </MockChip>
            </div>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <MockChip tone="warning">
              <Clock size={11} aria-hidden="true" />
              Expires in 09:41
            </MockChip>
            <MockChip>Works once</MockChip>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Arrow label="copy" />
          <span className="text-[11px] text-muted">Switch to the other computer</span>
          <Arrow label="paste" />
          <MockChip tone="accent" highlight>
            Genesis Compute Agent -&gt; Pairing code
          </MockChip>
        </div>
      </div>
    </VisualFrame>
  );
}

function AgentConnectVisual() {
  return (
    <VisualFrame title="Agent window - enter URL and code" note="Use the Genesis URL you normally open in your browser. The pairing code is consumed on the first successful Connect.">
      <div className="space-y-3">
        <div className="rounded-md border border-line bg-surface p-3">
          <div className="flex items-center justify-between border-b border-line pb-2">
            <span className="text-[11.5px] font-medium text-ink">Genesis Compute Agent</span>
            <MockChip tone="success">
              <Wifi size={11} aria-hidden="true" />
              Ready to pair
            </MockChip>
          </div>
          <div className="mt-3 space-y-2">
            <div className="rounded-md border border-line bg-canvas px-3 py-2">
              <p className="text-[10px] uppercase tracking-[0.08em] text-faint">Genesis URL</p>
              <p className="mt-0.5 font-mono text-[11.5px] text-ink">https://genesis.example.com</p>
            </div>
            <div className="rounded-md border border-accent/40 bg-canvas px-3 py-2 ring-2 ring-accent/40">
              <p className="text-[10px] uppercase tracking-[0.08em] text-faint">Pairing code (one-time)</p>
              <p className="mt-0.5 font-mono text-[11.5px] text-accent-bright">GEN-7K2P-9QMX</p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <MockChip tone="accent" highlight>
                <Wifi size={12} aria-hidden="true" />
                Connect
              </MockChip>
              <Arrow label="registers device" />
              <span className="text-[11px] text-muted">Genesis marks it paired and online</span>
            </div>
          </div>
        </div>
        <div className="grid gap-2 sm:grid-cols-2">
          <Callout n={1} title="Enter your Genesis URL">
            The same address you use to open Genesis in your browser.
          </Callout>
          <Callout n={2} title="Paste the code and press Connect">
            The code is single-use. If it expired, click Regenerate in the wizard.
          </Callout>
        </div>
      </div>
    </VisualFrame>
  );
}

function VerifyHardwareVisual() {
  return (
    <VisualFrame title="Step 4 - verify hardware and connection" note="Missing values are never invented. A detected GPU is not marked available until CUDA is verified.">
      <div className="space-y-3">
        <div className="grid gap-2 sm:grid-cols-3">
          <div className="rounded-md border border-success/30 bg-success-soft/40 px-3 py-2.5">
            <p className="flex items-center gap-1.5 text-[11px] font-medium text-success-bright">
              <CheckCircle2 size={12} aria-hidden="true" />
              Connection verified
            </p>
            <p className="mt-1 text-[10.5px] text-muted">Fresh heartbeat received</p>
          </div>
          <div className="rounded-md border border-line bg-surface px-3 py-2.5">
            <p className="flex items-center gap-1.5 text-[11px] font-medium text-ink">
              <Cpu size={12} aria-hidden="true" />
              CPU, RAM, OS
            </p>
            <p className="mt-1 text-[10.5px] text-muted">Model, threads, memory, architecture</p>
          </div>
          <div className="rounded-md border border-warning/40 bg-warning-soft/40 px-3 py-2.5">
            <p className="text-[11px] font-medium text-warning-bright">GPU / CUDA / PyTorch</p>
            <p className="mt-1 text-[10.5px] text-muted">
              Shows driver, VRAM, CUDA status, and PyTorch version when reported
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <MockChip tone="accent" highlight>
            <RefreshCw size={12} aria-hidden="true" />
            Run hardware test
          </MockChip>
          <Arrow label="isolated job" />
          <MockChip tone="success">
            <Check size={11} aria-hidden="true" />
            test_passed: true
          </MockChip>
          <Arrow />
          <MockChip tone="accent">Done - worker ready</MockChip>
        </div>
      </div>
    </VisualFrame>
  );
}

function SendJobVisual() {
  return (
    <VisualFrame title="Remote agent jobs" note="The agent runs only allowlisted jobs you send. Nothing starts when the worker connects.">
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <MockChip>Hardware test</MockChip>
          <MockChip highlight>Training smoke test</MockChip>
          <MockChip>Device: Auto</MockChip>
          <Arrow label="click" />
          <MockChip tone="accent" highlight>
            <Send size={12} aria-hidden="true" />
            Send job
          </MockChip>
        </div>
        <div className="rounded-md border border-line bg-surface p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[11px] font-medium text-ink">Training smoke test</span>
            <div className="flex items-center gap-2">
              <MockChip tone="warning">queued</MockChip>
              <Arrow />
              <MockChip tone="accent">running</MockChip>
              <Arrow />
              <MockChip tone="success">completed</MockChip>
            </div>
          </div>
          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-raised">
            <div className="h-full w-[72%] rounded-full bg-accent" />
          </div>
          <p className="mt-1 text-[10.5px] text-muted">
            Progress message from the agent appears here. Result JSON is shown when done.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <MockChip>
            <Square size={11} aria-hidden="true" />
            Cancel / Request cancel
          </MockChip>
          <span className="text-[11px] text-muted">
            Cancellation is checked by the agent at safe boundaries and recorded in job history.
          </span>
        </div>
      </div>
    </VisualFrame>
  );
}

function UpdateAgentVisual() {
  return (
    <VisualFrame title="Verified updates" note="The agent verifies SHA-256 against the release manifest and never executes an installer on its own.">
      <div className="flex flex-wrap items-center gap-2">
        <MockChip highlight>
          <RefreshCw size={12} aria-hidden="true" />
          Check for updates
        </MockChip>
        <Arrow label="manifest" />
        <MockChip>Current 1.0.0 -&gt; New 1.0.1</MockChip>
        <Arrow label="download" />
        <MockChip tone="success">
          <ShieldCheck size={12} aria-hidden="true" />
          SHA-256 verified
        </MockChip>
        <Arrow label="saved" />
        <MockChip>
          <FileText size={12} aria-hidden="true" />
          updates folder
        </MockChip>
      </div>
      <div className="mt-3 rounded-md border border-line bg-surface px-3 py-2 text-[11px] leading-4 text-muted">
        The agent stops there. Close it and open the verified installer or package yourself. An update
        that fails verification is discarded and reported as an error.
      </div>
    </VisualFrame>
  );
}

function DisconnectVisual() {
  return (
    <VisualFrame title="Disconnect, pause, stop, or revoke" note="Use Pause or Stop to temporarily stop contributing, or Revoke in Genesis to invalidate credentials immediately.">
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-md border border-line bg-surface p-3">
          <p className="flex items-center gap-1.5 text-[11.5px] font-medium text-ink">
            <Monitor size={13} aria-hidden="true" />
            On the computer (agent window)
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            <MockChip>Disconnect</MockChip>
            <MockChip>Pause jobs</MockChip>
            <MockChip>Stop current job</MockChip>
            <MockChip>Stop background agent</MockChip>
          </div>
          <p className="mt-2 text-[10.5px] leading-4 text-muted">
            The GPU is freed and Genesis marks the worker offline after its heartbeat expires.
          </p>
        </div>
        <div className="rounded-md border border-line bg-surface p-3">
          <p className="flex items-center gap-1.5 text-[11.5px] font-medium text-ink">
            <WifiOff size={13} aria-hidden="true" />
            In Genesis (Workers page)
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            <MockChip>Disable</MockChip>
            <MockChip>Drain</MockChip>
            <MockChip tone="danger" highlight>
              Revoke
            </MockChip>
            <MockChip>New pairing code</MockChip>
          </div>
          <p className="mt-2 text-[10.5px] leading-4 text-muted">
            Revoke invalidates all credentials and refuses pairing codes. Reconnecting needs a new
            worker and a new single-use code.
          </p>
        </div>
      </div>
    </VisualFrame>
  );
}

function CompatibilityVisual() {
  return (
    <VisualFrame title="Worker compatibility" note="Compatibility is advisory and owner-scoped. A compatible worker never starts a job automatically.">
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <MockChip>Min RAM 4096 MB</MockChip>
          <MockChip>Min VRAM 0 MB</MockChip>
          <MockChip tone="accent" highlight>
            <Check size={11} aria-hidden="true" />
            Require PyTorch
          </MockChip>
          <MockChip>Require verified CUDA</MockChip>
          <Arrow label="apply" />
        </div>
        <div className="rounded-md border border-line bg-surface px-3 py-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[11.5px] font-medium text-ink">office-pc</span>
            <div className="flex flex-wrap gap-1.5">
              <MockChip tone="success">online</MockChip>
              <MockChip tone="success">compatible</MockChip>
            </div>
          </div>
          <p className="mt-1 text-[10.5px] text-muted">
            CPU 20 threads · RAM 32549 MB · GPU 1 · CUDA verified · PyTorch 2.x
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Arrow label="then in Training Center" />
          <MockChip tone="accent" highlight>
            Start training
          </MockChip>
          <span className="text-[11px] text-muted">
            Only you can start the job; the worker must be online and compatible.
          </span>
        </div>
      </div>
    </VisualFrame>
  );
}

export function TutorialVisual({ visual }: { visual: TutorialVisualKey }) {
  switch (visual) {
    case 'workers-overview':
      return <WorkersOverviewVisual />;
    case 'shared-info':
      return <SharedInfoVisual />;
    case 'download-agent':
      return <DownloadAgentVisual />;
    case 'add-worker':
      return <AddWorkerVisual />;
    case 'pairing-code':
      return <PairingCodeVisual />;
    case 'agent-connect':
      return <AgentConnectVisual />;
    case 'verify-hardware':
      return <VerifyHardwareVisual />;
    case 'send-job':
      return <SendJobVisual />;
    case 'update-agent':
      return <UpdateAgentVisual />;
    case 'disconnect':
      return <DisconnectVisual />;
    case 'compatibility':
      return <CompatibilityVisual />;
    default:
      return null;
  }
}
