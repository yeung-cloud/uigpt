export type WorkspaceTab =
  | 'chat'
  | 'image-studio'
  | 'video-studio'
  | 'space'
  | 'mcp'
  | 'automations'
  | 'admin'
  | 'settings';

export type ThemeMode = 'light' | 'dark';

export type VisualPreset =
  | 'aero-base'
  | 'aero-studio'
  | 'aero-noir'
  | 'aero-variant-warm'
  | 'aero-3d'
  | 'q3-chart'
  | 'shot-1'
  | 'shot-2'
  | 'shot-3-v1'
  | 'shot-3-late'
  | 'shot-3-regen'
  | 'shot-4';

export type AssetKind = 'image' | 'video' | 'model3d' | 'document' | 'spreadsheet' | 'presentation';

export interface AssetVersion {
  id: string;
  versionLabel: string;
  createdAt: string;
  source: string;
  visualPreset?: VisualPreset;
  summary: string;
  parentVersionId?: string;
}

export interface AssetItem {
  id: string;
  name: string;
  kind: AssetKind;
  projectId: string;
  sizeLabel: string;
  selectedVersionId: string;
  versions: AssetVersion[];
  usedBy: string[];
  tags: string[];
}

export interface CanvasNode {
  id: string;
  title: string;
  nodeType: 'source' | 'variant' | 'edit' | 'model3d';
  assetId: string;
  assetVersionId: string;
  visualPreset: VisualPreset;
  x: number;
  y: number;
  width: number;
  height: number;
  prompt?: string;
  params: {
    aspectRatio: string;
    style: string;
    seed: number;
  };
}

export interface CanvasEdge {
  id: string;
  fromNodeId: string;
  toNodeId: string;
  label: string;
}

export interface ShotCandidate {
  versionId: string;
  label: string;
  visualPreset: VisualPreset;
  createdAt: string;
  sourceNote: string;
  isLateArrival?: boolean;
}

export interface VideoShot {
  id: string;
  index: number;
  title: string;
  durationSec: number;
  cameraMove: string;
  prompt: string;
  referenceAssetVersionId?: string;
  selectedVersionId: string;
  lockedByUser: boolean;
  status: 'ready' | 'generating';
  candidates: ShotCandidate[];
}

export type ApprovalStatus = 'pending' | 'approved' | 'rejected';

export interface ApprovalCardData {
  id: string;
  title: string;
  toolName: string;
  receiver: string;
  estimatedCredits: number;
  involvedAssets: string[];
  reason: string;
  status: ApprovalStatus;
  decidedAt?: string;
}

export interface AgentStep {
  id: string;
  title: string;
  tool: string;
  status: 'done' | 'running' | 'blocked' | 'cancelled';
  durationLabel: string;
  detail: string;
  sources?: { title: string; domain: string }[];
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'system-error';
  content: string;
  timestamp: string;
  modelUsed?: string;
  attachedAssetIds?: string[];
  steps?: AgentStep[];
  approval?: ApprovalCardData;
  deliverables?: {
    assetId: string;
    versionId: string;
    label: string;
    kind: AssetKind;
    visualPreset?: VisualPreset;
    actionTarget?: 'image-studio' | 'video-studio' | 'space';
  }[];
  steerNotes?: string[];
}

export interface ChatThread {
  id: string;
  title: string;
  projectId: string;
  updatedAt: string;
  runState: 'idle' | 'running' | 'waiting_approval' | 'stopped';
  messages: ChatMessage[];
}

export type McpApprovalPolicy = 'auto' | 'prompt' | 'writes' | 'approve';

export interface McpToolItem {
  name: string;
  description: string;
  readOnly: boolean;
  openWorld: boolean;
  destructive: boolean;
}

export interface McpServer {
  id: string;
  name: string;
  kind: 'builtin' | 'custom';
  transport: string;
  status: 'connected' | 'disabled' | 'error';
  policy: McpApprovalPolicy;
  description: string;
  tools: McpToolItem[];
}

export interface AutomationTask {
  id: string;
  name: string;
  instruction: string;
  scheduleLabel: string;
  timezone: string;
  enabled: boolean;
  nextRunAt: string;
  lastRunStatus: 'success' | 'partial' | 'idle';
  lastRunNote: string;
  deliverTo: string;
}

export interface MemoryItem {
  id: string;
  content: string;
  scope: 'user' | 'project';
  sourceRunId: string;
  updatedAt: string;
  externalPollutionBlocked?: boolean;
}

export interface CreditLedgerItem {
  id: string;
  idempotencyKey: string;
  action: string;
  amount: number;
  state: import('./commerce').LedgerState;
  timestamp: string;
}

export interface ModelOption {
  id: string;
  label: string;
  provider: string;
  supportsVision: boolean;
  available: boolean;
  unavailableReason?: string;
}
