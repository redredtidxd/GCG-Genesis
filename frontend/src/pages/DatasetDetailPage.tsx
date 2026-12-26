import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  Archive,
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  Database,
  Plus,
  RotateCcw,
  Search,
  SearchX,
  Trash2,
  Upload,
} from 'lucide-react';

import { DatasetPipelinePanel } from '@/components/datasets/DatasetPipelinePanel';
import { ImportVersionModal } from '@/components/datasets/ImportVersionModal';
import { TokenizationPanel } from '@/components/datasets/TokenizationPanel';
import { Alert } from '@/components/ui/Alert';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { ContextHelp } from '@/components/tutorial/ContextHelp';
import { Button } from '@/components/ui/Button';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { Field, Input } from '@/components/ui/Field';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, datasetsApi, platformApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { FORMAT_LABELS, SPLIT_LABELS, SPLIT_TONES } from '@/lib/datasets';
import {
  formatBytes,
  formatDateTime,
  formatNumber,
  formatRelativeDate,
  pluralize,
} from '@/lib/format';
import type {
  DatasetDetail,
  DatasetRecordListResponse,
  DatasetVersion,
  RecordSplit,
} from '@/lib/types';

type DialogKind = 'archive' | 'restore' | 'delete' | null;
type SplitFilter = 'all' | RecordSplit;
type DuplicateFilter = 'all' | 'only' | 'exclude';

const PAGE_SIZE = 25;

function DetailSkeleton() {
  return (
    <div className="space-y-6" role="status" aria-label="Loading dataset">
      <div>
        <Skeleton className="h-4 w-24" />
        <div className="mt-5 flex items-center gap-3">
          <Skeleton className="h-7 w-64 max-w-[60vw]" />
          <Skeleton className="h-5 w-16" />
        </div>
        <Skeleton className="mt-3 h-3 w-40" />
      </div>
      <div className="grid grid-cols-12 gap-4">
        <div className="panel col-span-12 p-5 xl:col-span-4">
          <Skeleton className="h-4 w-24" />
          <div className="mt-5 space-y-3">
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-12 w-full" />
          </div>
        </div>
        <div className="panel col-span-12 p-5 xl:col-span-8">
          <Skeleton className="h-4 w-32" />
          <div className="mt-6 grid gap-4 sm:grid-cols-2">
            {[0, 1, 2, 3, 4, 5].map((item) => (
              <Skeleton key={item} className="h-4 w-full" />
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

function PanelHeader({ title, action }: { title: string; action?: ReactNode }) {
  return (
    <div className="flex min-h-[46px] shrink-0 flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-2">
      <h2 className="text-[13px] font-medium text-ink">{title}</h2>
      {action}
    </div>
  );
}

function MetricBox({
  label,
  value,
  hint,
  muted = false,
}: {
  label: string;
  value: string;
  hint?: string;
  muted?: boolean;
}) {
  return (
    <div className="rounded-md border border-line bg-canvas px-3.5 py-3">
      <p className="font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">{label}</p>
      <p
        className={cn(
          'mt-1.5 leading-tight',
          muted ? 'text-[13px] font-medium text-faint' : 'font-mono text-[19px] font-medium tracking-[-0.02em] text-ink',
        )}
      >
        {value}
      </p>
      {hint ? <p className="mt-1.5 text-[11px] leading-4 text-faint">{hint}</p> : null}
    </div>
  );
}

function ParseForm({
  seed,
  setSeed,
  train,
  setTrain,
  validation,
  setValidation,
  test,
  setTest,
  errors,
  clearError,
}: {
  seed: string;
  setSeed: (value: string) => void;
  train: string;
  setTrain: (value: string) => void;
  validation: string;
  setValidation: (value: string) => void;
  test: string;
  setTest: (value: string) => void;
  errors: Record<string, string>;
  clearError: (key: string) => void;
}) {
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <Field label="Seed" error={errors.seed} hint="Whole number from 0 to 2,147,483,647.">
        <Input
          type="number"
          inputMode="numeric"
          min={0}
          step={1}
          value={seed}
          onChange={(event) => {
            setSeed(event.target.value);
            clearError('seed');
          }}
          className="font-mono text-[12.5px]"
        />
      </Field>
      <Field label="Train %" error={errors.train_percent}>
        <Input
          type="number"
          inputMode="numeric"
          min={1}
          max={100}
          step={1}
          value={train}
          onChange={(event) => {
            setTrain(event.target.value);
            clearError('train_percent');
          }}
          className="font-mono text-[12.5px]"
        />
      </Field>
      <Field label="Validation %" error={errors.validation_percent}>
        <Input
          type="number"
          inputMode="numeric"
          min={0}
          max={100}
          step={1}
          value={validation}
          onChange={(event) => {
            setValidation(event.target.value);
            clearError('validation_percent');
          }}
          className="font-mono text-[12.5px]"
        />
      </Field>
      <Field label="Test %" error={errors.test_percent}>
        <Input
          type="number"
          inputMode="numeric"
          min={0}
          max={100}
          step={1}
          value={test}
          onChange={(event) => {
            setTest(event.target.value);
            clearError('test_percent');
          }}
          className="font-mono text-[12.5px]"
        />
      </Field>
    </div>
  );
}

function SplitPanel({
  dataset,
  version,
  onUpdated,
}: {
  dataset: DatasetDetail;
  version: DatasetVersion;
  onUpdated: (version: DatasetVersion) => void;
}) {
  const { push } = useToast();
  const manifest = version.split;
  const [seed, setSeed] = useState(String(manifest?.seed ?? 42));
  const [train, setTrain] = useState(String(manifest?.ratios.train ?? 90));
  const [validation, setValidation] = useState(String(manifest?.ratios.validation ?? 5));
  const [test, setTest] = useState(String(manifest?.ratios.test ?? 5));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [generalError, setGeneralError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const archived = dataset.status === 'archived';

  const clearError = (key: string) => {
    setErrors((current) => {
      if (!current[key]) return current;
      const next = { ...current };
      delete next[key];
      return next;
    });
    setGeneralError(null);
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setGeneralError(null);
    const next: Record<string, string> = {};
    const parse = (value: string) => (/^\d+$/.test(value.trim()) ? Number(value.trim()) : Number.NaN);
    const seedValue = parse(seed);
    const trainValue = parse(train);
    const validationValue = parse(validation);
    const testValue = parse(test);

    if (!Number.isInteger(seedValue) || seedValue < 0 || seedValue > 2_147_483_647) {
      next.seed = 'Seed must be a whole number from 0 to 2,147,483,647.';
    }
    if (!Number.isInteger(trainValue) || trainValue < 1 || trainValue > 100) {
      next.train_percent = 'Train must be at least 1 and at most 100.';
    }
    if (!Number.isInteger(validationValue) || validationValue < 0 || validationValue > 100) {
      next.validation_percent = 'Use a whole number from 0 to 100.';
    }
    if (!Number.isInteger(testValue) || testValue < 0 || testValue > 100) {
      next.test_percent = 'Use a whole number from 0 to 100.';
    }
    if (
      !next.train_percent &&
      !next.validation_percent &&
      !next.test_percent &&
      trainValue + validationValue + testValue !== 100
    ) {
      next.train_percent = 'Percentages must add up to 100.';
    }
    setErrors(next);
    if (Object.keys(next).length > 0) {
      return;
    }

    setPending(true);
    try {
      const updated = await datasetsApi.createSplit(dataset.id, version.id, {
        seed: seedValue,
        train_percent: trainValue,
        validation_percent: validationValue,
        test_percent: testValue,
      });
      onUpdated(updated);
      push({
        kind: 'success',
        title: manifest ? 'Split updated' : 'Split created',
        description: `${formatNumber(updated.train_count)} train · ${formatNumber(updated.validation_count)} validation · ${formatNumber(updated.test_count)} test`,
      });
    } catch (caught) {
      if (caught instanceof ApiError) {
        const mapped: Record<string, string> = {};
        const other: string[] = [];
        for (const [field, message] of Object.entries(caught.fields)) {
          if (
            field === 'seed' ||
            field === 'train_percent' ||
            field === 'validation_percent' ||
            field === 'test_percent'
          ) {
            mapped[field] = message;
          } else {
            other.push(message);
          }
        }
        setErrors(mapped);
        if (other.length > 0) setGeneralError(other[0]);
        else if (Object.keys(mapped).length === 0) setGeneralError(caught.message);
      } else {
        setGeneralError('The split could not be created. Try again.');
      }
    } finally {
      setPending(false);
    }
  };

  const counts = manifest?.counts ?? {
    train: version.train_count,
    validation: version.validation_count,
    test: version.test_count,
  };

  return (
    <section className="panel overflow-hidden" aria-labelledby="split-heading">
      <PanelHeader
        title="Train / validation / test split"
        action={
          manifest ? (
            <Badge tone="success" dot>
              Split created
            </Badge>
          ) : (
            <Badge tone="outline">Not split</Badge>
          )
        }
      />
      <div className="px-5 py-4">
        <p className="max-w-[820px] text-[12px] leading-5 text-muted">
          Duplicate records are excluded. Every other record is assigned by SHA-256 of{' '}
          <span className="font-mono text-[11.5px] text-subtle">seed:record_index</span> into train,
          validation, or test buckets. The same seed, percentages, and source file always produce the
          same assignment. Saving replaces the current split.
        </p>

        <div className="mt-4 grid gap-3 sm:grid-cols-3">
          {(['train', 'validation', 'test'] as const).map((key) => (
            <div key={key} className="rounded-md border border-line bg-canvas px-3.5 py-3">
              <p className="flex items-center gap-2 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                {SPLIT_LABELS[key]}
                {manifest ? (
                  <span className="text-faint/80">· {manifest.ratios[key]}%</span>
                ) : null}
              </p>
              <p className="mt-1.5 font-mono text-[21px] font-medium leading-none text-ink">
                {formatNumber(counts[key])}
              </p>
              <p className="mt-2 text-[11px] text-faint">
                {manifest ? `${pluralize(counts[key], 'record')}` : 'Not assigned yet'}
              </p>
            </div>
          ))}
        </div>

        {manifest ? (
          <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-1.5 font-mono text-[10.5px] text-faint">
            <div className="flex gap-1.5">
              <dt>Algorithm</dt>
              <dd className="text-muted">{manifest.algorithm}</dd>
            </div>
            <div className="flex gap-1.5">
              <dt>Seed</dt>
              <dd className="text-muted">{manifest.seed}</dd>
            </div>
            <div className="flex gap-1.5">
              <dt>Duplicates</dt>
              <dd className="text-muted">excluded</dd>
            </div>
            <div className="flex gap-1.5">
              <dt>Created</dt>
              <dd className="text-muted">{version.split_created_at ? formatDateTime(version.split_created_at) : '—'}</dd>
            </div>
          </dl>
        ) : null}

        <form onSubmit={(event) => void handleSubmit(event)} noValidate className="mt-5 border-t border-line pt-4">
          {generalError ? (
            <Alert variant="error" className="mb-3">
              {generalError}
            </Alert>
          ) : null}
          {archived ? (
            <Alert variant="info" className="mb-3">
              Restore this dataset to change its split.
            </Alert>
          ) : null}
          <ParseForm
            seed={seed}
            setSeed={setSeed}
            train={train}
            setTrain={setTrain}
            validation={validation}
            setValidation={setValidation}
            test={test}
            setTest={setTest}
            errors={errors}
            clearError={clearError}
          />
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <Button type="submit" loading={pending} disabled={archived}>
              {manifest ? 'Update split' : 'Create split'}
            </Button>
            <span className="text-[11.5px] text-faint">
              Splits assign {formatNumber(version.unique_count)} unique{' '}
              {pluralize(version.unique_count, 'record')}. Duplicate records stay unsplit.
            </span>
          </div>
        </form>
      </div>
    </section>
  );
}

function RecordsPanel({ datasetId, version }: { datasetId: string; version: DatasetVersion }) {
  const [data, setData] = useState<DatasetRecordListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [searchInput, setSearchInput] = useState('');
  const [query, setQuery] = useState('');
  const [split, setSplit] = useState<SplitFilter>('all');
  const [duplicate, setDuplicate] = useState<DuplicateFilter>('all');
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(searchInput.trim()), 250);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    setData(null);
    datasetsApi
      .listRecords(datasetId, version.id, {
        split: split === 'all' ? undefined : split,
        duplicate,
        search: query || undefined,
        limit: PAGE_SIZE,
        offset,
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
          setError(caught instanceof ApiError ? caught.message : 'Samples could not be loaded. Try again.');
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [datasetId, version.id, version.split_created_at, split, duplicate, query, offset, reloadKey]);

  const hasRecordFilters = split !== 'all' || duplicate !== 'all' || query !== '';
  const clearRecordFilters = () => {
    setSearchInput('');
    setQuery('');
    setSplit('all');
    setDuplicate('all');
    setOffset(0);
  };

  const total = data?.total ?? 0;
  const start = total === 0 ? 0 : offset + 1;
  const end = offset + (data?.items.length ?? 0);

  return (
    <section className="panel overflow-hidden" aria-labelledby="samples-heading">
      <PanelHeader
        title="Samples"
        action={
          <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-faint">
            {version.record_count.toLocaleString('en-US')} stored {pluralize(version.record_count, 'record')}
          </span>
        }
      />
      <div className="flex flex-col gap-3 border-b border-line p-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="relative w-full lg:max-w-[300px]">
          <Search
            size={15}
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-faint"
            aria-hidden="true"
          />
          <input
            type="search"
            value={searchInput}
            onChange={(event) => {
              setSearchInput(event.target.value);
              setOffset(0);
            }}
            placeholder="Search record text…"
            aria-label="Search records by text"
            className="control h-9 pl-9"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <select
            value={split}
            onChange={(event) => {
              setSplit(event.target.value as SplitFilter);
              setOffset(0);
            }}
            aria-label="Filter records by split"
            className="control select-control h-8 w-auto text-[12px]"
          >
            <option value="all">All splits</option>
            <option value="train">Train</option>
            <option value="validation">Validation</option>
            <option value="test">Test</option>
          </select>
          <select
            value={duplicate}
            onChange={(event) => {
              setDuplicate(event.target.value as DuplicateFilter);
              setOffset(0);
            }}
            aria-label="Filter duplicate records"
            className="control select-control h-8 w-auto text-[12px]"
          >
            <option value="all">All records</option>
            <option value="exclude">Unique only</option>
            <option value="only">Duplicates only</option>
          </select>
          {hasRecordFilters ? (
            <Button variant="ghost" size="sm" onClick={clearRecordFilters}>
              Clear
            </Button>
          ) : null}
        </div>
      </div>

      {error ? (
        <ErrorState
          title="Samples could not be loaded"
          message={error}
          onRetry={() => setReloadKey((key) => key + 1)}
          className="border-0 bg-transparent"
        />
      ) : loading || !data ? (
        <div className="space-y-3 p-5" role="status" aria-label="Loading samples">
          {[0, 1, 2, 3].map((item) => (
            <div key={item} className="space-y-2">
              <Skeleton className="h-3.5 w-full" />
              <Skeleton className="h-3 w-2/3" />
            </div>
          ))}
        </div>
      ) : data.items.length === 0 ? (
        hasRecordFilters ? (
          <EmptyState
            icon={SearchX}
            title="No records match these filters"
            description="Try different text, split, or duplicate filters."
            action={
              <Button variant="secondary" size="sm" onClick={clearRecordFilters}>
                Clear filters
              </Button>
            }
            compact
          />
        ) : (
          <EmptyState
            icon={Database}
            title="No records stored"
            description="This version has no parsed records."
            compact
          />
        )
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] border-collapse text-left">
              <thead>
                <tr className="border-b border-line bg-raised/40">
                  <th scope="col" className="py-2.5 pl-5 pr-3 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    #
                  </th>
                  <th scope="col" className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    Line
                  </th>
                  <th scope="col" className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    Split
                  </th>
                  <th scope="col" className="px-3 py-2.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    Text
                  </th>
                  <th scope="col" className="py-2.5 pl-3 pr-5 text-right font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-faint">
                    Chars
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.items.map((record) => (
                  <tr key={record.record_index} className="align-top">
                    <td className="whitespace-nowrap py-3 pl-5 pr-3 font-mono text-[11px] text-faint">
                      {record.record_index}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 font-mono text-[11px] text-faint">
                      {record.line_no}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3">
                      {record.split ? (
                        <Badge tone={SPLIT_TONES[record.split]}>{SPLIT_LABELS[record.split]}</Badge>
                      ) : (
                        <span className="text-[11px] text-faint">Unassigned</span>
                      )}
                    </td>
                    <td className="px-3 py-3">
                      {record.is_duplicate ? (
                        <Badge tone="warning" className="mb-1.5">
                          Duplicate
                        </Badge>
                      ) : null}
                      <p className="line-clamp-3 whitespace-pre-wrap break-words text-[12.5px] leading-5 text-subtle">
                        {record.text}
                      </p>
                    </td>
                    <td className="whitespace-nowrap py-3 pl-3 pr-5 text-right font-mono text-[11px] text-faint">
                      {record.char_count.toLocaleString('en-US')}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-3">
            <p className="font-mono text-[10.5px] text-faint">
              {formatNumber(start)}–{formatNumber(end)} of {formatNumber(total)}
            </p>
            <div className="flex items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                disabled={offset === 0}
              >
                <ChevronLeft size={14} aria-hidden="true" />
                Previous
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setOffset(offset + PAGE_SIZE)}
                disabled={end >= total}
              >
                Next
                <ChevronRight size={14} aria-hidden="true" />
              </Button>
            </div>
          </div>
        </>
      )}
    </section>
  );
}

export function DatasetDetailPage() {
  const { datasetId } = useParams<{ datasetId: string }>();
  const navigate = useNavigate();
  const { push } = useToast();
  const [dataset, setDataset] = useState<DatasetDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ kind: 'not_found' | 'other'; message: string } | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [selectedVersionId, setSelectedVersionId] = useState<string | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [dialog, setDialog] = useState<DialogKind>(null);
  const [maxUploadBytes, setMaxUploadBytes] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    platformApi
      .resources()
      .then((resources) => {
        if (active) setMaxUploadBytes(resources.limits.max_upload_bytes);
      })
      .catch(() => {
        if (active) setMaxUploadBytes(null);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!datasetId) {
      setError({ kind: 'not_found', message: 'Dataset not found.' });
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError(null);

    datasetsApi
      .get(datasetId, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return;
        setDataset(response);
        setSelectedVersionId((previous) =>
          previous && response.versions.some((version) => version.id === previous)
            ? previous
            : (response.versions[0]?.id ?? null),
        );
        setLoading(false);
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        if (!controller.signal.aborted) {
          if (caught instanceof ApiError && caught.status === 404) {
            setError({ kind: 'not_found', message: caught.message });
          } else {
            setError({
              kind: 'other',
              message: caught instanceof ApiError ? caught.message : 'The dataset could not be loaded. Try again.',
            });
          }
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [datasetId, reloadKey]);

  const selectedVersion = dataset
    ? (dataset.versions.find((version) => version.id === selectedVersionId) ?? dataset.versions[0] ?? null)
    : null;

  const handleStatusChange = async () => {
    if (!dataset || (dialog !== 'archive' && dialog !== 'restore')) return;
    const nextStatus = dialog === 'archive' ? 'archived' : 'active';
    const updated = await datasetsApi.update(dataset.id, { status: nextStatus });
    setDataset(updated);
    setDialog(null);
    push({
      kind: 'success',
      title: nextStatus === 'archived' ? 'Dataset archived' : 'Dataset restored',
      description: dataset.name,
    });
  };

  const handleDelete = async () => {
    if (!dataset) return;
    const name = dataset.name;
    await datasetsApi.remove(dataset.id);
    setDialog(null);
    push({ kind: 'success', title: 'Dataset deleted', description: name });
    navigate('/datasets');
  };

  const handleSplitUpdated = (updated: DatasetVersion) => {
    setDataset((current) => {
      if (!current) return current;
      return {
        ...current,
        versions: current.versions.map((version) => (version.id === updated.id ? updated : version)),
        latest_version:
          current.latest_version && current.latest_version.id === updated.id
            ? { ...current.latest_version, has_split: true }
            : current.latest_version,
      };
    });
  };

  const openImport = () => {
    if (!dataset) return;
    if (dataset.status === 'archived') {
      push({
        kind: 'info',
        title: 'Dataset is archived',
        description: 'Restore the dataset before importing a version.',
      });
      return;
    }
    setImportOpen(true);
  };

  return (
    <div className="space-y-6">
      <Link
        to="/datasets"
        className="inline-flex items-center gap-1.5 rounded px-0.5 py-0.5 text-[12.5px] text-muted transition-colors hover:text-ink"
      >
        <ArrowLeft size={14} aria-hidden="true" />
        Dataset Manager
      </Link>

      {loading ? (
        <DetailSkeleton />
      ) : error?.kind === 'not_found' ? (
        <div className="panel">
          <EmptyState
            icon={Database}
            title="Dataset not found"
            description="This dataset does not exist or is not available in this workspace."
            action={
              <Button variant="secondary" size="sm" onClick={() => navigate('/datasets')}>
                Back to Dataset Manager
              </Button>
            }
          />
        </div>
      ) : error ? (
        <ErrorState
          title="Dataset could not be loaded"
          message={error.message}
          onRetry={() => setReloadKey((key) => key + 1)}
        />
      ) : dataset ? (
        <>
          <header className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
            <div className="min-w-0">
              <p className="eyebrow">Dataset Manager</p>
              <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-2">
                <h1 className="break-words text-[24px] font-semibold leading-[1.2] tracking-[-0.022em] text-ink">
                  {dataset.name}
                </h1>
                <StatusBadge status={dataset.status} />
              </div>
              <p className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[11.5px] text-faint">
                <span>{dataset.identifier}</span>
                <span aria-hidden="true" className="text-line-strong">
                  /
                </span>
                <Link to={`/projects/${dataset.project_id}`} className="rounded transition-colors hover:text-ink">
                  {dataset.project_name}
                </Link>
              </p>
              {dataset.description ? (
                <p className="mt-3 max-w-[760px] whitespace-pre-wrap break-words text-[13px] leading-5 text-muted">
                  {dataset.description}
                </p>
              ) : null}
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <Button onClick={openImport} disabled={dataset.status === 'archived'}>
                <Upload size={14} aria-hidden="true" />
                Import version
              </Button>
              {dataset.status === 'archived' ? (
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
              'importing-datasets',
              'understanding-dataset-samples',
              'duplicates-and-malformed-records',
              'train-validation-test-splits',
              'tokenizers-and-token-counts',
            ]}
          />

          {dataset.status === 'archived' ? (
            <Alert variant="info">
              This dataset is archived. Versions, samples, split manifests, tokenization results,
              and pipeline artifacts remain available. Restore it to import data, change splits, run
              tokenization, or start and resume dataset pipeline runs.
            </Alert>
          ) : null}

          {dataset.versions.length === 0 ? (
            <section className="panel">
              <EmptyState
                icon={Database}
                title="No versions yet"
                description="Import a UTF-8 TXT, JSONL, CSV, or JSON file. Genesis stores the original unchanged and creates the first immutable version with real parsing statistics."
                action={
                  <Button size="sm" onClick={openImport} disabled={dataset.status === 'archived'}>
                    <Plus size={14} aria-hidden="true" />
                    Import version
                  </Button>
                }
              />
            </section>
          ) : (
            <div className="grid grid-cols-12 gap-4">
              <section className="panel col-span-12 h-fit overflow-hidden xl:col-span-4" aria-label="Dataset versions">
                <PanelHeader
                  title={`Versions · ${dataset.version_count}`}
                  action={
                    <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-faint">
                      Immutable
                    </span>
                  }
                />
                <div className="divide-y divide-line">
                  {dataset.versions.map((version) => {
                    const active = selectedVersion?.id === version.id;
                    return (
                      <button
                        key={version.id}
                        type="button"
                        aria-pressed={active}
                        onClick={() => setSelectedVersionId(version.id)}
                        className={cn(
                          'flex w-full items-center gap-3 px-5 py-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent',
                          active ? 'bg-accent-soft/60' : 'hover:bg-raised/40',
                        )}
                      >
                        <span
                          className={cn(
                            'h-9 w-0.5 shrink-0 rounded-full',
                            active ? 'bg-accent' : 'bg-transparent',
                          )}
                          aria-hidden="true"
                        />
                        <span className="min-w-0 flex-1">
                          <span className="flex flex-wrap items-center justify-between gap-2">
                            <span
                              className={cn(
                                'font-mono text-[12.5px] font-medium',
                                active ? 'text-ink' : 'text-subtle',
                              )}
                            >
                              {version.version}
                            </span>
                            <Badge tone="outline">{FORMAT_LABELS[version.format]}</Badge>
                          </span>
                          <span className="mt-1 block text-[11.5px] text-faint">
                            {formatNumber(version.record_count)} records · {version.duplicate_count} duplicate
                            {version.duplicate_count === 1 ? '' : 's'} · {formatRelativeDate(version.created_at)}
                          </span>
                          {version.split ? (
                            <span className="mt-1 block text-[11px] text-faint">
                              Split: {version.train_count} / {version.validation_count} / {version.test_count}
                            </span>
                          ) : null}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </section>

              {selectedVersion ? (
                <div className="col-span-12 space-y-4 xl:col-span-8">
                  <section className="panel overflow-hidden" aria-labelledby="version-overview-heading">
                    <PanelHeader
                      title="Version overview"
                      action={
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge tone="outline">{FORMAT_LABELS[selectedVersion.format]}</Badge>
                          <span className="font-mono text-[11px] text-faint">{selectedVersion.version}</span>
                        </div>
                      }
                    />
                    <div className="px-5 py-4">
                      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
                        <div className="min-w-0">
                          <h3 id="version-overview-heading" className="break-all text-[13px] font-medium text-ink">
                            {selectedVersion.source_filename}
                          </h3>
                          <p className="mt-1 break-all font-mono text-[10.5px] text-faint" title={selectedVersion.sha256}>
                            sha256 {selectedVersion.sha256}
                          </p>
                        </div>
                        <p className="shrink-0 text-[11.5px] text-faint">
                          Imported {formatDateTime(selectedVersion.created_at)} ·{' '}
                          {selectedVersion.encoding.toUpperCase()}
                        </p>
                      </div>

                      {selectedVersion.notes ? (
                        <p className="mt-3 whitespace-pre-wrap break-words rounded-md border border-line bg-raised/40 px-3 py-2.5 text-[12.5px] leading-5 text-muted">
                          {selectedVersion.notes}
                        </p>
                      ) : null}

                      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                        <MetricBox
                          label="Records"
                          value={formatNumber(selectedVersion.record_count)}
                          hint={`${formatNumber(selectedVersion.unique_count)} unique after duplicate check`}
                        />
                        <MetricBox
                          label="Duplicates"
                          value={formatNumber(selectedVersion.duplicate_count)}
                          hint="Same text after whitespace normalization"
                        />
                        <MetricBox
                          label="Empty"
                          value={formatNumber(selectedVersion.empty_count)}
                          hint="Blank lines or blank text values"
                        />
                        <MetricBox
                          label="Malformed"
                          value={formatNumber(selectedVersion.malformed_count)}
                          hint="Rows or items that could not be parsed"
                        />
                        <MetricBox
                          label="Characters"
                          value={formatNumber(selectedVersion.char_count)}
                          hint="Sum of stored record text"
                        />
                        <MetricBox
                          label="Source file"
                          value={formatBytes(selectedVersion.byte_size)}
                          hint={selectedVersion.format.toUpperCase()}
                        />
                        <MetricBox
                          label="Text field"
                          value={selectedVersion.text_field ?? 'None (line-based)'}
                          muted={!selectedVersion.text_field}
                          hint={selectedVersion.format === 'txt' ? 'TXT uses one record per line' : 'Field or column read during import'}
                        />
                        <MetricBox
                          label="Tokens"
                          value="Run a tokenizer"
                          muted
                          hint="Real counts appear in Tokenization below. No token count is estimated."
                        />
                      </div>

                      {selectedVersion.issues.length > 0 ? (
                        <div className="mt-4 border-t border-line pt-4">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <h4 className="text-[12.5px] font-medium text-ink">Malformed row examples</h4>
                            <Badge tone="warning">
                              {selectedVersion.issues.length} of {selectedVersion.malformed_count} shown
                            </Badge>
                          </div>
                          <ul className="mt-2.5 divide-y divide-line/70 rounded-md border border-line bg-canvas">
                            {selectedVersion.issues.map((issue, index) => (
                              <li
                                key={`${issue.line}-${index}`}
                                className="flex items-start gap-3 px-3 py-2 text-[12px] leading-5"
                              >
                                <span className="w-14 shrink-0 font-mono text-[10.5px] text-faint">
                                  line {issue.line}
                                </span>
                                <span className="min-w-0 break-words text-muted">{issue.reason}</span>
                              </li>
                            ))}
                          </ul>
                        </div>
                      ) : null}
                    </div>
                  </section>

                  {dataset.status === 'archived' ? null : (
                    <SplitPanel
                      key={`split-${selectedVersion.id}`}
                      dataset={dataset}
                      version={selectedVersion}
                      onUpdated={handleSplitUpdated}
                    />
                  )}

                  <TokenizationPanel
                    key={`tokenization-${selectedVersion.id}`}
                    dataset={dataset}
                    version={selectedVersion}
                    archived={dataset.status === 'archived'}
                  />

                  <DatasetPipelinePanel
                    key={`pipeline-${selectedVersion.id}`}
                    dataset={dataset}
                    version={selectedVersion}
                    archived={dataset.status === 'archived'}
                  />

                  <RecordsPanel key={`records-${selectedVersion.id}`} datasetId={dataset.id} version={selectedVersion} />
                </div>
              ) : null}
            </div>
          )}

          <ImportVersionModal
            open={importOpen}
            dataset={dataset}
            maxUploadBytes={maxUploadBytes}
            onClose={() => setImportOpen(false)}
            onImported={(version) => {
              setImportOpen(false);
              setSelectedVersionId(version.id);
              push({
                kind: 'success',
                title: 'Version imported',
                description: `${version.version} · ${formatNumber(version.record_count)} records, ${formatNumber(version.duplicate_count)} duplicates, ${formatNumber(version.malformed_count)} malformed`,
              });
              setReloadKey((key) => key + 1);
            }}
          />

          <ConfirmDialog
            open={dialog === 'archive' || dialog === 'restore'}
            title={dialog === 'restore' ? 'Restore this dataset?' : 'Archive this dataset?'}
            description={
              dialog === 'restore'
                ? 'The dataset becomes active again. Versions and source files stay unchanged.'
                : 'Archived datasets stay in the manager with their versions and source files. You can restore this dataset at any time.'
            }
            confirmLabel={dialog === 'restore' ? 'Restore dataset' : 'Archive dataset'}
            variant="primary"
            onConfirm={handleStatusChange}
            onClose={() => setDialog(null)}
          />

          <ConfirmDialog
            open={dialog === 'delete'}
            title="Delete this dataset?"
            description="This permanently deletes the dataset, its versions, and its stored records. Source files are removed from the artifact store when no other dataset version uses them. This action cannot be undone."
            confirmLabel="Delete dataset"
            variant="danger"
            requireText={{
              value: dataset.identifier,
              label: `Type ${dataset.identifier} to confirm`,
            }}
            onConfirm={handleDelete}
            onClose={() => setDialog(null)}
          />
        </>
      ) : null}
    </div>
  );
}
