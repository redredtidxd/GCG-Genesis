// Independent API client for the private /admin console.
// It never uses or dispatches the workspace user session events.

const ADMIN_API_BASE = '/api/v1/admin/console';
export const ADMIN_EXPIRED_EVENT = 'genesis:admin-expired';

let adminCsrfToken: string | null = null;

export function setAdminCsrfToken(token: string | null) {
  adminCsrfToken = token;
}

interface ErrorEnvelope {
  error?: { code?: unknown; message?: unknown; fields?: unknown };
}

export class AdminApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields: Record<string, string>;

  constructor(status: number, code: string, message: string, fields: Record<string, string> = {}) {
    super(message);
    this.name = 'AdminApiError';
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

async function adminRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const method = (options.method ?? 'GET').toUpperCase();
  const headers = new Headers(options.headers);
  if (options.body !== undefined && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && adminCsrfToken) {
    headers.set('X-CSRF-Token', adminCsrfToken);
  }

  let response: Response;
  try {
    response = await fetch(`${ADMIN_API_BASE}${path}`, {
      ...options,
      method,
      headers,
      credentials: 'include',
    });
  } catch {
    throw new AdminApiError(
      0,
      'network_error',
      'Cannot reach the Genesis API. Check your connection and try again.',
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
        throw new AdminApiError(response.status, 'invalid_response', 'The API returned an unreadable response.');
      }
    }
  }

  if (!response.ok) {
    const envelope = (typeof payload === 'object' && payload !== null ? payload : null) as ErrorEnvelope | null;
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
          typeof item.message === 'string' &&
          !(item.field in fields)
        ) {
          fields[item.field] = item.message;
        }
      }
    }
    const error = new AdminApiError(response.status, code, message, fields);
    if (
      response.status === 401 &&
      !path.startsWith('/auth/login') &&
      !path.startsWith('/auth/state')
    ) {
      window.dispatchEvent(new Event(ADMIN_EXPIRED_EVENT));
    }
    throw error;
  }

  return payload as T;
}

function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') {
      search.set(key, String(value));
    }
  }
  const text = search.toString();
  return text ? `?${text}` : '';
}

export type ReadinessStatus = 'ok' | 'warning' | 'error' | 'not_configured' | 'manual' | 'unverifiable';
export type ServiceStatus = 'ok' | 'warning' | 'error' | 'unknown' | 'unverifiable' | 'not_configured';

export interface AdminState {
  initialized: boolean;
  authenticated: boolean;
  csrf_token: string | null;
  idle_timeout_minutes: number;
  https_required: boolean;
  https_active: boolean;
}

export interface AdminAuthResponse {
  csrf_token: string;
  idle_timeout_minutes: number;
}

export interface ServiceState {
  name: string;
  status: ServiceStatus;
  detail: string;
}

export interface ReadinessSummary {
  overall: ReadinessStatus;
  ok: number;
  warning: number;
  error: number;
  not_configured: number;
  manual: number;
  unverifiable: number;
}

export interface AdminOverview {
  version: string;
  environment: string;
  uptime_seconds: number;
  started_at: string;
  public_app_url: string;
  services: ServiceState[];
  users: { total: number; active: number; suspended: number; recent: number };
  workers: { total: number; online: number };
  training: { running: number; queued: number; failed: number; completed: number };
  alerts: Array<{ severity: 'info' | 'warning' | 'error'; title: string; detail: string }>;
  readiness: ReadinessSummary;
}

export interface ConsoleUser {
  id: string;
  email: string;
  name: string;
  role: string;
  email_verified: boolean;
  suspended: boolean;
  suspended_at: string | null;
  suspended_reason: string | null;
  created_at: string;
  last_login_at: string | null;
  active_sessions: number;
}

export interface ConsoleUserList {
  items: ConsoleUser[];
  total: number;
  limit: number;
  offset: number;
}

export interface UserPasswordResetResult {
  user_id: string;
  email: string;
  message: string;
  reset_link: string | null;
  email_sent: boolean;
  expires_at: string;
  must_change_password: boolean;
}

export interface InfrastructureWorker {
  id: string;
  name: string;
  owner_email: string | null;
  status: string;
  enabled: boolean;
  last_heartbeat_at: string | null;
  heartbeat_fresh?: boolean;
  connection_status?: string | null;
  cpu_count: number | null;
  ram_total_mb: number | null;
  gpu_info: unknown;
}

export interface InfrastructureAgent {
  id: string;
  name: string;
  owner_email: string | null;
  provider: string;
  status: string;
  runtime_status: string | null;
  agent_version: string | null;
  last_heartbeat_at: string | null;
}

export interface HardwareInfo {
  hostname: string;
  os_name: string;
  architecture: string;
  cpu_model: string;
  cpu_logical_cores: number | null;
  cpu_physical_cores: number | null;
  ram_total_mb: number | null;
  ram_available_mb: number | null;
  disk_total_bytes: number | null;
  disk_free_bytes: number | null;
  torch_installed: boolean;
  torch_version: string | null;
  cuda_available: boolean;
  cuda_version: string | null;
  cuda_device_count: number;
  gpus: Array<{
    index: number;
    name: string;
    memory_total_mb: number | null;
    memory_used_mb: number | null;
    utilization_percent: number | null;
  }>;
  message: string;
}

export interface AdminInfrastructure {
  services: ServiceState[];
  resources: HardwareInfo;
  database: ServiceState;
  migrations: ServiceState;
  https: ServiceState;
  workers: InfrastructureWorker[];
  agents: InfrastructureAgent[];
  tasks: { queued: number; running: number; completed: number; failed: number; cancelled: number };
}

export interface TrainingRow {
  id: string;
  model_name: string;
  owner_email: string | null;
  status: string;
  strategy: string;
  current_step: number;
  max_steps: number;
  train_loss: number | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface AdminModels {
  registered_models: number;
  model_versions: number;
  running: number;
  queued: number;
  failed: number;
  completed: number;
  cancelled: number;
  workers_total: number;
  workers_online: number;
  remote_jobs_queued: number;
  remote_jobs_running: number;
  workers: InfrastructureWorker[];
  recent_trainings: TrainingRow[];
}

export interface AdminSystem {
  version: string;
  environment: string;
  config: Record<string, unknown>;
  services: ServiceState[];
  logs: string[];
  integrations: ServiceState[];
}

export interface AdminSessionItem {
  id: string;
  created_at: string;
  expires_at: string;
  last_seen_at: string;
  ip_address: string | null;
  user_agent: string | null;
  current: boolean;
}

export interface AdminSecurityEvent {
  id: string;
  kind: string;
  ip_address: string | null;
  user_agent: string | null;
  summary: string;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface AdminSecurity {
  sessions: AdminSessionItem[];
  events: AdminSecurityEvent[];
  failed_attempts_recent: number;
  account_failed_attempts: number;
  locked_until: string | null;
  config: Record<string, unknown>;
}

export interface BackupFile {
  name: string;
  size_bytes: number;
  modified_at: string;
}

export interface AdminMaintenance {
  version: string;
  update_check: ServiceState;
  backups: BackupFile[];
  backup_status: ServiceState;
  artifacts: { count: number; total_bytes: number };
  commands: string[];
}

export interface IntegrityCheck {
  checked: number;
  missing: number;
  mismatched: number;
  db_ok: boolean;
  detail: string;
  checked_at: string;
}

export interface ReadinessCheck {
  key: string;
  name: string;
  category: string;
  status: ReadinessStatus;
  meaning: string;
  why_it_matters: string;
  missing: string | null;
  how_to_fix: string | null;
  commands: string[];
  requires_ssh: boolean;
  requires_manual: boolean;
  requires_credentials: boolean;
  auto_fixable: boolean;
  details: string | null;
}

export interface SetupStep {
  title: string;
  detail: string;
  technical: string | null;
  commands: string[];
}

export interface SetupGuide {
  key: string;
  title: string;
  summary: string;
  status: ReadinessStatus;
  steps: SetupStep[];
  env_vars: string[];
  requires_ssh: boolean;
  requires_credentials: boolean;
  verify: string | null;
}

export interface ReadinessResponse {
  generated_at: string;
  version: string;
  overall: ReadinessStatus;
  summary: ReadinessSummary;
  checks: ReadinessCheck[];
  guides: SetupGuide[];
}

export const adminApi = {
  state: () => adminRequest<AdminState>('/auth/state'),
  login: (password: string, totp_code?: string, recovery_code?: string) =>
    adminRequest<AdminAuthResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({
        password,
        totp_code: totp_code || null,
        recovery_code: recovery_code || null,
      }),
    }),
  logout: () => adminRequest<void>('/auth/logout', { method: 'POST' }),
  overview: () => adminRequest<AdminOverview>('/overview'),
  users: (params: { search?: string; limit?: number; offset?: number } = {}) =>
    adminRequest<ConsoleUserList>(`/users${query(params)}`),
  suspendUser: (userId: string, reason: string) =>
    adminRequest<ConsoleUser>(`/users/${encodeURIComponent(userId)}/suspend`, {
      method: 'POST',
      body: JSON.stringify({ reason, confirm: true }),
    }),
  reactivateUser: (userId: string, reason: string) =>
    adminRequest<ConsoleUser>(`/users/${encodeURIComponent(userId)}/reactivate`, {
      method: 'POST',
      body: JSON.stringify({ reason, confirm: true }),
    }),
  resetUserPassword: (userId: string, reason: string) =>
    adminRequest<UserPasswordResetResult>(`/users/${encodeURIComponent(userId)}/password-reset`, {
      method: 'POST',
      body: JSON.stringify({ reason, confirm: true }),
    }),
  infrastructure: () => adminRequest<AdminInfrastructure>('/infrastructure'),
  models: () => adminRequest<AdminModels>('/models'),
  system: () => adminRequest<AdminSystem>('/system'),
  security: () => adminRequest<AdminSecurity>('/security'),
  revokeSession: (sessionId: string) =>
    adminRequest<void>(`/security/sessions/${encodeURIComponent(sessionId)}/revoke`, {
      method: 'POST',
    }),
  revokeOtherSessions: () =>
    adminRequest<void>('/security/sessions/revoke-others', { method: 'POST' }),
  readiness: () => adminRequest<ReadinessResponse>('/readiness'),
  testEmail: (to: string) =>
    adminRequest<{ message: string }>('/readiness/test-email', {
      method: 'POST',
      body: JSON.stringify({ to, confirm: true }),
    }),
  maintenance: () => adminRequest<AdminMaintenance>('/maintenance'),
  integrityCheck: () =>
    adminRequest<IntegrityCheck>('/maintenance/integrity-check', { method: 'POST' }),
};
