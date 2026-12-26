import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  Archive,
  ArrowLeft,
  ArrowUpRight,
  Check,
  FolderKanban,
  Pencil,
  RotateCcw,
  Trash2,
} from 'lucide-react';

import { ProjectFormModal } from '@/components/projects/ProjectFormModal';
import { Alert } from '@/components/ui/Alert';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { ContextHelp } from '@/components/tutorial/ContextHelp';
import { Button } from '@/components/ui/Button';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, projectsApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { formatDateTime } from '@/lib/format';
import { OBJECTIVE_LABELS } from '@/lib/project';
import type { Project } from '@/lib/types';

type DialogKind = 'archive' | 'restore' | 'delete' | null;

const PIPELINE = [
  {
    title: 'Project workspace',
    description: 'Metadata, ownership, and status are stored in the Genesis database.',
    status: 'Complete',
    completed: true,
    available: true,
    to: undefined,
  },
  {
    title: 'Model architecture',
    description: 'Register models and immutable architecture versions, estimate parameters, and export configurations in Model Studio.',
    status: 'Available',
    completed: false,
    available: true,
    to: '/model-studio',
  },
  {
    title: 'Dataset preparation',
    description: 'Create datasets, import TXT, JSONL, CSV, or JSON files, inspect samples, and create reproducible splits in Dataset Manager.',
    status: 'Available',
    completed: false,
    available: true,
    to: '/datasets',
  },
  {
    title: 'Training and evaluation',
    description: 'Configure real training jobs, watch metrics and checkpoints, resume, and evaluate in Training Center and Evaluations.',
    status: 'Available',
    completed: false,
    available: true,
    to: '/training',
  },
];

function DetailSkeleton() {
  return (
    <div className="space-y-6" role="status" aria-label="Loading project">
      <div>
        <Skeleton className="h-4 w-24" />
        <div className="mt-5 flex items-center gap-3">
          <Skeleton className="h-7 w-64 max-w-[60vw]" />
          <Skeleton className="h-5 w-16" />
        </div>
        <Skeleton className="mt-3 h-3 w-32" />
      </div>
      <div className="grid grid-cols-12 gap-4">
        <div className="col-span-12 space-y-4 xl:col-span-8">
          <div className="panel p-5">
            <Skeleton className="h-4 w-28" />
            <Skeleton className="mt-5 h-3.5 w-full" />
            <Skeleton className="mt-2.5 h-3.5 w-4/5" />
            <Skeleton className="mt-2.5 h-3.5 w-2/3" />
          </div>
          <div className="panel p-5">
            <Skeleton className="h-4 w-32" />
            <div className="mt-6 space-y-5">
              {[0, 1, 2, 3].map((item) => (
                <div key={item} className="flex gap-3">
                  <Skeleton className="h-6 w-6 shrink-0" />
                  <div className="flex-1 space-y-2">
                    <Skeleton className="h-3.5 w-40" />
                    <Skeleton className="h-3 w-3/4" />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
        <div className="col-span-12 xl:col-span-4">
          <div className="panel p-5">
            <Skeleton className="h-4 w-20" />
            <div className="mt-5 space-y-4">
              {[0, 1, 2, 3, 4].map((item) => (
                <div key={item} className="flex justify-between gap-6">
                  <Skeleton className="h-3 w-20" />
                  <Skeleton className="h-3 w-24" />
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

export function ProjectDetailPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const navigate = useNavigate();
  const { push } = useToast();
  const [project, setProject] = useState<Project | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ kind: 'not_found' | 'other'; message: string } | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [editOpen, setEditOpen] = useState(false);
  const [dialog, setDialog] = useState<DialogKind>(null);

  useEffect(() => {
    if (!projectId) {
      setError({ kind: 'not_found', message: 'Project not found.' });
      setLoading(false);
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    setError(null);
    setProject(null);

    projectsApi
      .get(projectId, controller.signal)
      .then((response) => {
        if (!controller.signal.aborted) {
          setProject(response);
          setLoading(false);
        }
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') {
          return;
        }
        if (!controller.signal.aborted) {
          if (caught instanceof ApiError && caught.status === 404) {
            setError({ kind: 'not_found', message: caught.message });
          } else {
            setError({
              kind: 'other',
              message: caught instanceof ApiError ? caught.message : 'The project could not be loaded. Try again.',
            });
          }
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [projectId, reloadKey]);

  const handleStatusChange = async () => {
    if (!project || (dialog !== 'archive' && dialog !== 'restore')) {
      return;
    }
    const nextStatus = dialog === 'archive' ? 'archived' : 'active';
    const updated = await projectsApi.update(project.id, { status: nextStatus });
    setProject(updated);
    setDialog(null);
    push({
      kind: 'success',
      title: nextStatus === 'archived' ? 'Project archived' : 'Project restored',
      description: project.name,
    });
  };

  const handleDelete = async () => {
    if (!project) {
      return;
    }
    const name = project.name;
    await projectsApi.remove(project.id);
    setDialog(null);
    push({ kind: 'success', title: 'Project deleted', description: name });
    navigate('/projects');
  };

  return (
    <div className="space-y-6">
      <Link
        to="/projects"
        className="inline-flex items-center gap-1.5 rounded px-0.5 py-0.5 text-[12.5px] text-muted transition-colors hover:text-ink"
      >
        <ArrowLeft size={14} aria-hidden="true" />
        Projects
      </Link>

      {loading ? (
        <DetailSkeleton />
      ) : error?.kind === 'not_found' ? (
        <div className="panel">
          <EmptyState
            icon={FolderKanban}
            title="Project not found"
            description="This project does not exist or is not available in this workspace."
            action={
              <Button variant="secondary" size="sm" onClick={() => navigate('/projects')}>
                Back to projects
              </Button>
            }
          />
        </div>
      ) : error ? (
        <ErrorState
          title="Project could not be loaded"
          message={error.message}
          onRetry={() => setReloadKey((key) => key + 1)}
        />
      ) : project ? (
        <>
          <header className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                <h1 className="break-words text-[24px] font-semibold leading-[1.2] tracking-[-0.022em] text-ink">
                  {project.name}
                </h1>
                <StatusBadge status={project.status} />
              </div>
              <p className="mt-2 font-mono text-[11.5px] text-faint">{project.identifier}</p>
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <Button variant="secondary" onClick={() => setEditOpen(true)}>
                <Pencil size={14} aria-hidden="true" />
                Edit
              </Button>
              {project.status === 'archived' ? (
                <Button variant="secondary" onClick={() => setDialog('restore')}>
                  <RotateCcw size={14} aria-hidden="true" />
                  Restore
                </Button>
              ) : (
                <Button variant="secondary" onClick={() => setDialog('archive')}>
                  <Archive size={14} aria-hidden="true" />
                  Archive
                </Button>
              )}
              <Button variant="dangerGhost" onClick={() => setDialog('delete')}>
                <Trash2 size={14} aria-hidden="true" />
                Delete
              </Button>
            </div>
          </header>

          <ContextHelp
            lessonIds={[
              'creating-your-first-project',
              'creating-a-model-in-model-studio',
              'importing-datasets',
            ]}
          />

          {project.status === 'archived' ? (
            <Alert variant="info">
              This project is archived. Its details remain available. Restore it to make it active
              again.
            </Alert>
          ) : null}

          <div className="grid grid-cols-12 gap-4">
            <div className="col-span-12 space-y-4 xl:col-span-8">
              <section className="panel" aria-labelledby="project-brief-heading">
                <div className="flex h-[46px] items-center justify-between gap-3 border-b border-line px-5">
                  <h2 id="project-brief-heading" className="text-[13px] font-medium text-ink">
                    Project brief
                  </h2>
                  <Badge tone="accent">{OBJECTIVE_LABELS[project.objective]}</Badge>
                </div>
                <div className="px-5 py-5">
                  {project.description ? (
                    <p className="whitespace-pre-wrap break-words text-[13px] leading-6 text-subtle">
                      {project.description}
                    </p>
                  ) : (
                    <p className="text-[13px] leading-6 text-muted">
                      No description has been added yet. Use Edit to record the scope and goals for
                      this project.
                    </p>
                  )}
                </div>
              </section>

              <section className="panel" aria-labelledby="pipeline-heading">
                <div className="flex h-[46px] items-center justify-between gap-3 border-b border-line px-5">
                  <h2 id="pipeline-heading" className="text-[13px] font-medium text-ink">
                    Project pipeline
                  </h2>
                  <span className="hidden text-[11.5px] text-faint sm:block">
                    How work progresses in Genesis
                  </span>
                </div>
                <ol className="divide-y divide-line">
                  {PIPELINE.map((step, index) => {
                    const done = step.completed;
                    const content = (
                      <>
                        <span
                          className={cn(
                            'mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md border font-mono text-[10px]',
                            done
                              ? 'border-accent/25 bg-accent-soft text-accent-bright'
                              : 'border-line bg-raised text-faint',
                          )}
                          aria-hidden="true"
                        >
                          {done ? <Check size={13} /> : index + 1}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block text-[13px] font-medium leading-5 text-ink">
                            {step.title}
                          </span>
                          <span className="mt-1 block max-w-[600px] text-[12.5px] leading-5 text-muted">
                            {step.description}
                          </span>
                        </span>
                        <span className="flex shrink-0 items-start gap-2 pt-0.5">
                          <Badge tone={done ? 'success' : step.available ? 'accent' : 'outline'}>
                            {done ? 'Complete' : step.available ? 'Available' : step.status}
                          </Badge>
                          {step.to ? (
                            <ArrowUpRight
                              size={14}
                              className="mt-0.5 text-faint transition-colors group-hover:text-subtle"
                              aria-hidden="true"
                            />
                          ) : null}
                        </span>
                      </>
                    );

                    return (
                      <li key={step.title}>
                        {step.to ? (
                          <Link
                            to={`${step.to}?project=${project.id}`}
                            className="group flex items-start gap-3.5 px-5 py-4 transition-colors hover:bg-raised/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
                          >
                            {content}
                          </Link>
                        ) : (
                          <div className="flex items-start gap-3.5 px-5 py-4">{content}</div>
                        )}
                      </li>
                    );
                  })}
                </ol>
              </section>
            </div>

            <div className="col-span-12 xl:col-span-4">
              <section className="panel" aria-labelledby="record-heading">
                <div className="flex h-[46px] items-center border-b border-line px-5">
                  <h2 id="record-heading" className="text-[13px] font-medium text-ink">
                    Record
                  </h2>
                </div>
                <dl className="divide-y divide-line">
                  <div className="flex items-start justify-between gap-4 px-5 py-3">
                    <dt className="shrink-0 text-[12px] text-faint">Identifier</dt>
                    <dd className="break-all text-right font-mono text-[11.5px] text-subtle">
                      {project.identifier}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between gap-4 px-5 py-3">
                    <dt className="shrink-0 text-[12px] text-faint">Status</dt>
                    <dd>
                      <StatusBadge status={project.status} />
                    </dd>
                  </div>
                  <div className="flex items-start justify-between gap-4 px-5 py-3">
                    <dt className="shrink-0 text-[12px] text-faint">Objective</dt>
                    <dd className="text-right text-[12.5px] text-subtle">
                      {OBJECTIVE_LABELS[project.objective]}
                    </dd>
                  </div>
                  <div className="flex items-start justify-between gap-4 px-5 py-3">
                    <dt className="shrink-0 text-[12px] text-faint">Created</dt>
                    <dd className="text-right text-[12px] text-subtle">
                      {formatDateTime(project.created_at)}
                    </dd>
                  </div>
                  <div className="flex items-start justify-between gap-4 px-5 py-3">
                    <dt className="shrink-0 text-[12px] text-faint">Last updated</dt>
                    <dd className="text-right text-[12px] text-subtle">
                      {formatDateTime(project.updated_at)}
                    </dd>
                  </div>
                  <div className="flex items-start justify-between gap-4 px-5 py-3">
                    <dt className="shrink-0 text-[12px] text-faint">Project ID</dt>
                    <dd className="max-w-[190px] break-all text-right font-mono text-[10.5px] leading-4 text-faint">
                      {project.id}
                    </dd>
                  </div>
                </dl>
              </section>
            </div>
          </div>

          <ProjectFormModal
            open={editOpen}
            mode="edit"
            project={project}
            onClose={() => setEditOpen(false)}
            onSaved={(updated) => {
              setProject(updated);
              setEditOpen(false);
              push({ kind: 'success', title: 'Project updated', description: updated.name });
            }}
          />

          <ConfirmDialog
            open={dialog === 'archive' || dialog === 'restore'}
            title={dialog === 'restore' ? 'Restore this project?' : 'Archive this project?'}
            description={
              dialog === 'restore'
                ? 'The project becomes active again. Its metadata stays exactly as it is.'
                : 'Archived projects stay in the workspace and keep their data. You can restore this project at any time.'
            }
            confirmLabel={dialog === 'restore' ? 'Restore project' : 'Archive project'}
            variant="primary"
            onConfirm={handleStatusChange}
            onClose={() => setDialog(null)}
          />

          <ConfirmDialog
            open={dialog === 'delete'}
            title="Delete this project?"
            description="This permanently deletes the project and its metadata. This action cannot be undone."
            confirmLabel="Delete project"
            variant="danger"
            requireText={{
              value: project.identifier,
              label: `Type ${project.identifier} to confirm`,
            }}
            onConfirm={handleDelete}
            onClose={() => setDialog(null)}
          />
        </>
      ) : null}
    </div>
  );
}
