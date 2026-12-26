import { useEffect, useState, type FormEvent } from 'react';

import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Field, Input, Select, Textarea } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { ApiError, datasetsApi, tokenizersApi } from '@/lib/api';
import { isValidVersion } from '@/lib/models';
import { isValidIdentifier, slugifyProjectName } from '@/lib/project';
import {
  ALGORITHM_DECODERS,
  ALGORITHM_OPTIONS,
  ALGORITHM_PRE_TOKENIZERS,
  DECODER_LABELS,
  NORMALIZER_OPTIONS,
  PRE_TOKENIZER_LABELS,
  TOKENIZER_DEFAULTS,
  splitList,
} from '@/lib/tokenizers';
import type {
  DatasetDetail,
  DatasetSummary,
  Project,
  TokenizerAlgorithm,
  TokenizerResponse,
} from '@/lib/types';

type Errors = Record<string, string>;

function initialState(projectId: string) {
  return {
    projectId,
    name: '',
    identifier: '',
    identifierTouched: false,
    version: 'v0.1',
    algorithm: 'bpe' as TokenizerAlgorithm,
    vocabSize: '16000',
    minFrequency: TOKENIZER_DEFAULTS.bpe.minFrequency,
    specialTokens: TOKENIZER_DEFAULTS.bpe.specialTokens,
    normalizer: TOKENIZER_DEFAULTS.bpe.normalizer,
    preTokenizer: TOKENIZER_DEFAULTS.bpe.pre_tokenizer,
    decoder: TOKENIZER_DEFAULTS.bpe.decoder,
    languages: '',
    datasetId: '',
    datasetVersionId: '',
    split: '',
    includeDuplicates: false,
  };
}

export function TrainTokenizerModal({
  open,
  projects,
  defaultProjectId,
  onClose,
  onQueued,
}: {
  open: boolean;
  projects: Project[];
  defaultProjectId?: string;
  onClose: () => void;
  onQueued: (tokenizer: TokenizerResponse) => void;
}) {
  const fallbackProject =
    defaultProjectId && projects.some((project) => project.id === defaultProjectId)
      ? defaultProjectId
      : (projects[0]?.id ?? '');
  const [form, setForm] = useState(() => initialState(fallbackProject));
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [datasetDetail, setDatasetDetail] = useState<DatasetDetail | null>(null);
  const [datasetsLoading, setDatasetsLoading] = useState(false);
  const [versionsLoading, setVersionsLoading] = useState(false);
  const [errors, setErrors] = useState<Errors>({});
  const [generalError, setGeneralError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    if (!open) return;
    setForm(initialState(fallbackProject));
    setDatasets([]);
    setDatasetDetail(null);
    setErrors({});
    setGeneralError(null);
    setPending(false);
  }, [open, fallbackProject]);

  useEffect(() => {
    if (!open || !form.projectId) {
      setDatasets([]);
      return;
    }
    let active = true;
    setDatasetsLoading(true);
    datasetsApi
      .list({ project_id: form.projectId, limit: 100 })
      .then((response) => {
        if (active) setDatasets(response.items);
      })
      .catch(() => {
        if (active) setDatasets([]);
      })
      .finally(() => {
        if (active) setDatasetsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, form.projectId]);

  useEffect(() => {
    if (!open || !form.datasetId) {
      setDatasetDetail(null);
      return;
    }
    let active = true;
    setVersionsLoading(true);
    datasetsApi
      .get(form.datasetId)
      .then((detail) => {
        if (active) setDatasetDetail(detail);
      })
      .catch(() => {
        if (active) setDatasetDetail(null);
      })
      .finally(() => {
        if (active) setVersionsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, form.datasetId]);

  const setField = <K extends keyof typeof form>(key: K, value: (typeof form)[K]) => {
    setForm((current) => ({ ...current, [key]: value }));
    setErrors((current) => {
      if (!Object.keys(current).length) return current;
      const next = { ...current };
      delete next[key];
      delete next[`corpus.${key}`];
      return next;
    });
    setGeneralError(null);
  };

  const clearError = (key: string) => {
    setErrors((current) => {
      if (!current[key]) return current;
      const next = { ...current };
      delete next[key];
      return next;
    });
    setGeneralError(null);
  };

  const handleAlgorithm = (algorithm: TokenizerAlgorithm) => {
    const defaults = TOKENIZER_DEFAULTS[algorithm];
    setForm((current) => ({
      ...current,
      algorithm,
      minFrequency: defaults.minFrequency,
      specialTokens: defaults.specialTokens,
      normalizer: defaults.normalizer,
      preTokenizer: defaults.pre_tokenizer,
      decoder: defaults.decoder,
    }));
    setErrors({});
    setGeneralError(null);
  };

  const validate = () => {
    const next: Errors = {};
    if (!form.projectId) next.projectId = 'Choose a project.';
    if (form.name.trim().length < 2 || form.name.trim().length > 80) {
      next.name = 'Tokenizer name must be 2 to 80 characters.';
    }
    if (!isValidIdentifier(form.identifier.trim())) {
      next.identifier = 'Use lowercase letters, numbers, and single hyphens (2 to 40 characters).';
    }
    if (!isValidVersion(form.version)) {
      next.version = 'Use 1 to 24 characters: letters, numbers, dots, hyphens, or underscores.';
    }
    const vocab = Number(form.vocabSize.trim());
    if (!/^\d+$/.test(form.vocabSize.trim()) || vocab < 2 || vocab > 1_000_000) {
      next.vocabSize = 'Vocabulary size must be a whole number from 2 to 1,000,000.';
    }
    const special = splitList(form.specialTokens);
    if (form.algorithm === 'bpe' && form.preTokenizer === 'byte_level') {
      const minimum = 256 + special.length;
      if (Number.isInteger(vocab) && vocab < minimum) {
        next.vocabSize = `Byte-level BPE needs at least ${minimum.toLocaleString()} entries (256 byte symbols plus special tokens). Increase the size or choose whitespace.`;
      }
    }
    if (form.algorithm !== 'unigram') {
      const minFreq = Number(form.minFrequency.trim());
      if (!/^\d+$/.test(form.minFrequency.trim()) || minFreq < 1 || minFreq > 1_000_000) {
        next.minFrequency = 'Minimum frequency must be a whole number from 1 to 1,000,000.';
      }
    }
    if (!form.datasetId) next.datasetId = 'Choose a dataset.';
    if (!form.datasetVersionId) next['corpus.dataset_version_id'] = 'Choose a dataset version.';
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setGeneralError(null);
    if (!validate()) return;
    setPending(true);
    try {
      const tokenizer = await tokenizersApi.train({
        project_id: form.projectId,
        name: form.name.trim(),
        identifier: form.identifier.trim(),
        version: form.version.trim(),
        algorithm: form.algorithm,
        vocab_size: Number(form.vocabSize.trim()),
        min_frequency: form.algorithm === 'unigram' ? null : Number(form.minFrequency.trim()),
        special_tokens: splitList(form.specialTokens),
        normalizer: form.normalizer,
        pre_tokenizer: form.preTokenizer,
        decoder: form.decoder,
        language_metadata: splitList(form.languages),
        corpus: {
          dataset_version_id: form.datasetVersionId,
          split: form.split ? (form.split as 'train' | 'validation' | 'test') : null,
          include_duplicates: form.includeDuplicates,
        },
      });
      onQueued(tokenizer);
    } catch (caught) {
      if (caught instanceof ApiError) {
        const mapped: Errors = {};
        const unmapped: string[] = [];
        for (const [field, message] of Object.entries(caught.fields)) {
          const key = field === 'corpus' ? 'corpus.dataset_version_id' : field;
          if (
            key.startsWith('config.') ||
            key === 'name' ||
            key === 'identifier' ||
            key === 'version' ||
            key === 'project_id' ||
            key === 'vocabSize' ||
            key.startsWith('corpus.')
          ) {
            mapped[key.replace(/^config\./, '')] = message;
          } else {
            unmapped.push(message);
          }
        }
        setErrors(mapped);
        if (unmapped.length > 0 || Object.keys(mapped).length === 0) {
          setGeneralError(unmapped.join(' ') || caught.message);
        }
      } else {
        setGeneralError('The tokenizer could not be queued. Try again.');
      }
    } finally {
      setPending(false);
    }
  };

  const preOptions = ALGORITHM_PRE_TOKENIZERS[form.algorithm];
  const decoderOptions = ALGORITHM_DECODERS[form.algorithm];
  const selectedVersion = datasetDetail?.versions.find((version) => version.id === form.datasetVersionId) ?? null;
  const canFilterSplit = selectedVersion?.split != null;

  return (
    <Modal
      open={open}
      onClose={() => {
        if (!pending) onClose();
      }}
      title="Train tokenizer"
      description="Train a real tokenizer on an existing dataset version. Training runs as a background job; the requested vocabulary size and configuration are stored unchanged."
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
          <Button type="submit" form="train-tokenizer-form" loading={pending}>
            Queue training
          </Button>
        </>
      }
    >
      <form
        id="train-tokenizer-form"
        onSubmit={(event) => void handleSubmit(event)}
        noValidate
        className="max-h-[65vh] space-y-5 overflow-y-auto pr-1"
      >
        {generalError ? <Alert variant="error">{generalError}</Alert> : null}

        <fieldset className="space-y-4">
          <legend className="eyebrow">Identity</legend>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Project" error={errors.project_id}>
              <Select
                value={form.projectId}
                onChange={(event) => {
                  setForm((current) => ({
                    ...current,
                    projectId: event.target.value,
                    datasetId: '',
                    datasetVersionId: '',
                    split: '',
                  }));
                  setDatasetDetail(null);
                  setGeneralError(null);
                }}
              >
                {projects.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Version label" error={errors.version} hint="Immutable label such as v0.1.">
              <Input
                value={form.version}
                onChange={(event) => setField('version', event.target.value)}
                maxLength={24}
                autoComplete="off"
                spellCheck={false}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field label="Name" error={errors.name}>
              <Input
                value={form.name}
                onChange={(event) => {
                  const name = event.target.value;
                  setForm((current) => ({
                    ...current,
                    name,
                    identifier: current.identifierTouched
                      ? current.identifier
                      : slugifyProjectName(name),
                  }));
                  setErrors((current) => {
                    const next = { ...current };
                    delete next.name;
                    return next;
                  });
                  setGeneralError(null);
                }}
                maxLength={80}
                placeholder="uNexus BPE tokenizer"
              />
            </Field>
            <Field label="Identifier" error={errors.identifier} hint="Lowercase letters, numbers, single hyphens.">
              <Input
                value={form.identifier}
                onChange={(event) => {
                  setForm((current) => ({
                    ...current,
                    identifier: event.target.value,
                    identifierTouched: true,
                  }));
                  clearError('identifier');
                }}
                maxLength={40}
                autoCapitalize="none"
                spellCheck={false}
                className="font-mono text-[12.5px]"
              />
            </Field>
          </div>
        </fieldset>

        <fieldset className="space-y-4 border-t border-line pt-5">
          <legend className="eyebrow">Algorithm and configuration</legend>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Algorithm">
              <Select
                value={form.algorithm}
                onChange={(event) => handleAlgorithm(event.target.value as TokenizerAlgorithm)}
              >
                {ALGORITHM_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Requested vocabulary size" error={errors.vocabSize}>
              <Input
                type="number"
                inputMode="numeric"
                min={2}
                max={1000000}
                value={form.vocabSize}
                onChange={(event) => setField('vocabSize', event.target.value)}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field
              label="Minimum token frequency"
              error={errors.minFrequency}
              hint={form.algorithm === 'unigram' ? 'Not supported for Unigram.' : 'Merges below this count are ignored.'}
            >
              <Input
                type="number"
                inputMode="numeric"
                min={1}
                value={form.minFrequency}
                disabled={form.algorithm === 'unigram'}
                onChange={(event) => setField('minFrequency', event.target.value)}
                className="font-mono text-[12.5px]"
              />
            </Field>
          </div>
          <p className="text-[11.5px] leading-5 text-faint">
            {ALGORITHM_OPTIONS.find((option) => option.value === form.algorithm)?.hint} Hugging Face may
            produce fewer entries than requested on a small corpus; the actual vocabulary size is reported separately.
          </p>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Normalizer">
              <Select value={form.normalizer} onChange={(event) => setField('normalizer', event.target.value)}>
                {NORMALIZER_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Pre-tokenizer">
              <Select
                value={form.preTokenizer}
                onChange={(event) => setField('preTokenizer', event.target.value)}
              >
                {preOptions.map((value) => (
                  <option key={value} value={value}>
                    {PRE_TOKENIZER_LABELS[value] ?? value}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Decoder">
              <Select value={form.decoder} onChange={(event) => setField('decoder', event.target.value)}>
                {decoderOptions.map((value) => (
                  <option key={value} value={value}>
                    {DECODER_LABELS[value] ?? value}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label="Special tokens"
              error={errors.special_tokens}
              hint="Comma or space separated. WordPiece requires [UNK]; Unigram requires <unk>."
            >
              <Textarea
                rows={2}
                value={form.specialTokens}
                onChange={(event) => setField('specialTokens', event.target.value)}
                className="font-mono text-[12px]"
              />
            </Field>
            <Field label="Language metadata" hint="Optional comma-separated tags, for example: es, en.">
              <Input
                value={form.languages}
                onChange={(event) => setField('languages', event.target.value)}
                placeholder="es, en"
              />
            </Field>
          </div>
        </fieldset>

        <fieldset className="space-y-4 border-t border-line pt-5">
          <legend className="eyebrow">Training corpus</legend>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label="Dataset"
              error={errors.datasetId}
              hint={!datasetsLoading && datasets.length === 0 ? 'This project has no datasets with versions.' : undefined}
            >
              <Select
                value={form.datasetId}
                disabled={datasetsLoading || datasets.length === 0}
                onChange={(event) => {
                  setForm((current) => ({
                    ...current,
                    datasetId: event.target.value,
                    datasetVersionId: '',
                    split: '',
                  }));
                  setDatasetDetail(null);
                  clearError('datasetId');
                  clearError('corpus.dataset_version_id');
                }}
              >
                <option value="">{datasetsLoading ? 'Loading datasets…' : 'Choose a dataset'}</option>
                {datasets.map((dataset) => (
                  <option key={dataset.id} value={dataset.id}>
                    {dataset.name} ({dataset.version_count} version{dataset.version_count === 1 ? '' : 's'})
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Dataset version" error={errors['corpus.dataset_version_id']}>
              <Select
                value={form.datasetVersionId}
                disabled={!form.datasetId || versionsLoading || !datasetDetail}
                onChange={(event) => {
                  setForm((current) => ({
                    ...current,
                    datasetVersionId: event.target.value,
                    split: '',
                  }));
                  clearError('corpus.dataset_version_id');
                }}
              >
                <option value="">
                  {versionsLoading ? 'Loading versions…' : !form.datasetId ? 'Choose a dataset first' : 'Choose a version'}
                </option>
                {datasetDetail?.versions.map((version) => (
                  <option key={version.id} value={version.id}>
                    {version.version} · {version.record_count.toLocaleString()} records
                  </option>
                ))}
              </Select>
            </Field>
            <Field
              label="Split filter"
              error={errors['corpus.split']}
              hint={form.datasetVersionId && !canFilterSplit ? 'Create a split first to filter by split.' : 'Optional. Uses all records when unset.'}
            >
              <Select
                value={form.split}
                disabled={!canFilterSplit}
                onChange={(event) => setField('split', event.target.value)}
              >
                <option value="">All records</option>
                <option value="train">Train</option>
                <option value="validation">Validation</option>
                <option value="test">Test</option>
              </Select>
            </Field>
            <label className="mt-1 flex cursor-pointer items-start gap-2.5 rounded-md border border-line bg-canvas px-3 py-2.5">
              <input
                type="checkbox"
                checked={form.includeDuplicates}
                onChange={(event) => setField('includeDuplicates', event.target.checked)}
                className="mt-0.5 h-4 w-4 shrink-0 cursor-pointer rounded border-line bg-canvas accent-[#8492f7]"
              />
              <span>
                <span className="block text-[12.5px] font-medium leading-5 text-subtle">Include duplicate records</span>
                <span className="mt-0.5 block text-[11.5px] leading-4 text-faint">By default duplicates are excluded from training.</span>
              </span>
            </label>
          </div>
          {selectedVersion ? (
            <p className="text-[11.5px] leading-5 text-faint">
              Selected corpus: {selectedVersion.record_count.toLocaleString()} records, {selectedVersion.duplicate_count.toLocaleString()} duplicates, {selectedVersion.format.toUpperCase()}.
            </p>
          ) : null}
        </fieldset>
      </form>
    </Modal>
  );
}
