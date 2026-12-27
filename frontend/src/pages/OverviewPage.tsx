import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  Activity,
  ArrowUpRight,
  Blocks,
  ChevronRight,
  Cpu,
  Database,
  FlaskConical,
  FolderKanban,
  FolderPlus,
  HardDriveDownload,
  MonitorDown,
  Plus,
  Rocket,
  Server,
  type LucideIcon,
} from 'lucide-react';

import { ProjectFormModal } from '@/components/projects/ProjectFormModal';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { PageHeader } from '@/components/ui/PageHeader';
import { ContextHelp } from '@/components/tutorial/ContextHelp';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, overviewApi } from '@/lib/api';
import { formatBytes, formatRelativeDate, pluralize, projectInitial } from '@/lib/format';
import { OBJECTIVE_LABELS } from '@/lib/project';
import type { OverviewResponse, Project } from '@/lib/types';

function StatCard({
  label,
  value,
  detail,
  icon: Icon,
}: {
  label: string;
  value: number;
  detail: string;
  icon: LucideIcon;
}) {
  return (
    <div className="panel px-4 py-3.5">
      <div className="flex items-center justify-between gap-3">
        <p className="text-[12px] font-medium text-muted">{label}</p>
        <Icon size={15} strokeWidth={1.7} className="shrink-0 text-faint" aria-hidden="true" />
      </div>
      <p className="mt-2.5 font-mono text-[26px] font-medium leading-none tracking-[-0.03em] text-ink">
        {value}
      </p>
      <p className="mt-2.5 text-[11.5px] leading-4 text-faint">{detail}</p>
    </div>
  );
}

function PanelHeader({
  title,
  id,
  action,
}: {
  title: string;
  id?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex h-[46px] shrink-0 items-center justify-between gap-3 border-b border-line px-5">
      <h2 id={id} className="text-[13px] font-medium text-ink">
        {title}
      </h2>
      {action}
    </div>
  );
}

function EmptyBlock({
  icon: Icon,
  title,
  description,
}: {
  icon: LucideIcon;
  title: string;
  description: string;
}) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center px-5 py-7 text-center">
      <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-line bg-raised text-faint">
        <Icon size={17} strokeWidth={1.65} aria-hidden="true" />
      </div>
      <h3 className="mt-3 text-[13px] font-medium leading-5 text-subtle">{title}</h3>
      <p className="mt-1 max-w-[290px] text-[12px] leading-5 text-faint">{description}</p>
    </div>
  );
}

function OverviewSkeleton() {
  return (
    <div className="space-y-4" aria-label="Loading workspace overview" role="status">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {[0, 1, 2, 3, 4, 5].map((item) => (
          <div key={item} className="panel px-4 py-3.5">
            <Skeleton className="h-3.5 w-24" />
            <Skeleton className="mt-4 h-7 w-12" />
            <Skeleton className="mt-3 h-3 w-32" />
          </div>
        ))}
      </div>
      <div className="grid grid-cols-12 gap-4">
        <div className="panel col-span-12 p-5 xl:col-span-8">
          <Skeleton className="h-4 w-32" />
          <div className="mt-6 space-y-4">
            {[0, 1, 2].map((item) => (
              <div key={item} className="flex items-center gap-3">
                <Skeleton className="h-8 w-8" />
                <div className="flex-1 space-y-2">
                  <Skeleton className="h-3.5 w-1/3" />
                  <Skeleton className="h-3 w-1/5" />
                </div>
              </div>
            ))}
          </div>
        </div>
        <div className="panel col-span-12 p-5 md:col-span-6 xl:col-span-4">
          <Skeleton className="h-4 w-28" />
          <Skeleton className="mt-6 h-3.5 w-36" />
          <Skeleton className="mt-3 h-3 w-48" />
        </div>
      </div>
    </div>
  );
}

function RecentProjectsPanel({
  projects,
  onCreate,
}: {
  projects: Project[];
  onCreate: () => void;
}) {
  return (
    <section aria-labelledby="recent-projects-heading" className="panel col-span-12 flex flex-col xl:col-span-8">
      <PanelHeader
        title="Recent projects"
        id="recent-projects-heading"
        action={
          <Link
            to="/projects"
            className="flex items-center gap-1 rounded px-1.5 py-1 text-[12px] text-muted transition-colors hover:text-ink"
          >
            View all
            <ChevronRight size={14} aria-hidden="true" />
          </Link>
        }
      />

      {projects.length === 0 ? (
        <EmptyState
          icon={FolderPlus}
          title="No projects yet"
          description="Create a project to organize a model, its datasets, and training runs in one workspace."
          action={
            <Button size="sm" onClick={onCreate}>
              <Plus size={14} aria-hidden="true" />
              Create project
            </Button>
          }
          compact
        />
      ) : (
        <div className="divide-y divide-line">
          {projects.map((project) => (
            <Link
              key={project.id}
              to={`/projects/${project.id}`}
              className="group flex items-center gap-3 px-5 py-3 transition-colors hover:bg-raised/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
            >
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-line bg-raised font-mono text-[11px] font-medium text-subtle">
                {projectInitial(project.name)}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] font-medium text-ink transition-colors group-hover:text-accent-bright">
                  {project.name}
                </span>
                <span className="mt-0.5 flex items-center gap-2 font-mono text-[10.5px] text-faint">
                  <span className="truncate">{project.identifier}</span>
                  <span aria-hidden="true" className="text-line-strong">
                    /
                  </span>
                  <span className="truncate">{OBJECTIVE_LABELS[project.objective]}</span>
                </span>
              </span>
              {project.status === 'archived' ? (
                <span className="hidden sm:block">
                  <Badge tone="neutral">Archived</Badge>
                </span>
              ) : null}
              <span className="hidden shrink-0 text-[11.5px] text-faint md:block">
                {formatRelativeDate(project.updated_at)}
              </span>
              <ChevronRight
                size={15}
                className="shrink-0 text-faint transition-colors group-hover:text-subtle"
                aria-hidden="true"
              />
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}

function environmentTone(status: OverviewResponse['compute_environments'][number]['status']) {
  if (status === 'connected') return 'success' as const;
  if (status === 'pending') return 'warning' as const;
  if (status === 'revoked') return 'danger' as const;
  return 'neutral' as const;
}

function environmentStatusLabel(status: OverviewResponse['compute_environments'][number]['status']) {
  if (status === 'pending') return 'Pending';
  if (status === 'connected') return 'Connected';
  if (status === 'revoked') return 'Revoked';
  return 'Disconnected';
}

function ComputePanel({ data }: { data: OverviewResponse }) {
  const connectedCount = data.compute_environments.filter(
    (environment) => environment.status === 'connected',
  ).length;
  return (
    <section aria-labelledby="compute-heading" className="panel col-span-12 flex flex-col md:col-span-6 xl:col-span-4">
      <PanelHeader
        title="Compute & GPUs"
        id="compute-heading"
        action={<Badge tone="accent">GPU Watcher</Badge>}
      />

      <div className="px-5 py-4">
        <p className="font-mono text-[10px] font-medium uppercase tracking-[0.12em] text-faint">
          Compute environments
        </p>
        {data.compute_environments.length === 0 ? (
          <div className="mt-2.5 flex items-start gap-2.5">
            <span className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-line-strong" aria-hidden="true" />
            <div>
              <p className="text-[13px] text-subtle">None registered</p>
              <p className="mt-1 text-[12px] leading-5 text-faint">
                Add an environment and run the official agent to report GPU and runtime status.
              </p>
            </div>
          </div>
        ) : (
          <ul className="mt-3 space-y-2.5">
            {data.compute_environments.map((environment) => (
              <li key={environment.id} className="flex items-center justify-between gap-3">
                <span className="min-w-0">
                  <span className="block truncate text-[12.5px] text-subtle">{environment.name}</span>
                  <span className="block font-mono text-[10px] text-faint">{environment.provider}</span>
                </span>
                <Badge tone={environmentTone(environment.status)} dot>
                  {environmentStatusLabel(environment.status)}
                </Badge>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="border-t border-line px-5 py-4">
        <div className="flex items-center justify-between gap-3">
          <p className="flex items-center gap-2 font-mono text-[10px] font-medium uppercase tracking-[0.12em] text-faint">
            Available GPU resources
          </p>
          <span className="font-mono text-[10px] text-faint">
            {connectedCount} connected
          </span>
        </div>
        {data.gpu_resources.length === 0 ? (
          <>
            <p className="mt-2.5 flex items-center gap-2.5 text-[13px] text-subtle">
              <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-line-strong" aria-hidden="true" />
              None available
            </p>
            <p className="mt-1 pl-4 text-[12px] leading-5 text-faint">
              Only GPUs verified by fresh heartbeats as idle and below thresholds are listed here.
            </p>
          </>
        ) : (
          <ul className="mt-3 space-y-2.5">
            {data.gpu_resources.map((gpu) => (
              <li key={gpu.id} className="flex items-center justify-between gap-3">
                <span className="min-w-0">
                  <span className="block truncate text-[12.5px] text-subtle">{gpu.name}</span>
                  <span className="block font-mono text-[10px] text-faint">
                    {Math.round(gpu.memory_total_mb / 1024)} GB · {gpu.provider}
                  </span>
                </span>
                <span className="font-mono text-[11px] text-muted">
                  {gpu.utilization_percent === null ? 'Unknown' : `${Math.round(gpu.utilization_percent)}%`}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <Link
        to="/compute"
        className="mt-auto flex items-center justify-between gap-3 border-t border-line px-5 py-2.5 text-[12px] text-muted transition-colors hover:bg-raised/50 hover:text-ink"
      >
        Open GPU Watcher
        <ArrowUpRight size={14} aria-hidden="true" />
      </Link>
    </section>
  );
}

function ActivityPanel({
  title,
  icon,
  emptyTitle,
  emptyDescription,
  children,
}: {
  title: string;
  icon: LucideIcon;
  emptyTitle: string;
  emptyDescription: string;
  children?: ReactNode;
}) {
  return (
    <section aria-label={title} className="panel col-span-12 flex flex-col md:col-span-6 xl:col-span-4">
      <PanelHeader title={title} />
      {children ?? <EmptyBlock icon={icon} title={emptyTitle} description={emptyDescription} />}
    </section>
  );
}

export function OverviewPage() {
  const navigate = useNavigate();
  const { push } = useToast();
  const [data, setData] = useState<OverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await overviewApi.get());
    } catch (caught) {
      setError(
        caught instanceof ApiError ? caught.message : 'The overview could not be loaded. Try again.',
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Workspace"
        title="Overview"
        description="The current state of this GCG Genesis workspace. Every count, job, experiment, checkpoint, and GPU comes from stored platform data."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Link
              to="/tutorial/start-from-the-beginning?guide=1"
              className="inline-flex h-9 items-center justify-center gap-1.5 rounded-md border border-accent/45 bg-accent-soft px-3.5 text-[13px] font-medium text-accent-bright transition-colors hover:border-accent/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-canvas"
            >
              <Rocket size={14} aria-hidden="true" />
              Start from the beginning
            </Link>
            <Button onClick={() => setCreateOpen(true)}>
              <Plus size={15} aria-hidden="true" />
              New project
            </Button>
          </div>
        }
      />

      <ContextHelp
        lessonIds={[
          'start-from-the-beginning',
          'what-is-gcg-genesis',
          'understanding-the-workspace',
          'understanding-the-navigation',
        ]}
      />

      {error && !data ? (
        <ErrorState
          title="Overview could not be loaded"
          message={error}
          onRetry={() => void load()}
        />
      ) : loading && !data ? (
        <OverviewSkeleton />
      ) : data ? (
        <div className="space-y-4">
          {data.counts.projects_total === 0 ? (
            <section
              aria-labelledby="overview-onboarding-heading"
              className="panel flex flex-col gap-4 border-accent/35 bg-accent-soft/20 p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5"
            >
              <div className="flex items-start gap-3">
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-accent/40 bg-accent-soft text-accent-bright">
                  <Rocket size={17} aria-hidden="true" />
                </span>
                <div>
                  <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-accent-bright">
                    New to Genesis?
                  </p>
                  <h2
                    id="overview-onboarding-heading"
                    className="mt-0.5 text-[14px] font-semibold text-ink"
                  >
                    Build your first model from scratch
                  </h2>
                  <p className="mt-1 max-w-2xl text-[12.5px] leading-5 text-muted">
                    The guided onboarding walks through every page: create a project, register a
                    model and version, prepare a dataset and tokenizer, connect your computer, train,
                    checkpoint, and evaluate. Each step shows what to click and validates practice
                    inputs as you go.
                  </p>
                </div>
              </div>
              <Link
                to="/tutorial/start-from-the-beginning?guide=1"
                className="inline-flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-md bg-accent px-3.5 text-[13px] font-semibold text-accent-ink transition-colors hover:bg-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-canvas"
              >
                <Rocket size={14} aria-hidden="true" />
                Start tutorial from the beginning
              </Link>
            </section>
          ) : null}
          <section aria-label="Workspace summary" className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
            <StatCard
              label="Projects"
              value={data.counts.projects_total}
              detail={
                data.counts.projects_total === 0
                  ? 'No projects yet'
                  : `${data.counts.projects_active} active · ${data.counts.projects_total - data.counts.projects_active} archived`
              }
              icon={FolderKanban}
            />
            <StatCard
              label="Models"
              value={data.counts.models_total}
              detail="Model Studio registry"
              icon={Blocks}
            />
            <StatCard
              label="Datasets"
              value={data.counts.datasets_total}
              detail="Dataset Manager"
              icon={Database}
            />
            <StatCard
              label="Active training jobs"
              value={data.counts.active_jobs}
              detail="Queued, preparing, running, or validating"
              icon={Activity}
            />
            <StatCard
              label="Compute environments"
              value={data.counts.compute_environments}
              detail="GPU Watcher · Operate"
              icon={Cpu}
            />
            <StatCard
              label="Checkpoints"
              value={data.counts.checkpoints}
              detail="Verified durable checkpoints"
              icon={HardDriveDownload}
            />
          </section>

          <section
            aria-labelledby="overview-desktop-heading"
            className="panel flex flex-col gap-4 p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5"
          >
            <div className="flex items-start gap-3">
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-line bg-raised text-accent-bright">
                <MonitorDown size={17} aria-hidden="true" />
              </span>
              <div>
                <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">
                  Desktop app
                </p>
                <h2 id="overview-desktop-heading" className="mt-0.5 text-[14px] font-semibold text-ink">
                  Connect your computer to Genesis
                </h2>
                <p className="mt-1 max-w-2xl text-[12.5px] leading-5 text-muted">
                  Install the desktop app to detect your real CPU, RAM, GPU and runtime on a computer
                  you own. It is optional: browser-only use needs no install, and your personal files
                  are never accessed.
                </p>
              </div>
            </div>
            <div className="flex shrink-0 flex-wrap gap-2">
              <Link
                to="/download"
                className="inline-flex h-9 items-center justify-center gap-1.5 rounded-md bg-accent px-3.5 text-[13px] font-semibold text-accent-ink transition-colors hover:bg-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-canvas"
              >
                <MonitorDown size={14} aria-hidden="true" />
                Download Desktop App
              </Link>
              <Link
                to="/workers"
                className="inline-flex h-9 items-center justify-center rounded-md border border-line bg-raised px-3.5 text-[13px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                Connect a computer
              </Link>
            </div>
          </section>

          <div className="grid grid-cols-12 gap-4">
            <RecentProjectsPanel projects={data.recent_projects} onCreate={() => setCreateOpen(true)} />
            <ComputePanel data={data} />

            <ActivityPanel
              title="Active training jobs"
              icon={Activity}
              emptyTitle="No active training jobs"
              emptyDescription="Start a run in Training Center and it will appear here while queued or running."
            >
              {data.active_jobs.length > 0 ? (
                <ul className="divide-y divide-line">
                  {data.active_jobs.map((job) => (
                    <li key={job.id} className="px-5 py-3">
                      <div className="flex items-center justify-between gap-3">
                        <p className="truncate text-[12.5px] font-medium text-ink">{job.name}</p>
                        <Badge tone="accent">{job.status}</Badge>
                      </div>
                      <p className="mt-1 font-mono text-[10.5px] text-faint">
                        {job.project_name} · step {job.current_step}/{job.max_steps}
                      </p>
                    </li>
                  ))}
                </ul>
              ) : undefined}
            </ActivityPanel>

            <ActivityPanel
              title="Recent experiments"
              icon={FlaskConical}
              emptyTitle="No experiments recorded"
              emptyDescription="Create an experiment in Experiments to group related training and evaluation runs."
            >
              {data.recent_experiments.length > 0 ? (
                <ul className="divide-y divide-line">
                  {data.recent_experiments.map((experiment) => (
                    <li key={experiment.id} className="px-5 py-3">
                      <p className="truncate text-[12.5px] font-medium text-ink">{experiment.name}</p>
                      <p className="mt-1 font-mono text-[10.5px] text-faint">
                        {experiment.project_name} · {formatRelativeDate(experiment.created_at)}
                      </p>
                    </li>
                  ))}
                </ul>
              ) : undefined}
            </ActivityPanel>

            <ActivityPanel
              title="Recent checkpoints"
              icon={HardDriveDownload}
              emptyTitle="No checkpoints stored"
              emptyDescription="Verified checkpoints from Training Center appear here after they are saved and checked."
            >
              {data.recent_checkpoints.length > 0 ? (
                <ul className="divide-y divide-line">
                  {data.recent_checkpoints.map((checkpoint) => (
                    <li key={checkpoint.id} className="px-5 py-3">
                      <p className="truncate text-[12.5px] font-medium text-ink">{checkpoint.label}</p>
                      <p className="mt-1 font-mono text-[10.5px] text-faint">
                        {checkpoint.project_name} · step {checkpoint.step} ·{' '}
                        {formatRelativeDate(checkpoint.created_at)}
                      </p>
                    </li>
                  ))}
                </ul>
              ) : undefined}
            </ActivityPanel>
          </div>

          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11.5px] text-faint">
            <Server size={13} aria-hidden="true" />
            <span>
              {data.counts.projects_total} {pluralize(data.counts.projects_total, 'project')} ·{' '}
              {data.counts.models_total} {pluralize(data.counts.models_total, 'model')} ·{' '}
              {data.counts.datasets_total} {pluralize(data.counts.datasets_total, 'dataset')} ·{' '}
              {formatBytes(data.counts.storage_bytes)} in artifact storage. Open Help Center to
              learn how every module works.
            </span>
          </p>
        </div>
      ) : null}

      <ProjectFormModal
        open={createOpen}
        mode="create"
        onClose={() => setCreateOpen(false)}
        onSaved={(project) => {
          setCreateOpen(false);
          push({ kind: 'success', title: 'Project created', description: project.name });
          navigate(`/projects/${project.id}`);
        }}
      />
    </div>
  );
}
