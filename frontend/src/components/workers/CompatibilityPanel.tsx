import { useCallback, useEffect, useState } from 'react';
import { Cpu, RefreshCw, ShieldCheck, XCircle } from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Field, Input } from '@/components/ui/Field';
import { Skeleton } from '@/components/ui/Skeleton';
import { ApiError, workersApi } from '@/lib/api';
import { formatDateTime, formatNumber } from '@/lib/format';
import type { WorkerCompatibilityItem } from '@/lib/types';

function friendly(caught: unknown, fallback: string): string {
  if (caught instanceof ApiError) return caught.message;
  if (caught instanceof Error) return caught.message;
  return fallback;
}

function formatMb(value: number | null): string {
  if (value === null || value === undefined) return 'Not reported';
  return `${formatNumber(value)} MB`;
}

interface CompatibilityFilters {
  minRamMb: number;
  minVramMb: number;
  requireTorch: boolean;
  requireCuda: boolean;
}

const DEFAULT_FILTERS: CompatibilityFilters = {
  minRamMb: 0,
  minVramMb: 0,
  requireTorch: true,
  requireCuda: false,
};

function CompatibilityRow({
  item,
  onSelect,
}: {
  item: WorkerCompatibilityItem;
  onSelect?: (workerId: string) => void;
}) {
  return (
    <li className="rounded-md border border-line bg-canvas px-3.5 py-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => onSelect?.(item.worker_id)}
              className="truncate text-left text-[12.5px] font-medium text-ink hover:text-accent-bright"
            >
              {item.display_name}
            </button>
            <Badge tone={item.online ? 'success' : 'neutral'} dot>
              {item.online ? 'online' : 'offline'}
            </Badge>
            <Badge tone={item.compatible ? 'success' : 'warning'}>
              {item.compatible ? 'compatible' : 'not compatible'}
            </Badge>
            <Badge tone="outline">{item.environment}</Badge>
          </div>
          <p className="mt-0.5 font-mono text-[10px] text-faint">
            {item.name}
            {item.worker_version ? ` - agent ${item.worker_version}` : ''}
            {item.last_heartbeat_at ? ` - heartbeat ${formatDateTime(item.last_heartbeat_at)}` : ''}
          </p>
        </div>
      </div>
      <div className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-[11px] text-muted sm:grid-cols-4">
        <span>CPU: {item.cpu_count ?? 'Not reported'} threads</span>
        <span>RAM: {formatMb(item.ram_total_mb)}</span>
        <span>RAM free: {formatMb(item.ram_free_mb)}</span>
        <span>GPUs: {item.gpu_count}</span>
        <span>VRAM: {formatMb(item.vram_total_mb)}</span>
        <span>VRAM free: {formatMb(item.vram_free_mb)}</span>
        <span>CUDA: {item.cuda_available ? 'verified' : 'not verified'}</span>
        <span>
          PyTorch: {item.torch_installed ? (item.torch_version ?? 'installed') : 'not installed'}
        </span>
      </div>
      {item.reasons.length > 0 ? (
        <ul className="mt-2 space-y-1">
          {item.reasons.map((reason) => (
            <li key={reason} className="flex items-start gap-1.5 text-[11.5px] leading-4 text-warning-bright">
              <XCircle size={12} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span>{reason}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 flex items-center gap-1.5 text-[11.5px] text-success-bright">
          <ShieldCheck size={12} aria-hidden="true" />
          Meets the selected memory, PyTorch, and CUDA requirements.
        </p>
      )}
    </li>
  );
}

export function CompatibilityPanel({
  refreshKey,
  onSelectWorker,
}: {
  refreshKey?: number;
  onSelectWorker?: (workerId: string) => void;
}) {
  const [minRam, setMinRam] = useState('');
  const [minVram, setMinVram] = useState('');
  const [requireTorch, setRequireTorch] = useState(true);
  const [requireCuda, setRequireCuda] = useState(false);
  const [applied, setApplied] = useState<CompatibilityFilters>(DEFAULT_FILTERS);
  const [items, setItems] = useState<WorkerCompatibilityItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      try {
        const response = await workersApi.compatibility({
          min_ram_mb: applied.minRamMb,
          min_vram_mb: applied.minVramMb,
          require_torch: applied.requireTorch,
          require_cuda: applied.requireCuda,
          signal,
        });
        setItems(response.items);
        setError(null);
      } catch (caught) {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        setError(friendly(caught, 'Could not check worker compatibility.'));
      } finally {
        setLoading(false);
      }
    },
    [applied],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load, refreshKey]);

  const applyFilters = () => {
    const ram = minRam.trim() === '' ? 0 : Number(minRam);
    const vram = minVram.trim() === '' ? 0 : Number(minVram);
    setApplied({
      minRamMb: Number.isFinite(ram) && ram > 0 ? Math.round(ram) : 0,
      minVramMb: Number.isFinite(vram) && vram > 0 ? Math.round(vram) : 0,
      requireTorch,
      requireCuda,
    });
  };

  return (
    <section className="panel p-4 sm:p-5" aria-labelledby="worker-compatibility-heading">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Cpu size={15} className="text-accent" aria-hidden="true" />
            <h2 id="worker-compatibility-heading" className="text-[14px] font-semibold text-ink">
              Worker compatibility
            </h2>
          </div>
          <p className="mt-1 max-w-2xl text-[12px] leading-5 text-muted">
            Check which of your workers can satisfy a training run. Only you can assign your own
            workers; compatible does not mean a job starts automatically. The Training Center still
            requires you to press Start training and runs its own validation before dispatch.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={() => void load()} loading={loading}>
          <RefreshCw size={13} aria-hidden="true" />
          Refresh
        </Button>
      </div>

      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Minimum RAM (MB)" hint="Free memory checked against the worker's available RAM.">
          <Input
            type="number"
            min={0}
            step={256}
            value={minRam}
            onChange={(event) => setMinRam(event.target.value)}
            placeholder="4096"
            className="font-mono text-[12.5px]"
          />
        </Field>
        <Field label="Minimum GPU memory (MB)" hint="Requires verified CUDA free VRAM.">
          <Input
            type="number"
            min={0}
            step={256}
            value={minVram}
            onChange={(event) => setMinVram(event.target.value)}
            placeholder="0"
            className="font-mono text-[12.5px]"
          />
        </Field>
        <div className="flex flex-col justify-end gap-2 pb-1">
          <label className="flex cursor-pointer items-center gap-2 text-[12px] text-subtle">
            <input
              type="checkbox"
              checked={requireTorch}
              onChange={(event) => setRequireTorch(event.target.checked)}
              className="h-4 w-4 rounded border-line bg-canvas accent-[#8492f7]"
            />
            Require PyTorch
          </label>
          <label className="flex cursor-pointer items-center gap-2 text-[12px] text-subtle">
            <input
              type="checkbox"
              checked={requireCuda}
              onChange={(event) => setRequireCuda(event.target.checked)}
              className="h-4 w-4 rounded border-line bg-canvas accent-[#8492f7]"
            />
            Require verified CUDA
          </label>
        </div>
        <div className="flex items-end">
          <Button variant="secondary" onClick={applyFilters} className="w-full">
            Apply filters
          </Button>
        </div>
      </div>

      {error ? (
        <Alert variant="error" className="mt-4">
          {error}
        </Alert>
      ) : null}

      {loading && items.length === 0 ? (
        <div className="mt-4 space-y-2">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-20 w-full" />
        </div>
      ) : items.length === 0 ? (
        <p className="mt-4 rounded-md border border-dashed border-line px-3 py-4 text-[12px] text-faint">
          No workers are registered in your workspace yet. Add a worker and pair it to check
          compatibility.
        </p>
      ) : (
        <ul className="mt-4 space-y-2">
          {items.map((item) => (
            <CompatibilityRow key={item.worker_id} item={item} onSelect={onSelectWorker} />
          ))}
        </ul>
      )}
    </section>
  );
}
