import { Link } from 'react-router-dom';
import { ArrowLeft, Cpu, FlaskConical, History, Workflow, type LucideIcon } from 'lucide-react';

import { Badge } from '@/components/ui/Badge';
import { PageHeader } from '@/components/ui/PageHeader';
import { ContextHelp } from '@/components/tutorial/ContextHelp';

type ModuleKey = 'training' | 'experiments' | 'checkpoints' | 'compute';

interface ModulePlan {
  group: string;
  phase: number;
  title: string;
  summary: string;
  icon: LucideIcon;
  capabilities: string[];
  dependency: string;
  tutorialIds: string[];
}

const MODULE_PLANS: Record<ModuleKey, ModulePlan> = {
  training: {
    group: 'Develop',
    phase: 3,
    title: 'Training Center',
    summary: 'Configure and run pretraining, fine-tuning, continued pretraining, and experimental jobs.',
    icon: Workflow,
    capabilities: [
      'Guided training project setup',
      'Model, dataset, optimizer, precision, and checkpoint validation',
      'Real PyTorch pretraining and fine-tuning engine',
      'Live loss, learning-rate, throughput, and GPU monitor',
      'Pause, resume, and safe stop controls where the backend supports them',
      'Evaluation runs and automatic checkpoints',
    ],
    dependency: 'Depends on Model Studio, Dataset Manager, and checkpoint storage.',
    tutorialIds: [
      'pretraining-from-scratch',
      'training-configurations',
      'loss-validation-perplexity',
    ],
  },
  experiments: {
    group: 'Operate',
    phase: 5,
    title: 'Experiments',
    summary: 'Organize training runs, compare configurations, and review evaluation results.',
    icon: FlaskConical,
    capabilities: [
      'Experiment records tied to projects and training runs',
      'Side-by-side run comparison',
      'Metric overlays and evaluation summaries',
      'Run notes and linked checkpoints',
      'Architecture, dataset, and provider provenance',
    ],
    dependency: 'Depends on training runs and checkpoints from Phase 3.',
    tutorialIds: ['creating-experiments', 'comparing-training-runs'],
  },
  checkpoints: {
    group: 'Operate',
    phase: 3,
    title: 'Checkpoints',
    summary: 'Store, inspect, and restore complete training state.',
    icon: History,
    capabilities: [
      'Latest, best, and historical checkpoints',
      'Model, optimizer, scheduler, and RNG state inspection',
      'Training metadata and evaluation context',
      'Restore and resume interrupted training',
      'Weight export with explicit confirmation before any removal',
      'Checkpoint metadata comparison',
    ],
    dependency: 'Depends on the training engine from Phase 3.',
    tutorialIds: [
      'checkpoints-and-training-recovery',
      'latest-and-best-checkpoints',
      'recovering-interrupted-training',
    ],
  },
  compute: {
    group: 'Operate',
    phase: 4,
    title: 'Compute',
    summary: 'Connect user-authorized Google Colab runtimes and other GPU providers to Genesis.',
    icon: Cpu,
    capabilities: [
      'GCG Compute Connector with a provider-neutral job contract',
      'Colab execution agent with explicit user authorization',
      'Short-lived, job-scoped agent tokens',
      'Outbound agent connection for logs, metrics, and status',
      'Disconnect detection, session recovery, and checkpoint resume',
      'Local GPU, remote Linux, and dedicated GCG GPU providers later',
    ],
    dependency: 'Depends on the training engine from Phase 3 and checkpoint recovery.',
    tutorialIds: [
      'gcg-compute-connector',
      'google-colab',
      'local-gpu',
      'remote-linux-servers',
      'connection-states-and-permissions',
    ],
  },
};

export function UpcomingModulePage({ moduleKey }: { moduleKey: ModuleKey }) {
  const plan = MODULE_PLANS[moduleKey];
  const Icon = plan.icon;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={`${plan.group} · Phase ${plan.phase}`}
        title={plan.title}
        description={plan.summary}
        actions={<Badge tone="outline" className="h-7 px-2.5 text-[10.5px]">Planned module</Badge>}
      />

      <ContextHelp lessonIds={plan.tutorialIds} />

      <section className="panel max-w-[980px]" aria-labelledby="module-status-heading">
        <div className="flex flex-col gap-4 p-5 sm:flex-row sm:items-start sm:p-6">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg border border-line bg-raised text-accent-bright">
            <Icon size={20} strokeWidth={1.7} aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2.5">
              <h2 id="module-status-heading" className="text-[15px] font-medium leading-6 text-ink">
                Not enabled in this build
              </h2>
              <Badge tone="outline">Arrives in Phase {plan.phase}</Badge>
            </div>
            <p className="mt-2 max-w-[740px] text-[13px] leading-5 text-muted">
              This build delivers workspace access, project management, Model Studio, Dataset
              Manager, and the Tutorial learning center. {plan.title} is planned for Phase{' '}
              {plan.phase}. Nothing on this page runs work or shows simulated training, compute, or
              metric data.
            </p>
          </div>
        </div>

        <div className="border-t border-line px-5 py-5 sm:px-6">
          <h3 className="eyebrow">Planned capabilities</h3>
          <ul className="mt-4 grid gap-x-8 gap-y-3 sm:grid-cols-2">
            {plan.capabilities.map((capability) => (
              <li key={capability} className="flex items-start gap-2.5 text-[12.5px] leading-5 text-subtle">
                <span
                  className="mt-[6px] h-1.5 w-1.5 shrink-0 rounded-full border border-accent/60 bg-accent-soft"
                  aria-hidden="true"
                />
                {capability}
              </li>
            ))}
          </ul>
        </div>

        <div className="flex flex-col gap-3 border-t border-line px-5 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <p className="text-[11.5px] leading-5 text-faint">{plan.dependency}</p>
          <Link
            to="/"
            className="inline-flex h-8 shrink-0 items-center justify-center gap-1.5 self-start rounded-md border border-line bg-raised px-3 text-[12px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-canvas sm:self-auto"
          >
            <ArrowLeft size={14} aria-hidden="true" />
            Back to overview
          </Link>
        </div>
      </section>
    </div>
  );
}
