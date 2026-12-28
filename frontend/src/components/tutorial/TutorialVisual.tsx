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
  MousePointerClick,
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

interface AppPageSpec {
  title: string;
  crumb?: string;
  action?: string;
  fields?: string[];
  panels: Array<{ title: string; rows?: string[]; chips?: string[] }>;
  callouts: Array<[string, string]>;
  note?: string;
}

const APP_PAGE_VISUALS: Partial<Record<TutorialVisualKey, AppPageSpec>> = {
  'app-overview': {
    title: 'Overview',
    action: 'New project',
    panels: [
      {
        title: 'Workspace counts',
        chips: ['Projects', 'Models', 'Datasets', 'Active jobs', 'Compute', 'Checkpoints'],
      },
      { title: 'Recent projects', rows: ['uNexus v0.2 · active', 'Open Studio project · active'] },
      { title: 'Compute and activity', rows: ['GPU Watcher environments', 'Active training jobs'] },
    ],
    callouts: [
      ['Sidebar', 'Workspace, Develop, Operate, and Learn groups.'],
      ['Overview stats', 'Real counts from stored platform data.'],
      ['Context help', 'Links to the tutorial lessons for this page.'],
    ],
    note: 'The Overview is the home base; every stat comes from stored rows and reported hardware.',
  },
  'sidebar-navigation': {
    title: 'Main navigation',
    action: 'Guided Tutorial',
    panels: [
      {
        title: 'Workspace and Develop',
        rows: ['Overview · Projects', 'Model Studio · Dataset Manager · Tokenizers', 'Training Center · Import Manager · Google Drive · uNexus Project'],
      },
      {
        title: 'Operate and Learn',
        rows: ['Experiments · Evaluations · Checkpoints · Workers', 'Scheduler · GPU Watcher · Notifications · Setup & System', 'Guided Tutorial · Help Center'],
      },
    ],
    callouts: [
      ['Groups', 'Each sidebar label groups related pages.'],
      ['Live status', 'Core API indicator shows browser-to-API reachability.'],
      ['Account', 'Settings and Sign out live in the account menu.'],
    ],
  },
  'projects-list': {
    title: 'Projects',
    action: 'New project',
    panels: [
      { title: 'uNexus v0.2', chips: ['active', 'pretraining', 'Open project'] },
      { title: 'Studio research', chips: ['active', 'experimental', 'Open project'] },
      { title: 'Archived project', chips: ['archived', 'Restore'] },
    ],
    callouts: [
      ['Open project', 'Opens the project detail with its models and datasets.'],
      ['New project', 'Always available from the page header.'],
      ['Archive first', 'Delete is permanent and requires typing the identifier.'],
    ],
  },
  'new-project-form': {
    title: 'New project dialog',
    action: 'Create project',
    fields: ['Project name', 'Identifier', 'Objective', 'Description'],
    panels: [
      {
        title: 'Form fields',
        rows: [
          'Name: uNexus v0.2',
          'Identifier: unexus-v02',
          'Objective: pretraining',
          'Description (optional)',
        ],
      },
    ],
    callouts: [
      ['Name', 'Free text, 2 to 80 characters.'],
      ['Identifier', 'Lowercase letters, numbers, single hyphens. Permanent.'],
      ['Objective', 'pretraining, fine tuning, continued pretraining, or experimental.'],
    ],
  },
  'model-studio': {
    title: 'Model Studio',
    action: 'New model',
    panels: [
      { title: 'Models', chips: ['uNexus v0.2 · U-Series', 'uNexus baseline · U-Series'] },
      { title: 'Model filters', rows: ['Search, project, series, status', 'Import config (genesis.model.v1)'] },
    ],
    callouts: [
      ['New model', 'Registers a family inside a project.'],
      ['Import config', 'Imports a genesis.model.v1 file safely.'],
      ['Model rows', 'Open a model to manage its versions.'],
    ],
  },
  'new-model-form': {
    title: 'New model dialog',
    action: 'Create model',
    fields: ['Project', 'Model name', 'Identifier', 'Series', 'Description'],
    panels: [
      {
        title: 'Registry fields',
        rows: [
          'Project: uNexus v0.2',
          'Model name: uNexus v0.2',
          'Identifier: unexus-v02',
          'Series: U-Series',
          'Description (optional)',
        ],
      },
    ],
    callouts: [
      ['Project', 'Every model belongs to one project.'],
      ['Identifier', 'Unique inside the project; used in URLs and exports.'],
      ['Series', 'U-Series, D-Series, N-Series, or Custom label only.'],
    ],
  },
  'new-version-form': {
    title: 'New version dialog',
    action: 'Register version',
    fields: ['Version label', 'Hidden size', 'Layers', 'Attention heads', 'Feed-forward size', 'Context length', 'Tokenizer kind', 'Vocabulary size'],
    panels: [
      {
        title: 'Architecture',
        rows: [
          'Version: v0.1',
          'Layers / hidden size / heads',
          'Context length: 2048',
          'Positional encoding: RoPE',
          'Normalization: RMSNorm · Activation: SwiGLU',
        ],
      },
      { title: 'Parameter estimate', rows: ['Embeddings', 'Attention', 'Feed-forward', 'Output head'] },
    ],
    callouts: [
      ['Version label', 'Immutable. Suggested from the newest version.'],
      ['Architecture', 'Heads must divide hidden size evenly.'],
      ['Register version', 'Stores the validated config and computes parameters.'],
    ],
    note: 'A version is never edited. Register a new version to change the architecture.',
  },
  'model-version-detail': {
    title: 'Model detail · version',
    action: 'Link tokenizer',
    panels: [
      { title: 'Version specification', rows: ['Architecture table', 'Parameter breakdown', 'Tokenizer metadata'] },
      { title: 'Tokenizer panel', chips: ['Ready tokenizer v0.1', 'Link tokenizer / Change tokenizer'] },
      { title: 'Actions', chips: ['Export JSON', 'Archive model'] },
    ],
    callouts: [
      ['Versions', 'Immutable list with parameter counts.'],
      ['Link tokenizer', 'Algorithm and actual vocabulary size must match.'],
      ['Export', 'Downloads a genesis.model.v1 file.'],
    ],
  },
  'new-dataset-form': {
    title: 'New dataset dialog',
    action: 'Create dataset',
    fields: ['Project', 'Dataset name', 'Identifier', 'Description'],
    panels: [
      {
        title: 'Collection fields',
        rows: [
          'Project: uNexus v0.2',
          'Dataset name: uNexus pretraining corpus',
          'Identifier: unexus-pretraining-corpus',
          'Description (optional)',
        ],
      },
    ],
    callouts: [
      ['Project', 'Datasets live inside one project.'],
      ['Identifier', 'Lowercase slug, unique inside the project.'],
      ['Create dataset', 'Then import the first immutable version.'],
    ],
  },
  'import-dataset-form': {
    title: 'Import dataset version',
    action: 'Import version',
    fields: ['Source file', 'Version label', 'Text field', 'Notes'],
    panels: [
      {
        title: 'Supported input',
        rows: [
          'corpus.txt · UTF-8 · .txt .jsonl .ndjson .csv .json',
          'Version: v0.1',
          'Text field: text (CSV / JSON)',
          'Limits: 25 MB per file, 50,000 records',
        ],
      },
    ],
    callouts: [
      ['Source file', 'Stored unchanged by SHA-256; duplicates reuse the artifact.'],
      ['Version label', 'Immutable version inside the dataset collection.'],
      ['Import version', 'Parses real rows and reports empty, malformed, duplicate counts.'],
    ],
  },
  'dataset-version-overview': {
    title: 'Dataset version',
    action: 'Import version',
    panels: [
      { title: 'Version stats', chips: ['Records', 'Unique', 'Duplicates', 'Empty rows', 'Malformed rows'] },
      { title: 'Samples panel', rows: ['Search text', 'Filter by split', 'Only duplicates'] },
      { title: 'Issues', rows: ['Up to 20 example malformed rows with line numbers'] },
    ],
    callouts: [
      ['Stats', 'Counts come from real parsing and checks.'],
      ['Samples', 'Read parsed records before training.'],
      ['Issues', 'Fix the source and import a new version; old versions never change.'],
    ],
  },
  'dataset-split': {
    title: 'Dataset split panel',
    action: 'Create split',
    fields: ['Seed', 'Train %', 'Validation %', 'Test %'],
    panels: [
      {
        title: 'Split settings',
        rows: ['Seed: 42', 'Train %: 90 · Validation %: 5 · Test %: 5', 'Algorithm: sha256-bucket-v1'],
      },
      { title: 'Manifest', rows: ['Seed, ratios, source hash, counts per split'] },
    ],
    callouts: [
      ['Ratios', 'Train + Validation + Test must equal 100.'],
      ['Create split', 'Replaces the previous split for this version.'],
      ['Duplicates excluded', 'Only unique records get a split.'],
    ],
  },
  'tokenization-panel': {
    title: 'Dataset tokenization',
    action: 'Count tokens',
    panels: [
      { title: 'Token counting', rows: ['Choose ready tokenizer versions', 'Counts come from encoding stored records', 'Same dataset + tokenizer pair not repeated silently'] },
      { title: 'Results', chips: ['Tokens per split', 'Tokens per document', 'Tokenizer version'] },
    ],
    callouts: [
      ['Select tokenizers', 'Only ready versions from the same project.'],
      ['Count tokens', 'Creates a real run; no estimate from characters.'],
      ['History', 'Every count run stores its tokenizer and artifact checksum.'],
    ],
  },
  'dataset-pipeline': {
    title: 'Dataset pipeline',
    action: 'Configure run',
    panels: [
      { title: 'Runs', chips: ['Completed', 'Running', 'Cancelled', 'Resume'] },
      { title: 'Artifact', rows: ['Ready JSONL sequence artifact', 'Split counts: documents, sequences, real tokens, padded, truncated'] },
    ],
    callouts: [
      ['Configure run', 'Choose tokenizer, sequence length, and policies.'],
      ['Start pipeline', 'Queues a real background run over the immutable version.'],
      ['Artifact', 'Training Center selects only completed artifacts.'],
    ],
    note: 'Original dataset records and splits are never modified by pipeline runs.',
  },
  'pipeline-config': {
    title: 'Configure dataset pipeline',
    action: 'Start pipeline',
    fields: ['Tokenizer version', 'Batch size', 'Sequence length', 'Truncation', 'Padding', 'Packing', 'BOS/EOS/Pad'],
    panels: [
      {
        title: 'Policies',
        rows: [
          'Tokenizer version: v0.1 · Batch size: 8',
          'Deterministic shuffling · Shuffle seed: 42',
          'Normalization · Duplicate policy · Split seed',
          'Sequence length: 512 · Truncate / pad policy',
          'Pack multiple documents · Document separator',
        ],
      },
    ],
    callouts: [
      ['Tokenizer', 'Ready tokenizer from the same project.'],
      ['Sequence length', 'Must fit the model context length.'],
      ['Start pipeline', 'Creates a versioned artifact; resume from saved cursor when interrupted.'],
    ],
  },
  tokenizers: {
    title: 'Tokenizers',
    action: 'Train tokenizer',
    panels: [
      { title: 'Tokenizer versions', chips: ['v0.1 · BPE · ready', 'v0.2 · WordPiece · queued', 'Import tokenizer'] },
      { title: 'Inspector', rows: ['Algorithm and vocabulary sizes', 'Special tokens and normalization', 'Encode / decode sample with the stored artifact'] },
    ],
    callouts: [
      ['Train tokenizer', 'Trains BPE, WordPiece, or Unigram on a dataset version.'],
      ['Import tokenizer', 'Accepts a compatible Hugging Face tokenizer.json.'],
      ['Inspector', 'Shows real token ids from the actual artifact.'],
    ],
  },
  'train-tokenizer-form': {
    title: 'Train tokenizer dialog',
    action: 'Queue training',
    fields: ['Project', 'Version label', 'Name', 'Identifier', 'Algorithm', 'Requested vocabulary size', 'Minimum token frequency', 'Dataset version'],
    panels: [
      {
        title: 'Tokenizer job',
        rows: [
          'Algorithm: BPE · Vocabulary: 8000',
          'Normalizer / Pre-tokenizer / Decoder',
          'Special tokens · Language metadata',
          'Dataset + version + split filter',
          'Include duplicate records toggle',
        ],
      },
    ],
    callouts: [
      ['Version label', 'Immutable tokenizer version.'],
      ['Vocabulary size', 'Actual size is measured from the trained artifact.'],
      ['Queue training', 'Background job; the tokenizer becomes ready on success.'],
    ],
  },
  'training-center': {
    title: 'Training Center',
    action: 'New training job',
    panels: [
      { title: 'Jobs', chips: ['queued', 'preparing', 'running', 'validating', 'completed'] },
      { title: 'Compatibility', rows: ['Owner-scoped workers', 'Min RAM / VRAM / PyTorch / verified CUDA', 'Reasons for incompatible workers'] },
      { title: 'Job detail', rows: ['Real status, step, tokens, metrics, events', 'Start training on a compatible worker'] },
    ],
    callouts: [
      ['New training job', 'Choose references, strategy, and configuration.'],
      ['Start training', 'Explicit dispatch; queued jobs never self-start.'],
      ['Live monitor', 'Metrics and events come from the executing worker.'],
    ],
  },
  'new-training-job': {
    title: 'New training job dialog',
    action: 'Queue training job',
    fields: ['Project / Model / Version', 'Dataset / Version / Artifact', 'Tokenizer version', 'Strategy', 'Optimizer / LR schedule', 'Learning rate', 'Micro-batch / Grad accumulation', 'Max steps', 'Device / Precision'],
    panels: [
      {
        title: 'Sections',
        rows: [
          'References: model, artifact, tokenizer',
          'Strategy: causal_lm or sft (training_type fixed)',
          'Optimizer, LR schedule, warmup, weight decay, betas, seed',
          'Validation / logging / checkpoint intervals, max runtime',
          'Device auto/cpu/cuda · precision catalog values',
        ],
      },
    ],
    callouts: [
      ['References', 'Only completed artifacts and ready tokenizers from the project.'],
      ['Strategy', 'causal_lm → pretraining; sft → supervised_fine_tuning.'],
      ['Queue training job', 'Validates and saves a queued job; nothing runs yet.'],
    ],
  },
  'training-monitor': {
    title: 'Training job monitor',
    action: 'Start training',
    panels: [
      { title: 'Progress', chips: ['Status: running', 'Optimizer step', 'Tokens processed', 'Throughput'] },
      { title: 'Metrics', rows: ['Training loss', 'Validation loss', 'Perplexity where measured', 'Validation / checkpoint events'] },
      { title: 'Checkpoints', rows: ['Latest and best durable checkpoints', 'Inspect, verify, pin, resume'] },
    ],
    callouts: [
      ['Refresh', 'Reload real job state and events.'],
      ['Metrics', 'Missing metrics stay unavailable, never zero.'],
      ['Cancel', 'Cooperative stop at a safe boundary.'],
    ],
  },
  checkpoints: {
    title: 'Checkpoints',
    action: 'Verify',
    panels: [
      { title: 'Storage summary', chips: ['Durable checkpoints', 'Configured byte budget', 'Pinned count'] },
      { title: 'Checkpoint list', rows: ['latest · full · step 2000 · verified', 'best · weights-only · step 2250', 'integrity / pinned badges'] },
    ],
    callouts: [
      ['Verify', 'Re-checks stored file hashes and manifest.'],
      ['Pin', 'Protects a checkpoint from retention and deletion.'],
      ['Resume in Training', 'Creates a new queued job from verified state.'],
    ],
  },
  'checkpoint-actions': {
    title: 'Checkpoint detail',
    action: 'Resume in Training',
    panels: [
      { title: 'Manifest', rows: ['Type: full or weights-only', 'Step, tokens, config hash', 'Files, sizes, SHA-256 hashes'] },
      { title: 'Actions', chips: ['Verify', 'Pin / Unpin', 'Resume in Training', 'Delete (disabled when pinned or in use)'] },
    ],
    callouts: [
      ['Full checkpoint', 'Weights + optimizer + scheduler + scaler + RNG + cursor.'],
      ['Weights-only', 'Starts a new run at step 0 with fresh optimizer state.'],
      ['Resume', 'Validates compatibility, then queues; press Start training.'],
    ],
  },
  experiments: {
    title: 'Experiments',
    action: 'New experiment',
    panels: [
      { title: 'Experiments', chips: ['uNexus baseline sweep · active', 'Archived experiment'] },
      { title: 'Experiment detail', rows: ['Linked training and evaluation runs', 'Attach an existing training run', 'Archive / Restore / Delete'] },
    ],
    callouts: [
      ['New experiment', 'Choose project, unique name, description.'],
      ['Attach run', 'Group real runs for comparison.'],
      ['Archive', 'Keeps history while hiding active work.'],
    ],
  },
  'experiment-compare': {
    title: 'Experiment comparison',
    action: 'Export',
    panels: [
      { title: 'Selected runs', chips: ['lr-3e-4', 'lr-1e-4'] },
      { title: 'Configuration diff', rows: ['Learning rate', 'Strategy', 'Dataset artifact', 'Tokenizer', 'Validation interval'] },
      { title: 'Metric history', rows: ['Validation loss per reported step', 'Perplexity where measured', 'Missing points remain gaps'] },
    ],
    callouts: [
      ['Compare runs', 'Select two or more attached runs.'],
      ['Read provenance', 'Different artifacts or tokenizers are not directly comparable.'],
      ['Export', 'Exports stored metrics and configuration only.'],
    ],
  },
  evaluations: {
    title: 'Evaluations',
    action: 'New evaluation',
    panels: [
      { title: 'Evaluation runs', chips: ['queued', 'running', 'completed', 'failed'] },
      { title: 'Evaluation detail', rows: ['Source job, checkpoint or base weights', 'Split and bounds', 'Stored metrics and status'] },
    ],
    callouts: [
      ['New evaluation', 'Pick a completed training job and a checkpoint.'],
      ['Splits', 'Evaluate train, validation, or test from the job artifact.'],
      ['Read-only', 'Does not modify training jobs or checkpoints.'],
    ],
  },
  'new-evaluation': {
    title: 'New evaluation dialog',
    action: 'Queue evaluation',
    fields: ['Source training job', 'Checkpoint', 'Evaluation name', 'Experiment', 'Split', 'Micro-batch size', 'Max sequences', 'Max runtime (minutes)'],
    panels: [
      {
        title: 'Evaluation settings',
        rows: [
          'Source training job (completed)',
          'Checkpoint or base model weights',
          'Split: validation',
          'Micro-batch size / max sequences / max runtime',
          'CPU FP32 forward passes on a worker',
        ],
      },
    ],
    callouts: [
      ['Source job', 'Provides project, model version, dataset, and artifact.'],
      ['Checkpoint', 'Optional; omit to score base weights.'],
      ['Queue evaluation', 'Runs on a worker and stores real metrics.'],
    ],
  },
  scheduler: {
    title: 'Scheduler',
    action: 'Run scheduler pass',
    panels: [
      { title: 'Policy summary', chips: ['Online workers', 'Queued jobs', 'Active leases'] },
      { title: 'Queue', rows: ['Job → eligible workers', 'Rejected workers with reasons', 'Worker evaluation details'] },
    ],
    callouts: [
      ['Run scheduler pass', 'Recovers stale leases, reconciles reservations, assigns eligible jobs.'],
      ['Reasons', 'Derived from reported capabilities and active reservations.'],
      ['No automatic start', 'Start training stays an explicit action in Training Center.'],
    ],
  },
  'import-manager': {
    title: 'Import Manager',
    action: 'Scan source and build preview',
    fields: ['Project', 'Authorized source directory or ZIP archive', 'Original project identifier'],
    panels: [
      { title: 'Staged workflow', chips: ['Select source', 'Scan files', 'Confirm import', 'Execute import', 'Verify artifacts', 'Register resources'] },
      { title: 'Preview and history', rows: ['Inventory, warnings, rejected entries', 'Architecture, tokenizer, datasets, weights, checkpoints', 'Historical runs marked source-reported'] },
    ],
    callouts: [
      ['Scan source', 'Read-only inventory; rejects unsafe archives and paths.'],
      ['Confirm and execute import', 'Requires explicit confirmation; never overwrites existing resources.'],
      ['Verify artifacts', 'Re-checks imported artifacts after execution.'],
    ],
  },
  'unexus-project': {
    title: 'uNexus Project',
    panels: [
      { title: 'Identity and architecture', rows: ['Original identifier and source label', 'ON-U-001 verification and reported parameter count'] },
      { title: 'Tokenizer, datasets, weights', rows: ['Linked project resources', 'Imported weights and checkpoints'] },
      { title: 'Historical runs and provenance', rows: ['Source-reported runs, not executed by Genesis', 'Metrics, scan history, import record'] },
    ],
    callouts: [
      ['Read-only', 'Links open the real Model Studio, Tokenizers, Datasets, or Checkpoints pages.'],
      ['Provenance', 'Every value comes from stored import records.'],
      ['Historical runs', 'Clearly labelled as not executed by Genesis.'],
    ],
  },
  'google-drive': {
    title: 'Google Drive',
    action: 'Connect Google Drive',
    fields: ['Search files', 'Kind filter', 'Target project'],
    panels: [
      { title: 'Explorer', rows: ['Folders and breadcrumbs', 'Files with format, size, modified date, import status', 'Import button on each file row'] },
      { title: 'Recent Drive imports', rows: ['Stored resource, format, and any error', 'Imported model configs open in Model Studio'] },
    ],
    callouts: [
      ['Connect', 'OAuth with read-only Drive access (drive.readonly) and basic profile email.'],
      ['Search and filter', 'Lists and searches files in the connected Google account; never edits or deletes them.'],
      ['Import', 'Stored in artifact store with SHA-256; genesis.model.v1 also registers a model.'],
    ],
  },
  'gpu-watcher': {
    title: 'GPU Watcher',
    action: 'Add environment',
    fields: ['Environment name', 'Provider'],
    panels: [
      { title: 'Environments', chips: ['Pending pairing', 'Connected', 'Disconnected', 'Revoked'] },
      { title: 'Environment detail', rows: ['Hardware: GPU name, VRAM, utilization, status', 'Runtime and declared workload', 'Pending jobs eligibility', 'Events and pairing code'] },
    ],
    callouts: [
      ['Add environment', 'Choose Google Colab, Local GPU, or Remote Linux server.'],
      ['Pairing code', 'Single-use and expiring; copy before it disappears.'],
      ['Revoke', 'Invalidates tokens and codes immediately.'],
    ],
    note: 'GPU Watcher agents only report monitoring data; they do not accept job commands.',
  },
  settings: {
    title: 'Settings',
    panels: [
      { title: 'Profile and security', rows: ['Display name', 'Change password (12+ characters, signs out other sessions)', 'Active sessions'] },
      { title: 'Workspace', rows: ['Resources and limits', 'Artifact storage use', 'Audit log', 'Data export and account deletion'] },
    ],
    callouts: [
      ['Profile', 'Email is the sign-in identifier and cannot be changed here.'],
      ['Resources', 'Storage use, artifact count, enforced upload and dataset limits.'],
      ['Audit', 'Resource changes stay even after a resource is deleted.'],
    ],
  },
  'system-page': {
    title: 'Setup & System',
    action: 'Run checks again',
    panels: [
      { title: 'Your device and connected compute', rows: ['Browser-reported platform, threads, memory', 'Connected Workers and GPU Watcher environments'] },
      { title: 'Setup checklist and diagnostics', rows: ['Required and optional setup steps', 'Instance diagnostics (admin and owner only)'] },
    ],
    callouts: [
      ['Run checks again', 'Refreshes browser details, connected compute, and administrator diagnostics.'],
      ['Mark setup complete', 'Available once required checks are done.'],
      ['Access control', 'Admin-only endpoints are protected by the API, not just hidden.'],
    ],
  },
  notifications: {
    title: 'Notifications',
    action: 'Mark all read',
    panels: [
      { title: 'Notification list', chips: ['All', 'Unread', 'GPU available', 'Job eligible', 'Hardware change'] },
      { title: 'Preferences', rows: ['Choose which new events create notifications', 'Existing notifications keep their history'] },
    ],
    callouts: [
      ['Refresh', 'Loads newly recorded events.'],
      ['Mark all read', 'Clears unread state without deleting history.'],
      ['Dedupe', 'Repeated heartbeats and retries never duplicate alerts.'],
    ],
  },
  'help-center': {
    title: 'Help Center',
    action: 'Search guides, options, errors.',
    fields: ['Search guides, options, errors.'],
    panels: [
      { title: 'Categories', chips: ['Getting started', 'Model development', 'Datasets', 'Training', 'Compute', 'Security'] },
      { title: 'Articles', rows: ['Feature explanations', 'Field and option reference', 'Error messages and resolutions', 'Related tutorial links'] },
    ],
    callouts: [
      ['Search', 'Find a feature name, option, or exact error code.'],
      ['Open article', 'See what the field or error expects.'],
      ['Tutorial link', 'Jump to the matching interactive lesson.'],
    ],
  },
};

function AppPageVisual({ spec }: { spec: AppPageSpec }) {
  return (
    <VisualFrame title={`${spec.title} page`} note={spec.note}>
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line bg-surface px-3 py-2">
          <div className="min-w-0">
            <p className="font-mono text-[9px] uppercase tracking-[0.12em] text-faint">
              {spec.crumb ? `GCG Genesis · ${spec.crumb}` : 'GCG Genesis'}
            </p>
            <p className="truncate text-[12px] font-semibold text-ink">{spec.title}</p>
          </div>
          {spec.action ? (
            <span className="relative">
              <MockChip tone="accent" highlight>
                <MousePointerClick size={12} aria-hidden="true" />
                {spec.action}
              </MockChip>
            </span>
          ) : null}
        </div>

        {spec.fields && spec.fields.length > 0 ? (
          <div className="rounded-md border border-line bg-surface p-3">
            <p className="font-mono text-[9px] uppercase tracking-[0.12em] text-faint">Main controls</p>
            <div className="mt-2 grid gap-1.5 sm:grid-cols-2">
              {spec.fields.map((field) => (
                <div
                  key={field}
                  className="rounded border border-line bg-canvas px-2.5 py-1.5 text-[10.5px] text-subtle"
                >
                  {field}
                </div>
              ))}
            </div>
          </div>
        ) : null}

        <div className="grid gap-2 sm:grid-cols-2">
          {spec.panels.map((panel) => (
            <div key={panel.title} className="rounded-md border border-line bg-surface p-3">
              <p className="text-[11px] font-medium text-ink">{panel.title}</p>
              {panel.chips && panel.chips.length > 0 ? (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {panel.chips.map((chip) => (
                    <MockChip key={chip}>{chip}</MockChip>
                  ))}
                </div>
              ) : null}
              {panel.rows && panel.rows.length > 0 ? (
                <ul className="mt-2 space-y-1 text-[10.5px] leading-4 text-muted">
                  {panel.rows.map((row) => (
                    <li key={row} className="flex items-start gap-1.5">
                      <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-faint" aria-hidden="true" />
                      <span>{row}</span>
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          ))}
        </div>

        <div className="grid gap-2 sm:grid-cols-2">
          {spec.callouts.map(([title, body], index) => (
            <Callout key={title} n={index + 1} title={title}>
              {body}
            </Callout>
          ))}
        </div>
      </div>
    </VisualFrame>
  );
}

export function TutorialVisual({ visual }: { visual: TutorialVisualKey }) {
  const appVisual = APP_PAGE_VISUALS[visual];
  if (appVisual) {
    return <AppPageVisual spec={appVisual} />;
  }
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
