import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  Check,
  ChevronRight,
  Cloud,
  Copy,
  Database,
  Download,
  FileJson,
  FileText,
  Folder,
  FolderOpen,
  HardDriveDownload,
  Link2Off,
  Loader2,
  RefreshCw,
  Search,
  ShieldAlert,
  Unplug,
} from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { PageHeader } from '@/components/ui/PageHeader';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, datasetsApi, driveApi, projectsApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { formatDateTime, formatNumber } from '@/lib/format';
import type {
  DatasetSummary,
  DriveFileItem,
  DriveFileListResponse,
  DriveImportResponse,
  DriveStatus,
  Project,
} from '@/lib/types';

function formatBytes(value: number | null): string {
  if (value === null || value === undefined) return '—';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let amount = value;
  let index = 0;
  while (amount >= 1024 && index < units.length - 1) {
    amount /= 1024;
    index += 1;
  }
  return `${amount >= 10 || index === 0 ? amount.toFixed(0) : amount.toFixed(1)} ${units[index]}`;
}

function formatDate(value: string | null): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return formatDateTime(value);
}

function itemIcon(item: DriveFileItem) {
  if (item.is_folder) return Folder;
  if (item.kind === 'tokenizer' || item.kind === 'config') return FileJson;
  if (item.kind === 'model') return HardDriveDownload;
  if (item.kind === 'dataset') return Database;
  return FileText;
}

const KIND_OPTIONS = [
  { value: 'all', label: 'All items' },
  { value: 'folder', label: 'Folders' },
  { value: 'model', label: 'Model weights' },
  { value: 'tokenizer', label: 'Tokenizers' },
  { value: 'config', label: 'Configs' },
  { value: 'dataset', label: 'Datasets' },
] as const;

const IMPORTABLE = new Set([
  'safetensors',
  'bin',
  'pt',
  'pth',
  'gguf',
  'onnx',
  'json',
  'jsonl',
  'ndjson',
  'csv',
  'txt',
]);

export function GoogleDrivePage() {
  const { push } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const [status, setStatus] = useState<DriveStatus | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [statusLoading, setStatusLoading] = useState(true);
  const [connecting, setConnecting] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const [copiedRedirect, setCopiedRedirect] = useState(false);

  const [listing, setListing] = useState<DriveFileListResponse | null>(null);
  const [filesLoading, setFilesLoading] = useState(false);
  const [filesError, setFilesError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [folderStack, setFolderStack] = useState<Array<{ id: string; name: string }>>([]);
  const [query, setQuery] = useState('');
  const [searchTerm, setSearchTerm] = useState('');
  const [kind, setKind] = useState<(typeof KIND_OPTIONS)[number]['value']>('all');
  const [nextPageToken, setNextPageToken] = useState<string | null>(null);
  const [pageToken, setPageToken] = useState<string | undefined>(undefined);

  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState('');
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [datasetId, setDatasetId] = useState('');
  const [datasetVersion, setDatasetVersion] = useState('v0.1');
  const [importingId, setImportingId] = useState<string | null>(null);
  const [imports, setImports] = useState<DriveImportResponse[]>([]);
  const lastMessageRef = useRef<string | null>(null);

  const currentFolder = folderStack.length > 0 ? folderStack[folderStack.length - 1] : null;

  const loadStatus = useCallback(async (signal?: AbortSignal) => {
    setStatusLoading(true);
    setStatusError(null);
    try {
      const response = await driveApi.status(signal);
      setStatus(response);
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === 'AbortError') return;
      setStatusError(
        caught instanceof ApiError ? caught.message : 'Could not read Google Drive status.',
      );
    } finally {
      setStatusLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadStatus(controller.signal);
    return () => controller.abort();
  }, [loadStatus]);

  useEffect(() => {
    const connected = searchParams.get('connected');
    const driveError = searchParams.get('drive_error');
    if (!connected && !driveError) return;
    if (connected) {
      push({ kind: 'success', title: 'Google Drive connected', description: 'The account is linked with read-only Drive access.' });
    } else if (driveError) {
      push({
        kind: 'error',
        title: 'Google Drive connection failed',
        description: driveError,
      });
    }
    const next = new URLSearchParams(searchParams);
    next.delete('connected');
    next.delete('drive_error');
    setSearchParams(next, { replace: true });
    setReloadKey((key) => key + 1);
  }, [push, searchParams, setSearchParams]);

  useEffect(() => {
    const controller = new AbortController();
    projectsApi
      .list({ limit: 100, signal: controller.signal })
      .then((response) => {
        if (controller.signal.aborted) return;
        setProjects(response.items);
        if (response.items.length > 0) {
          setProjectId((current) => current || response.items[0].id);
        }
      })
      .catch(() => undefined);
    return () => controller.abort();
  }, []);

  const connected = Boolean(status?.configured && status?.connected);

  useEffect(() => {
    if (!connected) {
      setDatasets([]);
      return;
    }
    const controller = new AbortController();
    datasetsApi
      .list({ limit: 100, signal: controller.signal })
      .then((response) => {
        if (controller.signal.aborted) return;
        setDatasets(response.items);
        setDatasetId((current) => current || response.items[0]?.id || '');
      })
      .catch(() => undefined);
    return () => controller.abort();
  }, [connected]);

  useEffect(() => {
    if (!connected) {
      setListing(null);
      return;
    }
    const controller = new AbortController();
    setFilesLoading(true);
    setFilesError(null);
    driveApi
      .files({
        folder_id: searchTerm ? undefined : currentFolder?.id ?? 'root',
        search: searchTerm || undefined,
        kind,
        page_token: pageToken,
        signal: controller.signal,
      })
      .then((response) => {
        if (controller.signal.aborted) return;
        setListing(response);
        setNextPageToken(response.next_page_token);
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        setFilesError(
          caught instanceof ApiError ? caught.message : 'Google Drive files could not be loaded.',
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setFilesLoading(false);
      });
    return () => controller.abort();
  }, [connected, currentFolder?.id, searchTerm, kind, pageToken, reloadKey]);

  useEffect(() => {
    if (!connected) return;
    const controller = new AbortController();
    driveApi
      .imports(controller.signal)
      .then((response) => {
        if (!controller.signal.aborted) setImports(response.items);
      })
      .catch(() => undefined);
    return () => controller.abort();
  }, [connected, reloadKey, importingId]);

  const copyRedirectUri = async () => {
    if (!status?.redirect_uri) return;
    try {
      await navigator.clipboard.writeText(status.redirect_uri);
      setCopiedRedirect(true);
      push({ kind: 'success', title: 'Redirect URI copied' });
      window.setTimeout(() => setCopiedRedirect(false), 2000);
    } catch {
      push({
        kind: 'error',
        title: 'Copy failed',
        description: 'Select the redirect URI and copy it manually.',
      });
    }
  };

  const handleConnect = async () => {
    setConnecting(true);
    try {
      const response = await driveApi.connect();
      window.location.assign(response.authorization_url);
    } catch (caught) {
      push({
        kind: 'error',
        title: 'Could not start Google connection',
        description: caught instanceof ApiError ? caught.message : 'Try again.',
      });
      setConnecting(false);
    }
  };

  const handleDisconnect = async () => {
    setDisconnecting(true);
    try {
      const response = await driveApi.disconnect();
      setStatus(response);
      setFolderStack([]);
      setPageToken(undefined);
      setListing(null);
      push({ kind: 'success', title: 'Google Drive disconnected', description: 'Stored tokens were revoked and removed.' });
    } catch (caught) {
      push({
        kind: 'error',
        title: 'Could not disconnect Google Drive',
        description: caught instanceof ApiError ? caught.message : 'Try again.',
      });
    } finally {
      setDisconnecting(false);
    }
  };

  const openFolder = (item: DriveFileItem) => {
    setFolderStack((stack) => [...stack, { id: item.id, name: item.name }]);
    setPageToken(undefined);
    setSearchTerm('');
    setQuery('');
  };

  const goToCrumb = (index: number) => {
    setFolderStack((stack) => stack.slice(0, index));
    setPageToken(undefined);
    setSearchTerm('');
    setQuery('');
  };

  const runSearch = () => {
    setSearchTerm(query.trim());
    setPageToken(undefined);
  };

  const handleImport = async (item: DriveFileItem) => {
    if (item.kind === 'dataset' && !datasetId) {
      push({
        kind: 'error',
        title: 'Select a target dataset',
        description: 'Choose the Genesis dataset that receives this Drive file before importing.',
      });
      return;
    }
    setImportingId(item.id);
    try {
      const result = await driveApi.importFile({
        file_id: item.id,
        project_id: item.kind === 'dataset' ? undefined : projectId || undefined,
        dataset_id: item.kind === 'dataset' ? datasetId : undefined,
        dataset_version: item.kind === 'dataset' ? datasetVersion.trim() || 'v0.1' : undefined,
        version: 'v0.1',
      });
      lastMessageRef.current = result.message;
      push({
        kind: 'success',
        title: `Imported ${result.file_name}`,
        description: result.message,
      });
      setReloadKey((key) => key + 1);
    } catch (caught) {
      push({
        kind: 'error',
        title: 'Import failed',
        description: caught instanceof ApiError ? caught.message : 'The file could not be imported.',
      });
    } finally {
      setImportingId(null);
    }
  };

  const refresh = () => setReloadKey((key) => key + 1);

  const items = listing?.items ?? [];
  const supportedFormats = listing?.supported_formats ?? [];
  const importableCount = useMemo(
    () => items.filter((item) => !item.is_folder && IMPORTABLE.has(item.format)).length,
    [items],
  );

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Integrations"
        title="Google Drive"
        description="Connect a Google account with read-only Drive access, browse folders, import model files as artifacts or models, and import training datasets into Dataset Manager."
        actions={
          <Button variant="secondary" onClick={refresh} loading={statusLoading || filesLoading}>
            <RefreshCw size={14} aria-hidden="true" />
            Refresh
          </Button>
        }
      />

      {statusError ? (
        <ErrorState
          title="Google Drive status could not be loaded"
          message={statusError}
          onRetry={() => void loadStatus()}
        />
      ) : statusLoading && !status ? (
        <Skeleton className="h-36 w-full" />
      ) : status ? (
        <section className="panel overflow-hidden" aria-labelledby="drive-connection-heading">
          <div className="flex flex-col gap-3 p-5 sm:flex-row sm:items-start sm:justify-between">
            <div className="flex items-start gap-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-line bg-canvas text-accent">
                <Cloud size={19} aria-hidden="true" />
              </span>
              <div className="min-w-0">
                <h2 id="drive-connection-heading" className="text-[13px] font-medium text-ink">
                  Google Drive connection
                </h2>
                {connected ? (
                  <>
                    <p className="mt-1 text-[12.5px] text-subtle">
                      Connected as <span className="font-medium text-ink">{status.account_email ?? 'Google account'}</span>
                    </p>
                    <p className="mt-1 font-mono text-[10.5px] leading-4 text-faint">
                      Scope: {status.scope || status.scope_requested || 'https://www.googleapis.com/auth/drive.readonly'}
                    </p>
                  </>
                ) : (
                  <p className="mt-1 max-w-[680px] text-[12.5px] leading-5 text-muted">
                    Genesis requests read-only access{' '}
                    (<code className="font-mono text-[11px] text-subtle">drive.readonly</code>) to list,
                    search and download files you choose. It never edits, uploads, shares or deletes your
                    Drive files.
                  </p>
                )}
              </div>
            </div>
            <div className="flex shrink-0 flex-wrap gap-2">
              {connected ? (
                <Button variant="secondary" onClick={handleDisconnect} loading={disconnecting}>
                  <Unplug size={14} aria-hidden="true" />
                  Disconnect
                </Button>
              ) : (
                <Button
                  onClick={handleConnect}
                  loading={connecting}
                  disabled={!status.configured || status.https_required}
                >
                  <Link2Off size={14} aria-hidden="true" />
                  Connect Google Drive
                </Button>
              )}
            </div>
          </div>

          {!status.configured ? (
            <div className="border-t border-line p-4">
              <Alert variant="warning">
                <p className="font-medium">Google Drive is not configured for this Genesis workspace yet.</p>
                <p className="mt-1">
                  An administrator must finish the Google Cloud OAuth setup. Follow the steps below,
                  then restart the API and reload this page.
                </p>
              </Alert>
              <div className="mt-4 rounded-md border border-line bg-canvas p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-[12px] font-medium text-ink">Administrator setup (one time)</p>
                  <Button variant="secondary" size="sm" onClick={() => void copyRedirectUri()}>
                    {copiedRedirect ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
                    {copiedRedirect ? 'Copied' : 'Copy redirect URI'}
                  </Button>
                </div>
                <ol className="mt-2 list-decimal space-y-1.5 pl-4 text-[11.5px] leading-5 text-subtle">
                  <li>
                    Create or select a project in{' '}
                    <a
                      href="https://console.cloud.google.com/"
                      target="_blank"
                      rel="noreferrer"
                      className="font-medium text-accent-bright hover:underline"
                    >
                      Google Cloud Console
                    </a>
                    .
                  </li>
                  <li>
                    Enable the{' '}
                    <a
                      href="https://console.cloud.google.com/apis/library/drive.googleapis.com"
                      target="_blank"
                      rel="noreferrer"
                      className="font-medium text-accent-bright hover:underline"
                    >
                      Google Drive API
                    </a>
                    .
                  </li>
                  <li>
                    In the{' '}
                    <a
                      href="https://console.cloud.google.com/apis/credentials/consent"
                      target="_blank"
                      rel="noreferrer"
                      className="font-medium text-accent-bright hover:underline"
                    >
                      OAuth consent screen
                    </a>
                    , choose External, add your Google account as a test user, and add the scope{' '}
                    <code className="break-all font-mono text-[10.5px]">https://www.googleapis.com/auth/drive.readonly</code>.
                  </li>
                  <li>
                    In{' '}
                    <a
                      href="https://console.cloud.google.com/apis/credentials"
                      target="_blank"
                      rel="noreferrer"
                      className="font-medium text-accent-bright hover:underline"
                    >
                      Credentials
                    </a>
                    , create an OAuth client ID (Web application) and add this Authorized redirect URI:{' '}
                    <code className="break-all font-mono text-[10.5px] text-muted">{status.redirect_uri}</code>
                  </li>
                  <li>
                    Add <code className="font-mono text-[10.5px]">GENESIS_GOOGLE_OAUTH_CLIENT_ID</code> and{' '}
                    <code className="font-mono text-[10.5px]">GENESIS_GOOGLE_OAUTH_CLIENT_SECRET</code> to the
                    server environment, then restart <code className="font-mono text-[10.5px]">genesis-api</code>.
                  </li>
                </ol>
                {status.missing_config.length > 0 ? (
                  <p className="mt-3 break-all font-mono text-[10.5px] leading-4 text-warning-bright">
                    Missing now: {status.missing_config.join(', ')}
                  </p>
                ) : null}
              </div>
            </div>
          ) : null}

          {status.configured && status.https_required ? (
            <div className="border-t border-line p-4">
              <Alert variant="warning">
                <p className="flex items-start gap-2 font-medium">
                  <ShieldAlert size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
                  HTTPS is required for Google OAuth on a public host
                </p>
                <p className="mt-1">
                  Google only accepts HTTPS callback URLs for non-localhost hosts. This Genesis
                  address currently uses HTTP, so the connection cannot start yet. Ask the workspace
                  administrator to enable HTTPS and register the HTTPS callback URL. Plain HTTP is
                  also not adequate for entering Google credentials on a public network.
                </p>
              </Alert>
            </div>
          ) : null}

          <div className="border-t border-line bg-canvas/40 px-5 py-3 font-mono text-[10.5px] leading-4 text-faint">
            Redirect URI: <span className="break-all text-muted">{status.redirect_uri}</span>
            {status.hint ? <span className="mt-1 block font-sans text-[11.5px] text-muted">{status.hint}</span> : null}
          </div>
        </section>
      ) : null}

      {connected ? (
        <>
          <section className="panel overflow-hidden" aria-labelledby="drive-files-heading">
            <div className="border-b border-line p-4">
              <div className="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
                <div>
                  <h2 id="drive-files-heading" className="text-[13px] font-medium text-ink">
                    Drive explorer
                  </h2>
                  <p className="mt-1 text-[12px] leading-5 text-muted">
                    Browse folders or search files. Supported model and dataset formats:{' '}
                    {supportedFormats.length > 0
                      ? supportedFormats.map((format) => `.${format}`).join(', ')
                      : '.safetensors, .bin, .pt, .pth, .gguf, .onnx, .json, .jsonl, .ndjson, .csv, .txt'}
                    .
                  </p>
                </div>
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                  <label className="flex items-center gap-2 text-[11.5px] text-muted">
                    Model config project
                    <select
                      value={projectId}
                      onChange={(event) => setProjectId(event.target.value)}
                      className="control h-8 max-w-[220px] text-[12px]"
                      aria-label="Target project for model config imports"
                    >
                      <option value="">None (store as artifact)</option>
                      {projects.map((project) => (
                        <option key={project.id} value={project.id}>
                          {project.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="flex items-center gap-2 text-[11.5px] text-muted">
                    Dataset target
                    <select
                      value={datasetId}
                      onChange={(event) => setDatasetId(event.target.value)}
                      className="control h-8 max-w-[220px] text-[12px]"
                      aria-label="Target dataset for Drive dataset imports"
                    >
                      <option value="">Select a dataset</option>
                      {datasets.map((dataset) => (
                        <option key={dataset.id} value={dataset.id}>
                          {dataset.name}
                        </option>
                      ))}
                    </select>
                    <input
                      value={datasetVersion}
                      onChange={(event) => setDatasetVersion(event.target.value)}
                      className="control h-8 w-[92px] text-[12px]"
                      aria-label="New dataset version label"
                      placeholder="v0.1"
                      maxLength={24}
                    />
                  </label>
                  <Link
                    to="/model-studio"
                    className="inline-flex h-8 items-center justify-center rounded-md border border-line bg-raised px-3 text-[12px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay"
                  >
                    Open Model Studio
                  </Link>
                </div>
              </div>

              <div className="mt-3 flex flex-col gap-2 md:flex-row md:items-center">
                <form
                  className="relative flex-1"
                  onSubmit={(event) => {
                    event.preventDefault();
                    runSearch();
                  }}
                >
                  <Search
                    size={15}
                    className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-faint"
                    aria-hidden="true"
                  />
                  <input
                    type="search"
                    value={query}
                    onChange={(event) => {
                      setQuery(event.target.value);
                      if (event.target.value === '' && searchTerm) {
                        setSearchTerm('');
                        setPageToken(undefined);
                      }
                    }}
                    placeholder="Search files and folders in your Drive…"
                    aria-label="Search Google Drive files"
                    className="control h-9 w-full pl-9"
                  />
                </form>
                <select
                  value={kind}
                  onChange={(event) => {
                    setKind(event.target.value as (typeof KIND_OPTIONS)[number]['value']);
                    setPageToken(undefined);
                  }}
                  className="control h-9 md:w-[190px]"
                  aria-label="Filter by file kind"
                >
                  {KIND_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
                <Button type="button" variant="secondary" onClick={runSearch}>
                  Search
                </Button>
              </div>

              <nav className="mt-3 flex flex-wrap items-center gap-1 text-[11.5px] text-muted" aria-label="Drive folder path">
                <button
                  type="button"
                  onClick={() => goToCrumb(0)}
                  className={cn(
                    'inline-flex items-center gap-1.5 rounded px-1.5 py-0.5 transition-colors hover:bg-raised hover:text-ink',
                    folderStack.length === 0 && !searchTerm && 'text-ink',
                  )}
                >
                  <FolderOpen size={13} aria-hidden="true" />
                  My Drive
                </button>
                {searchTerm ? (
                  <>
                    <ChevronRight size={12} className="text-faint" aria-hidden="true" />
                    <span className="text-ink">Search: “{searchTerm}”</span>
                  </>
                ) : null}
                {folderStack.map((crumb, index) => (
                  <span key={`${crumb.id}-${index}`} className="inline-flex items-center gap-1">
                    <ChevronRight size={12} className="text-faint" aria-hidden="true" />
                    <button
                      type="button"
                      onClick={() => goToCrumb(index + 1)}
                      className={cn(
                        'rounded px-1.5 py-0.5 transition-colors hover:bg-raised hover:text-ink',
                        index === folderStack.length - 1 && 'text-ink',
                      )}
                    >
                      {crumb.name}
                    </button>
                  </span>
                ))}
              </nav>
            </div>

            {filesError ? (
              <div className="p-5">
                <ErrorState
                  title="Google Drive files could not be loaded"
                  message={filesError}
                  onRetry={refresh}
                  className="border-0 bg-transparent px-0 py-0"
                />
              </div>
            ) : filesLoading && !listing ? (
              <div className="space-y-2 p-5" role="status" aria-label="Loading Drive files">
                {[0, 1, 2, 3].map((item) => (
                  <Skeleton key={item} className="h-11 w-full" />
                ))}
              </div>
            ) : items.length === 0 ? (
              <div className="p-5">
                <EmptyState
                  icon={Cloud}
                  title="No matching files"
                  description={
                    searchTerm
                      ? 'No authorized Drive items match this search. Try another term or open a different folder.'
                      : 'This folder is empty or contains no items readable by the selected Google account.'
                  }
                />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[880px] text-left text-[12px]">
                  <thead className="border-b border-line bg-canvas text-[10.5px] uppercase tracking-[0.08em] text-faint">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">Name</th>
                      <th className="px-4 py-2.5 font-medium">Format</th>
                      <th className="px-4 py-2.5 font-medium">Size</th>
                      <th className="px-4 py-2.5 font-medium">Modified</th>
                      <th className="px-4 py-2.5 font-medium">Import status</th>
                      <th className="px-4 py-2.5 text-right font-medium">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {items.map((item) => {
                      const Icon = itemIcon(item);
                      const importable = !item.is_folder && IMPORTABLE.has(item.format);
                      return (
                        <tr key={item.id} className="align-middle text-subtle hover:bg-raised/30">
                          <td className="px-4 py-2.5">
                            {item.is_folder ? (
                              <button
                                type="button"
                                onClick={() => openFolder(item)}
                                className="inline-flex items-center gap-2 rounded text-left text-ink transition-colors hover:text-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                              >
                                <Icon size={15} className="shrink-0 text-accent" aria-hidden="true" />
                                <span className="break-all">{item.name}</span>
                              </button>
                            ) : (
                              <span className="inline-flex items-center gap-2">
                                <Icon size={15} className="shrink-0 text-faint" aria-hidden="true" />
                                <span className="break-all text-ink">{item.name}</span>
                              </span>
                            )}
                          </td>
                          <td className="px-4 py-2.5">
                            <Badge
                              tone={
                                item.is_folder
                                  ? 'outline'
                                  : item.kind === 'model' || item.kind === 'dataset'
                                    ? 'accent'
                                    : 'outline'
                              }
                            >
                              {item.format}
                            </Badge>
                          </td>
                          <td className="px-4 py-2.5 font-mono text-[11px]">
                            {item.is_folder ? '—' : formatBytes(item.size_bytes)}
                          </td>
                          <td className="px-4 py-2.5 text-[11.5px]">{formatDate(item.modified_time)}</td>
                          <td className="px-4 py-2.5">
                            {item.import_status === 'imported' ? (
                              <Badge tone="success">Imported</Badge>
                            ) : item.import_status === 'failed' ? (
                              <Badge tone="danger">Failed</Badge>
                            ) : (
                              <Badge tone="outline">Not imported</Badge>
                            )}
                          </td>
                          <td className="px-4 py-2.5 text-right">
                            {item.is_folder ? (
                              <Button size="sm" variant="secondary" onClick={() => openFolder(item)}>
                                Open
                              </Button>
                            ) : importable ? (
                              <Button
                                size="sm"
                                variant="secondary"
                                loading={importingId === item.id}
                                disabled={importingId !== null}
                                onClick={() => void handleImport(item)}
                              >
                                <Download size={13} aria-hidden="true" />
                                {item.import_status === 'imported' ? 'Imported' : 'Import'}
                              </Button>
                            ) : (
                              <span className="inline-flex items-center gap-1 text-[11px] text-faint">
                                <AlertTriangle size={12} aria-hidden="true" />
                                Not importable
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-3 text-[11.5px] text-faint">
              <span>
                {formatNumber(items.length)} item(s) listed
                {importableCount > 0 ? ` · ${formatNumber(importableCount)} importable file(s)` : ''}
              </span>
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={!pageToken}
                  onClick={() => setPageToken(undefined)}
                >
                  First page
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={!nextPageToken || filesLoading}
                  onClick={() => setPageToken(nextPageToken ?? undefined)}
                >
                  Next page
                </Button>
              </div>
            </div>
          </section>

          <section className="panel overflow-hidden" aria-labelledby="drive-imports-heading">
            <div className="flex items-center justify-between gap-2 border-b border-line px-5 py-4">
              <div>
                <h2 id="drive-imports-heading" className="text-[13px] font-medium text-ink">
                  Recent Drive imports
                </h2>
                <p className="mt-1 text-[12px] leading-5 text-muted">
                  Files downloaded into Genesis artifact storage, imported as model configs, or added as dataset versions in Dataset Manager.
                </p>
              </div>
              {imports.length > 0 ? <Badge tone="outline">{imports.length} record(s)</Badge> : null}
            </div>
            {imports.length === 0 ? (
              <div className="p-5">
                <EmptyState
                  icon={Download}
                  title="No imports yet"
                  description="Choose a model or dataset file in the explorer and select Import. Dataset files require a target dataset above; imported files appear here with their Genesis resource."
                />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px] text-left text-[12px]">
                  <thead className="border-b border-line bg-canvas text-[10.5px] uppercase tracking-[0.08em] text-faint">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">File</th>
                      <th className="px-4 py-2.5 font-medium">Format</th>
                      <th className="px-4 py-2.5 font-medium">Status</th>
                      <th className="px-4 py-2.5 font-medium">Genesis resource</th>
                      <th className="px-4 py-2.5 font-medium">When</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {imports.map((record) => (
                      <tr key={record.id} className="text-subtle">
                        <td className="px-4 py-2.5">
                          <span className="block break-all text-ink">{record.file_name}</span>
                          <span className="mt-0.5 block text-[11px] text-faint">{record.message}</span>
                        </td>
                        <td className="px-4 py-2.5">
                          <Badge tone="outline">{record.model_format}</Badge>
                        </td>
                        <td className="px-4 py-2.5">
                          <Badge tone={record.status === 'imported' ? 'success' : 'danger'}>
                            {record.status === 'imported' ? 'Imported' : 'Failed'}
                          </Badge>
                        </td>
                        <td className="px-4 py-2.5 font-mono text-[11px]">
                          {record.resource_type ?? '—'}
                          {record.resource_id ? ` · ${record.resource_id.slice(0, 8)}…` : ''}
                        </td>
                        <td className="px-4 py-2.5 text-[11.5px]">{formatDate(record.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {imports.some((record) => record.resource_type === 'model') ? (
            <Alert variant="info">
              <p className="flex items-start gap-2">
                <Loader2 size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
                Imported Genesis model configs were registered in Model Studio. Weight files stay in
                owner-scoped artifact storage and are not loaded into training automatically.
              </p>
            </Alert>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
