import { Link } from 'react-router-dom';
import { ArrowRight, EyeOff, Laptop, Settings2, ShieldCheck } from 'lucide-react';

import { AgentDownloadPanel } from '@/components/workers/AgentDownloadPanel';
import { Alert } from '@/components/ui/Alert';
import { PageHeader } from '@/components/ui/PageHeader';

export function DownloadPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Downloads"
        title="Download Agent for Your Computer"
        description="Install the official agent on a computer you own to connect it, report its real hardware, and manage authorized local compute. You can use Genesis fully from a browser without installing anything."
      />

      <Alert variant="info">
        <p className="text-[12px] leading-5">
          <strong>Do not mix pairing codes.</strong> Genesis Compute Agent (this page) works only
          with a Workers pairing code from <strong>Workers → Add Worker</strong>. GPU Watcher uses
          its own agent (the Colab/Kaggle notebook or the downloadable Python script) and its own
          code from <strong>GPU Watcher → Add environment</strong>. A GPU Watcher code
          (<code>gcg_pair_...</code>) is rejected by Genesis Compute Agent.
        </p>
      </Alert>

      <AgentDownloadPanel />

      <Alert variant="info">
        <p className="text-[12px] leading-5">
          <strong>Rented or cloud Linux GPU server?</strong> Open <strong>Workers → Add Worker</strong>{' '}
          and copy the one-line Linux command. It downloads Genesis Compute Agent, pairs the server and
          runs it headless so Genesis can send isolated jobs to that GPU. To only monitor a GPU on
          RunPod, Vast.ai, Lambda, Paperspace, Lightning AI, Kaggle, Colab or a custom server, use{' '}
          <strong>GPU Watcher → Add environment</strong>, which gives you the notebook or command.
        </p>
      </Alert>

      <section className="panel overflow-hidden" aria-labelledby="desktop-privacy-heading">
        <div className="border-b border-line px-5 py-4">
          <h2 id="desktop-privacy-heading" className="text-[13px] font-medium text-ink">
            What the desktop app does and does not access
          </h2>
          <p className="mt-1 text-[12px] leading-5 text-muted">
            The agent runs under your account on a computer you control. You decide when to
            connect, which resources to share, and when to disconnect.
          </p>
        </div>
        <div className="grid divide-y divide-line lg:grid-cols-3 lg:divide-x lg:divide-y-0">
          <div className="p-5">
            <div className="flex items-center gap-2">
              <Laptop size={15} className="text-accent-bright" aria-hidden="true" />
              <h3 className="text-[12.5px] font-medium text-ink">Shared with Genesis</h3>
            </div>
            <ul className="mt-2 list-disc space-y-1.5 pl-4 text-[11.5px] leading-5 text-muted">
              <li>Real CPU, RAM, GPU, driver, CUDA and PyTorch details after you pair it.</li>
              <li>Connection heartbeats and online/offline status.</li>
              <li>
                Progress and results of owner-authorized isolated jobs from the allowlist
                (hardware test and training smoke test).
              </li>
            </ul>
          </div>
          <div className="p-5">
            <div className="flex items-center gap-2">
              <EyeOff size={15} className="text-success-bright" aria-hidden="true" />
              <h3 className="text-[12.5px] font-medium text-ink">Never accessed</h3>
            </div>
            <ul className="mt-2 list-disc space-y-1.5 pl-4 text-[11.5px] leading-5 text-muted">
              <li>Personal files, documents, browser history, passwords or credentials.</li>
              <li>Arbitrary shell commands from the server; jobs run only allowlisted probes.</li>
              <li>Windows auto-start is never enabled without your explicit consent.</li>
            </ul>
          </div>
          <div className="p-5">
            <div className="flex items-center gap-2">
              <Settings2 size={15} className="text-accent-bright" aria-hidden="true" />
              <h3 className="text-[12.5px] font-medium text-ink">You stay in control</h3>
            </div>
            <ul className="mt-2 list-disc space-y-1.5 pl-4 text-[11.5px] leading-5 text-muted">
              <li>Pause, stop, disconnect or uninstall at any time from the agent window.</li>
              <li>Revoke a worker in Genesis to invalidate its credentials immediately.</li>
              <li>Update checks verify SHA-256; updates are never installed automatically.</li>
            </ul>
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line bg-canvas/40 px-5 py-4">
          <p className="flex items-start gap-2 text-[11.5px] leading-5 text-muted">
            <ShieldCheck size={14} className="mt-0.5 shrink-0 text-accent-bright" aria-hidden="true" />
            Hardware from the hosted Genesis server is never shown as your device. Your device
            details come only from this browser or from compute you pair to your account.
          </p>
          <div className="flex flex-wrap gap-3 text-[12px]">
            <Link
              to="/workers"
              className="inline-flex items-center gap-1 rounded font-medium text-accent-bright hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              Connect a computer
              <ArrowRight size={13} aria-hidden="true" />
            </Link>
            <Link
              to="/help?article=desktop"
              className="rounded text-muted underline decoration-[#333b49] underline-offset-2 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              Desktop help guide
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}
