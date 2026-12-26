import { useEffect, useState, type FormEvent, type ReactNode } from 'react';

import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Field, Input, Select } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import {
  DEFAULT_PIPELINE_CONFIG,
  DOCUMENT_POLICY_OPTIONS,
  DOCUMENT_SEPARATOR_OPTIONS,
  DUPLICATE_POLICY_OPTIONS,
  NORMALIZATION_OPTIONS,
  PADDING_OPTIONS,
  TRUNCATION_OPTIONS,
} from '@/lib/pipeline';
import { ALGORITHM_LABELS } from '@/lib/tokenizers';
import { formatNumber } from '@/lib/format';
import type {
  DatasetPipelineConfig,
  DocumentPolicy,
  DocumentSeparator,
  DuplicatePolicy,
  PaddingPolicy,
  PipelineNormalization,
  TokenizerSummary,
  TruncationPolicy,
} from '@/lib/types';

const FORM_ID = 'pipeline-config-form';

interface FormState {
  tokenizerId: string;
  batchSize: string;
  seed: string;
  trainPercent: string;
  validationPercent: string;
  testPercent: string;
  duplicatePolicy: DuplicatePolicy;
  normalization: PipelineNormalization;
  lowercase: boolean;
  collapseWhitespace: boolean;
  emptyPolicy: DocumentPolicy;
  invalidPolicy: DocumentPolicy;
  errorPolicy: DocumentPolicy;
  shuffle: boolean;
  shuffleSeed: string;
  sequenceLength: string;
  truncation: TruncationPolicy;
  padding: PaddingPolicy;
  packing: boolean;
  documentSeparator: DocumentSeparator;
  addBos: boolean;
  addEos: boolean;
  bosToken: string;
  eosToken: string;
  padToken: string;
}

function emptyForm(tokenizerId = ''): FormState {
  const d = DEFAULT_PIPELINE_CONFIG;
  return {
    tokenizerId,
    batchSize: String(d.batch_size),
    seed: String(d.seed),
    trainPercent: String(d.train_percent),
    validationPercent: String(d.validation_percent),
    testPercent: String(d.test_percent),
    duplicatePolicy: d.duplicate_policy,
    normalization: d.normalization,
    lowercase: d.lowercase,
    collapseWhitespace: d.collapse_whitespace,
    emptyPolicy: d.empty_policy,
    invalidPolicy: d.invalid_policy,
    errorPolicy: d.error_policy,
    shuffle: d.shuffle,
    shuffleSeed: String(d.shuffle_seed),
    sequenceLength: String(d.sequence_length),
    truncation: d.truncation,
    padding: d.padding,
    packing: d.packing,
    documentSeparator: d.document_separator,
    addBos: d.add_bos,
    addEos: d.add_eos,
    bosToken: '',
    eosToken: '',
    padToken: '',
  };
}

function parseInteger(value: string): number {
  const trimmed = value.trim();
  return /^-?\d+$/.test(trimmed) ? Number(trimmed) : Number.NaN;
}

function Section({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: ReactNode;
}) {
  return (
    <section className="border-t border-line pt-4 first:border-t-0 first:pt-0">
      <h3 className="text-[12.5px] font-medium text-ink">{title}</h3>
      {description ? <p className="mt-1 text-[11.5px] leading-4 text-faint">{description}</p> : null}
      <div className="mt-3 space-y-3">{children}</div>
    </section>
  );
}

function CheckRow({
  label,
  hint,
  checked,
  onChange,
  disabled = false,
}: {
  label: string;
  hint?: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <label className="flex cursor-pointer items-start gap-2.5 text-[12px] leading-5 text-subtle">
      <input
        type="checkbox"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        disabled={disabled}
        className="mt-0.5 h-4 w-4 shrink-0 cursor-pointer rounded border-line bg-canvas accent-[#8492f7] disabled:cursor-not-allowed disabled:opacity-50"
      />
      <span>
        {label}
        {hint ? <span className="mt-0.5 block text-[11px] leading-4 text-faint">{hint}</span> : null}
      </span>
    </label>
  );
}

export function PipelineConfigModal({
  open,
  tokenizers,
  archived,
  initialTokenizerId,
  serverError,
  serverFields,
  pending,
  onClose,
  onSubmit,
}: {
  open: boolean;
  tokenizers: TokenizerSummary[];
  archived: boolean;
  initialTokenizerId?: string;
  serverError: string | null;
  serverFields: Record<string, string>;
  pending: boolean;
  onClose: () => void;
  onSubmit: (payload: { tokenizer_id: string; config: DatasetPipelineConfig }) => void;
}) {
  const [form, setForm] = useState<FormState>(() => emptyForm(initialTokenizerId));
  const [errors, setErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    if (open) {
      setForm(emptyForm(initialTokenizerId ?? ''));
      setErrors({});
    }
  }, [open, initialTokenizerId]);

  const set = <K extends keyof FormState>(key: K, value: FormState[K]) => {
    setForm((current) => ({ ...current, [key]: value }));
    setErrors((current) => {
      if (!current[key as string]) return current;
      const next = { ...current };
      delete next[key as string];
      return next;
    });
  };

  const fieldError = (key: keyof FormState | string) =>
    errors[key] ??
    serverFields[`config.${key}`] ??
    (key === 'tokenizerId' ? serverFields.tokenizer_id : undefined);

  const selectedTokenizer = tokenizers.find((item) => item.id === form.tokenizerId) ?? null;

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const next: Record<string, string> = {};
    if (!form.tokenizerId) {
      next.tokenizerId = 'Choose a ready tokenizer version.';
    }
    const batchSize = parseInteger(form.batchSize);
    const seed = parseInteger(form.seed);
    const train = parseInteger(form.trainPercent);
    const validation = parseInteger(form.validationPercent);
    const test = parseInteger(form.testPercent);
    const shuffleSeed = parseInteger(form.shuffleSeed);
    const sequenceLength = parseInteger(form.sequenceLength);

    if (!Number.isInteger(batchSize) || batchSize < 1 || batchSize > 512) {
      next.batchSize = 'Batch size must be a whole number from 1 to 512.';
    }
    if (!Number.isInteger(seed) || seed < 0 || seed > 2_147_483_647) {
      next.seed = 'Seed must be a whole number from 0 to 2,147,483,647.';
    }
    if (!Number.isInteger(train) || train < 1 || train > 100) {
      next.trainPercent = 'Train must be at least 1 and at most 100.';
    }
    if (!Number.isInteger(validation) || validation < 0 || validation > 100) {
      next.validationPercent = 'Use a whole number from 0 to 100.';
    }
    if (!Number.isInteger(test) || test < 0 || test > 100) {
      next.testPercent = 'Use a whole number from 0 to 100.';
    }
    if (
      !next.trainPercent &&
      !next.validationPercent &&
      !next.testPercent &&
      train + validation + test !== 100
    ) {
      next.trainPercent = 'Split percentages must add up to 100.';
    }
    if (!Number.isInteger(shuffleSeed) || shuffleSeed < 0 || shuffleSeed > 2_147_483_647) {
      next.shuffleSeed = 'Shuffle seed must be a whole number from 0 to 2,147,483,647.';
    }
    if (!Number.isInteger(sequenceLength) || sequenceLength < 2 || sequenceLength > 32768) {
      next.sequenceLength = 'Sequence length must be a whole number from 2 to 32,768.';
    }

    const cleanToken = (value: string, key: keyof FormState, label: string) => {
      const token = value.trim();
      if (!token) return null;
      if (/[\s\x00-\x1f\x7f]/.test(token)) {
        next[key as string] = `${label} cannot contain whitespace or control characters.`;
        return null;
      }
      if (token.length > 64) {
        next[key as string] = `${label} must be 64 characters or fewer.`;
        return null;
      }
      return token;
    };
    const bosToken = cleanToken(form.bosToken, 'bosToken', 'BOS token');
    const eosToken = cleanToken(form.eosToken, 'eosToken', 'EOS token');
    const padToken = cleanToken(form.padToken, 'padToken', 'Pad token');

    if (form.addBos && !bosToken && !next.bosToken) {
      next.bosToken = 'Enter the BOS token name. It must exist in the tokenizer.';
    }
    if (form.addEos && !eosToken && !next.eosToken) {
      next.eosToken = 'Enter the EOS token name. It must exist in the tokenizer.';
    }
    if (form.padding === 'max_length' && !padToken && !next.padToken) {
      next.padToken = 'Enter the pad token name. It must exist in the tokenizer.';
    }
    if (
      form.packing &&
      form.documentSeparator === 'eos' &&
      !eosToken &&
      !next.eosToken
    ) {
      next.eosToken = 'Packing with the EOS separator needs an EOS token.';
    }
    if (
      !next.sequenceLength &&
      Number.isInteger(sequenceLength) &&
      sequenceLength <= Number(form.addBos) + Number(form.addEos)
    ) {
      next.sequenceLength = 'Sequence length must leave room for at least one content token.';
    }

    setErrors(next);
    if (Object.keys(next).length > 0) return;

    const config: DatasetPipelineConfig = {
      batch_size: batchSize,
      seed,
      train_percent: train,
      validation_percent: validation,
      test_percent: test,
      duplicate_policy: form.duplicatePolicy,
      normalization: form.normalization,
      lowercase: form.lowercase,
      collapse_whitespace: form.collapseWhitespace,
      empty_policy: form.emptyPolicy,
      invalid_policy: form.invalidPolicy,
      error_policy: form.errorPolicy,
      shuffle: form.shuffle,
      shuffle_seed: shuffleSeed,
      sequence_length: sequenceLength,
      truncation: form.truncation,
      padding: form.padding,
      packing: form.packing,
      document_separator: form.documentSeparator,
      add_bos: form.addBos,
      add_eos: form.addEos,
      bos_token: bosToken,
      eos_token: eosToken,
      pad_token: padToken,
    };
    onSubmit({ tokenizer_id: form.tokenizerId, config });
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Configure dataset pipeline"
      description="Normalize documents, assign reproducible splits, shuffle, batch-tokenize, and prepare versioned training sequences. The original dataset version is never changed."
      size="lg"
      dismissible={!pending}
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={pending}>
            Cancel
          </Button>
          <Button type="submit" form={FORM_ID} loading={pending} disabled={archived}>
            Start pipeline
          </Button>
        </>
      }
    >
      <form id={FORM_ID} onSubmit={handleSubmit} noValidate className="space-y-4">
        {archived ? (
          <Alert variant="info">
            This dataset is archived. Restore it before starting a new pipeline run.
          </Alert>
        ) : null}
        {serverError ? <Alert variant="error">{serverError}</Alert> : null}

        <Section
          title="Tokenizer and batch processing"
          description="The pipeline encodes only one batch of documents at a time with the selected tokenizer version."
        >
          <Field
            label="Tokenizer version"
            error={fieldError('tokenizerId')}
            hint={
              selectedTokenizer
                ? `${ALGORITHM_LABELS[selectedTokenizer.algorithm]} · ${formatNumber(selectedTokenizer.actual_vocab_size ?? selectedTokenizer.vocab_size)} actual tokens · only ready tokenizers from this project`
                : 'Choose a ready tokenizer version from this project.'
            }
          >
            <Select
              value={form.tokenizerId}
              onChange={(event) => set('tokenizerId', event.target.value)}
              disabled={pending || archived}
            >
              <option value="">Choose a tokenizer version</option>
              {tokenizers.map((tokenizer) => (
                <option key={tokenizer.id} value={tokenizer.id}>
                  {tokenizer.name} · {tokenizer.version} ·{' '}
                  {ALGORITHM_LABELS[tokenizer.algorithm]} (
                  {formatNumber(tokenizer.actual_vocab_size ?? tokenizer.vocab_size)} tokens)
                </option>
              ))}
            </Select>
          </Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field
              label="Batch size"
              error={fieldError('batchSize')}
              hint="Documents per incremental batch. Progress is saved after each batch."
            >
              <Input
                type="number"
                inputMode="numeric"
                min={1}
                max={512}
                step={1}
                value={form.batchSize}
                onChange={(event) => set('batchSize', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <div className="space-y-2 pt-1">
              <CheckRow
                label="Deterministic shuffling"
                hint="Shuffle before batching with an affine permutation and save the cursor."
                checked={form.shuffle}
                onChange={(checked) => set('shuffle', checked)}
                disabled={pending}
              />
              <CheckRow
                label="Collapse whitespace"
                hint="Replace runs of whitespace with one space during normalization."
                checked={form.collapseWhitespace}
                onChange={(checked) => set('collapseWhitespace', checked)}
                disabled={pending}
              />
              <CheckRow
                label="Lowercase documents"
                checked={form.lowercase}
                onChange={(checked) => set('lowercase', checked)}
                disabled={pending}
              />
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field
              label="Shuffle seed"
              error={fieldError('shuffleSeed')}
              hint="The same eligible document count and seed always give the same order."
            >
              <Input
                type="number"
                inputMode="numeric"
                min={0}
                step={1}
                value={form.shuffleSeed}
                onChange={(event) => set('shuffleSeed', event.target.value)}
                disabled={pending || !form.shuffle}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field
              label="Normalization"
              error={fieldError('normalization')}
              hint="Applied to a working copy; stored dataset records stay unchanged."
            >
              <Select
                value={form.normalization}
                onChange={(event) =>
                  set('normalization', event.target.value as PipelineNormalization)
                }
                disabled={pending}
              >
                {NORMALIZATION_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
        </Section>

        <Section
          title="Splits and duplicates"
          description="Every eligible document receives a split from SHA-256(seed:record_index). No split manifest is written to the dataset version."
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <Field
              label="Duplicate policy"
              error={fieldError('duplicatePolicy')}
              hint="Uses the duplicate flags stored by the dataset import."
            >
              <Select
                value={form.duplicatePolicy}
                onChange={(event) =>
                  set('duplicatePolicy', event.target.value as DuplicatePolicy)
                }
                disabled={pending}
              >
                {DUPLICATE_POLICY_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field
              label="Split seed"
              error={fieldError('seed')}
              hint="Whole number from 0 to 2,147,483,647."
            >
              <Input
                type="number"
                inputMode="numeric"
                min={0}
                step={1}
                value={form.seed}
                onChange={(event) => set('seed', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Train %" error={fieldError('trainPercent')}>
              <Input
                type="number"
                inputMode="numeric"
                min={1}
                max={100}
                step={1}
                value={form.trainPercent}
                onChange={(event) => set('trainPercent', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field label="Validation %" error={fieldError('validationPercent')}>
              <Input
                type="number"
                inputMode="numeric"
                min={0}
                max={100}
                step={1}
                value={form.validationPercent}
                onChange={(event) => set('validationPercent', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field label="Test %" error={fieldError('testPercent')}>
              <Input
                type="number"
                inputMode="numeric"
                min={0}
                max={100}
                step={1}
                value={form.testPercent}
                onChange={(event) => set('testPercent', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field
              label="Empty document policy"
              error={fieldError('emptyPolicy')}
              hint="Empty after normalization, or zero tokens after encoding."
            >
              <Select
                value={form.emptyPolicy}
                onChange={(event) => set('emptyPolicy', event.target.value as DocumentPolicy)}
                disabled={pending}
              >
                {DOCUMENT_POLICY_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field
              label="Invalid document policy"
              error={fieldError('invalidPolicy')}
              hint="Invalid means control characters such as NUL survive normalization."
            >
              <Select
                value={form.invalidPolicy}
                onChange={(event) => set('invalidPolicy', event.target.value as DocumentPolicy)}
                disabled={pending}
              >
                {DOCUMENT_POLICY_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <Field
            label="Tokenization failure policy"
            error={fieldError('errorPolicy')}
            hint="Used when the tokenizer fails on a specific document."
          >
            <Select
              value={form.errorPolicy}
              onChange={(event) => set('errorPolicy', event.target.value as DocumentPolicy)}
              disabled={pending}
            >
              {DOCUMENT_POLICY_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
        </Section>

        <Section
          title="Sequence preparation"
          description="Packing is explicit. A packed sequence never mixes splits, and every sequence records its source document IDs."
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <Field
              label="Sequence length"
              error={fieldError('sequenceLength')}
              hint="Maximum tokens per sequence, including special tokens."
            >
              <Input
                type="number"
                inputMode="numeric"
                min={2}
                max={32768}
                step={1}
                value={form.sequenceLength}
                onChange={(event) => set('sequenceLength', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field label="Truncation" error={fieldError('truncation')}>
              <Select
                value={form.truncation}
                onChange={(event) => set('truncation', event.target.value as TruncationPolicy)}
                disabled={pending}
              >
                {TRUNCATION_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Padding" error={fieldError('padding')}>
              <Select
                value={form.padding}
                onChange={(event) => set('padding', event.target.value as PaddingPolicy)}
                disabled={pending}
              >
                {PADDING_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field
              label="Document separator when packing"
              error={fieldError('documentSeparator')}
              hint="An EOS separator makes document boundaries explicit in token IDs."
            >
              <Select
                value={form.documentSeparator}
                onChange={(event) =>
                  set('documentSeparator', event.target.value as DocumentSeparator)
                }
                disabled={pending || !form.packing}
              >
                {DOCUMENT_SEPARATOR_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <CheckRow
              label="Pack multiple documents into one sequence"
              hint="Greedy packing within the same split. Unused space carries to the next batch."
              checked={form.packing}
              onChange={(checked) => set('packing', checked)}
              disabled={pending}
            />
            <div className="space-y-2">
              <CheckRow
                label="Add BOS token at sequence start"
                checked={form.addBos}
                onChange={(checked) => set('addBos', checked)}
                disabled={pending}
              />
              <CheckRow
                label="Add EOS token at sequence end"
                checked={form.addEos}
                onChange={(checked) => set('addEos', checked)}
                disabled={pending}
              />
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field
              label="BOS token"
              optional
              error={fieldError('bosToken')}
              hint="Exact token name in the tokenizer."
            >
              <Input
                value={form.bosToken}
                onChange={(event) => set('bosToken', event.target.value)}
                placeholder="<bos>"
                autoComplete="off"
                spellCheck={false}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field
              label="EOS token"
              optional
              error={fieldError('eosToken')}
              hint="Also used as the optional packing separator."
            >
              <Input
                value={form.eosToken}
                onChange={(event) => set('eosToken', event.target.value)}
                placeholder="<eos>"
                autoComplete="off"
                spellCheck={false}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field
              label="Pad token"
              optional
              error={fieldError('padToken')}
              hint="Required only when padding to max length."
            >
              <Input
                value={form.padToken}
                onChange={(event) => set('padToken', event.target.value)}
                placeholder="<pad>"
                autoComplete="off"
                spellCheck={false}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
          </div>
          <p className="text-[11px] leading-4 text-faint">
            Special tokens must exist in the selected tokenizer version. Missing token names are
            rejected before a run is queued; the tokenizer artifact is never modified.
          </p>
        </Section>
      </form>
    </Modal>
  );
}
