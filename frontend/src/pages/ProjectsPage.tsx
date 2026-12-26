import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowUpRight, FolderPlus, Plus, Search, SearchX } from 'lucide-react';

import { ProjectFormModal } from '@/components/projects/ProjectFormModal';
import { StatusBadge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { PageHeader } from '@/components/ui/PageHeader';
import { ContextHelp } from '@/components/tutorial/ContextHelp';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, projectsApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { formatRelativeDate, pluralize, projectInitial } from '@/lib/format';
import { OBJECTIVE_LABELS } from '@/lib/project';
import type { ProjectListResponse, ProjectStatus } from '@/lib/types';

type StatusFilter = 'all' | ProjectStatus;

const FILTERS: Array<{ value: StatusFilter; label: string }> = [
  { value: 'all', label: 'All' },
  { value: 'active', label: 'Active' },
  { value: 'archived', label: 'Archived' },
];

function ListSkeleton() {
  return (
    <div className="divide-y divide-line" role="status" aria-label="Loading projects">
      {[0, 1, 2, 3].map((item) => (
        <div key={item} className="flex items-center gap-4 px-5 py-4">
          <Skeleton className="h-8 w-8 shrink-0" />
          <div className="flex-1 space-y-2">
            <Skeleton className="h-3.5 w-1/3" />
            <Skeleton className="h-3 w-1/5" />
          </div>
          <Skeleton className="hidden h-3 w-28 sm:block" />
          <Skeleton className="hidden h-5 w-16 md:block" />
          <Skeleton className="hidden h-3 w-20 lg:block" />
        </div>
      ))}
    </div>
  );
}

export function ProjectsPage() {
  const navigate = useNavigate();
  const { push } = useToast();
  const [data, setData] = useState<ProjectListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [searchInput, setSearchInput] = useState('');
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState<StatusFilter>('all');
  const [createOpen, setCreateOpen] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setQuery(searchInput.trim());
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    setData(null);

    projectsApi
      .list({
        search: query || undefined,
        status: status === 'all' ? undefined : status,
        limit: 100,
        signal: controller.signal,
      })
      .then((response) => {
        if (!controller.signal.aborted) {
          setData(response);
          setLoading(false);
        }
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') {
          return;
        }
        if (!controller.signal.aborted) {
          setError(caught instanceof ApiError ? caught.message : 'Projects could not be loaded. Try again.');
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [query, status, reloadKey]);

  const hasFilters = query !== '' || status !== 'all';

  const clearFilters = () => {
    setSearchInput('');
    setQuery('');
    setStatus('all');
  };

  const totalLabel = loading
    ? 'Loading'
    : `${data?.total ?? 0} ${pluralize(data?.total ?? 0, 'project')}`;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Workspace"
        title="Projects"
        description="Group a model initiative, its configuration, and its future datasets and training runs. Project metadata is stored in the workspace database."
        actions={
          <Button onClick={() => setCreateOpen(true)}>
            <Plus size={15} aria-hidden="true" />
            New project
          </Button>
        }
      />

      <ContextHelp lessonIds={['creating-your-first-project', 'understanding-the-workspace']} />

      <section aria-label="Project list" className="panel overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-line p-4 md:flex-row md:items-center md:justify-between">
          <div className="relative w-full md:max-w-[330px]">
            <Search
              size={15}
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-faint"
              aria-hidden="true"
            />
            <input
              type="search"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              placeholder="Search projects…"
              aria-label="Search projects by name, identifier, or description"
              className="control h-9 pl-9"
            />
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <span className="font-mono text-[10.5px] uppercase tracking-[0.08em] text-faint">
              {totalLabel}
            </span>
            <div
              role="group"
              aria-label="Filter by status"
              className="flex items-center gap-0.5 rounded-md border border-line bg-canvas p-0.5"
            >
              {FILTERS.map((filter) => (
                <button
                  key={filter.value}
                  type="button"
                  aria-pressed={status === filter.value}
                  onClick={() => setStatus(filter.value)}
                  className={cn(
                    'h-7 rounded px-2.5 text-[12px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
                    status === filter.value
                      ? 'bg-raised text-ink'
                      : 'text-muted hover:text-ink',
                  )}
                >
                  {filter.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {error ? (
          <ErrorState
            title="Projects could not be loaded"
            message={error}
            onRetry={() => setReloadKey((key) => key + 1)}
            className="border-0 bg-transparent"
          />
        ) : loading || !data ? (
          <ListSkeleton />
        ) : data.items.length === 0 ? (
          hasFilters ? (
            <EmptyState
              icon={SearchX}
              title="No projects match these filters"
              description="Try a different search term or status filter."
              action={
                <Button variant="secondary" size="sm" onClick={clearFilters}>
                  Clear filters
                </Button>
              }
            />
          ) : (
            <EmptyState
              icon={FolderPlus}
              title="No projects yet"
              description="Create your first project to give a model, its datasets, and its training runs a shared home in Genesis."
              action={
                <Button size="sm" onClick={() => setCreateOpen(true)}>
                  <Plus size={14} aria-hidden="true" />
                  Create project
                </Button>
              }
            />
          )
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] border-collapse text-left">
              <thead>
                <tr className="border-b border-line bg-raised/40">
                  <th
                    scope="col"
                    className="py-2.5 pl-5 pr-3 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint"
                  >
                    Project
                  </th>
                  <th
                    scope="col"
                    className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint"
                  >
                    Objective
                  </th>
                  <th
                    scope="col"
                    className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint"
                  >
                    Status
                  </th>
                  <th
                    scope="col"
                    className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint"
                  >
                    Updated
                  </th>
                  <th scope="col" className="w-12 py-2.5 pl-3 pr-5">
                    <span className="sr-only">Open project</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.items.map((project) => (
                  <tr key={project.id} className="group transition-colors hover:bg-raised/40">
                    <td className="py-3 pl-5 pr-3">
                      <Link
                        to={`/projects/${project.id}`}
                        className="flex min-w-0 items-center gap-3 rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                      >
                        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-line bg-raised font-mono text-[11px] font-medium text-subtle">
                          {projectInitial(project.name)}
                        </span>
                        <span className="min-w-0">
                          <span className="block truncate text-[13px] font-medium text-ink transition-colors group-hover:text-accent-bright">
                            {project.name}
                          </span>
                          <span className="mt-0.5 block truncate font-mono text-[10.5px] text-faint">
                            {project.identifier}
                          </span>
                        </span>
                      </Link>
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-[12.5px] text-muted">
                      {OBJECTIVE_LABELS[project.objective]}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3">
                      <StatusBadge status={project.status} />
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-[12px] text-faint">
                      {formatRelativeDate(project.updated_at)}
                    </td>
                    <td className="py-3 pl-3 pr-5 text-right">
                      <Link
                        to={`/projects/${project.id}`}
                        aria-label={`Open ${project.name}`}
                        className="inline-flex h-7 w-7 items-center justify-center rounded-md text-faint transition-colors hover:bg-overlay hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                      >
                        <ArrowUpRight size={15} aria-hidden="true" />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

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
