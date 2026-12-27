import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  Check,
  Copy,
  Download,
  ExternalLink,
  Laptop,
  Monitor,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, agentApi } from '@/lib/api';
import { detectVisitorOs } from '@/lib/device';
import { formatDateTime, formatNumber } from '@/lib/format';
import type { AgentReleaseAsset, AgentReleaseResponse } from '@/lib/types';

function friendly(caught: unknown, fallback: string): string {
  if (caught instanceof ApiError) return caught.message;
  if (caught instanceof Error) return caught.message;
  return fallback;
}

export function formatSize(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined || !Number.isFinite(bytes)) return 'Size unavailable';
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${formatNumber(bytes)} bytes`;
}

const OS_ORDER = ['windows', 'linux'] as const;
type SupportedOs = (typeof OS_ORDER)[number];

function osIcon(os: string) {
  if (os === 'linux') return Laptop;
  return Monitor;
}

function osTitle(release: AgentReleaseResponse, os: SupportedOs): string {
  const support = release.os_support.find((item) => item.os === os);
  if (support) return support.os_label;
  return os === 'windows' ? 'Windows x64' : 'Linux x86_64';
}

function AssetCard({
  asset,
  onCopied,
}: {
  asset: AgentReleaseAsset;
  onCopied: (label: string) => void;
}) {
  const [copied, setCopied] = useState(false);

  const copyChecksum = async () => {
    if (!asset.sha256) return;
    try {
      await navigator.clipboard.writeText(asset.sha256);
      setCopied(true);
      onCopied('SHA-256 checksum copied');
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      onCopied('Copy failed. Select the checksum and copy it manually.');
    }
  };

  return (
    <article className="rounded-lg border border-line bg-canvas p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h4 className="text-[13px] font-medium text-ink">{asset.label}</h4>
            <Badge tone={asset.available ? 'success' : 'warning'}>
              {asset.available ? 'available' : 'not published yet'}
            </Badge>
          </div>
          <p className="mt-1 text-[11.5px] leading-4 text-muted">{asset.description}</p>
          <p className="mt-1 break-all font-mono text-[10.5px] text-faint">
            {asset.filename} {asset.size_bytes ? `- ${formatSize(asset.size_bytes)}` : ''}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {asset.available && asset.download_url ? (
            <a
              href={asset.download_url}
              download={asset.filename}
              className="inline-flex h-9 items-center justify-center gap-2 rounded-md bg-accent px-3.5 text-[13px] font-semibold text-accent-ink transition-colors hover:bg-accent-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-canvas"
            >
              <Download size={14} aria-hidden="true" />
              Download
            </a>
          ) : (
            <Button variant="secondary" size="md" disabled>
              <Download size={14} aria-hidden="true" />
              Not published
            </Button>
          )}
          {asset.github_url ? (
            <a
              href={asset.github_url}
              target="_blank"
              rel="noreferrer noopener"
              className="inline-flex h-9 items-center justify-center gap-1.5 rounded-md border border-line bg-raised px-3 text-[12.5px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay"
            >
              <ExternalLink size={13} aria-hidden="true" />
              GitHub
            </a>
          ) : null}
        </div>
      </div>

      {asset.sha256 ? (
        <div className="mt-3 rounded-md border border-line bg-surface px-3 py-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">
              SHA-256 checksum
            </span>
            <Button variant="ghost" size="sm" onClick={() => void copyChecksum()}>
              {copied ? <Check size={12} aria-hidden="true" /> : <Copy size={12} aria-hidden="true" />}
              {copied ? 'Copied' : 'Copy'}
            </Button>
          </div>
          <code className="mt-1 block break-all font-mono text-[10.5px] text-subtle">{asset.sha256}</code>
        </div>
      ) : (
        <p className="mt-3 text-[11px] leading-4 text-faint">
          A checksum is published with the artifact when the release is built.
        </p>
      )}

      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <div>
          <p className="font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">Requirements</p>
          <ul className="mt-1.5 list-disc space-y-1 pl-4 text-[11.5px] leading-4 text-muted">
            {asset.requirements.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
        <div>
          <p className="font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">Install steps</p>
          <ol className="mt-1.5 list-decimal space-y-1 pl-4 text-[11.5px] leading-4 text-muted">
            {asset.install_steps.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ol>
        </div>
      </div>
    </article>
  );
}

export function AgentDownloadPanel() {
  const { push } = useToast();
  const [release, setRelease] = useState<AgentReleaseResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const visitorOs = useMemo(() => detectVisitorOs(), []);
  const [selectedOs, setSelectedOs] = useState<SupportedOs>(() =>
    visitorOs === 'linux' ? 'linux' : 'windows',
  );

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    try {
      const data = await agentApi.latestRelease(signal);
      setRelease(data);
      setError(null);
      setSelectedOs((current) => {
        const hasSelected = data.assets.some((asset) => asset.os === current);
        if (hasSelected) return current;
        const first = data.assets.find((asset) => asset.available) ?? data.assets[0];
        if (first && first.os === 'linux') return 'linux';
        return current;
      });
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === 'AbortError') return;
      setError(friendly(caught, 'The official agent release information could not be loaded.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const availableOs = useMemo(() => {
    const present = new Set((release?.assets ?? []).map((asset) => asset.os));
    const ordered = OS_ORDER.filter((os) => present.has(os));
    for (const asset of release?.assets ?? []) {
      if (!ordered.includes(asset.os as SupportedOs)) ordered.push(asset.os as SupportedOs);
    }
    return ordered.length > 0 ? ordered : [...OS_ORDER];
  }, [release]);

  const assetsForOs = useMemo(
    () => (release?.assets ?? []).filter((asset) => asset.os === selectedOs),
    [release, selectedOs],
  );

  const osSupport = release?.os_support.find((item) => item.os === selectedOs) ?? null;

  return (
    <section className="panel p-4 sm:p-5" aria-labelledby="agent-download-heading">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="eyebrow">Official agent</p>
          <h2 id="agent-download-heading" className="mt-1 text-[15px] font-semibold tracking-[-0.01em] text-ink">
            Download Genesis Compute Agent
          </h2>
          <p className="mt-1 max-w-2xl text-[12px] leading-5 text-muted">
            The Compute Agent runs on a computer you control. It reports real hardware only after you
            pair it with a one-time code, runs owner-authorized jobs in an isolated workspace, and
            never enables Windows auto-start on its own. Genesis itself does not need to be installed
            on that computer.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={() => void load()} loading={loading}>
          <RefreshCw size={13} aria-hidden="true" />
          Check release
        </Button>
      </div>

      {loading && !release ? (
        <div className="mt-4 space-y-2">
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-32 w-full" />
        </div>
      ) : error ? (
        <Alert variant="error" className="mt-4">
          {error}
        </Alert>
      ) : release ? (
        <>
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <Badge tone="accent">Version {release.version}</Badge>
            <Badge tone="outline">Protocol v{release.protocol_version}</Badge>
            {release.released_at ? (
              <span className="font-mono text-[10.5px] text-faint">
                Published {formatDateTime(release.released_at)}
              </span>
            ) : null}
            {release.available ? (
              <Badge tone="success">artifacts available</Badge>
            ) : (
              <Badge tone="warning">artifacts not published yet</Badge>
            )}
            {release.release_page ? (
              <a
                href={release.release_page}
                target="_blank"
                rel="noreferrer noopener"
                className="inline-flex items-center gap-1 text-[11.5px] font-medium text-accent-bright hover:underline"
              >
                <ExternalLink size={12} aria-hidden="true" />
                Release page
              </a>
            ) : null}
          </div>

          <div
            className="mt-4 flex flex-wrap gap-1.5"
            role="tablist"
            aria-label="Choose operating system"
          >
            {availableOs.map((os) => {
              const Icon = osIcon(os);
              const active = selectedOs === os;
              return (
                <button
                  key={os}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setSelectedOs(os)}
                  className={
                    active
                      ? 'inline-flex items-center gap-2 rounded-md border border-accent/40 bg-accent-soft px-3 py-2 text-[12px] font-medium text-accent-bright'
                      : 'inline-flex items-center gap-2 rounded-md border border-line bg-canvas px-3 py-2 text-[12px] font-medium text-muted transition-colors hover:text-ink'
                  }
                >
                  <Icon size={14} aria-hidden="true" />
                  {osTitle(release, os)}
                </button>
              );
            })}
          </div>

          {visitorOs === 'macos' || visitorOs === 'other' ? (
            <Alert variant="info" className="mt-3">
              {visitorOs === 'macos'
                ? 'This computer reports macOS. Genesis does not publish a macOS installer. Windows 10/11 x64 and Linux x86_64 packages are available below.'
                : 'This browser did not report a supported operating system. Windows 10/11 x64 and Linux x86_64 packages are available below; do not install a package for a different platform.'}
            </Alert>
          ) : null}

          {osSupport ? (
            <div className="mt-3 rounded-md border border-line bg-canvas px-3.5 py-2.5 text-[11.5px] leading-5 text-muted">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-ink">{osSupport.os_label}</span>
                <Badge tone={osSupport.support === 'official' ? 'success' : 'warning'}>
                  {osSupport.support === 'official' ? 'Tested release' : 'Release workflow build'}
                </Badge>
              </div>
              <p className="mt-1">{osSupport.details}</p>
            </div>
          ) : null}

          <div className="mt-3 space-y-3">
            {assetsForOs.length === 0 ? (
              <Alert variant="info">
                No {selectedOs} package is listed for version {release.version} yet.
              </Alert>
            ) : (
              assetsForOs.map((asset) => (
                <AssetCard
                  key={asset.key}
                  asset={asset}
                  onCopied={(message) => push({ kind: 'info', title: message })}
                />
              ))
            )}
          </div>

          <div className="mt-4 grid gap-3 lg:grid-cols-2">
            <div className="rounded-md border border-line bg-canvas px-3.5 py-3">
              <div className="flex items-center gap-2">
                <ShieldCheck size={14} className="text-success-bright" aria-hidden="true" />
                <h3 className="text-[12.5px] font-medium text-ink">Checksums and updates</h3>
              </div>
              <p className="mt-1.5 text-[11.5px] leading-5 text-muted">
                Every download lists its SHA-256 checksum. The Compute Agent checks for updates with
                the release manifest, downloads the matching package into its own updates folder,
                verifies the SHA-256 checksum and artifact identity, and never executes an update
                automatically. You close the agent and run the verified installer or package
                yourself.
              </p>
            </div>
            <div className="rounded-md border border-line bg-canvas px-3.5 py-3">
              <div className="flex items-center gap-2">
                <AlertCircle size={14} className="text-accent-bright" aria-hidden="true" />
                <h3 className="text-[12.5px] font-medium text-ink">Requirements</h3>
              </div>
              <ul className="mt-1.5 list-disc space-y-1 pl-4 text-[11.5px] leading-5 text-muted">
                {release.requirements.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>
          </div>

          {release.notes.length > 0 ? (
            <div className="mt-4">
              <p className="font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">
                Release notes
              </p>
              <ul className="mt-1.5 list-disc space-y-1 pl-4 text-[11.5px] leading-5 text-muted">
                {release.notes.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>
          ) : null}
          {release.changelog.length > 0 ? (
            <div className="mt-4">
              <p className="font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">Changelog</p>
              <ul className="mt-1.5 list-disc space-y-1 pl-4 text-[11.5px] leading-5 text-muted">
                {release.changelog.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </>
      ) : null}
    </section>
  );
}
