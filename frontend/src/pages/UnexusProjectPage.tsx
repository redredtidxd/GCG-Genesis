import { useEffect, useState, type ReactNode } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowUpRight,
  Boxes,
  CheckCircle2,
  Database,
  FileClock,
  Layers,
  ShieldCheck,
} from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { PageHeader } from '@/components/ui/PageHeader';
import { Skeleton } from '@/components/ui/Skeleton';
import { ApiError, importsApi, projectsApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { formatBytes, formatDateTime, formatNumber } from '@/lib/format';
import type {
  ImportArchitecturePreview,
  ImportedResourceResponse,
  Project,
  UnexusProjectView,
} from '@/lib/types';

type BadgeTone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'outline';

function obj(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}

function arr(value: unknown): Array<Record<string, unknown>> {
  return Array.isArray(value)
    ? value.filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === 'object' && !Array.isArray(item))
    : [];
}

function str(value: unknown, fallback = '—'): string {
  if (typeof value === 'string' && value.trim()) return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  return fallback;
}

function num(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function listText(value: unknown): string {
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  const record = obj(value);
  if (typeof record.reason === 'string') {
    return typeof record.line === 'number' && record.line > 0 ? `line ${record.line}: ${record.reason}` : record.reason;
  }
  return value == null ? '—' : JSON.stringify(value);
}

function toneFor(value: unknown): BadgeTone {
  const text = str(value, '').toLowerCase();
  if (['verified', 'completed', 'compatible', 'ready', 'ok', 'success'].includes(text)) return 'success';
  if (['partial', 'compatible with warnings', 'warning', 'inspection_only', 'weights_only', 'unverified'].includes(text)) return 'warning';
  if (['failed', 'incompatible', 'rejected', 'danger'].includes(text)) return 'danger';
  return 'neutral';
}

function Section({
  title,
  icon,
  children,
  action,
}: {
  title: string;
  icon?: ReactNode;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <section className="panel p-4 sm:p-5">
      <div className="mb-3.5 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-[13px] font-semibold tracking-[-0.01em] text-ink">
          {icon}
          {title}
        </h2>
        {action}
      </div>
      {children}
    </section>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1 border-b border-line/70 py-2 last:border-b-0 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
      <dt className="shrink-0 font-mono text-[10.5px] uppercase tracking-[0.08em] text-faint">{label}</dt>
      <dd className="min-w-0 break-words text-[12.5px] leading-5 text-subtle sm:text-right">{children}</dd>
    </div>
  );
}

function ProvenanceTable({ resources }: { resources: ImportedResourceResponse[] }) {
  if (resources.length === 0) {
    return <EmptyState icon={Layers} title="No imported provenance" description="This project has no imported resources yet." compact />;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[720px] text-left text-[12px]">
        <thead>
          <tr className="border-b border-line text-[10px] uppercase tracking-[0.08em] text-faint">
            <th className="py-2 pr-3 font-medium">Resource</th>
            <th className="py-2 pr-3 font-medium">Original project</th>
            <th className="py-2 pr-3 font-medium">Source path</th>
            <th className="py-2 pr-3 font-medium">Original SHA-256</th>
            <th className="py-2 pr-3 font-medium">Importer</th>
            <th className="py-2 pr-3 font-medium">Imported</th>
            <th className="py-2 font-medium">Verification</th>
          </tr>
        </thead>
        <tbody>
          {resources.map((resource) => (
            <tr key={resource.id} className="border-b border-line/60 align-top last:border-0">
              <td className="py-2 pr-3">
                <span className="font-mono text-[10.5px] text-ink">{resource.resource_type}</span>
                <p className="mt-0.5 break-all font-mono text-[9.5px] text-faint">{resource.resource_id}</p>
              </td>
              <td className="py-2 pr-3 font-mono text-[10px] text-muted">{resource.original_project_identifier}</td>
              <td className="py-2 pr-3 break-all font-mono text-[10.5px] text-muted">{resource.source_relative_path}</td>
              <td className="py-2 pr-3 font-mono text-[9.5px] text-faint" title={resource.source_sha256 ?? undefined}>{resource.source_sha256 ? `${resource.source_sha256.slice(0, 12)}…` : '—'}</td>
              <td className="py-2 pr-3 font-mono text-[10px] text-muted">v{resource.importer_version}</td>
              <td className="py-2 pr-3 whitespace-nowrap text-[11px] text-muted">{formatDateTime(resource.created_at)}</td>
              <td className="py-2"><Badge tone={toneFor(resource.verification_status)}>{resource.verification_status}</Badge></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ArchitecturePanel({ architecture }: { architecture: ImportArchitecturePreview | null }) {
  if (!architecture || !architecture.available) {
    return <Alert variant="warning">No verified architecture configuration has been imported for this project. Run an import from a real source; nothing is reconstructed.</Alert>;
  }
  const normalized = architecture.normalized_config ?? {};
  const fields = architecture.field_sources ?? {};
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={toneFor(architecture.status)}>{architecture.status}</Badge>
        <Badge tone={toneFor(architecture.compatibility)}>{architecture.compatibility}</Badge>
        {architecture.files?.map((file) => <span key={file} className="font-mono text-[10.5px] text-faint">{file}</span>)}
      </div>
      <dl className="grid grid-cols-1 gap-x-6 md:grid-cols-2">
        <Row label="Parameter count (source)">{architecture.parameter_count != null ? formatNumber(architecture.parameter_count) : '—'}</Row>
        <Row label="Documented ON-U-001">33,890,816</Row>
        {['num_layers', 'hidden_size', 'attention_heads', 'feed_forward_size', 'context_length', 'vocab_size', 'activation', 'positional_encoding', 'norm', 'tie_embeddings', 'bias', 'num_kv_heads'].map((key) => (
          <Row key={key} label={key}>
            {str(normalized[key])}
            {fields[key] ? <span className="ml-1.5 font-mono text-[9.5px] uppercase tracking-[0.06em] text-faint">[{fields[key]}]</span> : null}
          </Row>
        ))}
      </dl>
      {architecture.discrepancies && architecture.discrepancies.length > 0 ? (
        <div className="rounded-md border border-warning/25 bg-warning-soft p-3 text-warning-bright">
          <p className="flex items-center gap-1.5 text-[12px] font-medium">
            <AlertTriangle size={13} aria-hidden="true" />
            {architecture.discrepancies.length} discrepancy(ies) from the documented ON-U-001 profile — source values preserved
          </p>
          <ul className="mt-1.5 space-y-1 font-mono text-[10.5px]">
            {architecture.discrepancies.map((item) => (
              <li key={item.field}>{item.field}: source {listText(item.source_value)} vs documented {listText(item.documented_value)}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {(architecture.issues ?? []).map((issue) => <p key={issue} className="text-[12px] text-danger-bright">• {issue}</p>)}
      {(architecture.warnings ?? []).map((warning) => <p key={warning} className="text-[12px] text-warning-bright">• {warning}</p>)}
    </div>
  );
}

export function UnexusProjectPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialProject = searchParams.get('project') ?? '';
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(true);
  const [projectId, setProjectId] = useState(initialProject);
  const [view, setView] = useState<UnexusProjectView | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let active = true;
    projectsApi
      .list({ limit: 100 })
      .then((response) => {
        if (!active) return;
        setProjects(response.items);
        setProjectId((current) => current || response.items[0]?.id || '');
      })
      .catch(() => {
        if (active) setProjects([]);
      })
      .finally(() => {
        if (active) setProjectsLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!projectId) {
      setView(null);
      return;
    }
    let active = true;
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    importsApi
      .project(projectId, controller.signal)
      .then((response) => {
        if (!active) return;
        setView(response);
      })
      .catch((caught: unknown) => {
        if (!active) return;
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        setView(null);
        setError(caught instanceof ApiError ? caught.message : 'The imported project view could not be loaded.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [projectId, reloadKey]);

  const chooseProject = (value: string) => {
    setProjectId(value);
    const next = new URLSearchParams(searchParams);
    if (value) next.set('project', value);
    else next.delete('project');
    setSearchParams(next, { replace: true });
  };

  const source = view ? obj(view.source) : {};
  const verificationCounts = view ? obj(view.verification.status_counts) : {};
  const latestVerification = view ? obj(view.verification.latest_verification) : {};
  const strategySnapshots = view ? arr(obj(view.validation_metrics).jobs) : [];
  const limitations = view?.limitations ?? [];
  const warnings = view?.compatibility_warnings ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Develop"
        title="uNexus project"
        description="A dedicated, read-only view of the original uNexus project imported into Genesis: model identity, architecture, tokenizer, datasets, weights, checkpoints, historical training, provenance, verification and compatibility warnings. Resources still live in Model Studio, Dataset Manager, Tokenizers and Training Center."
        actions={
          <>
            {projectId ? (
              <Link
                to={`/imports?project=${encodeURIComponent(projectId)}`}
                className="inline-flex h-9 items-center gap-1.5 rounded-md bg-accent px-3.5 text-[13px] font-semibold text-accent-ink transition-colors hover:bg-accent-hover"
              >
                <ArrowUpRight size={14} aria-hidden="true" />
                Import Manager
              </Link>
            ) : null}
            <button
              type="button"
              onClick={() => setReloadKey((key) => key + 1)}
              className="inline-flex h-9 items-center gap-1.5 rounded-md border border-line bg-raised px-3.5 text-[13px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              Refresh
            </button>
          </>
        }
      />

      <section className="panel flex flex-col gap-3 p-4 sm:flex-row sm:items-end sm:justify-between sm:p-5">
        <div className="w-full max-w-[420px]">
          <label htmlFor="unexus-project-select" className="mb-1.5 block text-[12px] font-medium text-subtle">
            Workspace project
          </label>
          <select
            id="unexus-project-select"
            value={projectId}
            onChange={(event) => chooseProject(event.target.value)}
            disabled={projectsLoading || projects.length === 0}
            className="control"
          >
            {projects.length === 0 ? <option value="">No projects available</option> : null}
            {projects.map((project) => (
              <option key={project.id} value={project.id}>{project.name} ({project.identifier})</option>
            ))}
          </select>
        </div>
        <p className="text-[11.5px] leading-5 text-faint">
          This page does not duplicate editing workflows. Use the linked Model Studio, Dataset Manager, Tokenizers and Training Center pages for resources, and Import Manager for new scans.
        </p>
      </section>

      {error ? <ErrorState title="Imported project unavailable" message={error} onRetry={() => setReloadKey((key) => key + 1)} /> : null}

      {loading ? (
        <div className="space-y-3" role="status" aria-label="Loading imported uNexus project">
          <Skeleton className="h-36 w-full" />
          <div className="grid gap-3 lg:grid-cols-2">
            <Skeleton className="h-64 w-full" />
            <Skeleton className="h-64 w-full" />
          </div>
        </div>
      ) : null}

      {!loading && !error && view ? (
        <div className="space-y-4">
          {view.imports.length === 0 ? (
            <Alert variant="info">
              This project has no stored uNexus import yet. Open Import Manager to scan an authorized source and confirm an import. Real ON-U-001 files are only imported when present; no files are fabricated.
            </Alert>
          ) : null}

          <section className="panel p-4 sm:p-5">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <p className="eyebrow">Project identity</p>
                <h2 className="mt-1 text-[20px] font-semibold tracking-[-0.02em] text-ink">{view.project_name}</h2>
                <p className="mt-1 font-mono text-[11px] text-faint">
                  {view.project_identifier} · original identifier {str(source.original_project_identifier, view.imports[0]?.original_project_identifier ?? '—')}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={view.imports.length > 0 ? 'success' : 'neutral'}>{view.imports.length} import record(s)</Badge>
                {latestVerification.ok === true ? <Badge tone="success"><CheckCircle2 size={11} aria-hidden="true" /> Latest verification ok</Badge> : null}
                {latestVerification.ok === false ? <Badge tone="danger">Latest verification failed</Badge> : null}
              </div>
            </div>
            <dl className="mt-4 grid grid-cols-1 gap-x-6 md:grid-cols-2 xl:grid-cols-3">
              <Row label="Source label">{str(source.source_label, view.imports[0]?.source_label ?? '—')}</Row>
              <Row label="Authorized source path"><span className="break-all font-mono text-[10.5px]">{str(source.configured_source_dir, view.imports[0]?.source_dir ?? '—')}</span></Row>
              <Row label="Source access">{source.read_only === false ? 'Not confirmed read-only' : 'Read-only; originals preserved'}</Row>
              <Row label="Source directory id"><span className="break-all font-mono text-[10px]">{str(source.source_directory_id, view.imports[0]?.source_directory_id ?? '—')}</span></Row>
              <Row label="Last scan">{source.last_scan_at ? formatDateTime(str(source.last_scan_at)) : '—'}</Row>
              <Row label="Latest verification">
                {latestVerification.verified_at
                  ? `${formatDateTime(str(latestVerification.verified_at))} · ${str(latestVerification.checked, '0')} checked · ${str(latestVerification.failed, '0')} failed`
                  : 'Run Verify artifacts in Import Manager'}
              </Row>
              <Row label="Importer version">{view.imports[0] ? `v${view.imports[0].importer_version}` : '—'}</Row>
              <Row label="Source unchanged">{latestVerification.source_unchanged == null ? 'Not checked' : String(latestVerification.source_unchanged)}</Row>
              <Row label="Provenance links">{view.resources.length} resource(s)</Row>
            </dl>
            {Object.keys(verificationCounts).length > 0 ? (
              <div className="mt-3 flex flex-wrap gap-1.5">
                {Object.entries(verificationCounts).map(([status, count]) => (
                  <Badge key={status} tone={toneFor(status)}>{status.replace(/_/g, ' ')}: {String(count)}</Badge>
                ))}
              </div>
            ) : null}
          </section>

          {warnings.length > 0 ? (
            <Alert variant="warning">
              <p className="font-medium">Compatibility warnings ({warnings.length})</p>
              <ul className="mt-1 space-y-1">
                {warnings.map((warning, index) => <li key={index}>• {warning}</li>)}
              </ul>
            </Alert>
          ) : null}

          <div className="grid gap-4 xl:grid-cols-2">
            <Section title="Architecture & ON-U-001 verification" icon={<Boxes size={14} className="text-faint" aria-hidden="true" />}>
              <ArchitecturePanel architecture={view.architecture} />
              {view.models.length > 0 ? (
                <div className="mt-4 space-y-2 border-t border-line pt-3">
                  <p className="font-mono text-[10px] uppercase tracking-[0.1em] text-faint">Registered models (Model Studio)</p>
                  {view.models.map((model) => {
                    const modelId = str(model.id, '');
                    const versions = arr(model.versions);
                    return (
                      <div key={modelId} className="rounded-md border border-line bg-canvas p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <Link to={`/model-studio/${encodeURIComponent(modelId)}`} className="font-medium text-[12.5px] text-accent-bright hover:underline">
                            {str(model.name)} · {str(model.identifier)}
                          </Link>
                          <Badge tone="outline">Series {str(model.series)}</Badge>
                        </div>
                        {versions.map((version) => (
                          <p key={str(version.id)} className="mt-1.5 text-[11.5px] leading-5 text-muted">
                            {str(version.version)} · {num(version.param_count) != null ? formatNumber(num(version.param_count) ?? 0) : '—'} params · context {str(obj(version.config).context_length)} · vocab {str(obj(version.config).vocab_size)} · tokenizer {version.tokenizer_id ? 'linked' : 'not linked'} · {str(version.verification_status)}
                          </p>
                        ))}
                      </div>
                    );
                  })}
                </div>
              ) : null}
            </Section>

            <Section title="Tokenizer (M2)" icon={<FileClock size={14} className="text-faint" aria-hidden="true" />}>
              {view.tokenizers.length === 0 ? (
                <Alert variant="warning">No tokenizer version is linked to this project. The tokenizer is never fabricated; missing or malformed tokenizers are reported as failed items.</Alert>
              ) : (
                <div className="space-y-2">
                  {view.tokenizers.map((tokenizer) => {
                    const tokenizerId = str(tokenizer.id, '');
                    const provenance = obj(tokenizer.provenance);
                    const provenanceDetails = obj(provenance.details);
                    return (
                      <div key={tokenizerId} className="rounded-md border border-line bg-canvas p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <Link to={`/tokenizers/${encodeURIComponent(tokenizerId)}`} className="font-medium text-[12.5px] text-accent-bright hover:underline">
                            {str(tokenizer.name)} · {str(tokenizer.version)}
                          </Link>
                          <Badge tone={toneFor(tokenizer.status)}>{str(tokenizer.status)}</Badge>
                        </div>
                        <dl className="mt-2 grid grid-cols-1 gap-x-5 sm:grid-cols-2">
                          <Row label="Identifier">{str(tokenizer.identifier)}</Row>
                          <Row label="Algorithm / vocab">{str(tokenizer.algorithm)} · {num(tokenizer.vocab_size) != null ? formatNumber(num(tokenizer.vocab_size) ?? 0) : '—'}</Row>
                          <Row label="Artifact SHA-256"><span className="break-all font-mono text-[10px]">{str(tokenizer.artifact_sha256)}</span></Row>
                          <Row label="Source relative path">{str(provenanceDetails.source_relative_path ?? provenance.source_relative_path)}</Row>
                          <Row label="Encode/decode">{str(tokenizer.encode_decode_verified ?? provenanceDetails.encode_decode_verified, 'verified at import')}</Row>
                        </dl>
                      </div>
                    );
                  })}
                </div>
              )}
            </Section>
          </div>

          <Section title="Datasets (M3)" icon={<Database size={14} className="text-faint" aria-hidden="true" />}>
            {view.datasets.length === 0 ? (
              <EmptyState icon={Database} title="No imported datasets" description="No dataset versions have been imported into this project yet." compact />
            ) : (
              <div className="grid gap-3 lg:grid-cols-2">
                {view.datasets.map((dataset) => {
                  const datasetId = str(dataset.id, '');
                  const versions = arr(dataset.versions);
                  return (
                    <div key={datasetId} className="rounded-md border border-line bg-canvas p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <Link to={`/datasets/${encodeURIComponent(datasetId)}`} className="font-medium text-[12.5px] text-accent-bright hover:underline">
                          {str(dataset.name)} · {str(dataset.identifier)}
                        </Link>
                        <Badge tone="outline">{versions.length} version(s)</Badge>
                      </div>
                      <div className="mt-2 space-y-2">
                        {versions.map((version) => {
                          const manifest = obj(version.split_manifest);
                          const counts = obj(manifest.counts);
                          return (
                            <div key={str(version.id)} className="rounded border border-line/70 bg-canvas/60 px-2.5 py-2">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="font-mono text-[10.5px] text-subtle">{str(version.version)} · {str(version.format)}</span>
                                <span className="font-mono text-[9.5px] text-faint" title={str(version.sha256)}>{str(version.sha256).slice(0, 12)}…</span>
                              </div>
                              <p className="mt-1 text-[11.5px] leading-5 text-muted">
                                {formatNumber(num(version.record_count) ?? 0)} records · {formatNumber(num(version.duplicate_count) ?? 0)} duplicates · {formatNumber(num(version.malformed_count) ?? 0)} malformed · {formatNumber(num(version.empty_count) ?? 0)} empty
                              </p>
                              {Object.keys(counts).length > 0 ? (
                                <p className="mt-1 font-mono text-[10px] text-faint">
                                  splits: train {str(counts.train, '0')} · validation {str(counts.validation, '0')} · test {str(counts.test, '0')}
                                </p>
                              ) : null}
                              {str(version.sha256) !== '—' ? (
                                <p className="mt-1 font-mono text-[9.5px] text-faint">{str(version.sha256)}</p>
                              ) : null}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </Section>

          <div className="grid gap-4 xl:grid-cols-2">
            <Section title="Imported model weights" icon={<ShieldCheck size={14} className="text-faint" aria-hidden="true" />}>
              {view.weights.length === 0 ? (
                <Alert variant="info">No compatible model weights registered for this project.</Alert>
              ) : (
                <div className="space-y-2">
                  {view.weights.map((weight) => {
                    const validation = obj(weight.validation);
                    return (
                      <div key={str(weight.artifact_id)} className="rounded-md border border-line bg-canvas p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="break-all font-mono text-[11px] text-ink">{str(weight.filename)}</span>
                          <div className="flex gap-1.5">
                            <Badge tone={weight.loadable ? 'success' : 'danger'}>{weight.loadable ? 'Validated loadable' : 'Not loadable'}</Badge>
                            <Badge tone={toneFor(weight.verification_status)}>{str(weight.verification_status)}</Badge>
                          </div>
                        </div>
                        <dl className="mt-2 grid grid-cols-1 gap-x-5 sm:grid-cols-2">
                          <Row label="Size">{num(weight.size_bytes) != null ? formatBytes(num(weight.size_bytes) ?? 0) : '—'}</Row>
                          <Row label="Tensors / parameters">{str(weight.tensor_count)} · {num(weight.parameter_count) != null ? formatNumber(num(weight.parameter_count) ?? 0) : '—'}</Row>
                          <Row label="SHA-256"><span className="break-all font-mono text-[10px]">{str(weight.sha256)}</span></Row>
                          <Row label="Validation issues">{arr(validation.issues).length ? arr(validation.issues).length : (Array.isArray(validation.issues) ? validation.issues.length : 0)}</Row>
                        </dl>
                      </div>
                    );
                  })}
                </div>
              )}
            </Section>

            <Section title="Imported checkpoints & resumability (M5)" icon={<CheckCircle2 size={14} className="text-faint" aria-hidden="true" />}>
              {view.checkpoints.length === 0 ? (
                <Alert variant="info">No converted Genesis checkpoints registered for this project.</Alert>
              ) : (
                <div className="space-y-2">
                  {view.checkpoints.map((checkpoint) => (
                    <div key={str(checkpoint.id)} className="rounded-md border border-line bg-canvas p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono text-[11px] text-ink">{str(checkpoint.label, str(checkpoint.id).slice(0, 12))}</span>
                        <div className="flex flex-wrap gap-1.5">
                          <Badge tone={toneFor(checkpoint.checkpoint_type)}>{str(checkpoint.checkpoint_type).replace(/_/g, ' ')}</Badge>
                          <Badge tone={checkpoint.resumable ? 'success' : 'warning'}>{checkpoint.resumable ? 'Resumable' : 'Not resumable'}</Badge>
                          <Badge tone={toneFor(checkpoint.verification_status)}>{str(checkpoint.verification_status)}</Badge>
                        </div>
                      </div>
                      <dl className="mt-2 grid grid-cols-1 gap-x-5 sm:grid-cols-2">
                        <Row label="Step / epoch">{str(checkpoint.step)} · {str(checkpoint.epoch)}</Row>
                        <Row label="Trigger">{str(checkpoint.trigger)}</Row>
                        <Row label="Tokens processed">{num(checkpoint.tokens_processed) != null ? formatNumber(num(checkpoint.tokens_processed) ?? 0) : '—'}</Row>
                        <Row label="Train loss">{str(checkpoint.train_loss)}</Row>
                        <Row label="Best / latest">{checkpoint.is_best ? 'best' : '—'} · {checkpoint.is_latest ? 'latest' : '—'}</Row>
                        <Row label="Missing state">{Array.isArray(checkpoint.missing_state_components) ? (checkpoint.missing_state_components as unknown[]).map(listText).join(', ') || 'none' : '—'}</Row>
                      </dl>
                      <p className="mt-2 text-[11px] text-faint">
                        {checkpoint.resumable
                          ? 'A controlled new Genesis job can be created from this verified checkpoint in Import Manager.'
                          : 'Weights-only or incomplete state is explicitly non-resumable. No optimizer/RNG state or progress is invented.'}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </Section>
          </div>

          <Section title="Historical training runs" icon={<FileClock size={14} className="text-faint" aria-hidden="true" />}>
            <Alert variant="info" className="mb-3">
              Imported historical runs are source-reported metadata. They are marked <strong>not executed by Genesis</strong> and remain distinct from new or resumed Genesis training jobs.
            </Alert>
            {view.training_history.length === 0 ? (
              <Alert variant="warning">No imported training history is available for this project.</Alert>
            ) : (
              <div className="space-y-3">
                {view.training_history.map((job) => {
                  const resultMeta = obj(job.result_metadata);
                  const metrics = arr(job.metrics);
                  const validation = arr(job.validation_metrics);
                  const jobId = str(job.id, '');
                  return (
                    <div key={jobId} className="rounded-md border border-line bg-canvas p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <Link to="/training" className="font-medium text-[12.5px] text-accent-bright hover:underline">
                            Historical run {str(job.job_id, jobId.slice(0, 12))}
                          </Link>
                          <p className="mt-0.5 font-mono text-[10px] text-faint">{jobId}</p>
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          <Badge tone="outline">Imported historical</Badge>
                          <Badge tone="warning">Not Genesis-executed</Badge>
                          <Badge tone="outline">Source-reported metrics</Badge>
                          <Badge tone={toneFor(job.status)}>{str(job.status)}</Badge>
                        </div>
                      </div>
                      <dl className="mt-2 grid grid-cols-1 gap-x-6 md:grid-cols-2 xl:grid-cols-3">
                        <Row label="Execution origin">{str(job.execution_origin, str(resultMeta.execution_origin))}</Row>
                        <Row label="Genesis executed">{job.genesis_executed === true ? 'yes' : 'no'}</Row>
                        <Row label="Metrics origin">{str(job.metrics_origin, str(resultMeta.metrics_origin))}</Row>
                        <Row label="Strategy / optimizer">{str(job.strategy)} · {str(job.optimizer)}</Row>
                        <Row label="LR schedule / precision">{str(job.lr_schedule)} · {str(job.precision)}</Row>
                        <Row label="Steps">{str(job.current_step)} / {str(job.max_steps)} · epoch {str(job.current_epoch)}</Row>
                        <Row label="Tokens seen">{num(job.tokens_processed) != null ? formatNumber(num(job.tokens_processed) ?? 0) : '—'}</Row>
                        <Row label="Train loss">{str(job.train_loss)}</Row>
                        <Row label="Validation loss">{str(job.validation_loss)}</Row>
                        <Row label="Throughput">{num(job.throughput_tokens_per_second) != null ? `${formatNumber(num(job.throughput_tokens_per_second) ?? 0)} tok/s` : '—'}</Row>
                        <Row label="Batch config">seq {str(job.sequence_length)} · micro {str(job.micro_batch_size)} · accum {str(job.gradient_accumulation_steps)}</Row>
                        <Row label="Started (source timestamp)">{job.started_at ? formatDateTime(str(job.started_at)) : '—'}</Row>
                        <Row label="Finished (source timestamp)">{job.finished_at ? formatDateTime(str(job.finished_at)) : '—'}</Row>
                        <Row label="Best checkpoint">{str(job.best_checkpoint ?? resultMeta.best_checkpoint)}</Row>
                        <Row label="Latest checkpoint">{str(job.latest_checkpoint ?? resultMeta.latest_checkpoint)}</Row>
                      </dl>
                      {metrics.length > 0 ? (
                        <div className="mt-3 overflow-x-auto">
                          <table className="w-full min-w-[520px] text-left text-[12px]">
                            <thead>
                              <tr className="border-b border-line text-[10px] uppercase tracking-[0.08em] text-faint">
                                <th className="py-1.5 pr-3 font-medium">Kind</th>
                                <th className="py-1.5 pr-3 font-medium">Step</th>
                                <th className="py-1.5 pr-3 font-medium">Epoch</th>
                                <th className="py-1.5 pr-3 font-medium">Loss</th>
                                <th className="py-1.5 pr-3 font-medium">LR</th>
                                <th className="py-1.5 pr-3 font-medium">Tokens/s</th>
                                <th className="py-1.5 font-medium">Origin</th>
                              </tr>
                            </thead>
                            <tbody>
                              {metrics.map((metric, index) => (
                                <tr key={index} className="border-b border-line/60 last:border-0">
                                  <td className="py-1.5 pr-3 font-mono text-[10.5px] text-subtle">{str(metric.kind)}</td>
                                  <td className="py-1.5 pr-3 text-muted">{str(metric.step)}</td>
                                  <td className="py-1.5 pr-3 text-muted">{str(metric.epoch)}</td>
                                  <td className="py-1.5 pr-3 text-ink">{str(metric.loss)}</td>
                                  <td className="py-1.5 pr-3 text-muted">{str(metric.learning_rate)}</td>
                                  <td className="py-1.5 pr-3 text-muted">{str(metric.tokens_per_second)}</td>
                                  <td className="py-1.5 font-mono text-[10px] text-faint">{str(metric.origin)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      ) : (
                        <p className="mt-2 text-[11.5px] text-faint">No per-step metrics were recorded in the source. Nothing was fabricated.</p>
                      )}
                      {validation.length > 0 ? (
                        <p className="mt-2 font-mono text-[10.5px] text-faint">
                          Validation points: {validation.map((point) => `step ${str(point.step)} loss ${str(point.loss)}`).join(' · ')}
                        </p>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            )}
          </Section>

          <Section title="Validation metrics" icon={<CheckCircle2 size={14} className="text-faint" aria-hidden="true" />}>
            {str(obj(view.validation_metrics).origin) === 'source_reported' ? (
              <p className="mb-2 text-[11.5px] text-faint">
                Validation metrics shown here are source-reported, not independently recalculated by Genesis.
              </p>
            ) : null}
            {strategySnapshots.length === 0 ? (
              <Alert variant="info">No validation metric snapshots are available.</Alert>
            ) : (
              <div className="space-y-2">
                {strategySnapshots.map((snapshot) => {
                  const points = arr(snapshot.points);
                  return (
                    <div key={str(snapshot.training_job_id)} className="rounded-md border border-line bg-canvas p-3">
                      <p className="font-mono text-[10.5px] text-subtle">Job {str(snapshot.training_job_id)}</p>
                      <p className="mt-1 text-[12px] text-muted">
                        Latest validation loss: {str(snapshot.validation_loss)} · {points.length} validation point(s) recorded in source history.
                      </p>
                    </div>
                  );
                })}
              </div>
            )}
          </Section>

          <Section
            title="Provenance, traceability and verification"
            icon={<Layers size={14} className="text-faint" aria-hidden="true" />}
            action={<Badge tone={latestVerification.ok === false ? 'danger' : 'outline'}>{latestVerification.ok === true ? 'Artifacts verified' : 'Verification status recorded'}</Badge>}
          >
            <ProvenanceTable resources={view.provenance.length > 0 ? (view.provenance as unknown as ImportedResourceResponse[]) : view.resources} />
          </Section>

          {limitations.length > 0 ? (
            <section className="panel border-warning/25 p-4 sm:p-5">
              <h2 className="flex items-center gap-2 text-[13px] font-semibold text-ink">
                <AlertTriangle size={14} className="text-warning-bright" aria-hidden="true" />
                Known limitations and pending work
              </h2>
              <ul className={cn('mt-2.5 space-y-1.5 text-[12px] leading-5 text-muted')}>
                {limitations.map((limitation, index) => (
                  <li key={index} className="flex gap-2">
                    <span className="text-faint" aria-hidden="true">•</span>
                    <span>{limitation}</span>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}
        </div>
      ) : null}

      {!loading && !error && !view && projectId && !projectsLoading ? (
        <section className="panel">
          <EmptyState
            icon={Layers}
            title="No imported project data"
            description="Open Import Manager to scan an authorized uNexus source, preview compatibility and import its resources into this project."
            action={
              <Link to={`/imports?project=${encodeURIComponent(projectId)}`} className="text-[12.5px] font-medium text-accent-bright hover:underline">
                Open Import Manager
              </Link>
            }
          />
        </section>
      ) : null}

      {!loading && !error && !view && !projectId && !projectsLoading ? (
        <section className="panel">
          <EmptyState icon={Boxes} title="No project selected" description="Create a project in Projects and run an import from Import Manager to see the uNexus project view." />
        </section>
      ) : null}
    </div>
  );
}
