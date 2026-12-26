import { useEffect, useState, type FormEvent } from 'react';

import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Field, Input, Select } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { ApiError, modelsApi } from '@/lib/api';
import {
  ACTIVATION_OPTIONS,
  DEFAULT_MODEL_CONFIG,
  NORM_OPTIONS,
  POSITIONAL_OPTIONS,
  TOKENIZER_OPTIONS,
  isValidVersion,
  suggestNextVersion,
} from '@/lib/models';
import type {
  ActivationKind,
  ModelConfig,
  ModelDetail,
  ModelVersion,
  NormKind,
  PositionalEncoding,
  TokenizerKind,
} from '@/lib/types';

interface FormState {
  version: string;
  hidden_size: string;
  num_layers: string;
  attention_heads: string;
  num_kv_heads: string;
  feed_forward_size: string;
  context_length: string;
  vocab_size: string;
  positional_encoding: PositionalEncoding;
  norm: NormKind;
  activation: ActivationKind;
  tie_embeddings: boolean;
  bias: boolean;
  dropout: string;
  tokenizer_kind: TokenizerKind;
  tokenizer_vocab_size: string;
}

type Errors = Record<string, string>;

function initialState(model: ModelDetail): FormState {
  const source: ModelConfig = model.versions[0]?.config ?? DEFAULT_MODEL_CONFIG;
  return {
    version: suggestNextVersion(model.versions),
    hidden_size: String(source.hidden_size),
    num_layers: String(source.num_layers),
    attention_heads: String(source.attention_heads),
    num_kv_heads: source.num_kv_heads === null ? '' : String(source.num_kv_heads),
    feed_forward_size: String(source.feed_forward_size),
    context_length: String(source.context_length),
    vocab_size: String(source.vocab_size),
    positional_encoding: source.positional_encoding,
    norm: source.norm,
    activation: source.activation,
    tie_embeddings: source.tie_embeddings,
    bias: source.bias,
    dropout: String(source.dropout),
    tokenizer_kind: source.tokenizer.kind,
    tokenizer_vocab_size: String(source.tokenizer.vocab_size),
  };
}

function parseInteger(value: string): number {
  const trimmed = value.trim();
  if (!/^\d+$/.test(trimmed)) {
    return Number.NaN;
  }
  return Number(trimmed);
}

function parseFloatValue(value: string): number {
  const trimmed = value.trim();
  if (trimmed === '') {
    return Number.NaN;
  }
  const parsed = Number(trimmed);
  return Number.isFinite(parsed) ? parsed : Number.NaN;
}

function CheckboxRow({
  checked,
  onChange,
  label,
  hint,
}: {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: string;
  hint: string;
}) {
  return (
    <label className="flex cursor-pointer items-start gap-2.5 rounded-md border border-line bg-canvas px-3 py-2.5">
      <input
        type="checkbox"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        className="mt-0.5 h-4 w-4 shrink-0 cursor-pointer rounded border-line bg-canvas accent-[#8492f7]"
      />
      <span className="min-w-0">
        <span className="block text-[12.5px] font-medium leading-5 text-subtle">{label}</span>
        <span className="mt-0.5 block text-[11.5px] leading-4 text-faint">{hint}</span>
      </span>
    </label>
  );
}

export function VersionFormModal({
  open,
  model,
  onClose,
  onSaved,
}: {
  open: boolean;
  model: ModelDetail;
  onClose: () => void;
  onSaved: (version: ModelVersion) => void;
}) {
  const [form, setForm] = useState<FormState>(() => initialState(model));
  const [errors, setErrors] = useState<Errors>({});
  const [generalError, setGeneralError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    if (!open) {
      return;
    }
    setForm(initialState(model));
    setErrors({});
    setGeneralError(null);
    setPending(false);
  }, [open, model]);

  const update = <K extends keyof FormState>(key: K, value: FormState[K]) => {
    setForm((current) => ({ ...current, [key]: value }));
    setErrors((current) => {
      if (!Object.keys(current).length) return current;
      const next = { ...current };
      delete next[key === 'version' ? 'version' : `config.${key}`];
      return next;
    });
    setGeneralError(null);
  };

  const clearFieldError = (key: string) => {
    setErrors((current) => {
      if (!current[key]) return current;
      const next = { ...current };
      delete next[key];
      return next;
    });
    setGeneralError(null);
  };

  const validate = (): ModelConfig | null => {
    const next: Errors = {};
    if (!isValidVersion(form.version)) {
      next.version = 'Use 1 to 24 characters: letters, numbers, dots, hyphens, or underscores.';
    }

    const hidden = parseInteger(form.hidden_size);
    if (!Number.isInteger(hidden) || hidden < 8 || hidden > 16384) {
      next['config.hidden_size'] = 'Hidden size must be a whole number from 8 to 16,384.';
    }
    const layers = parseInteger(form.num_layers);
    if (!Number.isInteger(layers) || layers < 1 || layers > 256) {
      next['config.num_layers'] = 'Layers must be a whole number from 1 to 256.';
    }
    const heads = parseInteger(form.attention_heads);
    if (!Number.isInteger(heads) || heads < 1 || heads > 512) {
      next['config.attention_heads'] = 'Attention heads must be a whole number from 1 to 512.';
    } else if (Number.isInteger(hidden) && hidden >= 8 && hidden % heads !== 0) {
      next['config.attention_heads'] = 'Attention heads must divide the hidden size evenly.';
    }

    let kvHeads: number | null = null;
    if (form.num_kv_heads.trim() !== '') {
      const parsedKv = parseInteger(form.num_kv_heads);
      if (!Number.isInteger(parsedKv) || parsedKv < 1 || parsedKv > 512) {
        next['config.num_kv_heads'] = 'KV heads must be empty or a whole number from 1 to 512.';
      } else if (Number.isInteger(heads) && (parsedKv > heads || heads % parsedKv !== 0)) {
        next['config.num_kv_heads'] = 'KV heads must divide the attention heads evenly and cannot exceed them.';
      } else {
        kvHeads = parsedKv;
      }
    }

    const feedForward = parseInteger(form.feed_forward_size);
    if (!Number.isInteger(feedForward) || feedForward < 8 || feedForward > 131072) {
      next['config.feed_forward_size'] = 'Feed-forward size must be a whole number from 8 to 131,072.';
    }
    const context = parseInteger(form.context_length);
    if (!Number.isInteger(context) || context < 1 || context > 1_048_576) {
      next['config.context_length'] = 'Context length must be a whole number from 1 to 1,048,576.';
    }
    const vocab = parseInteger(form.vocab_size);
    if (!Number.isInteger(vocab) || vocab < 2 || vocab > 1_000_000) {
      next['config.vocab_size'] = 'Vocabulary size must be a whole number from 2 to 1,000,000.';
    }
    const tokenizerVocab = parseInteger(form.tokenizer_vocab_size);
    if (!Number.isInteger(tokenizerVocab) || tokenizerVocab < 2 || tokenizerVocab > 1_000_000) {
      next['config.tokenizer.vocab_size'] = 'Tokenizer vocabulary must be a whole number from 2 to 1,000,000.';
    } else if (Number.isInteger(vocab) && vocab >= 2 && tokenizerVocab > vocab) {
      next['config.tokenizer.vocab_size'] = 'Tokenizer vocabulary cannot exceed the model vocabulary size.';
    }
    const dropout = parseFloatValue(form.dropout);
    if (Number.isNaN(dropout) || dropout < 0 || dropout > 0.5) {
      next['config.dropout'] = 'Dropout must be between 0 and 0.5.';
    }

    setErrors(next);
    if (Object.keys(next).length > 0) {
      return null;
    }
    return {
      architecture: 'decoder_only_transformer',
      hidden_size: hidden,
      num_layers: layers,
      attention_heads: heads,
      num_kv_heads: kvHeads,
      feed_forward_size: feedForward,
      context_length: context,
      vocab_size: vocab,
      positional_encoding: form.positional_encoding,
      norm: form.norm,
      activation: form.activation,
      tie_embeddings: form.tie_embeddings,
      bias: form.bias,
      dropout,
      tokenizer: { kind: form.tokenizer_kind, vocab_size: tokenizerVocab },
    };
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setGeneralError(null);
    const config = validate();
    if (!config) {
      return;
    }
    setPending(true);
    try {
      const saved = await modelsApi.createVersion(model.id, {
        version: form.version.trim(),
        config,
      });
      onSaved(saved);
    } catch (caught) {
      if (caught instanceof ApiError) {
        const mapped: Errors = {};
        const unmapped: string[] = [];
        for (const [field, message] of Object.entries(caught.fields)) {
          if (field === 'version') {
            mapped.version = message;
          } else if (field.startsWith('config.')) {
            const normalized = field === 'config.tokenizer' ? 'config.tokenizer.vocab_size' : field;
            mapped[normalized] = message;
          } else {
            unmapped.push(message);
          }
        }
        setErrors(mapped);
        if (unmapped.length > 0) {
          setGeneralError(unmapped[0]);
        } else if (Object.keys(mapped).length === 0) {
          setGeneralError(caught.message);
        }
      } else {
        setGeneralError('The version could not be registered. Try again.');
      }
    } finally {
      setPending(false);
    }
  };

  const numberInput = (
    key: keyof FormState,
    label: string,
    value: string,
    options: { min?: number; max?: number; step?: number; placeholder?: string; hint?: string; optional?: boolean } = {},
  ) => {
    const fieldKey = `config.${key}`;
    return (
      <Field
        label={label}
        optional={options.optional}
        hint={options.hint}
        error={errors[fieldKey]}
      >
        <Input
          type="number"
          inputMode="numeric"
          value={value}
          min={options.min}
          max={options.max}
          step={options.step ?? 1}
          placeholder={options.placeholder}
          onChange={(event) => update(key, event.target.value as FormState[typeof key])}
          onFocus={() => clearFieldError(fieldKey)}
          className="font-mono text-[12.5px]"
        />
      </Field>
    );
  };

  return (
    <Modal
      open={open}
      onClose={() => {
        if (!pending) onClose();
      }}
      title="Register version"
      description={`Add an immutable architecture definition to ${model.name}. Existing versions cannot be edited or overwritten.`}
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
            Cancel
          </Button>
          <Button type="submit" form="version-form" loading={pending}>
            Register version
          </Button>
        </>
      }
    >
      <form id="version-form" onSubmit={(event) => void handleSubmit(event)} noValidate className="space-y-5">
        {generalError ? <Alert variant="error">{generalError}</Alert> : null}

        <Field
          label="Version label"
          error={errors.version}
          hint="Use a new label such as v0.1 or v0.2. The label is fixed after creation."
        >
          <Input
            value={form.version}
            onChange={(event) => update('version', event.target.value)}
            onFocus={() => clearFieldError('version')}
            placeholder="v0.1"
            maxLength={24}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            className="max-w-[220px] font-mono text-[12.5px]"
            autoFocus
          />
        </Field>

        <fieldset className="space-y-3">
          <legend className="eyebrow">Architecture · decoder-only Transformer</legend>
          <div className="grid gap-4 sm:grid-cols-2">
            {numberInput('hidden_size', 'Hidden size (d_model)', form.hidden_size, { min: 8, max: 16384 })}
            {numberInput('num_layers', 'Layers', form.num_layers, { min: 1, max: 256 })}
            {numberInput('attention_heads', 'Attention heads', form.attention_heads, {
              min: 1,
              max: 512,
              hint: 'Must divide the hidden size evenly.',
            })}
            {numberInput('num_kv_heads', 'KV heads', form.num_kv_heads, {
              min: 1,
              max: 512,
              optional: true,
              placeholder: 'Same as attention heads',
              hint: 'Leave empty for full multi-head attention. Set fewer heads for grouped-query attention.',
            })}
            {numberInput('feed_forward_size', 'Feed-forward size', form.feed_forward_size, {
              min: 8,
              max: 131072,
            })}
            {numberInput('context_length', 'Context length', form.context_length, {
              min: 1,
              max: 1048576,
              hint: 'Maximum positions the model can attend over.',
            })}
            {numberInput('vocab_size', 'Model vocabulary size', form.vocab_size, {
              min: 2,
              max: 1000000,
            })}
          </div>
        </fieldset>

        <fieldset className="space-y-3 border-t border-line pt-5">
          <legend className="eyebrow">Architecture options</legend>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Positional encoding">
              <Select
                value={form.positional_encoding}
                onChange={(event) => update('positional_encoding', event.target.value as PositionalEncoding)}
              >
                {POSITIONAL_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Normalization">
              <Select
                value={form.norm}
                onChange={(event) => update('norm', event.target.value as NormKind)}
              >
                {NORM_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Feed-forward activation">
              <Select
                value={form.activation}
                onChange={(event) => update('activation', event.target.value as ActivationKind)}
              >
                {ACTIVATION_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
            {numberInput('dropout', 'Dropout', form.dropout, {
              min: 0,
              max: 0.5,
              step: 0.01,
              hint: 'Does not change the parameter count.',
            })}
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <CheckboxRow
              checked={form.tie_embeddings}
              onChange={(checked) => update('tie_embeddings', checked)}
              label="Tie input and output embeddings"
              hint="No separate output head is counted when tied."
            />
            <CheckboxRow
              checked={form.bias}
              onChange={(checked) => update('bias', checked)}
              label="Use bias terms"
              hint="Adds bias vectors to attention and feed-forward projections."
            />
          </div>
        </fieldset>

        <fieldset className="space-y-3 border-t border-line pt-5">
          <legend className="eyebrow">Tokenizer</legend>
          <p className="text-[12px] leading-5 text-faint">
            Tokenizer metadata defines the expected kind and vocabulary for this version. After registration, link a compatible ready tokenizer version from the version detail page.
          </p>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Tokenizer kind">
              <Select
                value={form.tokenizer_kind}
                onChange={(event) => update('tokenizer_kind', event.target.value as TokenizerKind)}
              >
                {TOKENIZER_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
            {numberInput('tokenizer_vocab_size', 'Tokenizer vocabulary size', form.tokenizer_vocab_size, {
              min: 2,
              max: 1000000,
              hint: 'Cannot exceed the model vocabulary size.',
            })}
          </div>
        </fieldset>
      </form>
    </Modal>
  );
}
