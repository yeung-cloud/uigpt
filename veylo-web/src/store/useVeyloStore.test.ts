import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { veyloApi } from '../lib/apiClient';
import { useVeyloStore } from './useVeyloStore';

describe('Veylo 前端真实 API 联调 Store 测试', () => {
  afterEach(() => {
    expect(fetch).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn(() => { throw new Error('Unexpected network request'); }));
    vi.restoreAllMocks();
    try {
      globalThis.localStorage?.clear?.();
    } catch {
      // ignore
    }
    veyloApi.logout();
    useVeyloStore.setState({
      user: null,
      conversations: [],
      activeConversationId: null,
      messages: [],
      activeRun: null,
      activeRunRestoreError: null,
      isSendingChat: false,
      submittingApprovalIds: [],
      chatDraftVersionIds: [],
      chatDraftResetSeq: 0,
      activeTab: 'chat',
      previousTab: 'chat',
      assets: [],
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
      toastMessage: null,
    });
  });

  it('初始状态严格为空，不含任何演示耳机或虚构对话数据', () => {
    const s = useVeyloStore.getState();
    expect(s.user).toBeNull();
    expect(s.conversations).toEqual([]);
    expect(s.assets).toEqual([]);
    expect(s.memories).toEqual([]);
  });

  it('sendChatMessage 真实调用 createRun + streamRunEvents + getRun + 刷新会话历史', async () => {
    const createSpy = vi.spyOn(veyloApi, 'createRun').mockResolvedValue({
      id: 'run_1',
      conversation_id: 'conv_1',
      goal: '1+1等于几',
      model_preference: 'auto',
      resolved_model: null,
      status: 'queued',
      final_output: null,
      error_message: null,
      memory_polluted: false,
      last_seq: 0,
      events: [],
      tool_calls: [],
      approvals: [],
    });
    const sseSpy = vi.spyOn(veyloApi, 'streamRunEvents').mockImplementation(async (_id, _seq, onEv) => {
      onEv({ seq: 1, type: 'run.started', payload: {} });
      onEv({ seq: 2, type: 'run.completed', payload: { content: '2' } });
    });
    vi.spyOn(veyloApi, 'getRun').mockResolvedValue({
      id: 'run_1',
      conversation_id: 'conv_1',
      goal: '1+1等于几',
      model_preference: 'auto',
      resolved_model: 'gpt-4.1',
      status: 'completed',
      final_output: '2',
      error_message: null,
      memory_polluted: false,
      last_seq: 2,
      events: [
        { seq: 1, type: 'run.started', payload: {} },
        { seq: 2, type: 'run.completed', payload: { content: '2' } },
      ],
      tool_calls: [],
      approvals: [],
    });
    vi.spyOn(veyloApi, 'listConversations').mockResolvedValue([
      { id: 'conv_1', title: '1+1等于几', private_data_approved: false, updated_at: '' },
    ]);
    vi.spyOn(veyloApi, 'getConversationMessages').mockResolvedValue([
      { id: 'm1', run_id: 'run_1', role: 'user', content: '1+1等于几', tool_call_id: null, attached_version_ids: [], created_at: '' },
      { id: 'm2', run_id: 'run_1', role: 'assistant', content: '2', tool_call_id: null, attached_version_ids: [], created_at: '' },
    ]);
    vi.spyOn(veyloApi, 'getMe').mockResolvedValue({
      id: 'u1',
      username: 'alice',
      email: 'alice@test.com',
      credits: 1000,
      memory_enabled: true,
    });
    vi.spyOn(veyloApi, 'listAssets').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listLedger').mockResolvedValue([]);

    await useVeyloStore.getState().sendChatMessage('1+1等于几');

    expect(createSpy).toHaveBeenCalledWith(
      expect.objectContaining({ goal: '1+1等于几', background: true })
    );
    expect(sseSpy).toHaveBeenCalledTimes(1);
    const after = useVeyloStore.getState();
    expect(after.activeConversationId).toBe('conv_1');
    expect(after.messages).toHaveLength(2);
    expect(after.messages[1].content).toBe('2');
  });

  it('decideApproval 真实调用后端审批接口并更新余额与状态', async () => {
    vi.spyOn(veyloApi, 'listConversations').mockResolvedValue([]);
    const decideSpy = vi.spyOn(veyloApi, 'decideApproval').mockResolvedValue({
      id: 'run_2',
      conversation_id: 'conv_1',
      goal: '分析表格',
      model_preference: 'auto',
      resolved_model: null,
      status: 'cancelled',
      final_output: null,
      error_message: '用户已拒绝',
      memory_polluted: false,
      last_seq: 2,
      events: [],
      tool_calls: [],
      approvals: [],
    });
    vi.spyOn(veyloApi, 'getConversationMessages').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'getMe').mockResolvedValue({
      id: 'u1',
      username: 'alice',
      email: 'alice@test.com',
      credits: 1000,
      memory_enabled: true,
    });
    vi.spyOn(veyloApi, 'listAssets').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listLedger').mockResolvedValue([]);

    await useVeyloStore.getState().decideApproval('appr_1', 'rejected', false);
    expect(decideSpy).toHaveBeenCalledWith('appr_1', 'rejected', false);
    expect(useVeyloStore.getState().activeRun?.status).toBe('cancelled');
  });

  it('会话切换防竞争：慢速旧会话结果不得覆盖后切换的新会话，且跨会话附件清空', async () => {
    useVeyloStore.setState({ chatDraftVersionIds: ['ver_leak_1'] });

    let resolveA!: (value: any) => void;
    const msgA = new Promise<any>((r) => {
      resolveA = r;
    });

    vi.spyOn(veyloApi, 'getConversationMessages').mockImplementation((cid) => {
      if (cid === 'conv_a') return msgA;
      return Promise.resolve([
        { id: 'mb1', run_id: null, role: 'user', content: '来自会话 B', tool_call_id: null, attached_version_ids: [], created_at: '' },
      ]);
    });
    vi.spyOn(veyloApi, 'getConversationActiveRun').mockResolvedValue({
      conversation_id: 'conv_b',
      has_active_run: false,
      run: null,
      pending_approvals: [],
    });

    const pA = useVeyloStore.getState().selectConversation('conv_a');
    expect(useVeyloStore.getState().chatDraftVersionIds).toEqual([]);

    const pB = useVeyloStore.getState().selectConversation('conv_b');
    await pB;

    resolveA([
      { id: 'ma1', run_id: null, role: 'user', content: '来自慢速会话 A', tool_call_id: null, attached_version_ids: [], created_at: '' },
    ]);
    await pA;

    const state = useVeyloStore.getState();
    expect(state.activeConversationId).toBe('conv_b');
    expect(state.messages).toHaveLength(1);
    expect(state.messages[0].content).toBe('来自会话 B');
    expect(state.chatDraftVersionIds).toEqual([]);
  });

  it('切换会话或刷新时调用 active-run，从已有序号恢复 SSE 并去重事件', async () => {
    vi.spyOn(veyloApi, 'getConversationMessages').mockResolvedValue([
      { id: 'm1', run_id: 'run_resume', role: 'user', content: '继续分析', tool_call_id: null, attached_version_ids: [], created_at: '' },
    ]);
    const activeRunSpy = vi.spyOn(veyloApi, 'getConversationActiveRun').mockResolvedValue({
      conversation_id: 'conv_active',
      has_active_run: true,
      run: {
        id: 'run_resume',
        conversation_id: 'conv_active',
        goal: '继续分析',
        model_preference: 'auto',
        resolved_model: 'gpt-4.1',
        status: 'running',
        final_output: null,
        error_message: null,
        memory_polluted: false,
        last_seq: 2,
        events: [
          { seq: 1, type: 'run.started', payload: {} },
          { seq: 2, type: 'tool.call.started', payload: { tool_name: 'web_search' } },
        ],
        tool_calls: [],
        approvals: [],
      },
      pending_approvals: [],
    });

    const sseSpy = vi.spyOn(veyloApi, 'streamRunEvents').mockImplementation(async (_id, afterSeq, onEv) => {
      expect(afterSeq).toBe(2);
      // Duplicate seq 2 should be ignored, seq 3 appended
      onEv({ seq: 2, type: 'tool.call.started', payload: { tool_name: 'web_search' } });
      onEv({ seq: 3, type: 'run.completed', payload: { content: '已完成恢复' } });
    });
    vi.spyOn(veyloApi, 'getRun').mockResolvedValue({
      id: 'run_resume',
      conversation_id: 'conv_active',
      goal: '继续分析',
      model_preference: 'auto',
      resolved_model: 'gpt-4.1',
      status: 'completed',
      final_output: '已完成恢复',
      error_message: null,
      memory_polluted: false,
      last_seq: 3,
      events: [
        { seq: 1, type: 'run.started', payload: {} },
        { seq: 2, type: 'tool.call.started', payload: { tool_name: 'web_search' } },
        { seq: 3, type: 'run.completed', payload: { content: '已完成恢复' } },
      ],
      tool_calls: [],
      approvals: [],
    });
    vi.spyOn(veyloApi, 'listConversations').mockResolvedValue([
      { id: 'conv_active', title: '继续分析', private_data_approved: false, updated_at: '' },
    ]);
    vi.spyOn(veyloApi, 'getMe').mockResolvedValue({
      id: 'u1',
      username: 'alice',
      email: 'alice@test.com',
      credits: 990,
      memory_enabled: true,
    });
    vi.spyOn(veyloApi, 'listAssets').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listLedger').mockResolvedValue([]);

    await useVeyloStore.getState().selectConversation('conv_active');
    // Allow background resumed stream microtasks to settle
    await new Promise((r) => setTimeout(r, 20));

    expect(activeRunSpy).toHaveBeenCalledWith('conv_active');
    expect(sseSpy).toHaveBeenCalledTimes(1);
    const s = useVeyloStore.getState();
    expect(s.activeRun?.id).toBe('run_resume');
    expect(s.activeRun?.status).toBe('completed');
    expect(s.activeRun?.events.map((e) => e.seq)).toEqual([1, 2, 3]);
  });

  it('恢复 waiting_approval 运行时保留待审批列表且不重复建立 SSE', async () => {
    vi.spyOn(veyloApi, 'getConversationMessages').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'getConversationActiveRun').mockResolvedValue({
      conversation_id: 'conv_wait',
      has_active_run: true,
      run: {
        id: 'run_wait',
        conversation_id: 'conv_wait',
        goal: '分析私有表格',
        model_preference: 'auto',
        resolved_model: null,
        status: 'waiting_approval',
        final_output: null,
        error_message: null,
        memory_polluted: false,
        last_seq: 1,
        events: [{ seq: 1, type: 'approval.required', payload: {} }],
        tool_calls: [],
        approvals: [],
      },
      pending_approvals: [
        {
          id: 'appr_pending_1',
          approval_type: 'private_data_outbound',
          tool_call_id: null,
          tool_name: 'llm_outbound',
          receiver: 'OpenAI',
          estimated_credits: 5,
          involved_assets: ['季度报表.xlsx'],
          status: 'pending',
          reason: '需要外发私有表格',
        },
      ],
    });
    const sseSpy = vi.spyOn(veyloApi, 'streamRunEvents');

    await useVeyloStore.getState().selectConversation('conv_wait');

    expect(sseSpy).not.toHaveBeenCalled();
    const s = useVeyloStore.getState();
    expect(s.activeRun?.status).toBe('waiting_approval');
    expect(s.activeRun?.approvals).toHaveLength(1);
    expect(s.activeRun?.approvals[0].id).toBe('appr_pending_1');
  });

  it('SSE 中断后若服务端仍在运行则从最新序号自动重连，失败则展示错误', async () => {
    vi.spyOn(veyloApi, 'createRun').mockResolvedValue({
      id: 'run_reconn',
      conversation_id: 'conv_reconn',
      goal: '长任务',
      model_preference: 'auto',
      resolved_model: null,
      status: 'running',
      final_output: null,
      error_message: null,
      memory_polluted: false,
      last_seq: 0,
      events: [],
      tool_calls: [],
      approvals: [],
    });

    let streamAttempt = 0;
    const sseSpy = vi.spyOn(veyloApi, 'streamRunEvents').mockImplementation(async (_id, afterSeq, onEv) => {
      streamAttempt += 1;
      if (streamAttempt === 1) {
        onEv({ seq: 1, type: 'run.started', payload: {} });
        throw new Error('network drop');
      }
      expect(afterSeq).toBe(1);
      onEv({ seq: 2, type: 'run.completed', payload: { content: '重连成功' } });
    });

    let getRunCount = 0;
    vi.spyOn(veyloApi, 'getRun').mockImplementation(async () => {
      getRunCount += 1;
      if (getRunCount === 1) {
        return {
          id: 'run_reconn',
          conversation_id: 'conv_reconn',
          goal: '长任务',
          model_preference: 'auto',
          resolved_model: null,
          status: 'running',
          final_output: null,
          error_message: null,
          memory_polluted: false,
          last_seq: 1,
          events: [{ seq: 1, type: 'run.started', payload: {} }],
          tool_calls: [],
          approvals: [],
        };
      }
      return {
        id: 'run_reconn',
        conversation_id: 'conv_reconn',
        goal: '长任务',
        model_preference: 'auto',
        resolved_model: 'gpt-4.1',
        status: 'completed',
        final_output: '重连成功',
        error_message: null,
        memory_polluted: false,
        last_seq: 2,
        events: [
          { seq: 1, type: 'run.started', payload: {} },
          { seq: 2, type: 'run.completed', payload: { content: '重连成功' } },
        ],
        tool_calls: [],
        approvals: [],
      };
    });
    vi.spyOn(veyloApi, 'listConversations').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'getConversationMessages').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'getMe').mockResolvedValue({
      id: 'u1',
      username: 'alice',
      email: 'alice@test.com',
      credits: 1000,
      memory_enabled: true,
    });
    vi.spyOn(veyloApi, 'listAssets').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listLedger').mockResolvedValue([]);

    await useVeyloStore.getState().sendChatMessage('长任务');
    expect(sseSpy).toHaveBeenCalledTimes(2);
    expect(useVeyloStore.getState().activeRun?.status).toBe('completed');
  });

  it('sendChatMessage 进行中切换会话时中止旧 SSE 且不污染新会话', async () => {
    let capturedSignal: AbortSignal | undefined;
    let rejectStream!: (err: Error) => void;

    vi.spyOn(veyloApi, 'createRun').mockResolvedValue({
      id: 'run_old',
      conversation_id: 'conv_old',
      goal: '旧任务',
      model_preference: 'auto',
      resolved_model: null,
      status: 'running',
      final_output: null,
      error_message: null,
      memory_polluted: false,
      last_seq: 0,
      events: [],
      tool_calls: [],
      approvals: [],
    });
    vi.spyOn(veyloApi, 'streamRunEvents').mockImplementation((_id, _seq, _onEv, signal) => {
      capturedSignal = signal;
      return new Promise((_res, rej) => {
        rejectStream = rej;
        signal?.addEventListener('abort', () => {
          const err = new Error('Aborted');
          err.name = 'AbortError';
          rej(err);
        });
      });
    });
    vi.spyOn(veyloApi, 'getConversationMessages').mockResolvedValue([
      { id: 'm_new', run_id: null, role: 'user', content: '新会话内容', tool_call_id: null, attached_version_ids: [], created_at: '' },
    ]);
    vi.spyOn(veyloApi, 'getConversationActiveRun').mockResolvedValue({
      conversation_id: 'conv_new',
      has_active_run: false,
      run: null,
      pending_approvals: [],
    });

    const sendPromise = useVeyloStore.getState().sendChatMessage('旧任务');
    await new Promise((r) => setTimeout(r, 0));

    await useVeyloStore.getState().selectConversation('conv_new');
    expect(capturedSignal?.aborted).toBe(true);
    void rejectStream;
    await sendPromise;

    const s = useVeyloStore.getState();
    expect(s.activeConversationId).toBe('conv_new');
    expect(s.activeRun).toBeNull();
    expect(s.messages[0]?.content).toBe('新会话内容');
    expect(s.errorMessage).toBeNull();
  });

  it('revokeConversationOutbound 调用后端撤销接口并同步会话状态', async () => {
    useVeyloStore.setState({
      conversations: [
        { id: 'conv_1', title: '报表分析', private_data_approved: true, updated_at: '' },
      ],
    });
    const revokeSpy = vi.spyOn(veyloApi, 'revokeConversationOutbound').mockResolvedValue({
      conversation_id: 'conv_1',
      private_data_approved: false,
    });

    await useVeyloStore.getState().revokeConversationOutbound('conv_1');
    expect(revokeSpy).toHaveBeenCalledWith('conv_1');
    expect(useVeyloStore.getState().conversations[0].private_data_approved).toBe(false);
  });

  it('不再包含抽屉状态 settingsOpen，支持独立设置页面返回原标签页', () => {
    const s = useVeyloStore.getState() as unknown as Record<string, unknown>;
    expect('settingsOpen' in s).toBe(false);
    useVeyloStore.getState().setActiveTab('image-studio');
    useVeyloStore.getState().setActiveTab('settings');
    expect(useVeyloStore.getState().activeTab).toBe('settings');
    expect(useVeyloStore.getState().previousTab).toBe('image-studio');
    useVeyloStore.getState().leaveSettings();
    expect(useVeyloStore.getState().activeTab).toBe('image-studio');
  });

  it('图片工作台通过真实 Agent 发起生图并保留审批拦截不绕过', async () => {
    const createSpy = vi.spyOn(veyloApi, 'createRun').mockResolvedValue({
      id: 'run_img_1',
      conversation_id: 'conv_img_1',
      goal: '请参考所附图片生成新图片：极简陶瓷杯',
      model_preference: 'auto',
      resolved_model: null,
      status: 'waiting_approval',
      final_output: null,
      error_message: null,
      memory_polluted: false,
      last_seq: 1,
      events: [{ seq: 1, type: 'approval.required', payload: {} }],
      tool_calls: [],
      approvals: [
        {
          id: 'appr_img_1',
          approval_type: 'private_data_outbound',
          tool_call_id: null,
          tool_name: 'llm_outbound',
          receiver: 'OpenAI',
          estimated_credits: 10,
          involved_assets: ['ref.png'],
          status: 'pending',
          reason: '需授权使用参考图',
        },
      ],
    });
    vi.spyOn(veyloApi, 'streamRunEvents').mockResolvedValue();
    vi.spyOn(veyloApi, 'getRun').mockResolvedValue({
      id: 'run_img_1',
      conversation_id: 'conv_img_1',
      goal: '请参考所附图片生成新图片：极简陶瓷杯',
      model_preference: 'auto',
      resolved_model: null,
      status: 'waiting_approval',
      final_output: null,
      error_message: null,
      memory_polluted: false,
      last_seq: 1,
      events: [{ seq: 1, type: 'approval.required', payload: {} }],
      tool_calls: [],
      approvals: [
        {
          id: 'appr_img_1',
          approval_type: 'private_data_outbound',
          tool_call_id: null,
          tool_name: 'llm_outbound',
          receiver: 'OpenAI',
          estimated_credits: 10,
          involved_assets: ['ref.png'],
          status: 'pending',
          reason: '需授权使用参考图',
        },
      ],
    });
    vi.spyOn(veyloApi, 'listConversations').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'getMe').mockResolvedValue({
      id: 'u1',
      username: 'alice',
      email: 'alice@test.com',
      credits: 1000,
      memory_enabled: true,
    });
    vi.spyOn(veyloApi, 'listAssets').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listLedger').mockResolvedValue([]);

    await useVeyloStore.getState().startImageGenerationInStudio('极简陶瓷杯', 'ver_ref_1');

    expect(createSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        attached_version_ids: ['ver_ref_1'],
        requires_vision: true,
        background: true,
      })
    );
    expect(useVeyloStore.getState().imageStudioRun?.status).toBe('waiting_approval');
    expect(useVeyloStore.getState().imageStudioRun?.approvals[0].id).toBe('appr_img_1');
  });

  it('切换会话时 stopActiveRun 迟到的 getRun 回写不会串会话污染新会话', async () => {
    useVeyloStore.setState({
      activeConversationId: 'conv_a',
      activeRun: {
        id: 'run_a',
        conversation_id: 'conv_a',
        goal: '旧会话任务',
        model_preference: 'auto',
        resolved_model: null,
        status: 'running',
        final_output: null,
        error_message: null,
        memory_polluted: false,
        last_seq: 1,
        events: [{ seq: 1, type: 'run.started', payload: {} }],
        tool_calls: [],
        approvals: [],
      },
    });

    vi.spyOn(veyloApi, 'cancelRun').mockResolvedValue({ id: 'run_a', status: 'cancelled' });
    let resolveLateGetRun!: (value: any) => void;
    const lateGetRunPromise = new Promise<any>((r) => {
      resolveLateGetRun = r;
    });
    vi.spyOn(veyloApi, 'getRun').mockReturnValue(lateGetRunPromise);
    vi.spyOn(veyloApi, 'getConversationMessages').mockResolvedValue([
      {
        id: 'mb1',
        run_id: null,
        role: 'user',
        content: '新会话消息',
        tool_call_id: null,
        attached_version_ids: [],
        created_at: '',
      },
    ]);
    vi.spyOn(veyloApi, 'getConversationActiveRun').mockResolvedValue({
      conversation_id: 'conv_b',
      has_active_run: false,
      run: null,
      pending_approvals: [],
    });

    const stopPromise = useVeyloStore.getState().stopActiveRun();
    await new Promise((r) => setTimeout(r, 0));

    await useVeyloStore.getState().selectConversation('conv_b');

    resolveLateGetRun({
      id: 'run_a',
      conversation_id: 'conv_a',
      goal: '旧会话任务',
      model_preference: 'auto',
      resolved_model: null,
      status: 'cancelled',
      final_output: null,
      error_message: null,
      memory_polluted: false,
      last_seq: 2,
      events: [
        { seq: 1, type: 'run.started', payload: {} },
        { seq: 2, type: 'run.cancelled', payload: {} },
      ],
      tool_calls: [],
      approvals: [],
    });
    await stopPromise;

    const s = useVeyloStore.getState();
    expect(s.activeConversationId).toBe('conv_b');
    expect(s.activeRun).toBeNull();
    expect(s.messages).toHaveLength(1);
    expect(s.messages[0].content).toBe('新会话消息');
    expect(s.toastMessage).toBeNull();
  });

  it('logout 后旧 bootstrapSession 与 refreshAllData 返回不得写回用户数据', async () => {
    vi.spyOn(veyloApi, 'getToken').mockReturnValue('tok_user_a');
    vi.spyOn(veyloApi, 'listModels').mockResolvedValue([]);

    let resolveGetMe!: (value: any) => void;
    vi.spyOn(veyloApi, 'getMe').mockImplementation(
      () =>
        new Promise((r) => {
          resolveGetMe = r;
        })
    );

    const bootPromise = useVeyloStore.getState().bootstrapSession();
    await new Promise((r) => setTimeout(r, 0));

    useVeyloStore.getState().logout();
    resolveGetMe({
      id: 'u_a',
      username: 'alice',
      email: 'alice@test.com',
      credits: 500,
      memory_enabled: true,
    });
    await bootPromise;

    expect(useVeyloStore.getState().user).toBeNull();
    expect(useVeyloStore.getState().conversations).toEqual([]);

    let resolveRefreshMe!: (value: any) => void;
    vi.spyOn(veyloApi, 'getMe').mockImplementation(
      () =>
        new Promise((r) => {
          resolveRefreshMe = r;
        })
    );
    vi.spyOn(veyloApi, 'listConversations').mockResolvedValue([
      { id: 'conv_stale', title: '旧用户会话', private_data_approved: false, updated_at: '' },
    ]);
    vi.spyOn(veyloApi, 'listAssets').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listCanvases').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listVideoProjects').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listMcpServers').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listAutomations').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listMemories').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listLedger').mockResolvedValue([]);

    const refreshPromise = useVeyloStore.getState().refreshAllData();
    await new Promise((r) => setTimeout(r, 0));

    useVeyloStore.getState().logout();
    resolveRefreshMe({
      id: 'u_a',
      username: 'alice',
      email: 'alice@test.com',
      credits: 500,
      memory_enabled: true,
    });
    await refreshPromise;

    expect(useVeyloStore.getState().user).toBeNull();
    expect(useVeyloStore.getState().conversations).toEqual([]);
  });

  it('refreshAllData 加载中用户新建或切换会话时不被旧列表首项覆盖', async () => {
    vi.spyOn(veyloApi, 'getToken').mockReturnValue('tok_u1');
    let resolveList!: (value: any) => void;
    vi.spyOn(veyloApi, 'getMe').mockResolvedValue({
      id: 'u1',
      username: 'alice',
      email: 'alice@test.com',
      credits: 1000,
      memory_enabled: true,
    });
    vi.spyOn(veyloApi, 'listModels').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listConversations').mockImplementation(
      () =>
        new Promise((r) => {
          resolveList = r;
        })
    );
    vi.spyOn(veyloApi, 'listAssets').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listCanvases').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listVideoProjects').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listMcpServers').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listAutomations').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listMemories').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listLedger').mockResolvedValue([]);
    const msgSpy = vi.spyOn(veyloApi, 'getConversationMessages').mockResolvedValue([]);

    const refreshPromise = useVeyloStore.getState().refreshAllData();
    await new Promise((r) => setTimeout(r, 0));

    useVeyloStore.getState().startNewConversation();
    resolveList([
      { id: 'conv_first', title: '旧首项', private_data_approved: false, updated_at: '' },
    ]);
    await refreshPromise;

    expect(useVeyloStore.getState().activeConversationId).toBeNull();
    expect(msgSpy).not.toHaveBeenCalled();
  });

  it('会话恢复按用户 ID 隔离且只存会话 ID，刷新优先恢复该项，新建或删除时清理', async () => {
    vi.spyOn(veyloApi, 'getToken').mockReturnValue('tok_u1');
    vi.spyOn(veyloApi, 'getConversationMessages').mockResolvedValue([]);
    const activeRunSpy = vi.spyOn(veyloApi, 'getConversationActiveRun').mockResolvedValue({
      conversation_id: 'conv_2',
      has_active_run: false,
      run: null,
      pending_approvals: [],
    });

    useVeyloStore.setState({
      user: { id: 'u1', username: 'alice', email: 'a@test.com', credits: 100, memory_enabled: true },
    });
    await useVeyloStore.getState().selectConversation('conv_2');
    expect(globalThis.localStorage.getItem('veylo_last_conversation_id:u1')).toBe('conv_2');

    // 切到另一个用户 u2 时不复用 u1 的记忆，且刷新 u1 时优先恢复 conv_2
    vi.spyOn(veyloApi, 'getMe').mockResolvedValue({
      id: 'u1',
      username: 'alice',
      email: 'a@test.com',
      credits: 100,
      memory_enabled: true,
    });
    vi.spyOn(veyloApi, 'listModels').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listConversations').mockResolvedValue([
      { id: 'conv_1', title: '第一项', private_data_approved: false, updated_at: '' },
      { id: 'conv_2', title: '第二项', private_data_approved: false, updated_at: '' },
    ]);
    vi.spyOn(veyloApi, 'listAssets').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listCanvases').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listVideoProjects').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listMcpServers').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listAutomations').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listMemories').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listLedger').mockResolvedValue([]);

    useVeyloStore.setState({ activeConversationId: null });
    await useVeyloStore.getState().refreshAllData();
    expect(useVeyloStore.getState().activeConversationId).toBe('conv_2');
    expect(activeRunSpy).toHaveBeenCalledWith('conv_2');

    // 用户 u2 刷新不会读到 u1 的 conv_2
    vi.spyOn(veyloApi, 'getMe').mockResolvedValue({
      id: 'u2',
      username: 'bob',
      email: 'b@test.com',
      credits: 100,
      memory_enabled: true,
    });
    vi.spyOn(veyloApi, 'listConversations').mockResolvedValue([
      { id: 'conv_b1', title: 'Bob首项', private_data_approved: false, updated_at: '' },
    ]);
    useVeyloStore.setState({ activeConversationId: null });
    await useVeyloStore.getState().refreshAllData();
    expect(useVeyloStore.getState().activeConversationId).toBe('conv_b1');

    // 主动新建时清理当前用户的会话恢复 ID
    useVeyloStore.setState({
      user: { id: 'u1', username: 'alice', email: 'a@test.com', credits: 100, memory_enabled: true },
    });
    useVeyloStore.getState().startNewConversation();
    expect(globalThis.localStorage.getItem('veylo_last_conversation_id:u1')).toBeNull();
  });

  it('deleteConversation 网络返回前用户已切到新会话，不清空新消息也不跳走', async () => {
    useVeyloStore.setState({
      user: { id: 'u1', username: 'alice', email: 'a@test.com', credits: 100, memory_enabled: true },
      conversations: [
        { id: 'conv_a', title: '会话A', private_data_approved: false, updated_at: '' },
        { id: 'conv_b', title: '会话B', private_data_approved: false, updated_at: '' },
        { id: 'conv_c', title: '会话C', private_data_approved: false, updated_at: '' },
      ],
      activeConversationId: 'conv_a',
    });

    let resolveDelete!: () => void;
    vi.spyOn(veyloApi, 'deleteConversation').mockImplementation(
      () =>
        new Promise<any>((r) => {
          resolveDelete = () => r(undefined);
        })
    );
    vi.spyOn(veyloApi, 'listConversations').mockResolvedValue([
      { id: 'conv_b', title: '会话B', private_data_approved: false, updated_at: '' },
      { id: 'conv_c', title: '会话C', private_data_approved: false, updated_at: '' },
    ]);
    vi.spyOn(veyloApi, 'getConversationMessages').mockResolvedValue([
      {
        id: 'mb_1',
        run_id: null,
        role: 'user',
        content: '会话B的重要消息',
        tool_call_id: null,
        attached_version_ids: [],
        created_at: '',
      },
    ]);
    vi.spyOn(veyloApi, 'getConversationActiveRun').mockResolvedValue({
      conversation_id: 'conv_b',
      has_active_run: false,
      run: null,
      pending_approvals: [],
    });

    const delPromise = useVeyloStore.getState().deleteConversation('conv_a');
    await useVeyloStore.getState().selectConversation('conv_b');

    resolveDelete();
    await delPromise;

    const s = useVeyloStore.getState();
    expect(s.activeConversationId).toBe('conv_b');
    expect(s.messages).toHaveLength(1);
    expect(s.messages[0].content).toBe('会话B的重要消息');
    expect(s.conversations.map((c) => c.id)).toEqual(['conv_b', 'conv_c']);
  });

  it('uploadAssetAndAttachToChatDraft 在切换会话或登出后不把迟到附件挂到目标会话', async () => {
    let resolveUpload!: (value: any) => void;
    vi.spyOn(veyloApi, 'uploadAsset').mockImplementation(
      () =>
        new Promise((r) => {
          resolveUpload = r;
        })
    );
    vi.spyOn(veyloApi, 'listAssets').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'getConversationMessages').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'getConversationActiveRun').mockResolvedValue({
      conversation_id: 'conv_b',
      has_active_run: false,
      run: null,
      pending_approvals: [],
    });

    const file = new File(['hello'], 'a.pdf', { type: 'application/pdf' });
    const uploadPromise = useVeyloStore.getState().uploadAssetAndAttachToChatDraft(file, 'document');
    await useVeyloStore.getState().selectConversation('conv_b');

    resolveUpload({ asset_id: 'asset_1', version_id: 'ver_late_1', name: 'a.pdf' });
    await uploadPromise;

    expect(useVeyloStore.getState().activeConversationId).toBe('conv_b');
    expect(useVeyloStore.getState().chatDraftVersionIds).toEqual([]);
  });

  it('SSE 重试达到上限且服务端仍 running 时保留断线提示', async () => {
    const runningRun = {
      id: 'run_drop',
      conversation_id: 'conv_drop',
      goal: '长任务断线',
      model_preference: 'auto',
      resolved_model: null,
      status: 'running' as const,
      final_output: null,
      error_message: null,
      memory_polluted: false,
      last_seq: 1,
      events: [{ seq: 1, type: 'run.started', payload: {} }],
      tool_calls: [],
      approvals: [],
    };
    vi.spyOn(veyloApi, 'createRun').mockResolvedValue(runningRun);
    const sseSpy = vi.spyOn(veyloApi, 'streamRunEvents').mockRejectedValue(new Error('network drop'));
    vi.spyOn(veyloApi, 'getRun').mockResolvedValue(runningRun);
    vi.spyOn(veyloApi, 'listConversations').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'getConversationMessages').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'getMe').mockResolvedValue({
      id: 'u1',
      username: 'alice',
      email: 'a@test.com',
      credits: 100,
      memory_enabled: true,
    });
    vi.spyOn(veyloApi, 'listAssets').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listLedger').mockResolvedValue([]);

    await useVeyloStore.getState().sendChatMessage('长任务断线');

    expect(sseSpy).toHaveBeenCalledTimes(3);
    expect(useVeyloStore.getState().errorMessage).toBe('实时进度连接中断，刷新后可继续查看');
  });

  it('selectConversation 中 active-run 失败时保留错误提示以支持重试', async () => {
    vi.spyOn(veyloApi, 'getConversationMessages').mockResolvedValue([
      { id: 'm1', run_id: null, role: 'user', content: '历史消息', tool_call_id: null, attached_version_ids: [], created_at: '' },
    ]);
    vi.spyOn(veyloApi, 'getConversationActiveRun').mockRejectedValue(new Error('503'));

    await useVeyloStore.getState().selectConversation('conv_err');

    const s = useVeyloStore.getState();
    expect(s.messages).toHaveLength(1);
    expect(s.activeRunRestoreError).toContain('重试');
    expect(s.errorMessage).toContain('重试');
  });

  it('防止发送 pending/审批中重复发送、同一审批重复提交、旧审批覆盖新 run，并区分工具拒绝提示', async () => {
    let resolveCreate!: (value: any) => void;
    const createSpy = vi.spyOn(veyloApi, 'createRun').mockImplementation(
      () =>
        new Promise((r) => {
          resolveCreate = r;
        })
    );
    vi.spyOn(veyloApi, 'streamRunEvents').mockResolvedValue();
    vi.spyOn(veyloApi, 'getRun').mockResolvedValue({
      id: 'run_1',
      conversation_id: 'conv_1',
      goal: '测试',
      model_preference: 'auto',
      resolved_model: null,
      status: 'waiting_approval',
      final_output: null,
      error_message: null,
      memory_polluted: false,
      last_seq: 1,
      events: [],
      tool_calls: [],
      approvals: [
        {
          id: 'appr_tool_1',
          approval_type: 'tool_call' as any,
          tool_call_id: 'tc_1',
          tool_name: 'delete_file',
          receiver: 'local',
          estimated_credits: 0,
          involved_assets: [],
          status: 'pending',
          reason: '需要确认工具调用',
        },
      ],
    });
    vi.spyOn(veyloApi, 'listConversations').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'getConversationMessages').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'getMe').mockResolvedValue({
      id: 'u1',
      username: 'alice',
      email: 'a@test.com',
      credits: 100,
      memory_enabled: true,
    });
    vi.spyOn(veyloApi, 'listAssets').mockResolvedValue([]);
    vi.spyOn(veyloApi, 'listLedger').mockResolvedValue([]);

    const p1 = useVeyloStore.getState().sendChatMessage('第一次发送');
    const p2 = useVeyloStore.getState().sendChatMessage('重复发送');
    expect(createSpy).toHaveBeenCalledTimes(1);

    resolveCreate({
      id: 'run_1',
      conversation_id: 'conv_1',
      goal: '第一次发送',
      model_preference: 'auto',
      resolved_model: null,
      status: 'waiting_approval',
      final_output: null,
      error_message: null,
      memory_polluted: false,
      last_seq: 1,
      events: [],
      tool_calls: [],
      approvals: [
        {
          id: 'appr_tool_1',
          approval_type: 'tool_call' as any,
          tool_call_id: 'tc_1',
          tool_name: 'delete_file',
          receiver: 'local',
          estimated_credits: 0,
          involved_assets: [],
          status: 'pending',
          reason: '需要确认工具调用',
        },
      ],
    });
    await Promise.all([p1, p2]);

    // 审批中不允许再次发送
    await useVeyloStore.getState().sendChatMessage('审批中误发');
    expect(createSpy).toHaveBeenCalledTimes(1);

    // 同一审批防重复提交 + 拒绝工具只提示“已拒绝该操作”
    let resolveApprove!: (value: any) => void;
    const decideSpy = vi.spyOn(veyloApi, 'decideApproval').mockImplementation(
      () =>
        new Promise((r) => {
          resolveApprove = r;
        })
    );
    const d1 = useVeyloStore.getState().decideApproval('appr_tool_1', 'rejected', false);
    const d2 = useVeyloStore.getState().decideApproval('appr_tool_1', 'rejected', false);
    expect(decideSpy).toHaveBeenCalledTimes(1);

    resolveApprove({
      id: 'run_1',
      conversation_id: 'conv_1',
      goal: '第一次发送',
      model_preference: 'auto',
      resolved_model: null,
      status: 'completed',
      final_output: '已跳过工具继续完成',
      error_message: null,
      memory_polluted: false,
      last_seq: 2,
      events: [],
      tool_calls: [],
      approvals: [
        {
          id: 'appr_tool_1',
          approval_type: 'tool_call' as any,
          tool_call_id: 'tc_1',
          tool_name: 'delete_file',
          receiver: 'local',
          estimated_credits: 0,
          involved_assets: [],
          status: 'rejected',
          reason: '需要确认工具调用',
        },
      ],
    });
    await Promise.all([d1, d2]);
    expect(useVeyloStore.getState().toastMessage).toBe('已拒绝该操作');

    // 旧审批迟到不得覆盖新 run
    let resolveLateApproval!: (value: any) => void;
    vi.spyOn(veyloApi, 'decideApproval').mockImplementation(
      () =>
        new Promise((r) => {
          resolveLateApproval = r;
        })
    );
    useVeyloStore.setState({
      activeRun: {
        id: 'run_old',
        conversation_id: 'conv_1',
        goal: '旧run',
        model_preference: 'auto',
        resolved_model: null,
        status: 'waiting_approval',
        final_output: null,
        error_message: null,
        memory_polluted: false,
        last_seq: 1,
        events: [],
        tool_calls: [],
        approvals: [],
      },
    });
    const latePromise = useVeyloStore.getState().decideApproval('appr_old', 'approved', false);
    useVeyloStore.setState({
      activeRun: {
        id: 'run_new',
        conversation_id: 'conv_1',
        goal: '新run',
        model_preference: 'auto',
        resolved_model: null,
        status: 'running',
        final_output: null,
        error_message: null,
        memory_polluted: false,
        last_seq: 1,
        events: [],
        tool_calls: [],
        approvals: [],
      },
    });
    resolveLateApproval({
      id: 'run_old',
      conversation_id: 'conv_1',
      goal: '旧run',
      model_preference: 'auto',
      resolved_model: null,
      status: 'cancelled',
      final_output: null,
      error_message: null,
      memory_polluted: false,
      last_seq: 2,
      events: [],
      tool_calls: [],
      approvals: [],
    });
    await latePromise;
    expect(useVeyloStore.getState().activeRun?.id).toBe('run_new');
  });
});
