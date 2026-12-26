import { useEffect, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Link2 } from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Field, Select } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { Skeleton } from '@/components/ui/Skeleton';
import { useToast } from '@/context/ToastContext';
import { ApiError, modelsApi, tokenizersApi } from '@/lib/api';
import { formatNumber } from '@/lib/format';
import { ALGORITHM_LABELS, shortSha } from '@/lib/tokenizers';
import type { ModelDetail, ModelVersion, TokenizerSummary } from '@/lib/types';

function PanelHeader({ title, action }: { title: string; action?: ReactNode }) {
  return (
    <div className="flex min-h-[46px] shrink-0 flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-2">
      <h2 className="text-[13px] font-medium text-ink">{title}</h2>
      {action}
    </div>
  );
}

function compatibilityIssue(tokenizer: TokenizerSummary, version: ModelVersion): string | null {
  const kind = version.config.tokenizer.kind;
  if (kind === 'byte') {
    return "Model tokenizer kind 'byte' is not supported by Tokenizer Manager. Use bpe, wordpiece, or unigram.";
  }
  if (tokenizer.algorithm !== kind) {
    return `Requires ${kind}, this tokenizer is ${tokenizer.algorithm}.`;
  }
  const actual = tokenizer.actual_vocab_size ?? tokenizer.vocab_size;
  if (actual !== version.config.tokenizer.vocab_size) {
    return `Actual vocabulary ${formatNumber(actual)} differs from the declared ${formatNumber(version.config.tokenizer.vocab_size)}.`;
  }
  return null;
}

export function ModelTokenizerPanel({
  model,
  version,
  onUpdated,
}: {
  model: ModelDetail;
  version: ModelVersion;
  onUpdated: () => void;
}) {
  const { push } = useToast();
  const linked = version.tokenizer;
  const declared = version.config.tokenizer;
  const [open, setOpen] = useState(false);
  const [tokenizers, setTokenizers] = useState<TokenizerSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState('');
  const [replaceConfirmed, setReplaceConfirmed] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    if (!open) return;
    setSelectedId(version.tokenizer_id ?? '');
    setReplaceConfirmed(false);
    setSubmitError(null);
    setPending(false);
    setLoadError(null);
    const controller = new AbortController();
    setLoading(true);
    tokenizersApi
      .list({ project_id: model.project_id, status: 'ready', limit: 100, signal: controller.signal })
      .then((response) => {
        if (!controller.signal.aborted) setTokenizers(response.items);
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        if (!controller.signal.aborted) {
          setLoadError(caught instanceof ApiError ? caught.message : 'Tokenizer versions could not be loaded.');
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [open, model.project_id, version.tokenizer_id]);

  const compatible = tokenizers.filter((item) => compatibilityIssue(item, version) === null);
  const incompatible = tokenizers.filter((item) => compatibilityIssue(item, version) !== null);
  const selected = tokenizers.find((item) => item.id === selectedId) ?? null;
  const selectedIssue = selected ? compatibilityIssue(selected, version) : null;
  const isReplacement = Boolean(linked && selectedId && selectedId !== linked.id);
  const canSubmit = Boolean(selectedId && selected && !selectedIssue && (!isReplacement || replaceConfirmed) && !pending);

  const handleSubmit = async () => {
    if (!canSubmit) return;
    setSubmitError(null);
    setPending(true);
    try {
      await modelsApi.linkTokenizer(model.id, version.id, {
        tokenizer_id: selectedId,
        confirm_replace: isReplacement,
      });
      setOpen(false);
      push({
        kind: 'success',
        title: isReplacement ? 'Tokenizer changed' : 'Tokenizer linked',
        description: isReplacement
          ? `${selected?.name ?? 'Tokenizer'} ${selected?.version ?? ''} · existing weights may be incompatible with the new tokenizer.`
          : `${selected?.name ?? 'Tokenizer'} ${selected?.version ?? ''} linked to ${model.name} ${version.version}.`,
      });
      onUpdated();
    } catch (caught) {
      setSubmitError(caught instanceof ApiError ? caught.message : 'The tokenizer link could not be saved.');
    } finally {
      setPending(false);
    }
  };

  return (
    <>
      <section className="panel overflow-hidden" aria-labelledby="model-tokenizer-heading">
        <PanelHeader
          title="Linked tokenizer"
          action={
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge tone="outline">
                Declared: {ALGORITHM_LABELS[declared.kind as keyof typeof ALGORITHM_LABELS] ?? declared.kind} · {formatNumber(declared.vocab_size)}
              </Badge>
              <Button variant="secondary" size="sm" onClick={() => setOpen(true)}>
                <Link2 size={13} aria-hidden="true" />
                {linked ? 'Change tokenizer' : 'Link tokenizer'}
              </Button>
            </div>
          }
        />
        <div className="px-5 py-4">
          <h2 id="model-tokenizer-heading" className="sr-only">
            Linked tokenizer
          </h2>
          {linked ? (
            <div className="space-y-3">
              <div className="flex flex-col gap-3 rounded-md border border-line bg-canvas px-3.5 py-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <Link
                      to={`/tokenizers/${linked.id}`}
                      className="truncate text-[13px] font-medium text-ink underline decoration-line-strong underline-offset-2 hover:text-accent-bright"
                    >
                      {linked.name}
                    </Link>
                    <Badge tone="outline">{linked.version}</Badge>
                    <Badge tone="accent">{ALGORITHM_LABELS[linked.algorithm as keyof typeof ALGORITHM_LABELS] ?? linked.algorithm}</Badge>
                  </div>
                  <p className="mt-1 font-mono text-[10.5px] text-faint">
                    {linked.identifier} · {formatNumber(linked.actual_vocab_size ?? linked.vocab_size)} actual tokens
                    {linked.artifact_sha256 ? ` · sha256 ${shortSha(linked.artifact_sha256)}` : ''}
                  </p>
                </div>
                <Badge tone="success">Compatible</Badge>
              </div>
              <Alert variant="info">
                Changing the tokenizer version can make existing model weights incompatible. Replacement requires explicit confirmation and is recorded in the audit log.
              </Alert>
            </div>
          ) : (
            <Alert variant="info">
              No tokenizer version is linked to this model version. Link a ready tokenizer from the same project whose algorithm and actual vocabulary size match the declared settings: {ALGORITHM_LABELS[declared.kind as keyof typeof ALGORITHM_LABELS] ?? declared.kind} with {formatNumber(declared.vocab_size)} tokens.
            </Alert>
          )}
        </div>
      </section>

      <Modal
        open={open}
        onClose={() => {
          if (!pending) setOpen(false);
        }}
        title={linked ? 'Change linked tokenizer' : 'Link a tokenizer version'}
        description={`Validate tokenizer compatibility for ${model.name} version ${version.version}. The backend checks the algorithm and actual vocabulary size; no tokenizer is replaced silently.`}
        size="lg"
        dismissible={!pending}
        footer={
          <>
            <Button variant="secondary" onClick={() => { if (!pending) setOpen(false); }} disabled={pending}>
              Cancel
            </Button>
            <Button onClick={() => void handleSubmit()} loading={pending} disabled={!canSubmit}>
              {isReplacement ? 'Confirm tokenizer change' : 'Link tokenizer'}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          {submitError ? <Alert variant="error">{submitError}</Alert> : null}
          {isReplacement ? (
            <Alert variant="warning">
              <strong>Weights compatibility warning.</strong> The model version already uses {linked?.name} {linked?.version}. Changing to a different tokenizer version can make existing model weights incompatible because token IDs and token pieces may differ.
            </Alert>
          ) : null}

          {loading ? (
            <div className="space-y-2" role="status" aria-label="Loading compatible tokenizers">
              <Skeleton className="h-9 w-full" />
              <Skeleton className="h-4 w-2/3" />
            </div>
          ) : loadError ? (
            <Alert variant="error">{loadError}</Alert>
          ) : (
            <>
              <Field
                label="Ready tokenizer version"
                hint={
                  declared.kind === 'byte'
                    ? "Tokenizer Manager does not support the 'byte' tokenizer kind. Choose bpe, wordpiece, or unigram in a new model version."
                    : `Showing ready tokenizers from ${model.project_name} that match ${declared.kind} and actual vocabulary ${formatNumber(declared.vocab_size)}.`
                }
                error={selectedIssue ?? undefined}
              >
                <Select
                  value={selectedId}
                  onChange={(event) => {
                    setSelectedId(event.target.value);
                    setSubmitError(null);
                  }}
                  disabled={pending}
                >
                  <option value="">Choose a compatible tokenizer version</option>
                  {compatible.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name} · {item.version} · {ALGORITHM_LABELS[item.algorithm]} · {formatNumber(item.actual_vocab_size ?? item.vocab_size)} tokens{item.id === version.tokenizer_id ? ' (current)' : ''}
                    </option>
                  ))}
                </Select>
              </Field>

              {compatible.length === 0 ? (
                <Alert variant="warning">
                  No ready compatible tokenizer version exists in this project. Train or import a {declared.kind} tokenizer with {formatNumber(declared.vocab_size)} actual vocabulary entries in{' '}
                  <Link to="/tokenizers" className="underline decoration-line-strong underline-offset-2 hover:text-ink">
                    Tokenizers
                  </Link>
                  , then return here to link it.
                </Alert>
              ) : null}

              {incompatible.length > 0 ? (
                <div className="rounded-md border border-line bg-canvas px-3.5 py-3">
                  <p className="eyebrow">Incompatible ready tokenizers</p>
                  <ul className="mt-2 space-y-1.5">
                    {incompatible.map((item) => (
                      <li key={item.id} className="text-[11.5px] leading-4 text-muted">
                        <span className="font-medium text-subtle">{item.name} · {item.version}</span> — {compatibilityIssue(item, version)}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {isReplacement ? (
                <label className="flex cursor-pointer items-start gap-2.5 rounded-md border border-warning/30 bg-warning-soft px-3.5 py-3">
                  <input
                    type="checkbox"
                    checked={replaceConfirmed}
                    onChange={(event) => setReplaceConfirmed(event.target.checked)}
                    disabled={pending}
                    className="mt-0.5 h-4 w-4 shrink-0 cursor-pointer rounded border-line bg-canvas accent-[#8492f7]"
                  />
                  <span className="text-[12px] leading-5 text-warning-bright">
                    I understand that changing the tokenizer may make existing model weights incompatible. Record this replacement with confirmation.
                  </span>
                </label>
              ) : null}

              {linked ? (
                <p className="text-[11.5px] leading-5 text-faint">
                  Current link: {linked.name} {linked.version} ({linked.identifier}). This association is stored on the immutable model version and does not alter its architecture or parameter count.
                </p>
              ) : (
                <p className="text-[11.5px] leading-5 text-faint">
                  Linking validates algorithm and vocabulary compatibility and records the association. It does not initialize or modify model weights.
                </p>
              )}
            </>
          )}
        </div>
      </Modal>
    </>
  );
}
