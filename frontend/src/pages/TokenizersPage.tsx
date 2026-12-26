import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Braces, ChevronRight, FolderPlus, Languages, Plus, Search, SearchX, Upload } from 'lucide-react';

import { ImportTokenizerModal } from '@/components/tokenizers/ImportTokenizerModal';
import { TrainTokenizerModal } from '@/components/tokenizers/TrainTokenizerModal';
import { UnexusModal } from '@/components/tokenizers/UnexusModal';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { PageHeader } from '@/components/ui/PageHeader';
import { Skeleton } from '@/components/ui/Skeleton';
import { ContextHelp } from '@/components/tutorial/ContextHelp';
import { useToast } from '@/context/ToastContext';
import { ApiError, tokenizersApi, projectsApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { formatNumber, formatRelativeDate, pluralize } from '@/lib/format';
import {
  ALGORITHM_LABELS,
  ALGORITHM_OPTIONS,
  SOURCE_LABELS,
  TOKENIZER_STATUS_LABELS,
  TOKENIZER_STATUS_TONES,
} from '@/lib/tokenizers';
import type {
  Project,
  TokenizerAlgorithm,
  TokenizerListResponse,
  TokenizerStatus,
} from '@/lib/types';

type StatusFilter = 'all' | TokenizerStatus;

const STATUS_FILTERS: Array<{ value: StatusFilter; label: string }> = [
  { value: 'all', label: 'All' },
  { value: 'ready', label: 'Ready' },
  { value: 'queued', label: 'Queued' },
  { value: 'training', label: 'Training' },
  { value: 'failed', label: 'Failed' },
];

function ListSkeleton() {
  return (
    <div className="divide-y divide-line" role="status" aria-label="Loading tokenizers">
      {[0, 1, 2, 3].map((item) => (
        <div key={item} className="flex items-center gap-4 px-5 py-4">
          <Skeleton className="h-8 w-8 shrink-0" />
          <div className="flex-1 space-y-2">
            <Skeleton className="h-3.5 w-1/3" />
            <Skeleton className="h-3 w-1/5" />
          </div>
          <Skeleton className="hidden h-5 w-16 sm:block" />
          <Skeleton className="hidden h-3 w-24 lg:block" />
          <Skeleton className="hidden h-3 w-20 md:block" />
        </div>
      ))}
    </div>
  );
}

export function TokenizersPage() {
  const navigate = useNavigate();
  const { push } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialProject = searchParams.get('project') ?? 'all';

  const [data, setData] = useState<TokenizerListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectsLoaded, setProjectsLoaded] = useState(false);
  const [maxBytes, setMaxBytes] = useState(10_000_000);

  const [searchInput, setSearchInput] = useState('');
  const [query, setQuery] = useState('');
  const [projectFilter, setProjectFilter] = useState(initialProject);
  const [algorithmFilter, setAlgorithmFilter] = useState<'all' | TokenizerAlgorithm>('all');
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
  const [trainOpen, setTrainOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [unexusOpen, setUnexusOpen] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(searchInput.trim()), 250);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    let active = true;
    projectsApi
      .list({ limit: 100 })
      .then((response) => {
        if (active) {
          setProjects(response.items);
          setProjectsLoaded(true);
        }
      })
      .catch(() => {
        if (active) setProjectsLoaded(true);
      });
    tokenizersApi
      .capabilities()
      .then((response) => {
        if (active) setMaxBytes(response.max_tokenizer_file_bytes);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    tokenizersApi
      .list({
        project_id: projectFilter === 'all' ? undefined : projectFilter,
        search: query || undefined,
        algorithm: algorithmFilter === 'all' ? undefined : algorithmFilter,
        status: statusFilter === 'all' ? undefined : statusFilter,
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
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        if (!controller.signal.aborted) {
          setError(caught instanceof ApiError ? caught.message : 'Tokenizers could not be loaded. Try again.');
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [projectFilter, query, algorithmFilter, statusFilter, reloadKey]);

  const hasActiveRuns = Boolean(data?.items.some((item) => item.status === 'queued' || item.status === 'training'));
  useEffect(() => {
    if (!hasActiveRuns) return;
    const timer = window.setInterval(() => setReloadKey((key) => key + 1), 2000);
    return () => window.clearInterval(timer);
  }, [hasActiveRuns]);

  const hasProjects = projects.length > 0;
  const hasFilters = query !== '' || projectFilter !== 'all' || algorithmFilter !== 'all' || statusFilter !== 'all';
  const defaultProjectId = projectFilter !== 'all' ? projectFilter : undefined;

  const setProject = (value: string) => {
    setProjectFilter(value);
    const next = new URLSearchParams(searchParams);
    if (value === 'all') next.delete('project');
    else next.set('project', value);
    setSearchParams(next, { replace: true });
  };

  const clearFilters = () => {
    setSearchInput('');
    setQuery('');
    setAlgorithmFilter('all');
    setStatusFilter('all');
    setProject('all');
  };

  const requireProject = (action: () => void) => {
    if (!hasProjects) {
      push({ kind: 'info', title: 'Create a project first', description: 'Tokenizer versions belong to a project.' });
      return;
    }
    action();
  };

  const totalLabel = loading ? 'Loading' : `${data?.total ?? 0} ${pluralize(data?.total ?? 0, 'tokenizer version')}`;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Develop"
        title="Tokenizers"
        description="Train real BPE, WordPiece, and Unigram tokenizers, import validated Hugging Face artifacts, inspect real encoding, and export verified tokenizer.json files."
        actions={
          <>
            <Button variant="secondary" onClick={() => setUnexusOpen(true)} disabled={!projectsLoaded || !hasProjects}>
              <Languages size={14} aria-hidden="true" />
              uNexus v0.1
            </Button>
            <Button variant="secondary" onClick={() => requireProject(() => setImportOpen(true))} disabled={!projectsLoaded || !hasProjects}>
              <Upload size={14} aria-hidden="true" />
              Import tokenizer
            </Button>
            <Button onClick={() => requireProject(() => setTrainOpen(true))} disabled={!projectsLoaded || !hasProjects}>
              <Plus size={15} aria-hidden="true" />
              Train tokenizer
            </Button>
          </>
        }
      />

      <ContextHelp lessonIds={['tokenizers-and-token-counts']} />

      <section aria-label="Tokenizer list" className="panel overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-line p-4 xl:flex-row xl:items-center xl:justify-between">
          <div className="relative w-full xl:max-w-[300px]">
            <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-faint" aria-hidden="true" />
            <input
              type="search"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              placeholder="Search tokenizers…"
              aria-label="Search tokenizers by name or identifier"
              className="control h-9 pl-9"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <select
              value={projectFilter}
              onChange={(event) => setProject(event.target.value)}
              aria-label="Filter by project"
              className="control select-control h-8 w-auto max-w-[210px] text-[12px]"
            >
              <option value="all">All projects</option>
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
            <select
              value={algorithmFilter}
              onChange={(event) => setAlgorithmFilter(event.target.value as 'all' | TokenizerAlgorithm)}
              aria-label="Filter by algorithm"
              className="control select-control h-8 w-auto text-[12px]"
            >
              <option value="all">All algorithms</option>
              {ALGORITHM_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <div role="group" aria-label="Filter by status" className="flex items-center gap-0.5 rounded-md border border-line bg-canvas p-0.5">
              {STATUS_FILTERS.map((filter) => (
                <button
                  key={filter.value}
                  type="button"
                  aria-pressed={statusFilter === filter.value}
                  onClick={() => setStatusFilter(filter.value)}
                  className={cn(
                    'h-7 rounded px-2.5 text-[12px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
                    statusFilter === filter.value ? 'bg-raised text-ink' : 'text-muted hover:text-ink',
                  )}
                >
                  {filter.label}
                </button>
              ))}
            </div>
            <span className="font-mono text-[10.5px] uppercase tracking-[0.08em] text-faint">{totalLabel}</span>
          </div>
        </div>

        {error ? (
          <ErrorState
            title="Tokenizers could not be loaded"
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
              title="No tokenizers match these filters"
              description="Try a different search term, project, algorithm, or status filter."
              action={
                <Button variant="secondary" size="sm" onClick={clearFilters}>
                  Clear filters
                </Button>
              }
            />
          ) : projectsLoaded && !hasProjects ? (
            <EmptyState
              icon={FolderPlus}
              title="Create a project first"
              description="Tokenizer versions belong to a project. Create a project, add a dataset, then return here to train or import a tokenizer."
              action={
                <Button size="sm" onClick={() => navigate('/projects')}>
                  Go to projects
                </Button>
              }
            />
          ) : (
            <EmptyState
              icon={Braces}
              title="No tokenizers yet"
              description="Train a real tokenizer on a dataset version or import a compatible Hugging Face tokenizer.json. Original files are preserved unchanged."
              action={
                <>
                  <Button size="sm" onClick={() => requireProject(() => setTrainOpen(true))}>
                    <Plus size={14} aria-hidden="true" />
                    Train tokenizer
                  </Button>
                  <Button variant="secondary" size="sm" onClick={() => requireProject(() => setImportOpen(true))}>
                    <Upload size={14} aria-hidden="true" />
                    Import tokenizer
                  </Button>
                </>
              }
            />
          )
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[880px] border-collapse text-left">
              <thead>
                <tr className="border-b border-line bg-raised/40">
                  {['Tokenizer', 'Algorithm', 'Vocabulary', 'Special', 'Project', 'Status', 'Updated'].map((label) => (
                    <th key={label} scope="col" className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint first:pl-5">
                      {label}
                    </th>
                  ))}
                  <th scope="col" className="w-12 py-2.5 pl-3 pr-5">
                    <span className="sr-only">Open tokenizer</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.items.map((tokenizer) => (
                  <tr key={tokenizer.id} className="group transition-colors hover:bg-raised/40">
                    <td className="py-3 pl-5 pr-3">
                      <Link
                        to={`/tokenizers/${tokenizer.id}`}
                        className="flex min-w-0 items-center gap-3 rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                      >
                        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-line bg-raised text-accent-bright">
                          <Braces size={15} strokeWidth={1.8} aria-hidden="true" />
                        </span>
                        <span className="min-w-0">
                          <span className="flex flex-wrap items-center gap-2">
                            <span className="truncate text-[13px] font-medium text-ink transition-colors group-hover:text-accent-bright">
                              {tokenizer.name}
                            </span>
                            <Badge tone="outline">{tokenizer.version}</Badge>
                            <Badge tone={tokenizer.source === 'trained' ? 'accent' : 'neutral'}>
                              {SOURCE_LABELS[tokenizer.source]}
                            </Badge>
                          </span>
                          <span className="mt-0.5 block truncate font-mono text-[10.5px] text-faint">
                            {tokenizer.identifier}
                          </span>
                        </span>
                      </Link>
                    </td>
                    <td className="whitespace-nowrap px-3 py-3">
                      <Badge tone="outline">{ALGORITHM_LABELS[tokenizer.algorithm]}</Badge>
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 font-mono text-[11.5px] text-subtle">
                      {tokenizer.actual_vocab_size !== null ? formatNumber(tokenizer.actual_vocab_size) : '—'}
                      <span className="ml-1 text-[10px] text-faint">
                        {tokenizer.status === 'ready' ? 'actual' : `of ${formatNumber(tokenizer.vocab_size)}`}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 font-mono text-[11.5px] text-subtle">
                      {formatNumber(tokenizer.special_tokens_count)}
                    </td>
                    <td className="max-w-[180px] truncate px-3 py-3 text-[12px] text-muted">{tokenizer.project_name}</td>
                    <td className="whitespace-nowrap px-3 py-3">
                      <Badge tone={TOKENIZER_STATUS_TONES[tokenizer.status]} dot>
                        {TOKENIZER_STATUS_LABELS[tokenizer.status]}
                      </Badge>
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-[11.5px] text-faint">
                      {formatRelativeDate(tokenizer.created_at)}
                    </td>
                    <td className="py-3 pl-3 pr-5 text-right">
                      <Link
                        to={`/tokenizers/${tokenizer.id}`}
                        aria-label={`Open ${tokenizer.name} ${tokenizer.version}`}
                        className="inline-flex h-7 w-7 items-center justify-center rounded text-faint transition-colors hover:bg-raised hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                      >
                        <ChevronRight size={15} aria-hidden="true" />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <TrainTokenizerModal
        open={trainOpen}
        projects={projects}
        defaultProjectId={defaultProjectId}
        onClose={() => setTrainOpen(false)}
        onQueued={(tokenizer) => {
          setTrainOpen(false);
          push({
            kind: 'success',
            title: 'Tokenizer training queued',
            description: `${tokenizer.name} ${tokenizer.version} · ${ALGORITHM_LABELS[tokenizer.algorithm]} on a real corpus`,
          });
          navigate(`/tokenizers/${tokenizer.id}`);
        }}
      />

      <ImportTokenizerModal
        open={importOpen}
        projects={projects}
        defaultProjectId={defaultProjectId}
        maxBytes={maxBytes}
        onClose={() => setImportOpen(false)}
        onImported={(tokenizer) => {
          setImportOpen(false);
          push({
            kind: 'success',
            title: 'Tokenizer imported',
            description: `${tokenizer.name} ${tokenizer.version} · original bytes preserved unchanged`,
          });
          navigate(`/tokenizers/${tokenizer.id}`);
        }}
      />

      <UnexusModal
        open={unexusOpen}
        projects={projects}
        defaultProjectId={defaultProjectId}
        onClose={() => setUnexusOpen(false)}
        onImported={(tokenizer) => {
          setUnexusOpen(false);
          push({
            kind: 'success',
            title: 'uNexus tokenizer imported',
            description: `${tokenizer.name} ${tokenizer.version} · source checksum ${tokenizer.artifact_sha256?.slice(0, 12) ?? ''}…`,
          });
          navigate(`/tokenizers/${tokenizer.id}`);
        }}
      />
    </div>
  );
}
