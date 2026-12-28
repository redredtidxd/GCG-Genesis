import type {
  AppNotification,
  AuditListResponse,
  ComputeEnvironment,
  ComputeEnvironmentListResponse,
  ComputeEventListResponse,
  ComputeProvider,
  ComputeSummary,
  AuthResponse,
  AuthStateResponse,
  AuthUser,
  DiagnosticsResponse,
  HardwareResponse,
  PasswordResetResponse,
  RegisterResponse,
  SessionListResponse,
  CreateDatasetInput,
  CreateModelInput,
  CreateProjectInput,
  CreateVersionInput,
  DatasetDetail,
  DatasetListResponse,
  DatasetPipelineConfig,
  DatasetPipelineRun,
  DatasetPipelineRunListResponse,
  DatasetRecordListResponse,
  DatasetStatus,
  DatasetTokenization,
  DatasetTokenizationListResponse,
  DatasetVersion,
  HealthResponse,
  ImportModelInput,
  ImportVersionInput,
  ImportedResourceListResponse,
  ProviderProfileResponse,
  SourceImportExecuteInput,
  SourceImportListResponse,
  SourceImportRecord,
  SourceScanInput,
  SourceStatusResponse,
  UnexusProjectView,
  JobListResponse,
  NotificationListResponse,
  NotificationPreferences,
  NotificationPreferenceKey,
  NotificationReadAllResponse,
  JobState,
  ModelDetail,
  ModelExport,
  ModelListResponse,
  ModelSeries,
  ModelStatus,
  ModelVersion,
  OverviewResponse,
  PairingCodeResponse,
  AgentReleaseResponse,
  RemoteJobCreateInput,
  RemoteJobListResponse,
  RemoteJobResponse,
  WorkerCompatibilityResponse,
  WorkerPairingCodeResponse,
  PipelineSequenceListResponse,
  Project,
  ProjectListResponse,
  ProjectStatus,
  RecordSplit,
  RegisteredModel,
  ResourceSummary,
  SplitInput,
  TokenizerAlgorithm,
  TokenizerCapabilitiesResponse,
  TokenizerDetail,
  TokenizerExportResult,
  TokenizerImportInput,
  TokenizerInspectResponse,
  TokenizerListResponse,
  TokenizerResponse,
  TokenizerSource,
  TokenizerStatus,
  TokenizerTrainInput,
  UnexusCompatibilityResponse,
  UpdateDatasetInput,
  UpdateModelInput,
  UpdateProjectInput,
  TrainingCapabilitiesResponse,
  TrainingJob,
  TrainingJobConfigResponse,
  TrainingJobCreate,
  TrainingJobErrorsResponse,
  TrainingJobListResponse,
  TrainingMetricsResponse,
  TrainingStatus,
  TutorialProgressResponse,
  Checkpoint,
  CheckpointDetail,
  CheckpointListResponse,
  CheckpointResumeInput,
  CheckpointStorageResponse,
  CheckpointType,
  ManualCheckpointRequestResponse,
  EvaluationCompareResponse,
  EvaluationCreateInput,
  EvaluationListResponse,
  EvaluationRun,
  Experiment,
  ExperimentCompareResponse,
  ExperimentCreateInput,
  ExperimentDetail,
  ExperimentListResponse,
  ExperimentStatus,
  JobEventListResponse,
  SchedulerQueueResponse,
  SchedulerRunResponse,
  WorkerEnrollmentResponse,
  WorkerEnvironment,
  WorkerEventListResponse,
  WorkerListResponse,
  WorkerResponse,
  WorkerRotateResponse,
  AdminUser,
  AdminUserListResponse,
  PublicStatusResponse,
  SecurityAuditResponse,
  DriveConnectResponse,
  DriveFileListResponse,
  DriveImportListResponse,
  DriveImportResponse,
  DriveStatus,
} from '@/lib/types';

const API_BASE = '/api/v1';

export const AUTH_EXPIRED_EVENT = 'genesis:unauthorized';
export const COMPUTE_CHANGED_EVENT = 'genesis:compute-changed';
export const NOTIFICATIONS_CHANGED_EVENT = 'genesis:notifications-changed';
export const TOKENIZERS_CHANGED_EVENT = 'genesis:tokenizers-changed';

function emitChangeEvent(name: string): void {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new Event(name));
  }
}

let csrfToken: string | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

interface ErrorEnvelope {
  error?: {
    code?: unknown;
    message?: unknown;
    fields?: unknown;
  };
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields: Record<string, string>;
  readonly retryAfter: number | null;

  constructor(
    status: number,
    code: string,
    message: string,
    fields: Record<string, string> = {},
    retryAfter: number | null = null,
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.fields = fields;
    this.retryAfter = retryAfter;
  }
}

function readErrorEnvelope(payload: unknown): ErrorEnvelope | null {
  if (typeof payload !== 'object' || payload === null || !('error' in payload)) {
    return null;
  }
  return payload as ErrorEnvelope;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const method = (options.method ?? 'GET').toUpperCase();
  const headers = new Headers(options.headers);

  if (
    options.body !== undefined &&
    !(options.body instanceof FormData) &&
    !headers.has('Content-Type')
  ) {
    headers.set('Content-Type', 'application/json');
  }
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && csrfToken) {
    headers.set('X-CSRF-Token', csrfToken);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...options,
      method,
      headers,
      credentials: 'include',
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw error;
    }
    throw new ApiError(
      0,
      'network_error',
      'Cannot reach the GCG Genesis API. Check that the backend is running and try again.',
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text) as unknown;
    } catch {
      if (response.ok) {
        throw new ApiError(
          response.status,
          'invalid_response',
          'The API returned a response that could not be read.',
        );
      }
    }
  }

  if (!response.ok) {
    const envelope = readErrorEnvelope(payload);
    const code = typeof envelope?.error?.code === 'string' ? envelope.error.code : 'request_failed';
    const message =
      typeof envelope?.error?.message === 'string'
        ? envelope.error.message
        : `The request failed with status ${response.status}.`;
    const fields: Record<string, string> = {};

    if (Array.isArray(envelope?.error?.fields)) {
      for (const item of envelope.error.fields) {
        if (
          typeof item === 'object' &&
          item !== null &&
          'field' in item &&
          'message' in item &&
          typeof item.field === 'string' &&
          typeof item.message === 'string'
        ) {
          if (!(item.field in fields)) {
            fields[item.field] = item.message;
          }
        }
      }
    }

    let retryAfter: number | null = null;
    if (response.status === 429) {
      const rawRetry = response.headers.get('Retry-After');
      const parsedRetry = rawRetry ? Number.parseInt(rawRetry, 10) : Number.NaN;
      retryAfter = Number.isFinite(parsedRetry) && parsedRetry > 0 ? parsedRetry : null;
    }
    const readableMessage =
      response.status === 429 && retryAfter !== null
        ? `Too many requests. Try again in ${retryAfter} second${retryAfter === 1 ? '' : 's'}.`
        : message;

    const apiError = new ApiError(response.status, code, readableMessage, fields, retryAfter);
    if (
      response.status === 401 &&
      !path.startsWith('/auth/login') &&
      !path.startsWith('/auth/setup') &&
      !path.startsWith('/auth/logout') &&
      !path.startsWith('/auth/register') &&
      !path.startsWith('/auth/forgot-password') &&
      !path.startsWith('/auth/reset-password') &&
      !path.startsWith('/auth/verify-email') &&
      !path.startsWith('/auth/resend-verification') &&
      !path.startsWith('/auth/account/delete')
    ) {
      window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
    }
    throw apiError;
  }

  return payload as T;
}

function queryString(params: Record<string, string | number | boolean | undefined | null>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') {
      query.set(key, String(value));
    }
  }
  const text = query.toString();
  return text ? `?${text}` : '';
}

export interface LoginInput {
  email: string;
  password: string;
}

export interface SetupInput extends LoginInput {
  name: string;
}

export interface ChangePasswordInput {
  current_password: string;
  new_password: string;
}

export interface ListProjectsParams {
  search?: string;
  status?: ProjectStatus;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export interface ListModelsParams {
  project_id?: string;
  search?: string;
  series?: ModelSeries;
  status?: ModelStatus;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export interface ListDatasetsParams {
  project_id?: string;
  search?: string;
  status?: DatasetStatus;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export interface ListRecordsParams {
  split?: RecordSplit;
  duplicate?: 'all' | 'only' | 'exclude';
  search?: string;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export interface ListAuditParams {
  resource_type?: string;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export interface ListTokenizersParams {
  project_id?: string;
  search?: string;
  algorithm?: TokenizerAlgorithm;
  status?: TokenizerStatus;
  source?: TokenizerSource;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export interface ListTokenizationsParams {
  signal?: AbortSignal;
}

const pipelineBase = (datasetId: string, versionId: string) =>
  `/datasets/${encodeURIComponent(datasetId)}/versions/${encodeURIComponent(versionId)}/pipeline-runs`;

export interface ListPipelineSequencesParams {
  split?: RecordSplit;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export const authApi = {
  state: () => request<AuthStateResponse>('/auth/state'),
  me: () => request<AuthResponse>('/auth/me'),
  setup: (input: SetupInput) =>
    request<AuthResponse>('/auth/setup', { method: 'POST', body: JSON.stringify(input) }),
  register: (input: SetupInput) =>
    request<RegisterResponse>('/auth/register', { method: 'POST', body: JSON.stringify(input) }),
  login: (input: LoginInput) =>
    request<AuthResponse>('/auth/login', { method: 'POST', body: JSON.stringify(input) }),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
  updateProfile: (name: string) =>
    request<AuthUser>('/auth/profile', { method: 'PATCH', body: JSON.stringify({ name }) }),
  changePassword: (input: ChangePasswordInput) =>
    request<void>('/auth/change-password', { method: 'POST', body: JSON.stringify(input) }),
  forgotPassword: (email: string) =>
    request<PasswordResetResponse>('/auth/forgot-password', {
      method: 'POST',
      body: JSON.stringify({ email }),
    }),
  resetPassword: (token: string, newPassword: string) =>
    request<void>('/auth/reset-password', {
      method: 'POST',
      body: JSON.stringify({ token, new_password: newPassword }),
    }),
  verifyEmail: (token: string) =>
    request<AuthResponse>('/auth/verify-email', {
      method: 'POST',
      body: JSON.stringify({ token }),
    }),
  resendVerification: (email: string) =>
    request<PasswordResetResponse>('/auth/resend-verification', {
      method: 'POST',
      body: JSON.stringify({ email }),
    }),
  sessions: () => request<SessionListResponse>('/auth/sessions'),
  revokeOtherSessions: () =>
    request<SessionListResponse>('/auth/sessions/revoke-others', { method: 'POST' }),
  revokeSession: (sessionId: string) =>
    request<void>(`/auth/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE' }),
  exportData: async (): Promise<Blob> => {
    let response: Response;
    try {
      response = await fetch(`${API_BASE}/auth/account/export`, { credentials: 'include' });
    } catch {
      throw new ApiError(
        0,
        'network_error',
        'Cannot reach the GCG Genesis API. Check that the backend is running and try again.',
      );
    }
    if (!response.ok) {
      let message = `The export failed with status ${response.status}.`;
      let code = 'export_failed';
      try {
        const payload = readErrorEnvelope((await response.json()) as unknown);
        if (typeof payload?.error?.message === 'string') message = payload.error.message;
        if (typeof payload?.error?.code === 'string') code = payload.error.code;
      } catch {
        // Keep the status-based message when the body is not JSON.
      }
      throw new ApiError(response.status, code, message);
    }
    return response.blob();
  },
  deleteAccount: (password: string, confirm: boolean) =>
    request<void>('/auth/account/delete', {
      method: 'POST',
      body: JSON.stringify({ password, confirm }),
    }),
};

export const projectsApi = {
  list: (params: ListProjectsParams = {}) => {
    const suffix = queryString({
      search: params.search,
      status: params.status,
      limit: params.limit,
      offset: params.offset,
    });
    return request<ProjectListResponse>(`/projects${suffix}`, { signal: params.signal });
  },
  get: (projectId: string, signal?: AbortSignal) =>
    request<Project>(`/projects/${encodeURIComponent(projectId)}`, { signal }),
  create: (input: CreateProjectInput) =>
    request<Project>('/projects', { method: 'POST', body: JSON.stringify(input) }),
  update: (projectId: string, input: UpdateProjectInput) =>
    request<Project>(`/projects/${encodeURIComponent(projectId)}`, {
      method: 'PATCH',
      body: JSON.stringify(input),
    }),
  remove: (projectId: string) =>
    request<void>(`/projects/${encodeURIComponent(projectId)}`, { method: 'DELETE' }),
};

export const modelsApi = {
  list: (params: ListModelsParams = {}) => {
    const suffix = queryString({
      project_id: params.project_id,
      search: params.search,
      series: params.series,
      status: params.status,
      limit: params.limit,
      offset: params.offset,
    });
    return request<ModelListResponse>(`/models${suffix}`, { signal: params.signal });
  },
  get: (modelId: string, signal?: AbortSignal) =>
    request<ModelDetail>(`/models/${encodeURIComponent(modelId)}`, { signal }),
  create: (input: CreateModelInput) =>
    request<ModelDetail>('/models', { method: 'POST', body: JSON.stringify(input) }),
  update: (modelId: string, input: UpdateModelInput) =>
    request<ModelDetail>(`/models/${encodeURIComponent(modelId)}`, {
      method: 'PATCH',
      body: JSON.stringify(input),
    }),
  remove: (modelId: string) =>
    request<void>(`/models/${encodeURIComponent(modelId)}`, { method: 'DELETE' }),
  createVersion: (modelId: string, input: CreateVersionInput) =>
    request<ModelVersion>(`/models/${encodeURIComponent(modelId)}/versions`, {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  exportVersion: (modelId: string, versionId: string) =>
    request<ModelExport>(
      `/models/${encodeURIComponent(modelId)}/versions/${encodeURIComponent(versionId)}/export`,
    ),
  importModel: (input: ImportModelInput) =>
    request<ModelDetail>('/models/import', { method: 'POST', body: JSON.stringify(input) }),
  linkTokenizer: (
    modelId: string,
    versionId: string,
    input: { tokenizer_id: string | null; confirm_replace?: boolean },
  ) =>
    request<ModelVersion>(
      `/models/${encodeURIComponent(modelId)}/versions/${encodeURIComponent(versionId)}/tokenizer`,
      { method: 'POST', body: JSON.stringify(input) },
    ),
};

export const datasetsApi = {
  list: (params: ListDatasetsParams = {}) => {
    const suffix = queryString({
      project_id: params.project_id,
      search: params.search,
      status: params.status,
      limit: params.limit,
      offset: params.offset,
    });
    return request<DatasetListResponse>(`/datasets${suffix}`, { signal: params.signal });
  },
  get: (datasetId: string, signal?: AbortSignal) =>
    request<DatasetDetail>(`/datasets/${encodeURIComponent(datasetId)}`, { signal }),
  create: (input: CreateDatasetInput) =>
    request<DatasetDetail>('/datasets', { method: 'POST', body: JSON.stringify(input) }),
  update: (datasetId: string, input: UpdateDatasetInput) =>
    request<DatasetDetail>(`/datasets/${encodeURIComponent(datasetId)}`, {
      method: 'PATCH',
      body: JSON.stringify(input),
    }),
  remove: (datasetId: string) =>
    request<void>(`/datasets/${encodeURIComponent(datasetId)}`, { method: 'DELETE' }),
  importVersion: (datasetId: string, input: ImportVersionInput) => {
    const form = new FormData();
    form.append('file', input.file);
    form.append('version', input.version);
    if (input.text_field) form.append('text_field', input.text_field);
    if (input.notes) form.append('notes', input.notes);
    return request<DatasetVersion>(
      `/datasets/${encodeURIComponent(datasetId)}/versions/import`,
      { method: 'POST', body: form },
    );
  },
  listRecords: (
    datasetId: string,
    versionId: string,
    params: ListRecordsParams = {},
  ) => {
    const suffix = queryString({
      split: params.split,
      duplicate: params.duplicate,
      search: params.search,
      limit: params.limit,
      offset: params.offset,
    });
    return request<DatasetRecordListResponse>(
      `/datasets/${encodeURIComponent(datasetId)}/versions/${encodeURIComponent(versionId)}/records${suffix}`,
      { signal: params.signal },
    );
  },
  createSplit: (datasetId: string, versionId: string, input: SplitInput) =>
    request<DatasetVersion>(
      `/datasets/${encodeURIComponent(datasetId)}/versions/${encodeURIComponent(versionId)}/split`,
      { method: 'POST', body: JSON.stringify(input) },
    ),
  listTokenizations: (datasetId: string, versionId: string, params: ListTokenizationsParams = {}) =>
    request<DatasetTokenizationListResponse>(
      `/datasets/${encodeURIComponent(datasetId)}/versions/${encodeURIComponent(versionId)}/tokenizations`,
      { signal: params.signal },
    ),
  createTokenization: (
    datasetId: string,
    versionId: string,
    input: { tokenizer_id: string; force_rerun?: boolean; include_duplicates?: boolean },
  ) =>
    request<DatasetTokenization>(
      `/datasets/${encodeURIComponent(datasetId)}/versions/${encodeURIComponent(versionId)}/tokenizations`,
      { method: 'POST', body: JSON.stringify(input) },
    ),
  listPipelineRuns: (datasetId: string, versionId: string, signal?: AbortSignal) =>
    request<DatasetPipelineRunListResponse>(pipelineBase(datasetId, versionId), { signal }),
  createPipelineRun: (
    datasetId: string,
    versionId: string,
    input: { tokenizer_id: string; config: DatasetPipelineConfig },
  ) =>
    request<DatasetPipelineRun>(pipelineBase(datasetId, versionId), {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  cancelPipelineRun: (datasetId: string, versionId: string, runId: string) =>
    request<DatasetPipelineRun>(
      `${pipelineBase(datasetId, versionId)}/${encodeURIComponent(runId)}/cancel`,
      { method: 'POST' },
    ),
  resumePipelineRun: (datasetId: string, versionId: string, runId: string) =>
    request<DatasetPipelineRun>(
      `${pipelineBase(datasetId, versionId)}/${encodeURIComponent(runId)}/resume`,
      { method: 'POST' },
    ),
  listPipelineSequences: (
    datasetId: string,
    versionId: string,
    runId: string,
    params: ListPipelineSequencesParams = {},
  ) => {
    const suffix = queryString({
      split: params.split,
      limit: params.limit,
      offset: params.offset,
    });
    return request<PipelineSequenceListResponse>(
      `${pipelineBase(datasetId, versionId)}/${encodeURIComponent(runId)}/sequences${suffix}`,
      { signal: params.signal },
    );
  },
};

export const tokenizersApi = {
  list: (params: ListTokenizersParams = {}) => {
    const suffix = queryString({
      project_id: params.project_id,
      search: params.search,
      algorithm: params.algorithm,
      status: params.status,
      source: params.source,
      limit: params.limit,
      offset: params.offset,
    });
    return request<TokenizerListResponse>(`/tokenizers${suffix}`, { signal: params.signal });
  },
  capabilities: (signal?: AbortSignal) =>
    request<TokenizerCapabilitiesResponse>('/tokenizers/capabilities', { signal }),
  get: (tokenizerId: string, signal?: AbortSignal) =>
    request<TokenizerDetail>(`/tokenizers/${encodeURIComponent(tokenizerId)}`, { signal }),
  train: (input: TokenizerTrainInput) =>
    request<TokenizerResponse>('/tokenizers', { method: 'POST', body: JSON.stringify(input) }),
  import: (input: TokenizerImportInput) => {
    const form = new FormData();
    form.append('file', input.file);
    form.append('project_id', input.project_id);
    form.append('name', input.name);
    form.append('identifier', input.identifier);
    form.append('version', input.version);
    if (input.notes) form.append('notes', input.notes);
    return request<TokenizerResponse>('/tokenizers/import', { method: 'POST', body: form });
  },
  inspect: (tokenizerId: string, text: string) =>
    request<TokenizerInspectResponse>(
      `/tokenizers/${encodeURIComponent(tokenizerId)}/inspect`,
      { method: 'POST', body: JSON.stringify({ text }) },
    ),
  export: async (tokenizerId: string): Promise<TokenizerExportResult> => {
    let response: Response;
    try {
      response = await fetch(`${API_BASE}/tokenizers/${encodeURIComponent(tokenizerId)}/export`, {
        credentials: 'include',
      });
    } catch {
      throw new ApiError(0, 'network_error', 'Cannot reach the GCG Genesis API. Check that the backend is running and try again.');
    }
    if (!response.ok) {
      let message = `The export failed with status ${response.status}.`;
      let code = 'export_failed';
      try {
        const payload = readErrorEnvelope((await response.json()) as unknown);
        if (typeof payload?.error?.message === 'string') message = payload.error.message;
        if (typeof payload?.error?.code === 'string') code = payload.error.code;
      } catch {
        // Keep the status-based message when the body is not JSON.
      }
      throw new ApiError(response.status, code, message);
    }
    const disposition = response.headers.get('Content-Disposition') ?? '';
    const match = disposition.match(/filename="?([^";]+)"?/i);
    const filename = match?.[1] ?? 'tokenizer.json';
    return {
      blob: await response.blob(),
      sha256: response.headers.get('X-Content-SHA256') ?? '',
      filename,
    };
  },
  remove: (tokenizerId: string) =>
    request<void>(`/tokenizers/${encodeURIComponent(tokenizerId)}?confirm=true`, {
      method: 'DELETE',
    }),
  unexusCompatibility: (signal?: AbortSignal) =>
    request<UnexusCompatibilityResponse>('/tokenizers/unexus/compatibility', { signal }),
  importUnexus: (input: { project_id: string; name: string; identifier: string; version: string }) =>
    request<TokenizerResponse>('/tokenizers/import/unexus', {
      method: 'POST',
      body: JSON.stringify(input),
    }),
};

export const platformApi = {
  resources: (signal?: AbortSignal) =>
    request<ResourceSummary>('/resources', { signal }),
  audit: (params: ListAuditParams = {}) => {
    const suffix = queryString({
      resource_type: params.resource_type,
      limit: params.limit,
      offset: params.offset,
    });
    return request<AuditListResponse>(`/audit${suffix}`, { signal: params.signal });
  },
  jobs: (params: { state?: JobState; limit?: number; offset?: number; signal?: AbortSignal } = {}) => {
    const suffix = queryString({
      state: params.state,
      limit: params.limit,
      offset: params.offset,
    });
    return request<JobListResponse>(`/jobs${suffix}`, { signal: params.signal });
  },
};

export const overviewApi = {
  get: (signal?: AbortSignal) => request<OverviewResponse>('/overview', { signal }),
};

export const tutorialApi = {
  progress: (signal?: AbortSignal) =>
    request<TutorialProgressResponse>('/tutorial/progress', { signal }),
  setLesson: (lessonId: string, completed: boolean) =>
    request<TutorialProgressResponse>(
      `/tutorial/progress/${encodeURIComponent(lessonId)}`,
      { method: 'PUT', body: JSON.stringify({ completed }) },
    ),
};

export interface ComputeEventParams {
  environment_id?: string;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export interface NotificationListParams {
  unread_only?: boolean;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export const computeApi = {
  summary: (signal?: AbortSignal) =>
    request<ComputeSummary>('/compute/summary', { signal }),
  list: (signal?: AbortSignal) =>
    request<ComputeEnvironmentListResponse>('/compute/environments', { signal }),
  get: (environmentId: string, signal?: AbortSignal) =>
    request<ComputeEnvironment>(`/compute/environments/${encodeURIComponent(environmentId)}`, {
      signal,
    }),
  create: async (input: { name: string; provider: ComputeProvider }) => {
    const response = await request<PairingCodeResponse>('/compute/environments', {
      method: 'POST',
      body: JSON.stringify(input),
    });
    emitChangeEvent(COMPUTE_CHANGED_EVENT);
    return response;
  },
  issuePairingCode: async (environmentId: string) => {
    const response = await request<PairingCodeResponse>(
      `/compute/environments/${encodeURIComponent(environmentId)}/pairing-code`,
      { method: 'POST' },
    );
    emitChangeEvent(COMPUTE_CHANGED_EVENT);
    return response;
  },
  revoke: async (environmentId: string) => {
    const response = await request<ComputeEnvironment>(
      `/compute/environments/${encodeURIComponent(environmentId)}/revoke`,
      { method: 'POST' },
    );
    emitChangeEvent(COMPUTE_CHANGED_EVENT);
    return response;
  },
  events: (params: ComputeEventParams = {}) => {
    const suffix = queryString({
      environment_id: params.environment_id,
      limit: params.limit,
      offset: params.offset,
    });
    return request<ComputeEventListResponse>(`/compute/events${suffix}`, {
      signal: params.signal,
    });
  },
};

export const notificationsApi = {
  list: (params: NotificationListParams = {}) => {
    const suffix = queryString({
      unread_only: params.unread_only ? 'true' : undefined,
      limit: params.limit,
      offset: params.offset,
    });
    return request<NotificationListResponse>(`/notifications${suffix}`, {
      signal: params.signal,
    });
  },
  preferences: (signal?: AbortSignal) =>
    request<NotificationPreferences>('/notifications/preferences', { signal }),
  updatePreferences: async (
    changes: Partial<Record<NotificationPreferenceKey, boolean>>,
  ) => {
    const response = await request<NotificationPreferences>('/notifications/preferences', {
      method: 'PUT',
      body: JSON.stringify(changes),
    });
    emitChangeEvent(NOTIFICATIONS_CHANGED_EVENT);
    return response;
  },
  markRead: async (notificationId: string) => {
    const response = await request<AppNotification>(
      `/notifications/${encodeURIComponent(notificationId)}/read`,
      { method: 'POST' },
    );
    emitChangeEvent(NOTIFICATIONS_CHANGED_EVENT);
    return response;
  },
  markAllRead: async () => {
    const response = await request<NotificationReadAllResponse>('/notifications/read-all', {
      method: 'POST',
    });
    emitChangeEvent(NOTIFICATIONS_CHANGED_EVENT);
    return response;
  },
};

export interface ListTrainingJobsParams {
  project_id?: string;
  model_id?: string;
  status?: TrainingStatus;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export interface ListCheckpointsParams {
  training_job_id?: string;
  project_id?: string;
  model_id?: string;
  checkpoint_type?: CheckpointType;
  pinned?: boolean;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export const trainingApi = {
  capabilities: (signal?: AbortSignal) =>
    request<TrainingCapabilitiesResponse>('/training/capabilities', { signal }),
  listJobs: (params: ListTrainingJobsParams = {}) => {
    const suffix = queryString({
      project_id: params.project_id,
      model_id: params.model_id,
      status: params.status,
      limit: params.limit,
      offset: params.offset,
    });
    return request<TrainingJobListResponse>(`/training/jobs${suffix}`, { signal: params.signal });
  },
  createJob: (input: TrainingJobCreate) =>
    request<TrainingJob>('/training/jobs', {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  getJob: (jobId: string, signal?: AbortSignal) =>
    request<TrainingJob>(`/training/jobs/${encodeURIComponent(jobId)}`, { signal }),
  startJob: (jobId: string) =>
    request<TrainingJob>(`/training/jobs/${encodeURIComponent(jobId)}/start`, {
      method: 'POST',
    }),
  cancelJob: (jobId: string) =>
    request<TrainingJob>(`/training/jobs/${encodeURIComponent(jobId)}/cancel`, {
      method: 'POST',
    }),
  metrics: (jobId: string, params: { limit?: number; offset?: number; signal?: AbortSignal } = {}) => {
    const suffix = queryString({ limit: params.limit, offset: params.offset });
    return request<TrainingMetricsResponse>(
      `/training/jobs/${encodeURIComponent(jobId)}/metrics${suffix}`,
      { signal: params.signal },
    );
  },
  config: (jobId: string, signal?: AbortSignal) =>
    request<TrainingJobConfigResponse>(`/training/jobs/${encodeURIComponent(jobId)}/config`, {
      signal,
    }),
  errors: (jobId: string, signal?: AbortSignal) =>
    request<TrainingJobErrorsResponse>(`/training/jobs/${encodeURIComponent(jobId)}/errors`, {
      signal,
    }),
  requestManualCheckpoint: (jobId: string, checkpointType: CheckpointType) =>
    request<ManualCheckpointRequestResponse>(
      `/training/jobs/${encodeURIComponent(jobId)}/checkpoints`,
      {
        method: 'POST',
        body: JSON.stringify({ checkpoint_type: checkpointType }),
      },
    ),
  listCheckpoints: (params: ListCheckpointsParams = {}) => {
    const suffix = queryString({
      training_job_id: params.training_job_id,
      project_id: params.project_id,
      model_id: params.model_id,
      checkpoint_type: params.checkpoint_type,
      pinned: params.pinned,
      limit: params.limit,
      offset: params.offset,
    });
    return request<CheckpointListResponse>(`/training/checkpoints${suffix}`, {
      signal: params.signal,
    });
  },
  getCheckpoint: (checkpointId: string, signal?: AbortSignal) =>
    request<CheckpointDetail>(`/training/checkpoints/${encodeURIComponent(checkpointId)}`, {
      signal,
    }),
  verifyCheckpoint: (checkpointId: string) =>
    request<Checkpoint>(`/training/checkpoints/${encodeURIComponent(checkpointId)}/verify`, {
      method: 'POST',
    }),
  pinCheckpoint: (checkpointId: string, pinned: boolean) =>
    request<Checkpoint>(`/training/checkpoints/${encodeURIComponent(checkpointId)}/pin`, {
      method: 'POST',
      body: JSON.stringify({ pinned }),
    }),
  deleteCheckpoint: (checkpointId: string) =>
    request<void>(
      `/training/checkpoints/${encodeURIComponent(checkpointId)}?confirm=true`,
      { method: 'DELETE' },
    ),
  resumeCheckpoint: (checkpointId: string, input: CheckpointResumeInput) =>
    request<TrainingJob>(`/training/checkpoints/${encodeURIComponent(checkpointId)}/resume`, {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  checkpointStorage: (signal?: AbortSignal) =>
    request<CheckpointStorageResponse>('/training/checkpoints/storage', { signal }),
};

export interface ListWorkersParams {
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export interface WorkerCompatibilityParams {
  min_ram_mb?: number;
  min_vram_mb?: number;
  require_torch?: boolean;
  require_cuda?: boolean;
  signal?: AbortSignal;
}

export interface WorkerJobSummary {
  id: string;
  job_id: string;
  status: string;
  strategy: string;
  priority: string;
  current_step: number;
  max_steps: number;
  lease_owner: string | null;
  lease_fence: number;
  created_at: string;
  finished_at: string | null;
}

export const workersApi = {
  list: (params: ListWorkersParams = {}) => {
    const suffix = queryString({ limit: params.limit, offset: params.offset });
    return request<WorkerListResponse>(`/workers${suffix}`, { signal: params.signal });
  },
  create: (input: {
    name: string;
    display_name?: string;
    environment: WorkerEnvironment;
    description?: string;
    tags?: string[];
  }) =>
    request<WorkerEnrollmentResponse>('/workers', {
      method: 'POST',
      body: JSON.stringify({
        name: input.name,
        display_name: input.display_name?.trim() || input.name,
        environment: input.environment,
        description: input.description?.trim() || '',
        tags: input.tags ?? [],
      }),
    }),
  pairingCode: (workerId: string) =>
    request<WorkerPairingCodeResponse>(`/workers/${encodeURIComponent(workerId)}/pairing-code`, {
      method: 'POST',
    }),
  compatibility: (params: WorkerCompatibilityParams = {}) => {
    const suffix = queryString({
      min_ram_mb: params.min_ram_mb,
      min_vram_mb: params.min_vram_mb,
      require_torch: params.require_torch,
      require_cuda: params.require_cuda,
    });
    return request<WorkerCompatibilityResponse>(`/workers/compatibility${suffix}`, {
      signal: params.signal,
    });
  },
  remoteJobs: (workerId: string, signal?: AbortSignal) =>
    request<RemoteJobListResponse>(`/workers/${encodeURIComponent(workerId)}/remote-jobs`, {
      signal,
    }),
  createRemoteJob: (workerId: string, input: RemoteJobCreateInput) =>
    request<RemoteJobResponse>(`/workers/${encodeURIComponent(workerId)}/remote-jobs`, {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  getRemoteJob: (workerId: string, jobId: string, signal?: AbortSignal) =>
    request<RemoteJobResponse>(
      `/workers/${encodeURIComponent(workerId)}/remote-jobs/${encodeURIComponent(jobId)}`,
      { signal },
    ),
  cancelRemoteJob: (workerId: string, jobId: string) =>
    request<RemoteJobResponse>(
      `/workers/${encodeURIComponent(workerId)}/remote-jobs/${encodeURIComponent(jobId)}/cancel`,
      { method: 'POST' },
    ),
  get: (workerId: string, signal?: AbortSignal) =>
    request<WorkerResponse>(`/workers/${encodeURIComponent(workerId)}`, { signal }),
  events: (workerId: string, params: { limit?: number; offset?: number; signal?: AbortSignal } = {}) => {
    const suffix = queryString({ limit: params.limit, offset: params.offset });
    return request<WorkerEventListResponse>(
      `/workers/${encodeURIComponent(workerId)}/events${suffix}`,
      { signal: params.signal },
    );
  },
  jobs: (workerId: string, signal?: AbortSignal) =>
    request<{ items: WorkerJobSummary[] }>(`/workers/${encodeURIComponent(workerId)}/jobs`, { signal }),
  rotate: (workerId: string) =>
    request<WorkerRotateResponse>(`/workers/${encodeURIComponent(workerId)}/rotate-credentials`, {
      method: 'POST',
    }),
  enable: (workerId: string) =>
    request<WorkerResponse>(`/workers/${encodeURIComponent(workerId)}/enable`, { method: 'POST' }),
  disable: (workerId: string) =>
    request<WorkerResponse>(`/workers/${encodeURIComponent(workerId)}/disable`, { method: 'POST' }),
  drain: (workerId: string) =>
    request<WorkerResponse>(`/workers/${encodeURIComponent(workerId)}/drain`, { method: 'POST' }),
  revoke: (workerId: string) =>
    request<WorkerResponse>(`/workers/${encodeURIComponent(workerId)}/revoke`, { method: 'POST' }),
  remove: (workerId: string) =>
    request<void>(`/workers/${encodeURIComponent(workerId)}`, { method: 'DELETE' }),
  schedulerQueue: (signal?: AbortSignal) =>
    request<SchedulerQueueResponse>('/scheduler/queue', { signal }),
  runScheduler: () =>
    request<SchedulerRunResponse>('/scheduler/run', { method: 'POST' }),
};

export const agentApi = {
  latestRelease: (signal?: AbortSignal) =>
    request<AgentReleaseResponse>('/agent/releases/latest', { signal }),
};

export const eventsApi = {
  list: (params: {
    training_job_id?: string;
    evaluation_run_id?: string;
    worker_id?: string;
    project_id?: string;
    after_id?: number;
    limit?: number;
    signal?: AbortSignal;
  } = {}) => {
    const suffix = queryString({
      training_job_id: params.training_job_id,
      evaluation_run_id: params.evaluation_run_id,
      worker_id: params.worker_id,
      project_id: params.project_id,
      after_id: params.after_id,
      limit: params.limit,
    });
    return request<JobEventListResponse>(`/events${suffix}`, { signal: params.signal });
  },
  jobEvents: (jobId: string, afterId = 0, limit = 100, signal?: AbortSignal) =>
    request<JobEventListResponse>(
      `/training/jobs/${encodeURIComponent(jobId)}/events${queryString({ after_id: afterId, limit })}`,
      { signal },
    ),
  evaluationEvents: (runId: string, afterId = 0, limit = 100, signal?: AbortSignal) =>
    request<JobEventListResponse>(
      `/evaluations/${encodeURIComponent(runId)}/events${queryString({ after_id: afterId, limit })}`,
      { signal },
    ),
};

export interface ListExperimentsParams {
  project_id?: string;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export const experimentsApi = {
  list: (params: ListExperimentsParams = {}) => {
    const suffix = queryString({
      project_id: params.project_id,
      limit: params.limit,
      offset: params.offset,
    });
    return request<ExperimentListResponse>(`/experiments${suffix}`, { signal: params.signal });
  },
  create: (input: ExperimentCreateInput) =>
    request<Experiment>('/experiments', {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  get: (experimentId: string, signal?: AbortSignal) =>
    request<ExperimentDetail>(`/experiments/${encodeURIComponent(experimentId)}`, { signal }),
  update: (
    experimentId: string,
    input: { name?: string; description?: string; status?: ExperimentStatus },
  ) =>
    request<Experiment>(`/experiments/${encodeURIComponent(experimentId)}`, {
      method: 'PATCH',
      body: JSON.stringify(input),
    }),
  attachRun: (experimentId: string, trainingJobId: string) =>
    request<ExperimentDetail>(`/experiments/${encodeURIComponent(experimentId)}/runs`, {
      method: 'POST',
      body: JSON.stringify({ training_job_id: trainingJobId }),
    }),
  compare: (experimentId: string, signal?: AbortSignal) =>
    request<ExperimentCompareResponse>(`/experiments/${encodeURIComponent(experimentId)}/compare`, {
      signal,
    }),
  remove: (experimentId: string) =>
    request<void>(`/experiments/${encodeURIComponent(experimentId)}?confirm=true`, {
      method: 'DELETE',
    }),
};

export interface ListEvaluationsParams {
  experiment_id?: string;
  project_id?: string;
  checkpoint_id?: string;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export const evaluationsApi = {
  list: (params: ListEvaluationsParams = {}) => {
    const suffix = queryString({
      experiment_id: params.experiment_id,
      project_id: params.project_id,
      checkpoint_id: params.checkpoint_id,
      limit: params.limit,
      offset: params.offset,
    });
    return request<EvaluationListResponse>(`/evaluations${suffix}`, { signal: params.signal });
  },
  create: (input: EvaluationCreateInput) =>
    request<EvaluationRun>('/evaluations', {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  get: (runId: string, signal?: AbortSignal) =>
    request<EvaluationRun>(`/evaluations/${encodeURIComponent(runId)}`, { signal }),
  cancel: (runId: string) =>
    request<EvaluationRun>(`/evaluations/${encodeURIComponent(runId)}/cancel`, {
      method: 'POST',
    }),
  compare: (params: { experiment_id?: string; signal?: AbortSignal } = {}) =>
    request<EvaluationCompareResponse>(
      `/evaluations/compare${queryString({ experiment_id: params.experiment_id })}`,
      { signal: params.signal },
    ),
};

export interface ListImportsParams {
  project_id?: string;
  provider?: string;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export interface ListImportProvenanceParams {
  import_id?: string;
  project_id?: string;
  resource_type?: string;
  resource_id?: string;
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}

export const importsApi = {
  source: (signal?: AbortSignal) => request<SourceStatusResponse>('/imports/source', { signal }),
  profile: (signal?: AbortSignal) => request<ProviderProfileResponse>('/imports/profile', { signal }),
  list: (params: ListImportsParams = {}) => {
    const suffix = queryString({
      project_id: params.project_id,
      provider: params.provider,
      limit: params.limit,
      offset: params.offset,
    });
    return request<SourceImportListResponse>(`/imports${suffix}`, { signal: params.signal });
  },
  get: (importId: string, signal?: AbortSignal) =>
    request<SourceImportRecord>(`/imports/${encodeURIComponent(importId)}`, { signal }),
  scan: (input: SourceScanInput) =>
    request<SourceImportRecord>('/imports/scan', {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  execute: (importId: string, input: SourceImportExecuteInput) =>
    request<SourceImportRecord>(`/imports/${encodeURIComponent(importId)}/import`, {
      method: 'POST',
      body: JSON.stringify(input),
    }),
  verify: (importId: string) =>
    request<SourceImportRecord>(`/imports/${encodeURIComponent(importId)}/verify`, {
      method: 'POST',
    }),
  resources: (importId: string, params: { limit?: number; offset?: number; signal?: AbortSignal } = {}) =>
    request<ImportedResourceListResponse>(
      `/imports/${encodeURIComponent(importId)}/resources${queryString({ limit: params.limit, offset: params.offset })}`,
      { signal: params.signal },
    ),
  provenance: (params: ListImportProvenanceParams = {}) => {
    const suffix = queryString({
      import_id: params.import_id,
      project_id: params.project_id,
      resource_type: params.resource_type,
      resource_id: params.resource_id,
      limit: params.limit,
      offset: params.offset,
    });
    return request<ImportedResourceListResponse>(`/imports/provenance${suffix}`, { signal: params.signal });
  },
  project: (projectId: string, signal?: AbortSignal) =>
    request<UnexusProjectView>(
      `/imports/projects/${encodeURIComponent(projectId)}?provider=unexus`,
      { signal },
    ),
  resume: (importId: string, input: { checkpoint_id: string; mode?: 'full' | 'weights_only' }) =>
    request<TrainingJob>(`/imports/${encodeURIComponent(importId)}/resume`, {
      method: 'POST',
      body: JSON.stringify(input),
    }),
};

export const systemApi = {
  health: () => request<HealthResponse>('/health'),
  status: () => request<PublicStatusResponse>('/status'),
  hardware: (signal?: AbortSignal) => request<HardwareResponse>('/system/hardware', { signal }),
  diagnostics: (signal?: AbortSignal) =>
    request<DiagnosticsResponse>('/system/diagnostics', { signal }),
  security: (signal?: AbortSignal) =>
    request<SecurityAuditResponse>('/system/security', { signal }),
};

export const adminApi = {
  users: (signal?: AbortSignal) =>
    request<AdminUserListResponse>('/admin/users', { signal }),
  updateRole: (userId: string, role: 'user' | 'admin') =>
    request<AdminUser>(`/admin/users/${encodeURIComponent(userId)}/role`, {
      method: 'PATCH',
      body: JSON.stringify({ role }),
    }),
};

export interface DriveFilesParams {
  folder_id?: string;
  search?: string;
  kind?: 'all' | 'folder' | 'model' | 'tokenizer' | 'config' | 'dataset';
  page_token?: string;
  signal?: AbortSignal;
}

export interface DriveImportInput {
  file_id: string;
  project_id?: string;
  dataset_id?: string;
  dataset_version?: string;
  text_field?: string;
  notes?: string;
  model_name?: string;
  model_identifier?: string;
  model_series?: string;
  version?: string;
  description?: string;
}

export const driveApi = {
  status: (signal?: AbortSignal) => request<DriveStatus>('/integrations/google-drive/status', { signal }),
  connect: () =>
    request<DriveConnectResponse>('/integrations/google-drive/connect', { method: 'POST' }),
  disconnect: () =>
    request<DriveStatus>('/integrations/google-drive/disconnect', { method: 'POST' }),
  files: (params: DriveFilesParams = {}) => {
    const suffix = queryString({
      folder_id: params.folder_id,
      search: params.search,
      kind: params.kind && params.kind !== 'all' ? params.kind : undefined,
      page_token: params.page_token,
    });
    return request<DriveFileListResponse>(`/integrations/google-drive/files${suffix}`, {
      signal: params.signal,
    });
  },
  imports: (signal?: AbortSignal) =>
    request<DriveImportListResponse>('/integrations/google-drive/imports', { signal }),
  importFile: (input: DriveImportInput) =>
    request<DriveImportResponse>('/integrations/google-drive/import', {
      method: 'POST',
      body: JSON.stringify(input),
    }),
};

export type { RegisteredModel };
