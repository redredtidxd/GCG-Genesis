import { useEffect, useState, type FormEvent } from 'react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Field, Input, Select } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { Skeleton } from '@/components/ui/Skeleton';
import { ApiError, tokenizersApi } from '@/lib/api';
import { formatBytes } from '@/lib/format';
import { isValidVersion } from '@/lib/models';
import { isValidIdentifier, slugifyProjectName } from '@/lib/project';
import type { Project, TokenizerResponse, UnexusCompatibilityResponse } from '@/lib/types';

export function UnexusModal({
  open,
  projects,
  defaultProjectId,
  onClose,
  onImported,
}: {
  open: boolean;
  projects: Project[];
  defaultProjectId?: string;
  onClose: () => void;
  onImported: (tokenizer: TokenizerResponse) => void;
}) {
  const fallbackProject =
    defaultProjectId && projects.some((project) => project.id === defaultProjectId)
      ? defaultProjectId
      : (projects[0]?.id ?? '');
  const [compatibility, setCompatibility] = useState<UnexusCompatibilityResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [projectId, setProjectId] = useState(fallbackProject);
  const [name, setName] = useState('uNexus v0.1 Tokenizer');
  const [identifier, setIdentifier] = useState('unexus-v01-tokenizer');
  const [identifierTouched, setIdentifierTouched] = useState(false);
  const [version, setVersion] = useState('v0.1');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [generalError, setGeneralError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    if (!open) return;
    setCompatibility(null);
    setLoadError(null);
    setGeneralError(null);
    setErrors({});
    setPending(false);
    setProjectId(fallbackProject);
    const controller = new AbortController();
    setLoading(true);
    tokenizersApi
      .unexusCompatibility(controller.signal)
      .then((response) => {
        if (!controller.signal.aborted) setCompatibility(response);
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        if (!controller.signal.aborted) {
          setLoadError(caught instanceof ApiError ? caught.message : 'Compatibility could not be inspected.');
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [open, fallbackProject]);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setGeneralError(null);
    const next: Record<string, string> = {};
    if (!projectId) next.project_id = 'Choose a project.';
    if (name.trim().length < 2) next.name = 'Name must be at least 2 characters.';
    if (!isValidIdentifier(identifier.trim())) next.identifier = 'Use lowercase letters, numbers, and single hyphens.';
    if (!isValidVersion(version)) next.version = 'Use 1 to 24 letters, numbers, dots, hyphens, or underscores.';
    setErrors(next);
    if (Object.keys(next).length > 0) return;
    setPending(true);
    try {
      const imported = await tokenizersApi.importUnexus({
        project_id: projectId,
        name: name.trim(),
        identifier: identifier.trim(),
        version: version.trim(),
      });
      onImported(imported);
    } catch (caught) {
      if (caught instanceof ApiError) {
        const mapped: Record<string, string> = {};
        for (const [field, message] of Object.entries(caught.fields)) {
          if (field in next || ['project_id', 'name', 'identifier', 'version'].includes(field)) mapped[field] = message;
        }
        setErrors(mapped);
        setGeneralError(caught.message);
      } else {
        setGeneralError('The uNexus import failed. Try again.');
      }
    } finally {
      setPending(false);
    }
  };

  const available = compatibility?.status === 'available';
  const statusText =
    compatibility?.status === 'available'
      ? 'Verified profile match in authorized source'
      : compatibility?.status === 'incompatible'
        ? 'Files found, but no uNexus v0.1 profile match'
        : 'Original tokenizer files unavailable';

  return (
    <Modal
      open={open}
      onClose={() => {
        if (!pending) onClose();
      }}
      title="uNexus v0.1 compatibility"
      description="Dedicated compatibility path for the documented uNexus v0.1 profile. Genesis never fabricates an import or recreates a tokenizer from vocabulary size alone."
      size="lg"
      dismissible={!pending}
      footer={
        <>
          <Button
            variant="secondary"
            onClick={() => {
              if (!pending) onClose();
            }}
            disabled={pending}
          >
            Close
          </Button>
          {available ? (
            <Button type="submit" form="unexus-import-form" loading={pending}>
              Import verified tokenizer
            </Button>
          ) : null}
        </>
      }
    >
      <div className="max-h-[65vh] space-y-4 overflow-y-auto pr-1">
        {loading ? (
          <div className="space-y-3" role="status" aria-label="Inspecting uNexus source">
            <Skeleton className="h-4 w-2/3" />
            <Skeleton className="h-16 w-full" />
            <Skeleton className="h-20 w-full" />
          </div>
        ) : loadError ? (
          <Alert variant="error">{loadError}</Alert>
        ) : compatibility ? (
          <>
            <Alert variant={available ? 'success' : compatibility.status === 'incompatible' ? 'warning' : 'info'}>
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={available ? 'success' : compatibility.status === 'incompatible' ? 'warning' : 'neutral'}>
                  {statusText}
                </Badge>
                {compatibility.compatibility_verified ? <Badge tone="success">Compatibility verified</Badge> : <Badge tone="outline">Unverified</Badge>}
              </div>
              <p className="mt-2">{compatibility.message}</p>
            </Alert>

            <div className="rounded-md border border-line bg-canvas px-3.5 py-3">
              <p className="eyebrow">Documented profile</p>
              <dl className="mt-2 grid gap-x-6 gap-y-1.5 text-[12px] sm:grid-cols-2">
                <div className="flex justify-between gap-3">
                  <dt className="text-faint">Algorithm</dt>
                  <dd className="font-mono text-subtle">BPE</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-faint">Vocabulary size</dt>
                  <dd className="font-mono text-subtle">16,000</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-faint">Languages</dt>
                  <dd className="text-subtle">Spanish · English</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-faint">Source directory</dt>
                  <dd className="text-subtle">{compatibility.source_configured ? 'Configured (read-only)' : 'Not configured'}</dd>
                </div>
              </dl>
            </div>

            <div>
              <p className="eyebrow">Inspected files</p>
              {compatibility.inspected_files.length === 0 ? (
                <p className="mt-2 text-[12px] leading-5 text-muted">
                  No candidate files were inspected. The original uNexus tokenizer files are not present in this workspace.
                </p>
              ) : (
                <ul className="mt-2 divide-y divide-line rounded-md border border-line bg-canvas">
                  {compatibility.inspected_files.map((item) => (
                    <li key={item.filename} className="px-3.5 py-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono text-[11.5px] text-subtle">{item.filename}</span>
                        <div className="flex flex-wrap items-center gap-1.5">
                          {item.algorithm ? <Badge tone="outline">{item.algorithm.toUpperCase()}</Badge> : null}
                          {item.vocab_size !== null ? <Badge tone="outline">{item.vocab_size.toLocaleString()} tokens</Badge> : null}
                          {item.byte_size !== null ? <span className="font-mono text-[10.5px] text-faint">{formatBytes(item.byte_size)}</span> : null}
                          <Badge tone={item.compatible ? 'success' : 'warning'}>{item.compatible ? 'Compatible' : 'Incompatible'}</Badge>
                        </div>
                      </div>
                      {item.sha256 ? (
                        <p className="mt-1 break-all font-mono text-[10px] text-faint">sha256 {item.sha256}</p>
                      ) : null}
                      {item.issues.length > 0 ? (
                        <ul className="mt-1.5 space-y-1 text-[11.5px] leading-4 text-warning-bright">
                          {item.issues.map((issue) => (
                            <li key={issue}>{issue}</li>
                          ))}
                        </ul>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div>
              <p className="eyebrow">Unverified items</p>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-[12px] leading-5 text-muted">
                {compatibility.unverified.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>

            {available ? (
              <form id="unexus-import-form" onSubmit={(event) => void handleSubmit(event)} noValidate className="space-y-4 border-t border-line pt-4">
                <p className="text-[12px] leading-5 text-muted">
                  The inspected file will be imported byte-for-byte unchanged and recorded with its source checksum. Original files are only read.
                </p>
                {generalError ? <Alert variant="error">{generalError}</Alert> : null}
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Project" error={errors.project_id}>
                    <Select value={projectId} onChange={(event) => setProjectId(event.target.value)}>
                      {projects.map((project) => (
                        <option key={project.id} value={project.id}>
                          {project.name}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Field label="Version label" error={errors.version}>
                    <Input value={version} onChange={(event) => setVersion(event.target.value)} maxLength={24} className="font-mono text-[12.5px]" />
                  </Field>
                  <Field label="Name" error={errors.name}>
                    <Input
                      value={name}
                      onChange={(event) => {
                        setName(event.target.value);
                        if (!identifierTouched) setIdentifier(slugifyProjectName(event.target.value));
                      }}
                      maxLength={80}
                    />
                  </Field>
                  <Field label="Identifier" error={errors.identifier}>
                    <Input
                      value={identifier}
                      onChange={(event) => {
                        setIdentifier(event.target.value);
                        setIdentifierTouched(true);
                      }}
                      maxLength={40}
                      className="font-mono text-[12.5px]"
                    />
                  </Field>
                </div>
              </form>
            ) : (
              <Alert variant="info">
                No import can run from this state. An administrator can configure an authorized read-only source with GENESIS_UNEXUS_SOURCE_DIR containing the original tokenizer.json. Real compatibility stays unverified until then.
              </Alert>
            )}
          </>
        ) : null}
      </div>
    </Modal>
  );
}
