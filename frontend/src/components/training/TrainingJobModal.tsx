import { useEffect, useState, type FormEvent, type ReactNode } from 'react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Field, Input, Select } from '@/components/ui/Field';
import { InfoTip } from '@/components/ui/InfoTip';
import { Modal } from '@/components/ui/Modal';
import {
  ApiError,
  datasetsApi,
  modelsApi,
  projectsApi,
  tokenizersApi,
  workersApi,
} from '@/lib/api';
import { formatNumber } from '@/lib/format';
import {
  DEFAULT_TRAINING_CONFIG,
  PRECISION_LABELS,
  STRATEGY_LABELS,
} from '@/lib/training';
import type {
  DatasetPipelineRun,
  DatasetSummary,
  ModelDetail,
  Project,
  RegisteredModel,
  TokenizerSummary,
  TrainingCapabilitiesResponse,
  TrainingConfig,
  TrainingJobCreate,
  TrainingLrSchedule,
  TrainingPrecision,
  TrainingStrategyKey,
  WorkerCompatibilityItem,
} from '@/lib/types';

const FORM_ID = 'training-job-form';

interface FormState {
  strategy: TrainingStrategyKey;
  optimizer: string;
  lrSchedule: TrainingLrSchedule;
  learningRate: string;
  minLearningRate: string;
  warmupSteps: string;
  maxSteps: string;
  maxEpochs: string;
  weightDecay: string;
  beta1: string;
  beta2: string;
  gradientClipNorm: string;
  microBatchSize: string;
  gradientAccumulationSteps: string;
  sequenceLength: string;
  seed: string;
  evalIntervalSteps: string;
  checkpointIntervalSteps: string;
  loggingIntervalSteps: string;
  maxRuntimeMinutes: string;
  precision: TrainingPrecision;
  device: string;
  allowCpuFallback: boolean;
  sftCompletionOnly: boolean;
}

function initialForm(sequenceLength = DEFAULT_TRAINING_CONFIG.sequence_length): FormState {
  const d = DEFAULT_TRAINING_CONFIG;
  return {
    strategy: 'causal_lm',
    optimizer: d.optimizer,
    lrSchedule: d.lr_schedule,
    learningRate: String(d.learning_rate),
    minLearningRate: String(d.min_learning_rate),
    warmupSteps: String(d.warmup_steps),
    maxSteps: String(d.max_steps),
    maxEpochs: d.max_epochs === null ? '' : String(d.max_epochs),
    weightDecay: String(d.weight_decay),
    beta1: String(d.beta1),
    beta2: String(d.beta2),
    gradientClipNorm: String(d.gradient_clip_norm),
    microBatchSize: String(d.micro_batch_size),
    gradientAccumulationSteps: String(d.gradient_accumulation_steps),
    sequenceLength: String(sequenceLength),
    seed: String(d.seed),
    evalIntervalSteps: String(d.eval_interval_steps),
    checkpointIntervalSteps: String(d.checkpoint_interval_steps),
    loggingIntervalSteps: String(d.logging_interval_steps),
    maxRuntimeMinutes: String(d.max_runtime_minutes),
    precision: d.precision,
    device: d.device,
    allowCpuFallback: d.allow_cpu_fallback,
    sftCompletionOnly: d.sft_completion_only,
  };
}

function parseInteger(value: string): number {
  const trimmed = value.trim();
  return /^-?\d+$/.test(trimmed) ? Number(trimmed) : Number.NaN;
}

function parseFloatValue(value: string): number {
  const trimmed = value.trim();
  if (!/^-?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(trimmed)) return Number.NaN;
  return Number(trimmed);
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

const FALLBACK_PRECISIONS: TrainingCapabilitiesResponse['precisions'] = [
  { key: 'fp32', label: 'FP32', requires_cuda: false, description: 'Full float32 training.' },
  {
    key: 'bf16',
    label: 'BF16 mixed precision',
    requires_cuda: false,
    description: 'FP32 master weights with BF16 autocast.',
  },
  {
    key: 'fp16',
    label: 'FP16 mixed precision',
    requires_cuda: true,
    description: 'FP16 autocast with CUDA gradient scaling. CUDA only.',
  },
];

export function TrainingJobModal({
  open,
  capabilities,
  serverError,
  serverFields,
  pending,
  onClose,
  onSubmit,
}: {
  open: boolean;
  capabilities: TrainingCapabilitiesResponse | null;
  serverError: string | null;
  serverFields: Record<string, string>;
  pending: boolean;
  onClose: () => void;
  onSubmit: (payload: TrainingJobCreate) => void;
}) {
  const [form, setForm] = useState<FormState>(() => initialForm());
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState('');
  const [models, setModels] = useState<RegisteredModel[]>([]);
  const [modelId, setModelId] = useState('');
  const [modelDetail, setModelDetail] = useState<ModelDetail | null>(null);
  const [modelVersionId, setModelVersionId] = useState('');
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [datasetId, setDatasetId] = useState('');
  const [datasetVersions, setDatasetVersions] = useState<Array<{ id: string; version: string; record_count: number; duplicate_count: number; has_split?: boolean }>>([]);
  const [versionId, setVersionId] = useState('');
  const [pipelineRuns, setPipelineRuns] = useState<DatasetPipelineRun[]>([]);
  const [pipelineRunId, setPipelineRunId] = useState('');
  const [tokenizers, setTokenizers] = useState<TokenizerSummary[]>([]);
  const [tokenizerId, setTokenizerId] = useState('');
  const [contextLoading, setContextLoading] = useState(false);
  const [contextError, setContextError] = useState<string | null>(null);
  const [workerCompat, setWorkerCompat] = useState<WorkerCompatibilityItem[]>([]);
  const [workerCompatLoading, setWorkerCompatLoading] = useState(false);
  const [workerCompatError, setWorkerCompatError] = useState<string | null>(null);

  const strategies =
    capabilities?.strategies ?? [
      { key: 'causal_lm', display_name: 'Causal Language Modeling', description: 'Next-token pretraining.', training_type: 'pretraining' },
      { key: 'sft', display_name: 'Supervised Fine-Tuning', description: 'Completion-focused SFT.', training_type: 'supervised_fine_tuning' },
    ];
  const schedules = capabilities?.schedulers ?? [
    { key: 'cosine', display_name: 'Cosine decay', description: null },
    { key: 'linear', display_name: 'Linear decay', description: null },
    { key: 'constant', display_name: 'Constant after warmup', description: null },
  ];
  const optimizers = capabilities?.optimizers ?? [
    { key: 'adamw', display_name: 'AdamW', description: null },
  ];
  const precisions = capabilities?.precisions ?? FALLBACK_PRECISIONS;

  const onlineCompatibleWorkers = workerCompat.filter(
    (item) => item.compatible && item.online,
  );
  const cudaReadyWorkers = onlineCompatibleWorkers.filter(
    (item) => item.cuda_available && item.gpu_count > 0,
  );
  const cudaCheckReady = !workerCompatLoading && !workerCompatError;
  const cudaUnavailable = cudaCheckReady && cudaReadyWorkers.length === 0;
  const deviceOptions = Array.from(new Set(['auto', 'cpu', 'cuda', form.device]));

  useEffect(() => {
    if (!open) return;
    setForm(initialForm());
    setErrors({});
    setProjectId('');
    setModels([]);
    setModelId('');
    setModelDetail(null);
    setModelVersionId('');
    setDatasets([]);
    setDatasetId('');
    setDatasetVersions([]);
    setVersionId('');
    setPipelineRuns([]);
    setPipelineRunId('');
    setTokenizers([]);
    setTokenizerId('');
    setContextError(null);
    setContextLoading(true);
    const controller = new AbortController();
    projectsApi
      .list({ status: 'active', limit: 100, signal: controller.signal })
      .then((response) => {
        if (controller.signal.aborted) return;
        setProjects(response.items);
        if (response.items.length > 0) setProjectId(response.items[0].id);
        else setContextLoading(false);
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        setContextError(caught instanceof ApiError ? caught.message : 'Projects could not be loaded.');
        setContextLoading(false);
      });
    return () => controller.abort();
  }, [open]);

  useEffect(() => {
    if (!open || !projectId) return;
    const controller = new AbortController();
    setContextLoading(true);
    setContextError(null);
    Promise.all([
      modelsApi.list({ project_id: projectId, limit: 100, signal: controller.signal }),
      datasetsApi.list({ project_id: projectId, limit: 100, signal: controller.signal }),
      tokenizersApi.list({ project_id: projectId, status: 'ready', limit: 100, signal: controller.signal }),
    ])
      .then(([modelsResponse, datasetsResponse, tokenizersResponse]) => {
        if (controller.signal.aborted) return;
        setModels(modelsResponse.items);
        setDatasets(datasetsResponse.items);
        setTokenizers(tokenizersResponse.items);
        setModelId((current) =>
          current && modelsResponse.items.some((item) => item.id === current)
            ? current
            : (modelsResponse.items[0]?.id ?? ''),
        );
        setDatasetId((current) =>
          current && datasetsResponse.items.some((item) => item.id === current)
            ? current
            : (datasetsResponse.items[0]?.id ?? ''),
        );
        setContextLoading(false);
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        setContextError(caught instanceof ApiError ? caught.message : 'Training resources could not be loaded.');
        setContextLoading(false);
      });
    return () => controller.abort();
  }, [open, projectId]);

  const requiresVerifiedCuda = form.device.startsWith('cuda');
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setWorkerCompatLoading(true);
    workersApi
      .compatibility({
        require_torch: true,
        require_cuda: requiresVerifiedCuda,
        signal: controller.signal,
      })
      .then((response) => {
        if (controller.signal.aborted) return;
        setWorkerCompat(response.items);
        setWorkerCompatError(null);
        setWorkerCompatLoading(false);
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        if (controller.signal.aborted) return;
        setWorkerCompat([]);
        setWorkerCompatError(
          caught instanceof ApiError
            ? caught.message
            : 'Worker compatibility could not be checked.',
        );
        setWorkerCompatLoading(false);
      });
    return () => controller.abort();
  }, [open, requiresVerifiedCuda]);

  useEffect(() => {
    if (!open || !modelId) {
      setModelDetail(null);
      setModelVersionId('');
      return;
    }
    const controller = new AbortController();
    modelsApi
      .get(modelId, controller.signal)
      .then((detail) => {
        if (controller.signal.aborted) return;
        setModelDetail(detail);
        setModelVersionId((current) =>
          current && detail.versions.some((version) => version.id === current)
            ? current
            : (detail.versions[0]?.id ?? ''),
        );
      })
      .catch(() => {
        if (!controller.signal.aborted) setModelDetail(null);
      });
    return () => controller.abort();
  }, [open, modelId]);

  useEffect(() => {
    if (!open || !datasetId) {
        setDatasetVersions([]);
      setVersionId('');
      return;
    }
    const controller = new AbortController();
    datasetsApi
      .get(datasetId, controller.signal)
      .then((detail) => {
        if (controller.signal.aborted) return;
        setDatasetVersions(
          detail.versions.map((version) => ({
            id: version.id,
            version: version.version,
            record_count: version.record_count,
            duplicate_count: version.duplicate_count,
            has_split: version.split !== null,
          })),
        );
        setVersionId((current) =>
          current && detail.versions.some((version) => version.id === current)
            ? current
            : (detail.versions[0]?.id ?? ''),
        );
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setDatasetVersions([]);
          setVersionId('');
        }
      });
    return () => {
      controller.abort();
      };
  }, [open, datasetId]);

  useEffect(() => {
    if (!open || !datasetId || !versionId) {
      setPipelineRuns([]);
      setPipelineRunId('');
      return;
    }
    const controller = new AbortController();
    datasetsApi
      .listPipelineRuns(datasetId, versionId, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return;
        setPipelineRuns(response.items);
        const completed = response.items.find(
          (run) => run.status === 'completed' && run.artifact !== null,
        );
        setPipelineRunId((current) =>
          current && response.items.some((item) => item.id === current)
            ? current
            : (completed?.id ?? ''),
        );
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setPipelineRuns([]);
          setPipelineRunId('');
        }
      });
    return () => controller.abort();
  }, [open, datasetId, versionId]);

  const selectedRun = pipelineRuns.find((run) => run.id === pipelineRunId) ?? null;
  useEffect(() => {
    if (!open || !selectedRun) return;
    setTokenizerId(selectedRun.tokenizer_id);
    setForm((current) =>
      current.sequenceLength === String(selectedRun.sequence_length)
        ? current
        : { ...current, sequenceLength: String(selectedRun.sequence_length) },
    );
  }, [open, selectedRun]);

  const selectedModelVersion =
    modelDetail?.versions.find((version) => version.id === modelVersionId) ?? null;
  const selectedTokenizer = tokenizers.find((tokenizer) => tokenizer.id === tokenizerId) ?? null;
  const completedRuns = pipelineRuns.filter(
    (run) => run.status === 'completed' && run.artifact !== null,
  );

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
    errors[key] ?? serverFields[`config.${key}`] ?? serverFields[key];

  const selectTokenizer = (nextTokenizerId: string) => {
    setTokenizerId(nextTokenizerId);
    setErrors((current) => {
      if (!current.tokenizerId) return current;
      const next = { ...current };
      delete next.tokenizerId;
      return next;
    });
  };

  const handleProjectChange = (nextProjectId: string) => {
    setProjectId(nextProjectId);
    setModels([]);
    setModelId('');
    setModelDetail(null);
    setModelVersionId('');
    setDatasets([]);
    setDatasetId('');
    setDatasetVersions([]);
    setVersionId('');
    setPipelineRuns([]);
    setPipelineRunId('');
    setTokenizers([]);
    setTokenizerId('');
  };

  const handleDatasetVersionChange = (nextVersionId: string) => {
    setVersionId(nextVersionId);
    setPipelineRuns([]);
    setPipelineRunId('');
  };

  const compatibilityIssues: string[] = [];
  if (selectedRun && !selectedTokenizer) {
    compatibilityIssues.push('Select a ready tokenizer version that matches the pipeline artifact.');
  }
  if (selectedRun && selectedTokenizer && selectedRun.tokenizer_id !== selectedTokenizer.id) {
    compatibilityIssues.push('The selected tokenizer version must match the tokenizer used to build the pipeline artifact.');
  }
  if (selectedModelVersion && selectedTokenizer) {
    const modelConfig = selectedModelVersion.config;
    const actualVocab = selectedTokenizer.actual_vocab_size ?? selectedTokenizer.vocab_size;
    if (modelConfig.tokenizer.kind !== selectedTokenizer.algorithm) {
      compatibilityIssues.push(
        `The model requires a ${modelConfig.tokenizer.kind} tokenizer, but the selected tokenizer is ${selectedTokenizer.algorithm}.`,
      );
    }
    if (modelConfig.tokenizer.vocab_size !== actualVocab) {
      compatibilityIssues.push(
        `The model declares tokenizer vocabulary ${formatNumber(modelConfig.tokenizer.vocab_size)}, but this tokenizer has ${formatNumber(actualVocab)} tokens.`,
      );
    }
    if (selectedModelVersion.tokenizer_id && selectedModelVersion.tokenizer_id !== selectedTokenizer.id) {
      compatibilityIssues.push('This model version is linked to a different tokenizer version.');
    }
    if (
      selectedRun &&
      selectedRun.sequence_length > modelConfig.context_length
    ) {
      compatibilityIssues.push(
        `The pipeline sequence length (${formatNumber(selectedRun.sequence_length)}) exceeds the model context length (${formatNumber(modelConfig.context_length)}).`,
      );
    }
  }

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const next: Record<string, string> = {};
    if (!projectId) next.projectId = 'Choose a project.';
    if (!modelId) next.modelId = 'Choose a model.';
    if (!modelVersionId) next.modelVersionId = 'Choose a model version.';
    if (!datasetId) next.datasetId = 'Choose a dataset.';
    if (!versionId) next.versionId = 'Choose a dataset version.';
    if (!pipelineRunId) next.pipelineRunId = 'Choose a completed pipeline artifact.';
    if (!tokenizerId) next.tokenizerId = 'Choose a compatible ready tokenizer version.';

    const learningRate = parseFloatValue(form.learningRate);
    const minLearningRate = parseFloatValue(form.minLearningRate);
    const warmupSteps = parseInteger(form.warmupSteps);
    const maxSteps = parseInteger(form.maxSteps);
    const maxEpochs = form.maxEpochs.trim() === '' ? null : parseInteger(form.maxEpochs);
    const weightDecay = parseFloatValue(form.weightDecay);
    const beta1 = parseFloatValue(form.beta1);
    const beta2 = parseFloatValue(form.beta2);
    const gradientClipNorm = parseFloatValue(form.gradientClipNorm);
    const microBatchSize = parseInteger(form.microBatchSize);
    const gradientAccumulationSteps = parseInteger(form.gradientAccumulationSteps);
    const sequenceLength = parseInteger(form.sequenceLength);
    const seed = parseInteger(form.seed);
    const evalIntervalSteps = parseInteger(form.evalIntervalSteps);
    const checkpointIntervalSteps = parseInteger(form.checkpointIntervalSteps);
    const loggingIntervalSteps = parseInteger(form.loggingIntervalSteps);
    const maxRuntimeMinutes = parseInteger(form.maxRuntimeMinutes);

    if (!Number.isFinite(learningRate) || learningRate <= 0 || learningRate > 1) {
      next.learningRate = 'Learning rate must be greater than 0 and at most 1.';
    }
    if (!Number.isFinite(minLearningRate) || minLearningRate < 0) {
      next.minLearningRate = 'Minimum learning rate must be 0 or greater.';
    } else if (Number.isFinite(learningRate) && minLearningRate > learningRate) {
      next.minLearningRate = 'Minimum learning rate cannot exceed the learning rate.';
    }
    if (!Number.isInteger(maxSteps) || maxSteps < 1) {
      next.maxSteps = 'Max steps must be a whole number of at least 1.';
    }
    if (!Number.isInteger(warmupSteps) || warmupSteps < 0) {
      next.warmupSteps = 'Warmup steps must be 0 or greater.';
    } else if (!next.maxSteps && warmupSteps > maxSteps) {
      next.warmupSteps = 'Warmup steps cannot exceed max steps.';
    }
    if (maxEpochs !== null && (!Number.isInteger(maxEpochs) || maxEpochs < 1)) {
      next.maxEpochs = 'Max epochs must be empty or a whole number of at least 1.';
    }
    if (!Number.isFinite(weightDecay) || weightDecay < 0 || weightDecay > 1) {
      next.weightDecay = 'Weight decay must be between 0 and 1.';
    }
    if (!Number.isFinite(beta1) || beta1 < 0 || beta1 >= 1) {
      next.beta1 = 'Beta 1 must be at least 0 and less than 1.';
    }
    if (!Number.isFinite(beta2) || beta2 < 0 || beta2 >= 1) {
      next.beta2 = 'Beta 2 must be at least 0 and less than 1.';
    }
    if (!Number.isFinite(gradientClipNorm) || gradientClipNorm < 0 || gradientClipNorm > 1000) {
      next.gradientClipNorm = 'Gradient clipping norm must be between 0 and 1000 (0 disables clipping).';
    }
    if (!Number.isInteger(microBatchSize) || microBatchSize < 1 || microBatchSize > 4096) {
      next.microBatchSize = 'Micro-batch size must be a whole number from 1 to 4096.';
    }
    if (
      !Number.isInteger(gradientAccumulationSteps) ||
      gradientAccumulationSteps < 1 ||
      gradientAccumulationSteps > 4096
    ) {
      next.gradientAccumulationSteps = 'Gradient accumulation must be a whole number from 1 to 4096.';
    }
    if (!Number.isInteger(sequenceLength) || sequenceLength < 2) {
      next.sequenceLength = 'Sequence length must be a whole number of at least 2.';
    } else if (selectedRun && sequenceLength !== selectedRun.sequence_length) {
      next.sequenceLength = `Sequence length must equal the pipeline artifact sequence length (${selectedRun.sequence_length}).`;
    }
    if (!Number.isInteger(seed) || seed < 0 || seed > 4_294_967_295) {
      next.seed = 'Seed must be a whole number from 0 to 4,294,967,295.';
    }
    for (const [key, value, label] of [
      ['evalIntervalSteps', evalIntervalSteps, 'Validation interval'],
      ['checkpointIntervalSteps', checkpointIntervalSteps, 'Checkpoint boundary interval'],
      ['loggingIntervalSteps', loggingIntervalSteps, 'Logging interval'],
      ['maxRuntimeMinutes', maxRuntimeMinutes, 'Max runtime minutes'],
    ] as const) {
      if (!Number.isInteger(value) || value < 1) {
        next[key] = `${label} must be a whole number of at least 1.`;
      }
    }
    if (form.precision === 'fp16' && form.device === 'cpu') {
      next.precision = 'FP16 is not supported on CPU. Choose fp32 or bf16, or select a CUDA device.';
    }
    if (
      form.device.startsWith('cuda') &&
      cudaUnavailable &&
      !form.allowCpuFallback
    ) {
      next.device =
        'No online compatible worker reports CUDA. Connect or start a GPU worker, enable explicit CPU fallback, or choose CPU.';
    }

    setErrors(next);
    if (Object.keys(next).length > 0) return;
    const config: TrainingConfig = {
      training_type: form.strategy === 'sft' ? 'supervised_fine_tuning' : 'pretraining',
      optimizer: 'adamw',
      learning_rate: learningRate,
      min_learning_rate: minLearningRate,
      lr_schedule: form.lrSchedule,
      warmup_steps: warmupSteps,
      max_steps: maxSteps,
      weight_decay: weightDecay,
      beta1,
      beta2,
      gradient_clip_norm: gradientClipNorm,
      micro_batch_size: microBatchSize,
      gradient_accumulation_steps: gradientAccumulationSteps,
      sequence_length: sequenceLength,
      precision: form.precision,
      seed,
      eval_interval_steps: evalIntervalSteps,
      checkpoint_interval_steps: checkpointIntervalSteps,
      max_runtime_minutes: maxRuntimeMinutes,
      device: form.device,
      allow_cpu_fallback: form.allowCpuFallback,
      max_epochs: maxEpochs,
      logging_interval_steps: loggingIntervalSteps,
      sft_completion_only: form.sftCompletionOnly,
    };
    onSubmit({
      project_id: projectId,
      model_id: modelId,
      model_version_id: modelVersionId,
      dataset_version_id: versionId,
      pipeline_run_id: pipelineRunId,
      tokenizer_id: tokenizerId,
      strategy: form.strategy,
      config,
    });
  };

  const effectiveBatch =
    (parseInteger(form.microBatchSize) || 0) * (parseInteger(form.gradientAccumulationSteps) || 0);
  const selectedStrategy = strategies.find((item) => item.key === form.strategy) ?? null;
  const selectedPrecision = precisions.find((item) => item.key === form.precision) ?? null;
  const sequenceLengthNumber = parseInteger(form.sequenceLength);
  const canSubmit = Boolean(
    projectId &&
      modelId &&
      modelVersionId &&
      datasetId &&
      versionId &&
      pipelineRunId &&
      tokenizerId &&
      completedRuns.length > 0,
  );

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="New training job"
      description="Configure real PyTorch training on a model version and a completed M3 pipeline artifact. The job is validated, queued, and only starts when you press Start training."
      size="lg"
      dismissible={!pending}
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={pending}>
            Cancel
          </Button>
          <Button type="submit" form={FORM_ID} loading={pending} disabled={!canSubmit || contextLoading}>
            Queue training job
          </Button>
        </>
      }
    >
      <form id={FORM_ID} onSubmit={handleSubmit} noValidate className="space-y-4">
        {serverError ? <Alert variant="error">{serverError}</Alert> : null}
        {contextError ? <Alert variant="error">{contextError}</Alert> : null}
        {!contextLoading && projects.length === 0 ? (
          <Alert variant="info">
            No active projects exist. Create a project, model version, ready tokenizer, and completed
            dataset pipeline artifact first.
          </Alert>
        ) : null}

        <Section
          title="Model, dataset artifact, and tokenizer"
          description="Only completed M3 pipeline artifacts are accepted. The worker re-verifies checksums, model architecture compatibility, tokenizer algorithm/vocabulary, and sequence length before training."
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Project" error={fieldError('projectId')}>
              <Select
                value={projectId}
                onChange={(event) => handleProjectChange(event.target.value)}
                disabled={pending || contextLoading}
              >
                <option value="">Choose a project</option>
                {projects.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Model" error={fieldError('modelId')}>
              <Select
                value={modelId}
                onChange={(event) => {
                  setModelId(event.target.value);
                  setModelVersionId('');
                  setModelDetail(null);
                }}
                disabled={pending || !projectId}
              >
                <option value="">Choose a model</option>
                {models.map((model) => (
                  <option key={model.id} value={model.id}>
                    {model.name} · {model.series}-Series
                  </option>
                ))}
              </Select>
            </Field>
            <Field
              label="Model version"
              error={fieldError('modelVersionId')}
              hint={
                selectedModelVersion
                  ? `${selectedModelVersion.version} · ${formatNumber(selectedModelVersion.param_count)} parameters · context ${formatNumber(selectedModelVersion.config.context_length)}`
                  : 'Choose a registered model first.'
              }
            >
              <Select
                value={modelVersionId}
                onChange={(event) => setModelVersionId(event.target.value)}
                disabled={pending || !modelDetail}
              >
                <option value="">Choose a model version</option>
                {(modelDetail?.versions ?? []).map((version) => (
                  <option key={version.id} value={version.id}>
                    {version.version} · {formatNumber(version.param_count)} params
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Dataset" error={fieldError('datasetId')}>
              <Select
                value={datasetId}
                onChange={(event) => {
                  setDatasetId(event.target.value);
                  setVersionId('');
                  setDatasetVersions([]);
                  setPipelineRuns([]);
                  setPipelineRunId('');
                }}
                disabled={pending || !projectId}
              >
                <option value="">Choose a dataset</option>
                {datasets.map((dataset) => (
                  <option key={dataset.id} value={dataset.id}>
                    {dataset.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field
              label="Dataset version"
              error={fieldError('versionId')}
              hint={
                datasetVersions.length === 0
                  ? 'Choose a dataset with an imported version.'
                  : 'Pipeline artifacts are immutable and tied to this version.'
              }
            >
              <Select
                value={versionId}
                onChange={(event) => handleDatasetVersionChange(event.target.value)}
                disabled={pending || datasetVersions.length === 0}
              >
                <option value="">Choose a dataset version</option>
                {datasetVersions.map((version) => (
                  <option key={version.id} value={version.id}>
                    {version.version} · {formatNumber(version.record_count)} records
                  </option>
                ))}
              </Select>
            </Field>
            <Field
              label="Pipeline artifact"
              error={fieldError('pipelineRunId')}
              hint={
                completedRuns.length === 0
                  ? 'Run the M3 dataset pipeline to completion for this version first.'
                  : 'Completed pipeline runs with a stored JSONL artifact.'
              }
            >
              <Select
                value={pipelineRunId}
                onChange={(event) => {
                  const nextRunId = event.target.value;
                  setPipelineRunId(nextRunId);
                  const run = pipelineRuns.find((item) => item.id === nextRunId);
                  if (run) {
                    selectTokenizer(run.tokenizer_id);
                    set('sequenceLength', String(run.sequence_length));
                  }
                }}
                disabled={pending || completedRuns.length === 0}
              >
                <option value="">Choose a completed pipeline run</option>
                {completedRuns.map((run) => (
                  <option key={run.id} value={run.id}>
                    Run {run.run_number} · {run.tokenizer_identifier} {run.tokenizer_version} · {run.sequence_length} tokens ·{' '}
                    {formatNumber(run.sequence_count ?? 0)} sequences
                  </option>
                ))}
              </Select>
            </Field>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <Field
              label="Tokenizer version"
              error={fieldError('tokenizerId')}
              hint={
                selectedTokenizer
                  ? `${selectedTokenizer.name} ${selectedTokenizer.version} · ${selectedTokenizer.algorithm} · ${formatNumber(selectedTokenizer.actual_vocab_size ?? selectedTokenizer.vocab_size)} tokens`
                  : 'Must match the tokenizer embedded in the pipeline artifact.'
              }
            >
              <Select
                value={tokenizerId}
                onChange={(event) => selectTokenizer(event.target.value)}
                disabled={pending || tokenizers.length === 0}
              >
                <option value="">Choose a ready tokenizer version</option>
                {tokenizers.map((tokenizer) => (
                  <option key={tokenizer.id} value={tokenizer.id}>
                    {tokenizer.name} · {tokenizer.version} · {tokenizer.algorithm} (
                    {formatNumber(tokenizer.actual_vocab_size ?? tokenizer.vocab_size)} tokens)
                  </option>
                ))}
              </Select>
            </Field>
            <div className="flex flex-col justify-end">
              {selectedRun ? (
                <div className="rounded-md border border-line bg-canvas px-3 py-2.5 text-[11.5px] leading-5 text-muted">
                  <p className="font-medium text-ink">Pipeline artifact summary</p>
                  <p className="mt-0.5">
                    Run {selectedRun.run_number} · {formatNumber(selectedRun.sequence_count ?? 0)} sequences ·{' '}
                    {formatNumber(selectedRun.total_tokens ?? 0)} real tokens · train{' '}
                    {formatNumber(selectedRun.split_stats?.train.sequences ?? 0)} / validation{' '}
                    {formatNumber(selectedRun.split_stats?.validation.sequences ?? 0)}
                  </p>
                  <p className="mt-0.5 break-all font-mono text-[10.5px] text-faint">
                    {selectedRun.artifact?.filename} · sha256 {selectedRun.artifact?.sha256.slice(0, 16)}…
                  </p>
                </div>
              ) : (
                <p className="rounded-md border border-dashed border-line px-3 py-2.5 text-[11.5px] leading-5 text-faint">
                  Select a completed pipeline artifact to see its sequence counts and tokenizer.
                </p>
              )}
            </div>
          </div>

          {compatibilityIssues.length > 0 ? (
            <Alert variant="warning">
              <p className="font-medium">Compatibility check</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-4">
                {compatibilityIssues.map((issue) => (
                  <li key={issue}>{issue}</li>
                ))}
              </ul>
              <p className="mt-1 text-[11.5px] opacity-90">
                These issues are validated by the backend. Fix them before queueing.
              </p>
            </Alert>
          ) : selectedRun && selectedModelVersion && selectedTokenizer ? (
            <Alert variant="success">
              Model, pipeline artifact, and tokenizer metadata are compatible at queue validation.
              The worker still verifies the real artifacts and checksums.
            </Alert>
          ) : null}
        </Section>

        <Section
          title="Training strategy"
          description="Strategies are registered trainer adapters. Causal LM shifts next-token labels and ignores padding. SFT excludes prompt tokens marked -100 and needs explicit labels or prompt_length in the artifact."
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <Field
              label="Strategy"
              error={fieldError('strategy')}
              hint={selectedStrategy?.description}
            >
              <Select
                value={form.strategy}
                onChange={(event) =>
                  set('strategy', event.target.value as TrainingStrategyKey)
                }
                disabled={pending}
              >
                {strategies.map((strategy) => (
                  <option key={strategy.key} value={strategy.key}>
                    {strategy.display_name} ({STRATEGY_LABELS[strategy.key] ?? strategy.key})
                  </option>
                ))}
              </Select>
            </Field>
            <div className="space-y-2 pt-6">
              {form.strategy === 'sft' ? (
                <CheckRow
                  label="Completion-only SFT objective"
                  hint="When enabled, each SFT sequence must contain labels aligned to input_ids or a prompt_length. M3 artifacts without labels fail clearly with training_sft_labels_missing; prompt tokens are never silently trained."
                  checked={form.sftCompletionOnly}
                  onChange={(checked) => set('sftCompletionOnly', checked)}
                  disabled={pending}
                />
              ) : (
                <p className="rounded-md border border-line bg-canvas px-3 py-2.5 text-[11.5px] leading-5 text-muted">
                  Training type is fixed to <span className="font-mono text-subtle">pretraining</span>{' '}
                  for causal LM. Labels are shifted by one token and padding positions are excluded
                  from the loss.
                </p>
              )}
            </div>
          </div>
        </Section>

        <Section
          title="Optimizer, learning rate, and schedule"
          description="AdamW is applied to FP32 master weights. Accumulation normalizes gradients by real target tokens across the accumulation window."
        >
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Optimizer" error={fieldError('optimizer')}>
              <Select
                value={form.optimizer}
                onChange={(event) => set('optimizer', event.target.value)}
                disabled={pending}
              >
                {optimizers.map((optimizer) => (
                  <option key={optimizer.key} value={optimizer.key}>
                    {optimizer.display_name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={<>LR schedule <InfoTip text="How the learning rate changes from warmup to the final step: cosine decay, linear decay, or constant after warmup." article="training-parameters" /></>} error={fieldError('lrSchedule')}>
              <Select
                value={form.lrSchedule}
                onChange={(event) =>
                  set('lrSchedule', event.target.value as TrainingLrSchedule)
                }
                disabled={pending}
              >
                {schedules.map((schedule) => (
                  <option key={schedule.key} value={schedule.key}>
                    {schedule.display_name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field
              label={<>Precision <InfoTip text="FP32 always works. BF16 uses FP32 master weights with BF16 autocast where supported. FP16 requires CUDA and uses gradient scaling. Unsupported choices are rejected, never silently changed." article="training-parameters" /></>}
              error={fieldError('precision')}
              hint={selectedPrecision?.description}
            >
              <Select
                value={form.precision}
                onChange={(event) =>
                  set('precision', event.target.value as TrainingPrecision)
                }
                disabled={pending}
              >
                {precisions.map((precision) => (
                  <option key={precision.key} value={precision.key}>
                    {PRECISION_LABELS[precision.key] ?? precision.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={<>Learning rate <InfoTip text="Peak update size after warmup. Too high can diverge; too low learns slowly. Small transformers often use 1e-4 to 1e-3." article="training-parameters" /></>} error={fieldError('learningRate')}>
              <Input
                type="number"
                inputMode="decimal"
                min={0}
                step="any"
                value={form.learningRate}
                onChange={(event) => set('learningRate', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field
              label="Minimum learning rate"
              error={fieldError('minLearningRate')}
              hint="Cosine/linear schedules decay toward this floor."
            >
              <Input
                type="number"
                inputMode="decimal"
                min={0}
                step="any"
                value={form.minLearningRate}
                onChange={(event) => set('minLearningRate', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field
              label={<>Warmup steps <InfoTip text="Steps used to ramp the learning rate from near zero to the peak, which stabilizes early updates. Cannot exceed max steps." article="training-parameters" /></>}
              error={fieldError('warmupSteps')}
              hint="Cannot exceed max steps."
            >
              <Input
                type="number"
                inputMode="numeric"
                min={0}
                step={1}
                value={form.warmupSteps}
                onChange={(event) => set('warmupSteps', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field
              label={<>Max optimizer steps <InfoTip text="Total optimizer updates for the run. One step happens after gradient accumulation micro-batches. Resume continues the remaining steps." article="training-parameters" /></>}
              error={fieldError('maxSteps')}
              hint="Hard step budget for the run."
            >
              <Input
                type="number"
                inputMode="numeric"
                min={1}
                step={1}
                value={form.maxSteps}
                onChange={(event) => set('maxSteps', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field
              label={<>Max epochs <InfoTip text="Optional cap on full passes over the dataset. Leave empty to stop only at max steps." article="training-parameters" /></>}
              optional
              error={fieldError('maxEpochs')}
              hint="Leave empty to run until max steps."
            >
              <Input
                type="number"
                inputMode="numeric"
                min={1}
                step={1}
                value={form.maxEpochs}
                onChange={(event) => set('maxEpochs', event.target.value)}
                disabled={pending}
                placeholder="Until max steps"
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field label={<>Weight decay <InfoTip text="Regularization that pulls weights toward zero. Typical values are 0.01 to 0.1; 0 disables it." article="training-parameters" /></>} error={fieldError('weightDecay')}>
              <Input
                type="number"
                inputMode="decimal"
                min={0}
                max={1}
                step="any"
                value={form.weightDecay}
                onChange={(event) => set('weightDecay', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field
              label={<>Gradient clipping norm <InfoTip text="Caps the global gradient norm to prevent explosive updates. 1.0 is common; 0 disables clipping." article="training-parameters" /></>}
              error={fieldError('gradientClipNorm')}
              hint="0 disables clipping; otherwise global L2 norm clipping."
            >
              <Input
                type="number"
                inputMode="decimal"
                min={0}
                max={1000}
                step="any"
                value={form.gradientClipNorm}
                onChange={(event) => set('gradientClipNorm', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field label={<>AdamW beta 1 <InfoTip text="Exponential decay rate for the first moment (momentum). Usually 0.9." article="training-parameters" /></>} error={fieldError('beta1')}>
              <Input
                type="number"
                inputMode="decimal"
                min={0}
                max={0.999}
                step="any"
                value={form.beta1}
                onChange={(event) => set('beta1', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field label={<>AdamW beta 2 <InfoTip text="Exponential decay rate for the second moment (gradient variance). Usually 0.95 to 0.999." article="training-parameters" /></>} error={fieldError('beta2')}>
              <Input
                type="number"
                inputMode="decimal"
                min={0}
                max={0.999}
                step="any"
                value={form.beta2}
                onChange={(event) => set('beta2', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
          </div>
        </Section>

        <Section
          title="Batching, sequence length, and validation"
          description="Sequence length is synchronized to the selected pipeline artifact because M4 requires exact compatibility with the prepared M3 sequences."
        >
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label={<>Micro-batch size <InfoTip text="Sequences processed in one forward/backward pass. Limited by device memory. Try 1-2 on CPU, 4-8 on an 8 GB GPU." article="training-parameters" /></>} error={fieldError('microBatchSize')}>
              <Input
                type="number"
                inputMode="numeric"
                min={1}
                max={4096}
                step={1}
                value={form.microBatchSize}
                onChange={(event) => set('microBatchSize', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field
              label={<>Gradient accumulation steps <InfoTip text="Micro-batches per optimizer step. Effective batch = micro-batch × accumulation. Example: 4 × 8 = 32 sequences per update; memory stays at 4 while the update sees 32." article="training-parameters" /></>}
              error={fieldError('gradientAccumulationSteps')}
              hint={
                effectiveBatch > 0
                  ? `Effective batch = ${formatNumber(effectiveBatch)} sequences per optimizer step`
                  : undefined
              }
            >
              <Input
                type="number"
                inputMode="numeric"
                min={1}
                max={4096}
                step={1}
                value={form.gradientAccumulationSteps}
                onChange={(event) => set('gradientAccumulationSteps', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field
              label={<>Sequence length <InfoTip text="Tokens per training sequence. It must equal the pipeline artifact length and fit in the model context length." article="training-parameters" /></>}
              error={fieldError('sequenceLength')}
              hint={
                selectedRun
                  ? 'Must equal the pipeline artifact sequence length.'
                  : 'Set automatically by the selected pipeline artifact.'
              }
            >
              <Input
                type="number"
                inputMode="numeric"
                min={2}
                value={form.sequenceLength}
                readOnly={selectedRun !== null}
                onChange={(event) => set('sequenceLength', event.target.value)}
                disabled={pending || selectedRun !== null}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field
              label={<>Validation interval (steps) <InfoTip text="Steps between validation passes. Validation never updates weights and contributes to best-checkpoint selection." article="training-parameters" /></>}
              error={fieldError('evalIntervalSteps')}
              hint="Validation runs under torch.no_grad and never updates weights."
            >
              <Input
                type="number"
                inputMode="numeric"
                min={1}
                step={1}
                value={form.evalIntervalSteps}
                onChange={(event) => set('evalIntervalSteps', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field
              label={<>Logging interval (steps) <InfoTip text="Steps between persisted real metric rows shown in charts and the metrics table. Lower values give smoother charts." article="training-parameters" /></>}
              error={fieldError('loggingIntervalSteps')}
            >
              <Input
                type="number"
                inputMode="numeric"
                min={1}
                step={1}
                value={form.loggingIntervalSteps}
                onChange={(event) => set('loggingIntervalSteps', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field
              label={<>Checkpoint boundary interval <InfoTip text="Optimizer-step interval for automatic full resumable checkpoints. Best, manual, and final checkpoints are also saved at safe boundaries." article="checkpoints" /></>}
              error={fieldError('checkpointIntervalSteps')}
              hint="Full resumable checkpoints are written at this optimizer-step interval; best-validation, manual, and final checkpoints are also saved at safe boundaries."
            >
              <Input
                type="number"
                inputMode="numeric"
                min={1}
                step={1}
                value={form.checkpointIntervalSteps}
                onChange={(event) => set('checkpointIntervalSteps', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
            <Field label={<>Random seed <InfoTip text="Integer seed for deterministic weight initialization and data ordering. Same seed and configuration reproduce the same run." article="training-parameters" /></>} error={fieldError('seed')}>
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
            <Field
              label={<>Max runtime (minutes) <InfoTip text="Hard runtime limit enforced by the worker. The job stops safely at the next boundary when reached." article="training-parameters" /></>}
              error={fieldError('maxRuntimeMinutes')}
              hint="Recorded as the run's runtime limit metadata."
            >
              <Input
                type="number"
                inputMode="numeric"
                min={1}
                step={1}
                value={form.maxRuntimeMinutes}
                onChange={(event) => set('maxRuntimeMinutes', event.target.value)}
                disabled={pending}
                className="font-mono text-[12.5px]"
              />
            </Field>
          </div>
          {selectedRun && sequenceLengthNumber >= 2 ? (
            <p className="text-[11px] leading-4 text-faint">
              Artifact sequence length {formatNumber(selectedRun.sequence_length)} · {formatNumber(selectedRun.sequence_count ?? 0)}{' '}
              sequences · {formatNumber(selectedRun.total_tokens ?? 0)} real tokens. Training reads
              lines from the verified artifact and pads only when a sequence is shorter.
            </p>
          ) : null}
        </Section>

        <Section
          title="Device and precision"
          description="Hardware is detected on the worker, assigned before start, and only reported as used after execution actually starts. CUDA is never assumed."
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <Field
              label={<>Requested device <InfoTip text="auto selects CUDA only when genuinely available on the assigned worker, otherwise CPU with a visible reason. CUDA is never assumed." article="training-parameters" /></>}
              error={fieldError('device')}
              hint="auto selects CUDA only when the worker genuinely reports it, otherwise CPU with a visible reason."
            >
              <Select
                value={form.device}
                onChange={(event) => {
                  set('device', event.target.value);
                  if (event.target.value === 'cpu' && form.precision === 'fp16') {
                    set('precision', 'fp32');
                  }
                }}
                disabled={pending}
              >
                {deviceOptions.map((device) => (
                  <option key={device} value={device}>
                    {device === 'auto'
                      ? 'Auto detect (CUDA on a compatible worker, else CPU)'
                      : device === 'cpu'
                        ? 'CPU'
                        : device === 'cuda'
                          ? cudaReadyWorkers.length > 0
                            ? 'CUDA (compatible GPU worker available)'
                            : 'CUDA (no compatible GPU worker detected)'
                          : device}
                  </option>
                ))}
              </Select>
            </Field>
            <div className="space-y-2 pt-6">
              <CheckRow
                label="Allow explicit CPU fallback"
                hint="Only applies when an explicit CUDA device is unavailable. The job records cpu_fallback_used and the reason; it never switches silently."
                checked={form.allowCpuFallback}
                onChange={(checked) => set('allowCpuFallback', checked)}
                disabled={pending}
              />
            </div>
          </div>
          <div className="rounded-md border border-line bg-canvas px-3.5 py-3 text-[11.5px] leading-5 text-muted">
            <p className="font-medium text-ink">Owner workers compatible with these requirements</p>
            <p className="mt-1">
              Only online workers in your workspace that pass RAM, VRAM, PyTorch, and CUDA checks
              are eligible. A compatible worker never starts a job when it connects; the job is
              scheduled only after you queue it and press Start training in the Training Center.
            </p>
            {workerCompatError ? (
              <p className="mt-2 text-warning-bright">{workerCompatError}</p>
            ) : workerCompatLoading ? (
              <p className="mt-2 font-mono text-[10.5px] text-faint">Checking your workers...</p>
            ) : workerCompat.length === 0 ? (
              <p className="mt-2 text-faint">
                No workers are registered in your workspace yet. You can queue this job, but it
                cannot start until a compatible worker is paired and online.
              </p>
            ) : (
              <>
                <p className="mt-2 font-mono text-[10.5px] text-subtle">
                  {workerCompat.filter((item) => item.compatible && item.online).length} online and
                  compatible - {workerCompat.filter((item) => item.compatible).length} compatible -{' '}
                  {workerCompat.length} total
                </p>
                <ul className="mt-2 space-y-1.5">
                  {workerCompat.map((item) => (
                    <li
                      key={item.worker_id}
                      className="rounded border border-line bg-surface px-2.5 py-1.5 text-[11px] leading-4"
                    >
                      <span className="font-medium text-ink">{item.display_name}</span>{' '}
                      <span className="text-faint">
                        {item.online ? 'online' : 'offline'} -{' '}
                        {item.compatible ? 'compatible' : 'not compatible'}
                      </span>
                      {item.reasons.length > 0 ? (
                        <span className="mt-0.5 block text-warning-bright">
                          {item.reasons.join(' ')}
                        </span>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
          <div className="rounded-md border border-line bg-canvas px-3.5 py-3 text-[11.5px] leading-5 text-muted">
            <p className="font-medium text-ink">Hardware reported by your workers</p>
            <p className="mt-1">
              Device and precision are validated against the worker that runs the job. Genesis does
              not use the hosted server or browser-detected CPU/RAM as your training hardware.
              Connect a worker in Workers to add verified CPU or CUDA capacity; GPU Watcher
              environments are monitoring-only.
            </p>
            {cudaReadyWorkers.length > 0 ? (
              <p className="mt-1 font-mono text-[10.5px] text-faint">
                {cudaReadyWorkers.length} online compatible CUDA{' '}
                {cudaReadyWorkers.length === 1 ? 'worker' : 'workers'}:{' '}
                {cudaReadyWorkers.map((worker) => worker.display_name).join(', ')}
              </p>
            ) : cudaCheckReady ? (
              <p className="mt-1 font-mono text-[10.5px] text-faint">
                No online compatible CUDA worker is currently available.
              </p>
            ) : null}
          </div>
          {form.precision === 'fp16' && form.device === 'cpu' ? (
            <Alert variant="warning">FP16 is not supported on CPU. Choose FP32/BF16 or a CUDA device.</Alert>
          ) : null}
          {form.device.startsWith('cuda') && cudaUnavailable ? (
            <Alert variant={form.allowCpuFallback ? 'info' : 'warning'}>
              {form.allowCpuFallback
                ? 'No online compatible worker currently reports CUDA. Because CPU fallback is explicitly enabled, the worker will record a visible fallback to CPU before training starts.'
                : 'No online compatible worker currently reports CUDA. The worker will fail with an explicit CUDA-unavailable error unless you enable CPU fallback or choose CPU.'}
            </Alert>
          ) : null}
          <p className="text-[11px] leading-4 text-faint">
            BF16 and FP16 keep FP32 master weights and use autocast. FP16 uses CUDA gradient scaling.
            Unsupported precision combinations are rejected before training. M5 persists full
            resumable and weights-only checkpoints; weights-only loading never claims resume
            support.
          </p>
        </Section>

        {contextLoading ? (
          <p className="font-mono text-[10.5px] uppercase tracking-[0.08em] text-faint" role="status">
            Loading projects, models, datasets, pipeline artifacts, and tokenizers…
          </p>
        ) : null}
        <Badge tone="outline">M4 · Real PyTorch execution</Badge>
      </form>
    </Modal>
  );
}
