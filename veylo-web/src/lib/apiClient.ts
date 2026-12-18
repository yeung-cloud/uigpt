/**
 * Veylo Real REST + Live SSE API Client (v1)
 * Zero mock data: every workspace action communicates with veylo-api (FastAPI).
 */

import type { AdminOverview, LedgerState, OperatingConfig, ServiceOptions, ServiceSource, Usage } from '../types/commerce';

const DEFAULT_API_BASE = import.meta.env.VITE_VEYLO_API_BASE ?? (import.meta.env.DEV ? 'http://127.0.0.1:8090' : '');
const TOKEN_STORAGE_KEY = 'veylo_access_token';

export interface BackendUser {
  role?: 'admin' | 'user';
  commercial?: boolean;
  source?: ServiceSource;
  id: string;
  username: string;
  email: string;
  credits: number;
  held_credits?: number;
  memory_enabled: boolean;
}

export interface BackendModelOption {
  id: string;
  label: string;
  provider: string;
  supports_vision: boolean;
  available: boolean;
  unavailable_reason: string | null;
}

export interface BackendConversation {
  id: string;
  title: string;
  private_data_approved: boolean;
  updated_at: string;
}

export interface BackendMessage {
  id: string;
  run_id: string | null;
  role: 'user' | 'assistant' | 'tool';
  content: string;
  tool_call_id: string | null;
  attached_version_ids: string[];
  created_at: string;
}

export interface BackendApproval {
  id: string;
  approval_type: 'tool_call' | 'private_data_outbound';
  tool_call_id: string | null;
  tool_name: string;
  receiver: string;
  estimated_credits: number;
  involved_assets: string[];
  status: 'pending' | 'approved' | 'rejected';
  reason: string;
}

export interface BackendRun {
  source?: ServiceSource;
  usage?: Usage[];
  id: string;
  conversation_id: string;
  goal: string;
  model_preference: string;
  resolved_model: string | null;
  status: 'queued' | 'running' | 'waiting_approval' | 'completed' | 'failed' | 'cancelled';
  final_output: string | null;
  error_message: string | null;
  memory_polluted: boolean;
  last_seq: number;
  events: { seq: number; type: string; payload: Record<string, unknown> }[];
  tool_calls: {
    id: string;
    call_id: string;
    tool_name: string;
    status: string;
    result_summary: string | null;
    is_external_context: boolean;
  }[];
  approvals: BackendApproval[];
}

export interface BackendActiveRunResponse {
  conversation_id: string;
  has_active_run: boolean;
  run: BackendRun | null;
  pending_approvals: BackendApproval[];
}

export interface BackendAsset {
  id: string;
  name: string;
  kind: string;
  mime_type: string;
  selected_version_id: string | null;
}

export interface BackendAssetVersion {
  id: string;
  version_number: number;
  parent_version_id: string | null;
  size_bytes: number;
  source: string;
  summary: string;
}

export interface BackendCanvasSummary {
  id: string;
  title: string;
}

export interface BackendCanvasDetail {
  id: string;
  title: string;
  nodes: {
    id: string;
    title: string;
    node_type: string;
    asset_id: string;
    asset_version_id: string;
    x: number;
    y: number;
    prompt: string;
  }[];
  edges: {
    id: string;
    from_node_id: string;
    to_node_id: string;
    label: string;
  }[];
}

export interface BackendVideoProjectSummary {
  id: string;
  title: string;
  script_summary: string;
  rendered_asset_version_id: string | null;
}

export interface BackendVideoProjectDetail {
  id: string;
  title: string;
  script_summary: string;
  rendered_asset_version_id: string | null;
  shots: {
    id: string;
    order_index: number;
    title: string;
    duration_sec: number;
    prompt: string;
    reference_asset_version_id: string | null;
    selected_version_id: string | null;
    locked_by_user: boolean;
    current_request_seq: number;
    candidates: {
      id: string;
      asset_version_id: string;
      request_seq: number;
      is_late_arrival: boolean;
      source_note: string;
    }[];
  }[];
}

export interface BackendMcpServer {
  id: string;
  name: string;
  kind: 'builtin' | 'custom';
  transport: string;
  status: string;
  policy: 'auto' | 'prompt' | 'writes' | 'approve';
  description: string;
  tools: { name: string; description?: string; read_only?: boolean; destructive?: boolean }[];
}

export interface BackendAutomation {
  source?: ServiceSource;
  id: string;
  name: string;
  instruction: string;
  cron_or_label: string;
  timezone: string;
  enabled: boolean;
  deliver_to: string;
  next_run_utc: string | null;
}

export interface BackendMemory {
  id: string;
  content: string;
  source_run_id: string | null;
  external_pollution_blocked: boolean;
}

export interface BackendLedgerItem {
  id: string;
  idempotency_key: string;
  action: string;
  amount: number;
  state: LedgerState;
  created_at?: string;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export class VeyloApiClient {
  private baseUrl: string;
  private token: string | null;

  constructor(baseUrl: string = DEFAULT_API_BASE) {
    this.baseUrl = baseUrl.replace(/\/$/, '');
    this.token = typeof window !== 'undefined' ? window.localStorage.getItem(TOKEN_STORAGE_KEY) : null;
  }

  getToken(): string | null {
    return this.token;
  }

  setToken(token: string | null) {
    const previous = this.token;
    this.token = token;
    if (typeof window !== 'undefined') {
      if (token) window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
      else if (window.localStorage.getItem(TOKEN_STORAGE_KEY) === previous) {
        window.localStorage.removeItem(TOKEN_STORAGE_KEY);
      }
    }
  }

  watchSession(onChange: () => void) {
    const checkSession = () => {
      if (this.token && window.localStorage.getItem(TOKEN_STORAGE_KEY) !== this.token) onChange();
    };
    const onStorage = (event: StorageEvent) => {
      if (event.key === null || event.key === TOKEN_STORAGE_KEY) checkSession();
    };
    window.addEventListener('storage', onStorage);
    window.addEventListener('pageshow', checkSession);
    checkSession();
    return () => {
      window.removeEventListener('storage', onStorage);
      window.removeEventListener('pageshow', checkSession);
    };
  }

  private checkSession(session: string | null) {
    if (session !== this.token || (session && typeof window !== 'undefined' &&
        window.localStorage.getItem(TOKEN_STORAGE_KEY) !== session)) {
      throw new ApiError(401, '登录状态已变更');
    }
  }

  private headers(extra?: Record<string, string>): Record<string, string> {
    this.checkSession(this.token);
    const h: Record<string, string> = { ...extra };
    if (this.token) {
      h.Authorization = `Bearer ${this.token}`;
    }
    return h;
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const session = this.token;
    const resp = await fetch(`${this.baseUrl}${path}`, {
      ...init,
      headers: this.headers(init?.headers as Record<string, string> | undefined),
    });
    if (!resp.ok) {
      let detail = `请求失败 (${resp.status})`;
      try {
        const body = await resp.json();
        // Validation arrays can include passwords, keys or one-time codes in "input".
        if (typeof body?.detail === 'string' && !path.includes('/keys/')) detail = body.detail;
        else if (resp.status === 422) detail = '输入格式有误，请检查后重试';
      } catch {
        // Never render raw error pages or request payloads.
      }
      throw new ApiError(resp.status, detail);
    }
    const data = (await resp.json()) as T;
    this.checkSession(session);
    return data;
  }

  health() {
    return this.request<Record<string, unknown>>('/api/v1/health');
  }

  listModels() {
    return this.request<BackendModelOption[]>('/api/v1/models');
  }

  private write<T = { ok: boolean }>(path: string, payload?: unknown, method: 'POST' | 'PUT' | 'DELETE' = 'POST', reason?: string) {
    return this.request<T>(`/api/v1${path}`, {
      method,
      headers: { 'Content-Type': 'application/json', ...(reason ? { 'X-Reason': encodeURIComponent(reason) } : {}) },
      body: JSON.stringify(payload),
    });
  }

  authOptions() {
    return this.request<{ verification_required: boolean; registration_open: boolean }>('/api/v1/auth/options');
  }

  sendCode(email: string, purpose: 'register' | 'reset') {
    return this.write('/auth/code', { email, purpose });
  }

  resetPassword(email: string, code: string, password: string) {
    return this.write('/auth/reset', { email, code, password });
  }

  services() {
    return this.request<ServiceOptions>('/api/v1/services');
  }

  changeSource(source: ServiceSource) {
    return this.write('/services/source', { source }, 'PUT');
  }

  changeKey(scope: 'admin' | 'services', provider: string, key: string | null, reason?: string) {
    const path = `/${scope}/keys/${encodeURIComponent(provider)}`;
    return key === null ? this.write(path, undefined, 'DELETE', reason) : this.write(path, { key }, 'PUT', reason);
  }

  redeem(code: string) {
    return this.write<{ amount: number }>('/credits/redeem', { code });
  }

  adminOverview() {
    return this.request<AdminOverview>('/api/v1/admin/overview');
  }

  saveConfig(config: OperatingConfig, reason: string) {
    return this.write('/admin/config', config, 'PUT', reason);
  }

  changeStatus(id: string, active: boolean, reason: string) {
    return this.write(`/admin/users/${encodeURIComponent(id)}/status`, { active, reason });
  }

  adjustCredits(id: string, amount: number, reason: string, requestId: string) {
    return this.write(`/admin/users/${encodeURIComponent(id)}/adjust`, { amount, reason, request_id: requestId });
  }

  issueCodes(count: number, amount: number, days: number, reason: string) {
    return this.write<{batch: string; codes: string[]}>('/admin/codes', { count, amount, days }, 'POST', reason);
  }

  revokeCode(id: string, reason: string) {
    return this.write(`/admin/codes/${encodeURIComponent(id)}/revoke`, undefined, 'POST', reason);
  }

  resolveReview(id: string, input: number, output: number, reason: string) {
    return this.write(`/admin/reviews/${encodeURIComponent(id)}`, { input_tokens: input, output_tokens: output, reason });
  }

  async register(username: string, email: string, password: string, code?: string) {
    const data = await this.request<{ access_token: string; user: BackendUser }>('/api/v1/auth/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, email, password, code }),
    });
    this.setToken(data.access_token);
    return data;
  }

  async login(username: string, password: string) {
    const data = await this.request<{ access_token: string; user: BackendUser }>('/api/v1/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password }),
    });
    this.setToken(data.access_token);
    return data;
  }

  logout() {
    this.setToken(null);
  }

  getMe() {
    return this.request<BackendUser>('/api/v1/me');
  }

  toggleMemory(enabled: boolean) {
    return this.request<{ memory_enabled: boolean }>('/api/v1/me/memory-toggle', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled }),
    });
  }

  // Conversations & Runs
  listConversations() {
    return this.request<BackendConversation[]>('/api/v1/conversations');
  }

  getConversationMessages(conversationId: string) {
    return this.request<BackendMessage[]>(`/api/v1/conversations/${conversationId}/messages`);
  }

  deleteConversation(conversationId: string) {
    return this.request<{ deleted: boolean }>(`/api/v1/conversations/${conversationId}`, {
      method: 'DELETE',
    });
  }

  getConversationActiveRun(conversationId: string) {
    return this.request<BackendActiveRunResponse>(`/api/v1/conversations/${conversationId}/active-run`);
  }

  revokeConversationOutbound(conversationId: string) {
    return this.request<{ conversation_id: string; private_data_approved: boolean }>(
      `/api/v1/conversations/${conversationId}/revoke-outbound`,
      { method: 'POST' }
    );
  }

  createRun(payload: {
    goal: string;
    source?: ServiceSource;
    conversation_id?: string | null;
    model_preference?: string;
    attached_version_ids?: string[];
    requires_vision?: boolean;
    background?: boolean;
  }) {
    return this.request<BackendRun>('/api/v1/runs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...payload, background: payload.background ?? true }),
    });
  }

  getRun(runId: string) {
    return this.request<BackendRun>(`/api/v1/runs/${runId}`);
  }

  async streamRunEvents(
    runId: string,
    afterSeq: number,
    onEvent: (ev: { seq: number; type: string; payload: Record<string, unknown> }) => void,
    signal?: AbortSignal
  ): Promise<void> {
    const resp = await fetch(`${this.baseUrl}/api/v1/runs/${runId}/events?after_seq=${afterSeq}`, {
      headers: this.headers({ Accept: 'text/event-stream' }),
      signal,
    });
    if (!resp.ok || !resp.body) {
      throw new ApiError(resp.status, `SSE 订阅失败 (${resp.status})`);
    }
    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split('\n\n');
      buffer = blocks.pop() ?? '';
      for (const block of blocks) {
        const dataLines = block
          .split('\n')
          .filter((l) => l.startsWith('data:'))
          .map((l) => l.slice(5).trim());
        if (!dataLines.length) continue;
        try {
          const parsed = JSON.parse(dataLines.join('\n'));
          onEvent(parsed);
        } catch {
          // ignore non-JSON heartbeat
        }
      }
    }
  }

  steerRun(runId: string, content: string) {
    return this.request(`/api/v1/runs/${runId}/steer`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content }),
    });
  }

  cancelRun(runId: string) {
    return this.request(`/api/v1/runs/${runId}/cancel`, { method: 'POST' });
  }

  decideApproval(
    approvalId: string,
    decision: 'approved' | 'rejected',
    approveForConversation = false
  ) {
    return this.request<BackendRun>(`/api/v1/approvals/${approvalId}/decision`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        decision,
        approve_for_conversation: approveForConversation,
        background: false,
      }),
    });
  }

  // Assets
  async uploadAsset(file: File, kind = 'document') {
    const session = this.token;
    const form = new FormData();
    form.append('file', file);
    const resp = await fetch(`${this.baseUrl}/api/v1/assets/upload?kind=${encodeURIComponent(kind)}`, {
      method: 'POST',
      headers: this.headers(),
      body: form,
    });
    if (!resp.ok) throw new ApiError(resp.status, await resp.text());
    const data = await resp.json();
    this.checkSession(session);
    return data as {
      asset_id: string;
      version_id: string;
      name: string;
      kind: string;
      size_bytes: number;
    };
  }

  listAssets() {
    return this.request<BackendAsset[]>('/api/v1/assets');
  }

  listAssetVersions(assetId: string) {
    return this.request<BackendAssetVersion[]>(`/api/v1/assets/${assetId}/versions`);
  }

  async downloadAssetBlob(versionId: string): Promise<Blob> {
    const session = this.token;
    const resp = await fetch(`${this.baseUrl}/api/v1/assets/versions/${versionId}/download`, {
      headers: this.headers(),
    });
    if (!resp.ok) throw new ApiError(resp.status, `下载失败 (${resp.status})`);
    const blob = await resp.blob();
    this.checkSession(session);
    return blob;
  }

  // Canvases & Sculta 3D
  listCanvases() {
    return this.request<BackendCanvasSummary[]>('/api/v1/canvases');
  }

  createCanvas(title: string) {
    return this.request<BackendCanvasSummary>('/api/v1/canvases', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title }),
    });
  }

  getCanvas(canvasId: string) {
    return this.request<BackendCanvasDetail>(`/api/v1/canvases/${canvasId}`);
  }

  addSourceNode(canvasId: string, payload: { asset_id: string; asset_version_id: string; title: string; x?: number; y?: number }) {
    return this.request(`/api/v1/canvases/${canvasId}/nodes`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  }

  moveCanvasNode(canvasId: string, nodeId: string, x: number, y: number) {
    return this.request(`/api/v1/canvases/${canvasId}/nodes/${nodeId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ x, y }),
    });
  }

  sendNodeToVideo(canvasId: string, nodeId: string, projectId: string, shotId: string) {
    return this.request(`/api/v1/canvases/${canvasId}/nodes/${nodeId}/send-to-video`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project_id: projectId, shot_id: shotId }),
    });
  }

  scultaModel(name: string, script: string, unit = 'mm') {
    return this.request<{
      asset_id: string;
      version_id: string;
      preview_version_id: string | null;
      name: string;
      engine_used: string;
      stdout_summary: string;
    }>('/api/v1/sculta/model', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, script, unit }),
    });
  }

  // Video Studio
  listVideoProjects() {
    return this.request<BackendVideoProjectSummary[]>('/api/v1/video-projects');
  }

  createVideoProject(title: string, scriptSummary: string, shots: { title: string; duration_sec: number; prompt?: string; reference_asset_version_id?: string }[]) {
    return this.request<BackendVideoProjectDetail>('/api/v1/video-projects', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title, script_summary: scriptSummary, shots }),
    });
  }

  getVideoProject(projectId: string) {
    return this.request<BackendVideoProjectDetail>(`/api/v1/video-projects/${projectId}`);
  }

  selectShotVersion(projectId: string, shotId: string, assetVersionId: string) {
    return this.request(`/api/v1/video-projects/${projectId}/shots/${shotId}/select-version`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ asset_version_id: assetVersionId }),
    });
  }

  regenerateShot(projectId: string, shotId: string, newPrompt?: string) {
    return this.request(`/api/v1/video-projects/${projectId}/shots/${shotId}/regenerate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ new_prompt: newPrompt ?? null }),
    });
  }

  renderVideoProject(projectId: string) {
    return this.request<{
      project_id: string;
      asset_id: string;
      rendered_asset_version_id: string;
      engine: string;
    }>(`/api/v1/video-projects/${projectId}/render`, { method: 'POST' });
  }

  // MCP
  listMcpServers() {
    return this.request<BackendMcpServer[]>('/api/v1/mcp/servers');
  }

  addMcpServer(name: string, transport: string, description: string, policy: BackendMcpServer['policy'] = 'prompt') {
    return this.request<BackendMcpServer>('/api/v1/mcp/servers', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, transport, description, policy }),
    });
  }

  updateMcpPolicy(serverId: string, policy: BackendMcpServer['policy']) {
    return this.request(`/api/v1/mcp/servers/${serverId}/policy`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ policy }),
    });
  }

  revokeMcpServer(serverId: string) {
    return this.request(`/api/v1/mcp/servers/${serverId}/revoke`, { method: 'POST' });
  }

  // Automations
  listAutomations() {
    return this.request<BackendAutomation[]>('/api/v1/automations');
  }

  createAutomation(name: string, instruction: string, cronOrLabel = '0 9 * * 1', timezone = 'Asia/Shanghai', source?: ServiceSource) {
    return this.request<BackendAutomation>('/api/v1/automations', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, instruction, cron_or_label: cronOrLabel, timezone, source }),
    });
  }

  toggleAutomation(scheduleId: string, enabled: boolean) {
    return this.request(`/api/v1/automations/${scheduleId}/toggle`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled }),
    });
  }

  deleteAutomation(scheduleId: string) {
    return this.request(`/api/v1/automations/${scheduleId}`, { method: 'DELETE' });
  }

  triggerAutomation(scheduleId: string, scheduledAtIso: string) {
    return this.request<{ run_id: string; status: string; summary: string; is_duplicate: boolean }>(
      `/api/v1/automations/${scheduleId}/trigger`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ scheduled_at_iso: scheduledAtIso }),
      }
    );
  }

  // Memories & Credits
  listMemories() {
    return this.request<BackendMemory[]>('/api/v1/memories');
  }

  createMemory(content: string) {
    return this.request<BackendMemory>('/api/v1/memories', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content }),
    });
  }

  updateMemory(memoryId: string, content: string) {
    return this.request(`/api/v1/memories/${memoryId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content }),
    });
  }

  deleteMemory(memoryId: string) {
    return this.request(`/api/v1/memories/${memoryId}`, { method: 'DELETE' });
  }

  listLedger() {
    return this.request<BackendLedgerItem[]>('/api/v1/credits/ledger');
  }
}

export const veyloApi = new VeyloApiClient();
