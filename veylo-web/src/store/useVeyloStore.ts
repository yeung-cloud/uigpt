import type { ServiceOptions } from '../types/commerce';
import { create } from 'zustand';
import {
  veyloApi,
  type BackendApproval,
  type BackendAsset,
  type BackendAssetVersion,
  type BackendAutomation,
  type BackendCanvasDetail,
  type BackendCanvasSummary,
  type BackendConversation,
  type BackendLedgerItem,
  type BackendMcpServer,
  type BackendMemory,
  type BackendMessage,
  type BackendModelOption,
  type BackendRun,
  type BackendUser,
  type BackendVideoProjectDetail,
  type BackendVideoProjectSummary,
} from '../lib/apiClient';
import { extractRunDeliverableVersionIds } from '../features/chat/runSteps';
import type { ThemeMode, WorkspaceTab } from '../types/veylo';

let authSessionSeq = 0;
let conversationSwitchSeq = 0;
let conversationListSeq = 0;
let activeStreamController: AbortController | null = null;
let imageStudioRunSeq = 0;
let imageStudioStreamController: AbortController | null = null;

const LAST_CONVERSATION_KEY_PREFIX = 'veylo_last_conversation_id:';

function getLastConversationStorageKey(userId: string): string {
  return `${LAST_CONVERSATION_KEY_PREFIX}${userId}`;
}

function readStoredConversationId(userId: string | null | undefined): string | null {
  if (!userId) return null;
  try {
    const storage = globalThis.localStorage;
    if (!storage) return null;
    const value = storage.getItem(getLastConversationStorageKey(userId));
    return value && value.trim() ? value : null;
  } catch {
    return null;
  }
}

function writeStoredConversationId(userId: string | null | undefined, conversationId: string | null): void {
  if (!userId) return;
  try {
    const storage = globalThis.localStorage;
    if (!storage) return;
    const key = getLastConversationStorageKey(userId);
    if (!conversationId) {
      storage.removeItem(key);
    } else {
      storage.setItem(key, conversationId);
    }
  } catch {
    // ignore storage errors
  }
}

function clearStoredConversationId(userId: string | null | undefined): void {
  writeStoredConversationId(userId, null);
}

function abortActiveChatStream() {
  if (activeStreamController) {
    activeStreamController.abort();
    activeStreamController = null;
  }
}

function abortImageStudioStream() {
  if (imageStudioStreamController) {
    imageStudioStreamController.abort();
    imageStudioStreamController = null;
  }
}

function isAbortError(err: unknown): boolean {
  return err instanceof Error && err.name === 'AbortError';
}

function mergePendingApprovals(run: BackendRun, pending?: BackendApproval[]): BackendRun {
  if (!pending || pending.length === 0) return run;
  const existingIds = new Set(run.approvals.map((a) => a.id));
  const merged = [...run.approvals];
  for (const appr of pending) {
    if (!existingIds.has(appr.id)) {
      merged.push(appr);
    }
  }
  return { ...run, approvals: merged };
}

function appendUniqueRunEvent(
  run: BackendRun,
  ev: { seq: number; type: string; payload: Record<string, unknown> }
): BackendRun {
  const nextSeq = Math.max(run.last_seq, ev.seq);
  if (run.events.some((e) => e.seq === ev.seq)) {
    return nextSeq === run.last_seq ? run : { ...run, last_seq: nextSeq };
  }
  return {
    ...run,
    last_seq: nextSeq,
    events: [...run.events, ev],
  };
}

interface VeyloState {
  // UI shell
  activeTab: WorkspaceTab;
  previousTab: WorkspaceTab;
  theme: ThemeMode;
  toastMessage: string | null;
  errorMessage: string | null;

  // Auth & Bootstrapped backend data
  authLoading: boolean;
  user: BackendUser | null;
  services: ServiceOptions | null;
  servicesBusy: boolean;
  serviceUncertain: boolean;
  refreshServices: (change?: () => Promise<unknown>) => Promise<void>;
  refreshBalance: () => Promise<void>;
  models: BackendModelOption[];
  selectedModelId: string;

  // Conversations & Active Run
  conversations: BackendConversation[];
  activeConversationId: string | null;
  messages: BackendMessage[];
  activeRun: BackendRun | null;
  activeRunRestoreError: string | null;
  isSendingChat: boolean;
  submittingApprovalIds: string[];
  chatDraftVersionIds: string[];
  chatDraftResetSeq: number;

  // Assets
  assets: BackendAsset[];
  assetVersionsByAssetId: Record<string, BackendAssetVersion[]>;

  // Image Studio Canvases & Studio Image Generation Run
  canvases: BackendCanvasSummary[];
  activeCanvas: BackendCanvasDetail | null;
  imageStudioRun: BackendRun | null;
  imageStudioResultVersionIds: string[];

  // Video Projects
  videoProjects: BackendVideoProjectSummary[];
  activeVideoProject: BackendVideoProjectDetail | null;

  // MCP, Automations, Memories, Credits
  mcpServers: BackendMcpServer[];
  automations: BackendAutomation[];
  memories: BackendMemory[];
  creditLedger: BackendLedgerItem[];

  // Shell actions
  setActiveTab: (tab: WorkspaceTab) => void;
  leaveSettings: () => void;
  toggleTheme: () => void;
  setSelectedModelId: (modelId: string) => void;
  showToast: (msg: string) => void;
  clearToast: () => void;
  clearError: () => void;

  // Auth & Refresh
  bootstrapSession: () => Promise<void>;
  login: (username: string, password: string) => Promise<void>;
  register: (username: string, email: string, password: string, code?: string) => Promise<void>;
  logout: () => void;
  refreshAllData: () => Promise<void>;

  // Chat / Agent Loop
  startNewConversation: () => void;
  selectConversation: (conversationId: string) => Promise<void>;
  deleteConversation: (conversationId: string) => Promise<void>;
  revokeConversationOutbound: (conversationId: string) => Promise<void>;
  attachVersionToChatDraft: (versionId: string) => void;
  removeVersionFromChatDraft: (versionId: string) => void;
  uploadAssetAndAttachToChatDraft: (
    file: File,
    kind?: string
  ) => Promise<{ asset_id: string; version_id: string; name: string } | null>;
  sendChatMessage: (goal: string) => Promise<void>;
  steerActiveRun: (content: string) => Promise<void>;
  stopActiveRun: () => Promise<void>;
  decideApproval: (
    approvalId: string,
    decision: 'approved' | 'rejected',
    approveForConversation?: boolean
  ) => Promise<void>;

  // Assets
  uploadAssetFile: (
    file: File,
    kind?: string
  ) => Promise<{ asset_id: string; version_id: string; name: string } | null>;
  loadAssetVersions: (assetId: string) => Promise<void>;

  // Canvases, Image Generation & 3D
  createCanvas: (title: string) => Promise<void>;
  selectCanvas: (canvasId: string) => Promise<void>;
  addAssetToActiveCanvas: (assetId: string, versionId: string, title: string) => Promise<void>;
  persistCanvasNodePosition: (nodeId: string, x: number, y: number) => Promise<void>;
  runSculta3DModel: (name: string, script: string) => Promise<void>;
  sendCanvasNodeToVideo: (nodeId: string, projectId: string, shotId: string) => Promise<void>;
  startImageGenerationInStudio: (prompt: string, referenceVersionId?: string | null) => Promise<void>;
  stopImageStudioRun: () => Promise<void>;
  decideImageStudioApproval: (
    approvalId: string,
    decision: 'approved' | 'rejected',
    approveForConversation?: boolean
  ) => Promise<void>;
  clearImageStudioRun: () => void;

  // Video Studio
  createVideoProject: (
    title: string,
    scriptSummary: string,
    shots: { title: string; duration_sec: number; prompt?: string; reference_asset_version_id?: string }[]
  ) => Promise<void>;
  selectVideoProject: (projectId: string) => Promise<void>;
  selectShotVersion: (shotId: string, versionId: string) => Promise<void>;
  renderActiveVideoProject: () => Promise<void>;

  // MCP, Automations, Memories
  addMcpServer: (
    name: string,
    transport: string,
    description: string,
    policy: BackendMcpServer['policy']
  ) => Promise<void>;
  updateMcpPolicy: (serverId: string, policy: BackendMcpServer['policy']) => Promise<void>;
  revokeMcpServer: (serverId: string) => Promise<void>;
  createAutomation: (name: string, instruction: string, cronOrLabel: string) => Promise<void>;
  toggleAutomation: (scheduleId: string, enabled: boolean) => Promise<void>;
  deleteAutomation: (scheduleId: string) => Promise<void>;
  triggerAutomationNow: (scheduleId: string) => Promise<void>;
  toggleMemoryEnabled: () => Promise<void>;
  addMemory: (content: string) => Promise<void>;
  updateMemory: (memoryId: string, content: string) => Promise<void>;
  deleteMemory: (memoryId: string) => Promise<void>;
}

const MAX_SSE_RECONNECTS = 2;

export const useVeyloStore = create<VeyloState>((set, get) => {
  let balanceSeq = 0;
  const sourceForTask = () => {
    const { user, services, servicesBusy } = get();
    if (!user?.commercial) return undefined;
    const source = services?.source ?? user.source;
    if (servicesBusy || get().serviceUncertain || !source) throw new Error('服务来源尚未确认，请稍后重试或在设置中刷新');
    return source;
  };

  const streamAndFinalizeChatRun = async (
    runId: string,
    initialSeq: number,
    switchSeq: number,
    authSeq: number
  ) => {
    abortActiveChatStream();
    const controller = new AbortController();
    activeStreamController = controller;
    let cursorSeq = initialSeq;
    let latestRun: BackendRun | null = null;
    let streamError: unknown = null;

    for (let attempt = 0; attempt <= MAX_SSE_RECONNECTS; attempt += 1) {
      if (
        switchSeq !== conversationSwitchSeq ||
        authSeq !== authSessionSeq ||
        controller.signal.aborted
      ) {
        return;
      }
      try {
        await veyloApi.streamRunEvents(
          runId,
          cursorSeq,
          (ev) => {
            if (
              switchSeq !== conversationSwitchSeq ||
              authSeq !== authSessionSeq ||
              controller.signal.aborted
            ) {
              return;
            }
            cursorSeq = Math.max(cursorSeq, ev.seq);
            set((s) => {
              if (!s.activeRun || s.activeRun.id !== runId) return s;
              return { activeRun: appendUniqueRunEvent(s.activeRun, ev) };
            });
          },
          controller.signal
        );
        streamError = null;
        break;
      } catch (err) {
        if (
          controller.signal.aborted ||
          switchSeq !== conversationSwitchSeq ||
          authSeq !== authSessionSeq ||
          isAbortError(err)
        ) {
          return;
        }
        streamError = err;
        try {
          latestRun = await veyloApi.getRun(runId);
        } catch {
          break;
        }
        if (
          switchSeq !== conversationSwitchSeq ||
          authSeq !== authSessionSeq ||
          controller.signal.aborted
        ) {
          return;
        }
        cursorSeq = Math.max(cursorSeq, latestRun.last_seq);
        set({ activeRun: latestRun });
        const stillRunning = latestRun.status === 'queued' || latestRun.status === 'running';
        if (stillRunning && attempt < MAX_SSE_RECONNECTS) {
          continue;
        }
        if (!stillRunning) {
          streamError = null;
        }
        break;
      }
    }

    if (activeStreamController === controller) {
      activeStreamController = null;
    }
    if (
      switchSeq !== conversationSwitchSeq ||
      authSeq !== authSessionSeq ||
      controller.signal.aborted
    ) {
      return;
    }

    try {
      const finalRun = await veyloApi.getRun(runId);
      if (switchSeq !== conversationSwitchSeq || authSeq !== authSessionSeq) return;
      const [conversations, messages, assets] = await Promise.all([
        veyloApi.listConversations().catch(() => get().conversations),
        veyloApi.getConversationMessages(finalRun.conversation_id).catch(() => get().messages),
        veyloApi.listAssets().catch(() => get().assets),
        get().refreshBalance(),
      ]);
      if (switchSeq !== conversationSwitchSeq || authSeq !== authSessionSeq) return;
      set({
        activeRun: finalRun,
        conversations,
        messages,
        assets,
        errorMessage:
          streamError && (finalRun.status === 'queued' || finalRun.status === 'running')
            ? '实时进度连接中断，刷新后可继续查看'
            : get().errorMessage,
      });
    } catch (err) {
      if (switchSeq !== conversationSwitchSeq || authSeq !== authSessionSeq) return;
      set({ errorMessage: err instanceof Error ? err.message : '获取任务结果失败' });
    }
  };

  const streamAndFinalizeStudioRun = async (
    runId: string,
    initialSeq: number,
    myStudioSeq: number,
    beforeAssetIds: Set<string>
  ) => {
    abortImageStudioStream();
    const controller = new AbortController();
    imageStudioStreamController = controller;
    let cursorSeq = initialSeq;

    for (let attempt = 0; attempt <= MAX_SSE_RECONNECTS; attempt += 1) {
      if (myStudioSeq !== imageStudioRunSeq || controller.signal.aborted) return;
      try {
        await veyloApi.streamRunEvents(
          runId,
          cursorSeq,
          (ev) => {
            if (myStudioSeq !== imageStudioRunSeq || controller.signal.aborted) return;
            cursorSeq = Math.max(cursorSeq, ev.seq);
            set((s) => {
              if (!s.imageStudioRun || s.imageStudioRun.id !== runId) return s;
              return { imageStudioRun: appendUniqueRunEvent(s.imageStudioRun, ev) };
            });
          },
          controller.signal
        );
        break;
      } catch (err) {
        if (controller.signal.aborted || myStudioSeq !== imageStudioRunSeq || isAbortError(err)) {
          return;
        }
        try {
          const checkRun = await veyloApi.getRun(runId);
          if (myStudioSeq !== imageStudioRunSeq) return;
          cursorSeq = Math.max(cursorSeq, checkRun.last_seq);
          set({ imageStudioRun: checkRun });
          if (
            (checkRun.status === 'queued' || checkRun.status === 'running') &&
            attempt < MAX_SSE_RECONNECTS
          ) {
            continue;
          }
        } catch {
          // ignore
        }
        break;
      }
    }

    if (imageStudioStreamController === controller) {
      imageStudioStreamController = null;
    }
    if (myStudioSeq !== imageStudioRunSeq || controller.signal.aborted) return;

    try {
      const finalRun = await veyloApi.getRun(runId);
      if (myStudioSeq !== imageStudioRunSeq) return;
      const [conversations, assets] = await Promise.all([
        veyloApi.listConversations().catch(() => get().conversations),
        veyloApi.listAssets().catch(() => get().assets),
        get().refreshBalance(),
      ]);
      if (myStudioSeq !== imageStudioRunSeq) return;

      const eventVersionIds = extractRunDeliverableVersionIds(finalRun);
      const newImageVersionIds = assets
        .filter(
          (a) =>
            a.kind === 'image' &&
            a.selected_version_id &&
            (!beforeAssetIds.has(a.id) || eventVersionIds.includes(a.selected_version_id))
        )
        .map((a) => a.selected_version_id as string);

      const mergedVersions = Array.from(new Set([...eventVersionIds, ...newImageVersionIds]));

      set({
        imageStudioRun: finalRun,
        imageStudioResultVersionIds: mergedVersions,
        conversations,
        assets,
      });
    } catch (err) {
      if (myStudioSeq !== imageStudioRunSeq) return;
      set({ errorMessage: err instanceof Error ? err.message : '获取生图结果失败' });
    }
  };

  return {
    activeTab: 'chat',
    previousTab: 'chat',
    theme: 'light',
    toastMessage: null,
    errorMessage: null,

    authLoading: true,
    user: null,
    services: null,
    servicesBusy: false,
    serviceUncertain: false,
    models: [],
    selectedModelId: 'auto',

    conversations: [],
    activeConversationId: null,
    messages: [],
    activeRun: null,
    activeRunRestoreError: null,
    isSendingChat: false,
    submittingApprovalIds: [],
    chatDraftVersionIds: [],
    chatDraftResetSeq: 0,

    assets: [],
    assetVersionsByAssetId: {},

    canvases: [],
    activeCanvas: null,
    imageStudioRun: null,
    imageStudioResultVersionIds: [],

    videoProjects: [],
    activeVideoProject: null,

    mcpServers: [],
    automations: [],
    memories: [],
    creditLedger: [],

    setActiveTab: (tab) =>
      set((s) => ({
        previousTab: tab === 'settings' && s.activeTab !== 'settings' && s.activeTab !== 'admin' ? s.activeTab : s.previousTab,
        activeTab: tab,
      })),
    leaveSettings: () =>
      set((s) => ({
        activeTab: s.previousTab === 'settings' ? 'chat' : s.previousTab,
      })),
    toggleTheme: () => set((s) => ({ theme: s.theme === 'light' ? 'dark' : 'light' })),
    setSelectedModelId: (modelId) => set({ selectedModelId: modelId }),
    showToast: (msg) => set({ toastMessage: msg }),
    clearToast: () => set({ toastMessage: null }),
    clearError: () => set({ errorMessage: null }),

    bootstrapSession: async () => {
      const myAuthSeq = ++authSessionSeq;
      set({ authLoading: true, errorMessage: null });
      try {
        if (!veyloApi.getToken()) {
          if (myAuthSeq !== authSessionSeq) return;
          set({ user: null, authLoading: false });
          return;
        }
        const me = await veyloApi.getMe();
        if (myAuthSeq !== authSessionSeq || !veyloApi.getToken()) return;
        set({ user: me, authLoading: false });
        await get().refreshAllData();
      } catch {
        if (myAuthSeq !== authSessionSeq) return;
        veyloApi.logout();
        set({ user: null, authLoading: false });
      }
    },

    login: async (username, password) => {
      abortActiveChatStream();
      abortImageStudioStream();
      const myAuthSeq = ++authSessionSeq;
      conversationSwitchSeq += 1;
      conversationListSeq += 1;
      imageStudioRunSeq += 1;
      set({ errorMessage: null });
      const res = await veyloApi.login(username, password);
      if (myAuthSeq !== authSessionSeq) return;
      set((s) => ({
        user: res.user,
        activeConversationId: null,
        messages: [],
        activeRun: null,
        activeRunRestoreError: null,
        isSendingChat: false,
        submittingApprovalIds: [],
        chatDraftVersionIds: [],
        chatDraftResetSeq: s.chatDraftResetSeq + 1,
        toastMessage: `欢迎回来，${res.user.username}`,
      }));
      await get().refreshAllData();
    },

    register: async (username, email, password, code) => {
      abortActiveChatStream();
      abortImageStudioStream();
      const myAuthSeq = ++authSessionSeq;
      conversationSwitchSeq += 1;
      conversationListSeq += 1;
      imageStudioRunSeq += 1;
      set({ errorMessage: null });
      const res = await veyloApi.register(username, email, password, code);
      if (myAuthSeq !== authSessionSeq) return;
      set((s) => ({
        user: res.user,
        activeConversationId: null,
        messages: [],
        activeRun: null,
        activeRunRestoreError: null,
        isSendingChat: false,
        submittingApprovalIds: [],
        chatDraftVersionIds: [],
        chatDraftResetSeq: s.chatDraftResetSeq + 1,
        toastMessage: `账号 ${res.user.username} 已创建`,
      }));
      await get().refreshAllData();
    },

    logout: () => {
      abortActiveChatStream();
      abortImageStudioStream();
      authSessionSeq += 1;
      conversationSwitchSeq += 1;
      conversationListSeq += 1;
      imageStudioRunSeq += 1;
      veyloApi.logout();
      set((s) => ({
        activeTab: 'chat',
        previousTab: 'chat',
        authLoading: false,
        user: null,
        services: null,
        servicesBusy: false,
        serviceUncertain: false,
        models: [],
        selectedModelId: 'auto',
        conversations: [],
        activeConversationId: null,
        messages: [],
        activeRun: null,
        activeRunRestoreError: null,
        isSendingChat: false,
        submittingApprovalIds: [],
        chatDraftVersionIds: [],
        chatDraftResetSeq: s.chatDraftResetSeq + 1,
        assets: [],
        assetVersionsByAssetId: {},
        canvases: [],
        activeCanvas: null,
        imageStudioRun: null,
        imageStudioResultVersionIds: [],
        videoProjects: [],
        activeVideoProject: null,
        mcpServers: [],
        automations: [],
        memories: [],
        creditLedger: [],
        errorMessage: null,
        toastMessage: '已退出登录',
      }));
    },

    refreshServices: async (change) => {
      if (!get().user?.commercial || get().servicesBusy) return;
      const session = authSessionSeq;
      set({ servicesBusy: true, errorMessage: null });
      try {
        if (change) {
          await change();
          if (session !== authSessionSeq) return;
          set({ services: null, models: [], selectedModelId: 'auto', serviceUncertain: true,
            user: { ...get().user!, source: undefined }, toastMessage: '服务设置已保存' });
        }
        const [services, models] = await Promise.all([veyloApi.services(), veyloApi.listModels()]);
        if (session !== authSessionSeq) return;
        set({ services, models, serviceUncertain: false, user: { ...get().user!, source: services.source },
          selectedModelId: models.some(model => model.id === get().selectedModelId && model.available)
            ? get().selectedModelId : 'auto' });
      } catch (err) {
        if (session !== authSessionSeq) return;
        set({ serviceUncertain: true, services: null, models: [],
          errorMessage: err instanceof Error ? err.message : '服务设置更新失败，请刷新' });
      } finally {
        if (session === authSessionSeq) set({ servicesBusy: false });
      }
    },

    refreshBalance: async () => {
      const session = authSessionSeq;
      const request = ++balanceSeq;
      try {
        const [user, creditLedger] = await Promise.all([veyloApi.getMe(), veyloApi.listLedger()]);
        if (session === authSessionSeq && request === balanceSeq) set({ user, creditLedger });
      } catch {
        if (session === authSessionSeq && request === balanceSeq) {
          set({ errorMessage: '积分信息刷新失败，请稍后刷新核对' });
        }
      }
    },

    refreshAllData: async () => {
      if (!veyloApi.getToken()) return;
      const myAuthSeq = authSessionSeq;
      const mySwitchSeq = conversationSwitchSeq;
      const myListSeq = ++conversationListSeq;
      const billingRequest = ++balanceSeq;
      const commercial = get().user?.commercial;
      if (commercial) void get().refreshServices();
      try {
        const [
          me,
          models,
          conversations,
          assets,
          canvases,
          videoProjects,
          mcpServers,
          automations,
          memories,
          creditLedger,
        ] = await Promise.all([
          veyloApi.getMe(),
          commercial ? [] : veyloApi.listModels(),
          veyloApi.listConversations(),
          veyloApi.listAssets(),
          veyloApi.listCanvases(),
          veyloApi.listVideoProjects(),
          veyloApi.listMcpServers(),
          veyloApi.listAutomations(),
          veyloApi.listMemories(),
          veyloApi.listLedger(),
        ]);

        if (myAuthSeq !== authSessionSeq || !veyloApi.getToken()) return;

        set((s) => ({
          user: billingRequest === balanceSeq ? me : s.user,
          models: commercial ? s.models : models,
          conversations: myListSeq === conversationListSeq ? conversations : s.conversations,
          assets,
          canvases,
          videoProjects,
          mcpServers,
          automations,
          memories,
          creditLedger: billingRequest === balanceSeq ? creditLedger : s.creditLedger,
        }));

        if (mySwitchSeq === conversationSwitchSeq) {
          const currentConvId = get().activeConversationId;
          const storedConvId = readStoredConversationId(me.id);
          const hasCurrent = Boolean(currentConvId && conversations.some((c) => c.id === currentConvId));
          const hasStored = Boolean(storedConvId && conversations.some((c) => c.id === storedConvId));
          if (storedConvId && !hasStored) {
            clearStoredConversationId(me.id);
          }
          const activeConvId = hasCurrent
            ? currentConvId
            : hasStored
              ? storedConvId
              : conversations[0]?.id ?? null;
          if (activeConvId) {
            await get().selectConversation(activeConvId);
          }
        }
        if (myAuthSeq !== authSessionSeq || !veyloApi.getToken()) return;
        if (!get().activeCanvas && canvases[0]) {
          await get().selectCanvas(canvases[0].id);
        }
        if (myAuthSeq !== authSessionSeq || !veyloApi.getToken()) return;
        if (!get().activeVideoProject && videoProjects[0]) {
          await get().selectVideoProject(videoProjects[0].id);
        }
      } catch (err) {
        if (myAuthSeq !== authSessionSeq || !veyloApi.getToken()) return;
        set({ errorMessage: err instanceof Error ? err.message : '加载工作区数据失败' });
      }
    },

    startNewConversation: () => {
      abortActiveChatStream();
      conversationSwitchSeq += 1;
      clearStoredConversationId(get().user?.id);
      set((s) => ({
        activeConversationId: null,
        messages: [],
        activeRun: null,
        activeRunRestoreError: null,
        isSendingChat: false,
        chatDraftVersionIds: [],
        chatDraftResetSeq: s.chatDraftResetSeq + 1,
        errorMessage: null,
      }));
    },

    selectConversation: async (conversationId) => {
      abortActiveChatStream();
      const myAuthSeq = authSessionSeq;
      const mySeq = ++conversationSwitchSeq;
      writeStoredConversationId(get().user?.id, conversationId);
      set((s) => ({
        activeConversationId: conversationId,
        messages: [],
        activeRun: null,
        activeRunRestoreError: null,
        isSendingChat: false,
        chatDraftVersionIds: [],
        chatDraftResetSeq: s.chatDraftResetSeq + 1,
        errorMessage: null,
      }));

      try {
        let activeRunFailed = false;
        const [msgs, activeRunRes] = await Promise.all([
          veyloApi.getConversationMessages(conversationId),
          veyloApi.getConversationActiveRun(conversationId).catch(() => {
            activeRunFailed = true;
            return null;
          }),
        ]);
        if (mySeq !== conversationSwitchSeq || myAuthSeq !== authSessionSeq) return;

        const restoredRun =
          activeRunRes?.has_active_run && activeRunRes.run
            ? mergePendingApprovals(activeRunRes.run, activeRunRes.pending_approvals)
            : null;
        const restoreError = activeRunFailed ? '恢复进行中的任务状态失败，请点击重试' : null;

        set({
          activeConversationId: conversationId,
          messages: msgs,
          activeRun: restoredRun,
          activeRunRestoreError: restoreError,
          errorMessage: restoreError,
        });

        if (restoredRun && (restoredRun.status === 'queued' || restoredRun.status === 'running')) {
          void streamAndFinalizeChatRun(restoredRun.id, restoredRun.last_seq, mySeq, myAuthSeq);
        }
      } catch (err) {
        if (mySeq !== conversationSwitchSeq || myAuthSeq !== authSessionSeq) return;
        set({ errorMessage: err instanceof Error ? err.message : '加载会话内容失败' });
      }
    },

    deleteConversation: async (conversationId) => {
      const myAuthSeq = authSessionSeq;
      const deletingCurrent = get().activeConversationId === conversationId;
      const mySwitchSeq = deletingCurrent ? ++conversationSwitchSeq : conversationSwitchSeq;
      if (deletingCurrent) {
        abortActiveChatStream();
      }
      await veyloApi.deleteConversation(conversationId);
      if (myAuthSeq !== authSessionSeq) return;
      const userId = get().user?.id;
      if (readStoredConversationId(userId) === conversationId) {
        clearStoredConversationId(userId);
      }
      const myListSeq = ++conversationListSeq;
      const conversations = await veyloApi.listConversations();
      if (myAuthSeq !== authSessionSeq) return;

      const stillDeletingCurrent =
        deletingCurrent &&
        mySwitchSeq === conversationSwitchSeq &&
        get().activeConversationId === conversationId;
      const nextConversations =
        myListSeq === conversationListSeq
          ? conversations
          : get().conversations.filter((c) => c.id !== conversationId);
      const nextId = stillDeletingCurrent ? nextConversations[0]?.id ?? null : get().activeConversationId;

      set((s) => ({
        conversations:
          myListSeq === conversationListSeq
            ? conversations
            : s.conversations.filter((c) => c.id !== conversationId),
        ...(stillDeletingCurrent
          ? {
              activeConversationId: nextId,
              messages: [],
              activeRun: null,
              activeRunRestoreError: null,
              isSendingChat: false,
              chatDraftVersionIds: [],
              chatDraftResetSeq: s.chatDraftResetSeq + 1,
            }
          : {}),
        toastMessage: '已删除会话',
      }));
      if (stillDeletingCurrent && nextId && mySwitchSeq === conversationSwitchSeq) {
        await get().selectConversation(nextId);
      }
    },

    revokeConversationOutbound: async (conversationId) => {
      set({ errorMessage: null });
      try {
        await veyloApi.revokeConversationOutbound(conversationId);
        set((s) => ({
          conversations: s.conversations.map((c) =>
            c.id === conversationId ? { ...c, private_data_approved: false } : c
          ),
          toastMessage: '已撤销本会话的资料授权',
        }));
      } catch (err) {
        set({ errorMessage: err instanceof Error ? err.message : '撤销资料授权失败' });
      }
    },

    attachVersionToChatDraft: (versionId) =>
      set((s) => ({
        chatDraftVersionIds: s.chatDraftVersionIds.includes(versionId)
          ? s.chatDraftVersionIds
          : [...s.chatDraftVersionIds, versionId],
      })),

    removeVersionFromChatDraft: (versionId) =>
      set((s) => ({
        chatDraftVersionIds: s.chatDraftVersionIds.filter((v) => v !== versionId),
      })),

    uploadAssetAndAttachToChatDraft: async (file, kind = 'document') => {
      const myAuthSeq = authSessionSeq;
      const mySwitchSeq = conversationSwitchSeq;
      const uploaded = await get().uploadAssetFile(file, kind);
      if (!uploaded) return null;
      if (myAuthSeq !== authSessionSeq) return null;
      if (mySwitchSeq !== conversationSwitchSeq) return uploaded;
      get().attachVersionToChatDraft(uploaded.version_id);
      return uploaded;
    },

    sendChatMessage: async (goal) => {
      const trimmed = goal.trim();
      if (!trimmed) return;
      const {
        activeConversationId,
        selectedModelId,
        chatDraftVersionIds,
        activeRun,
        isSendingChat,
        submittingApprovalIds,
      } = get();
      const hasActiveOrPendingRun =
        activeRun?.status === 'queued' ||
        activeRun?.status === 'running' ||
        activeRun?.status === 'waiting_approval' ||
        Boolean(activeRun?.approvals.some((a) => a.status === 'pending'));
      if (isSendingChat || hasActiveOrPendingRun || submittingApprovalIds.length > 0) {
        return;
      }

      set({ errorMessage: null, activeRunRestoreError: null, isSendingChat: true });

      const myAuthSeq = authSessionSeq;
      const mySeq = ++conversationSwitchSeq;
      try {
        const created = await veyloApi.createRun({
          goal: trimmed,
          conversation_id: activeConversationId,
          source: sourceForTask(),
          model_preference: selectedModelId,
          attached_version_ids: chatDraftVersionIds,
          background: true,
        });

        if (mySeq !== conversationSwitchSeq || myAuthSeq !== authSessionSeq) {
          return;
        }

        writeStoredConversationId(get().user?.id, created.conversation_id);
        set({
          activeConversationId: created.conversation_id,
          activeRun: created,
          chatDraftVersionIds: [],
          isSendingChat: false,
        });

        await streamAndFinalizeChatRun(created.id, created.last_seq, mySeq, myAuthSeq);
      } catch (err) {
        if (mySeq !== conversationSwitchSeq || myAuthSeq !== authSessionSeq) return;
        set({
          isSendingChat: false,
          ...(isAbortError(err)
            ? {}
            : { errorMessage: err instanceof Error ? err.message : '发送消息失败' }),
        });
      }
    },

    steerActiveRun: async (content) => {
      const run = get().activeRun;
      if (!run || !content.trim()) return;
      await veyloApi.steerRun(run.id, content.trim());
      set({ toastMessage: '已发送补充说明' });
    },

    stopActiveRun: async () => {
      const run = get().activeRun;
      if (!run) return;
      const myAuthSeq = authSessionSeq;
      const mySeq = conversationSwitchSeq;
      const targetRunId = run.id;
      await veyloApi.cancelRun(targetRunId);
      const updated = await veyloApi.getRun(targetRunId);
      if (
        myAuthSeq !== authSessionSeq ||
        mySeq !== conversationSwitchSeq ||
        get().activeRun?.id !== targetRunId
      ) {
        return;
      }
      set({ activeRun: updated, toastMessage: '已停止当前任务' });
    },

    decideApproval: async (approvalId, decision, approveForConversation = false) => {
      if (get().submittingApprovalIds.includes(approvalId)) {
        return;
      }
      const myAuthSeq = authSessionSeq;
      const mySeq = conversationSwitchSeq;
      const initialRunId = get().activeRun?.id ?? null;
      const targetApproval = get().activeRun?.approvals.find((a) => a.id === approvalId);

      set((s) => ({
        errorMessage: null,
        submittingApprovalIds: s.submittingApprovalIds.includes(approvalId)
          ? s.submittingApprovalIds
          : [...s.submittingApprovalIds, approvalId],
      }));

      try {
        const updated = await veyloApi.decideApproval(approvalId, decision, approveForConversation);
        const currentRunAfterDecide = get().activeRun?.id ?? null;
        if (
          myAuthSeq !== authSessionSeq ||
          mySeq !== conversationSwitchSeq ||
          (initialRunId !== null && currentRunAfterDecide !== initialRunId) ||
          (currentRunAfterDecide !== null && currentRunAfterDecide !== updated.id)
        ) {
          return;
        }
        const [conversations, messages, assets] = await Promise.all([
          veyloApi.listConversations().catch(() => get().conversations),
          veyloApi.getConversationMessages(updated.conversation_id),
          veyloApi.listAssets(),
          get().refreshBalance(),
        ]);
        const currentRunAfterLoad = get().activeRun?.id ?? null;
        if (
          myAuthSeq !== authSessionSeq ||
          mySeq !== conversationSwitchSeq ||
          (initialRunId !== null && currentRunAfterLoad !== initialRunId) ||
          (currentRunAfterLoad !== null && currentRunAfterLoad !== updated.id)
        ) {
          return;
        }
        const resolvedApproval =
          updated.approvals.find((a) => a.id === approvalId) ?? targetApproval;
        const isToolApproval = resolvedApproval
          ? resolvedApproval.approval_type !== 'private_data_outbound'
          : updated.status === 'queued' || updated.status === 'running';

        set({
          activeRun: updated,
          conversations,
          messages,
          assets,
          toastMessage:
            decision === 'approved'
              ? '已同意并继续执行'
              : isToolApproval
                ? '已拒绝该操作'
                : '已拒绝，未继续执行',
        });
        if (updated.status === 'queued' || updated.status === 'running') {
          void streamAndFinalizeChatRun(updated.id, updated.last_seq, mySeq, myAuthSeq);
        }
      } catch (err) {
        const currentRunOnError = get().activeRun?.id ?? null;
        if (
          myAuthSeq === authSessionSeq &&
          mySeq === conversationSwitchSeq &&
          (initialRunId === null ? currentRunOnError === null : currentRunOnError === initialRunId)
        ) {
          set({ errorMessage: err instanceof Error ? err.message : '处理授权确认失败' });
        }
      } finally {
        set((s) => ({
          submittingApprovalIds: s.submittingApprovalIds.filter((id) => id !== approvalId),
        }));
      }
    },

    uploadAssetFile: async (file, kind = 'document') => {
      const myAuthSeq = authSessionSeq;
      set({ errorMessage: null });
      try {
        const uploaded = await veyloApi.uploadAsset(file, kind);
        if (myAuthSeq !== authSessionSeq) return null;
        const assets = await veyloApi.listAssets();
        if (myAuthSeq !== authSessionSeq) return null;
        set({ assets, toastMessage: `已上传 ${uploaded.name}` });
        return uploaded;
      } catch (err) {
        if (myAuthSeq !== authSessionSeq) return null;
        set({ errorMessage: err instanceof Error ? err.message : '上传文件失败' });
        return null;
      }
    },

    loadAssetVersions: async (assetId) => {
      const versions = await veyloApi.listAssetVersions(assetId);
      set((s) => ({
        assetVersionsByAssetId: { ...s.assetVersionsByAssetId, [assetId]: versions },
      }));
    },

    createCanvas: async (title) => {
      const created = await veyloApi.createCanvas(title);
      const canvases = await veyloApi.listCanvases();
      const detail = await veyloApi.getCanvas(created.id);
      set({ canvases, activeCanvas: detail, toastMessage: `已新建画布：${title}` });
    },

    selectCanvas: async (canvasId) => {
      const myAuthSeq = authSessionSeq;
      const detail = await veyloApi.getCanvas(canvasId);
      if (myAuthSeq !== authSessionSeq) return;
      set({ activeCanvas: detail });
    },

    addAssetToActiveCanvas: async (assetId, versionId, title) => {
      let canvas = get().activeCanvas;
      if (!canvas) {
        const created = await veyloApi.createCanvas('默认画布');
        canvas = await veyloApi.getCanvas(created.id);
      }
      await veyloApi.addSourceNode(canvas.id, {
        asset_id: assetId,
        asset_version_id: versionId,
        title,
        x: 64 + (canvas.nodes.length % 4) * 280,
        y: 64 + Math.floor(canvas.nodes.length / 4) * 240,
      });
      const detail = await veyloApi.getCanvas(canvas.id);
      const canvases = await veyloApi.listCanvases();
      set({ canvases, activeCanvas: detail, toastMessage: `已将「${title}」放入画布` });
    },

    persistCanvasNodePosition: async (nodeId, x, y) => {
      const canvas = get().activeCanvas;
      if (!canvas) return;
      set({
        activeCanvas: {
          ...canvas,
          nodes: canvas.nodes.map((n) => (n.id === nodeId ? { ...n, x, y } : n)),
        },
      });
      await veyloApi.moveCanvasNode(canvas.id, nodeId, x, y);
    },

    runSculta3DModel: async (name, script) => {
      set({ errorMessage: null });
      try {
        const res = await veyloApi.scultaModel(name, script);
        if (get().user?.commercial) void get().refreshBalance();
        const assets = await veyloApi.listAssets();
        set({ assets, toastMessage: `已导出 3D 模型：${res.name}` });
        if (get().activeCanvas) {
          await get().addAssetToActiveCanvas(res.asset_id, res.version_id, res.name);
        }
      } catch (err) {
        set({ errorMessage: err instanceof Error ? err.message : '生成 3D 模型失败' });
      }
    },

    sendCanvasNodeToVideo: async (nodeId, projectId, shotId) => {
      const canvas = get().activeCanvas;
      if (!canvas) return;
      await veyloApi.sendNodeToVideo(canvas.id, nodeId, projectId, shotId);
      const proj = await veyloApi.getVideoProject(projectId);
      set({
        activeVideoProject: proj,
        activeTab: 'video-studio',
        toastMessage: '已将所选图片送入视频分镜',
      });
    },

    startImageGenerationInStudio: async (prompt, referenceVersionId = null) => {
      const trimmed = prompt.trim();
      if (!trimmed) return;
      set({ errorMessage: null });
      abortImageStudioStream();
      const myStudioSeq = ++imageStudioRunSeq;
      const beforeAssetIds = new Set(get().assets.map((a) => a.id));
      const { selectedModelId } = get();

      const goal = referenceVersionId
        ? `请参考所附图片生成新图片：${trimmed}`
        : `请根据以下描述生成图片：${trimmed}`;

      try {
        const created = await veyloApi.createRun({
          goal,
          conversation_id: null,
          source: sourceForTask(),
          model_preference: selectedModelId,
          attached_version_ids: referenceVersionId ? [referenceVersionId] : [],
          requires_vision: Boolean(referenceVersionId),
          background: true,
        });
        if (myStudioSeq !== imageStudioRunSeq) return;
        set({ imageStudioRun: created, imageStudioResultVersionIds: [] });
        await streamAndFinalizeStudioRun(created.id, created.last_seq, myStudioSeq, beforeAssetIds);
      } catch (err) {
        if (myStudioSeq !== imageStudioRunSeq || isAbortError(err)) return;
        set({ errorMessage: err instanceof Error ? err.message : '发起图片生成失败' });
      }
    },

    stopImageStudioRun: async () => {
      const run = get().imageStudioRun;
      if (!run) return;
      const myStudioSeq = imageStudioRunSeq;
      const targetRunId = run.id;
      await veyloApi.cancelRun(targetRunId);
      const updated = await veyloApi.getRun(targetRunId);
      if (myStudioSeq !== imageStudioRunSeq || get().imageStudioRun?.id !== targetRunId) {
        return;
      }
      set({ imageStudioRun: updated, toastMessage: '已停止生图任务' });
    },

    decideImageStudioApproval: async (approvalId, decision, approveForConversation = false) => {
      set({ errorMessage: null });
      const myStudioSeq = imageStudioRunSeq;
      const beforeAssetIds = new Set(get().assets.map((a) => a.id));
      try {
        const updated = await veyloApi.decideApproval(approvalId, decision, approveForConversation);
        if (myStudioSeq !== imageStudioRunSeq) return;
        const [conversations, assets] = await Promise.all([
          veyloApi.listConversations().catch(() => get().conversations),
          veyloApi.listAssets().catch(() => get().assets),
          get().refreshBalance(),
        ]);
        if (myStudioSeq !== imageStudioRunSeq) return;

        const eventVersionIds = extractRunDeliverableVersionIds(updated);
        const newImageVersionIds = assets
          .filter(
            (a) =>
              a.kind === 'image' &&
              a.selected_version_id &&
              (!beforeAssetIds.has(a.id) || eventVersionIds.includes(a.selected_version_id))
          )
          .map((a) => a.selected_version_id as string);

        set({
          imageStudioRun: updated,
          imageStudioResultVersionIds: Array.from(
            new Set([...get().imageStudioResultVersionIds, ...eventVersionIds, ...newImageVersionIds])
          ),
          conversations,
          assets,
          toastMessage: decision === 'approved' ? '已同意并继续生成' : '已拒绝，未继续生成',
        });

        if (updated.status === 'queued' || updated.status === 'running') {
          void streamAndFinalizeStudioRun(updated.id, updated.last_seq, myStudioSeq, beforeAssetIds);
        }
      } catch (err) {
        set({ errorMessage: err instanceof Error ? err.message : '处理授权确认失败' });
      }
    },

    clearImageStudioRun: () => {
      abortImageStudioStream();
      imageStudioRunSeq += 1;
      set({ imageStudioRun: null, imageStudioResultVersionIds: [] });
    },

    createVideoProject: async (title, scriptSummary, shots) => {
      const created = await veyloApi.createVideoProject(title, scriptSummary, shots);
      const videoProjects = await veyloApi.listVideoProjects();
      const detail = await veyloApi.getVideoProject(created.id);
      set({ videoProjects, activeVideoProject: detail, toastMessage: `已保存视频项目：${title}` });
    },

    selectVideoProject: async (projectId) => {
      const myAuthSeq = authSessionSeq;
      const detail = await veyloApi.getVideoProject(projectId);
      if (myAuthSeq !== authSessionSeq) return;
      set({ activeVideoProject: detail });
    },

    selectShotVersion: async (shotId, versionId) => {
      const proj = get().activeVideoProject;
      if (!proj) return;
      await veyloApi.selectShotVersion(proj.id, shotId, versionId);
      const detail = await veyloApi.getVideoProject(proj.id);
      set({ activeVideoProject: detail, toastMessage: '已更新并锁定该分镜素材' });
    },

    renderActiveVideoProject: async () => {
      const proj = get().activeVideoProject;
      if (!proj) return;
      set({ errorMessage: null });
      try {
        await veyloApi.renderVideoProject(proj.id);
        if (get().user?.commercial) void get().refreshBalance();
        const [detail, assets] = await Promise.all([
          veyloApi.getVideoProject(proj.id),
          veyloApi.listAssets(),
        ]);
        set({ activeVideoProject: detail, assets, toastMessage: '视频成片已合成并保存到资料空间' });
      } catch (err) {
        set({ errorMessage: err instanceof Error ? err.message : '视频合成失败' });
      }
    },

    addMcpServer: async (name, transport, description, policy) => {
      set({ errorMessage: null });
      try {
        await veyloApi.addMcpServer(name, transport, description, policy);
        const mcpServers = await veyloApi.listMcpServers();
        set({ mcpServers, toastMessage: `已添加工具扩展：${name}` });
      } catch (err) {
        set({ errorMessage: err instanceof Error ? err.message : '添加工具扩展失败' });
      }
    },

    updateMcpPolicy: async (serverId, policy) => {
      await veyloApi.updateMcpPolicy(serverId, policy);
      const mcpServers = await veyloApi.listMcpServers();
      set({ mcpServers, toastMessage: '已更新使用权限设置' });
    },

    revokeMcpServer: async (serverId) => {
      await veyloApi.revokeMcpServer(serverId);
      const mcpServers = await veyloApi.listMcpServers();
      set({ mcpServers, toastMessage: '已停用该工具扩展' });
    },

    createAutomation: async (name, instruction, cronOrLabel) => {
      await veyloApi.createAutomation(name, instruction, cronOrLabel, undefined, sourceForTask());
      const automations = await veyloApi.listAutomations();
      set({ automations, toastMessage: `已创建定时任务：${name}` });
    },

    toggleAutomation: async (scheduleId, enabled) => {
      await veyloApi.toggleAutomation(scheduleId, enabled);
      const automations = await veyloApi.listAutomations();
      set({ automations, toastMessage: enabled ? '已恢复定时任务' : '已暂停定时任务' });
    },

    deleteAutomation: async (scheduleId) => {
      await veyloApi.deleteAutomation(scheduleId);
      const automations = await veyloApi.listAutomations();
      set({ automations, toastMessage: '已删除定时任务' });
    },

    triggerAutomationNow: async (scheduleId) => {
      const session = authSessionSeq;
      set({ errorMessage: null, toastMessage: null });
      try {
        const res = await veyloApi.triggerAutomation(scheduleId, new Date().toISOString());
        if (session !== authSessionSeq) return;
        const [assets] = await Promise.all([
          veyloApi.listAssets().catch(() => get().assets),
          get().refreshBalance(),
        ]);
        if (session !== authSessionSeq) return;
        const status: Record<string, string> = {
          completed: '定时任务已执行完成', failed: '定时任务执行失败', cancelled: '定时任务已取消',
          queued: '定时任务已排队', running: '定时任务执行中',
        };
        const message = [res.is_duplicate && '当前时段已触发', status[res.status] ?? '定时任务未完成', res.summary]
          .filter(Boolean).join(' · ');
        if (['completed', 'running', 'queued'].includes(res.status)) {
          set({ assets, toastMessage: message });
        } else {
          set({ assets, errorMessage: message });
        }
      } catch (err) {
        if (session !== authSessionSeq) return;
        await get().refreshBalance();
        if (session === authSessionSeq) set({ errorMessage: err instanceof Error ? err.message : '执行定时任务失败' });
      }
    },

    toggleMemoryEnabled: async () => {
      const user = get().user;
      if (!user) return;
      const session = authSessionSeq;
      const res = await veyloApi.toggleMemory(!user.memory_enabled);
      if (session !== authSessionSeq) return;
      set({
        user: { ...get().user!, memory_enabled: res.memory_enabled },
        toastMessage: res.memory_enabled ? '已开启长期记忆' : '已关闭长期记忆',
      });
    },

    addMemory: async (content) => {
      if (!content.trim()) return;
      await veyloApi.createMemory(content.trim());
      const memories = await veyloApi.listMemories();
      set({ memories, toastMessage: '已保存个人偏好记忆' });
    },

    updateMemory: async (memoryId, content) => {
      await veyloApi.updateMemory(memoryId, content);
      const memories = await veyloApi.listMemories();
      set({ memories, toastMessage: '已更新记忆内容' });
    },

    deleteMemory: async (memoryId) => {
      await veyloApi.deleteMemory(memoryId);
      const memories = await veyloApi.listMemories();
      set({ memories, toastMessage: '已删除记忆' });
    },
  };
});
