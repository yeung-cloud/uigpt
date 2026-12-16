import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowUp,
  Paperclip,
  Upload,
  Loader2,
  ShieldAlert,
  Square,
  AlertTriangle,
  X,
  FileText,
  CheckCircle2,
  Plus,
  Trash2,
  Search,
  BarChart3,
  Image as ImageIcon,
  History,
  ExternalLink,
  ShieldOff,
  Clock,
} from 'lucide-react';
import { useVeyloStore } from '../../store/useVeyloStore';
import { BrandMark } from '../../components/BrandMark';
import { AssetPreview, DownloadAssetButton } from '../../components/AssetPreview';
import {
  extractRunDeliverableVersionIds,
  extractRunSources,
  formatCompactRunSteps,
} from './runSteps';

const QUICK_ACTIONS = [
  {
    id: 'research',
    title: '深度研究',
    prompt: '请帮我调研 2026 年国内新能源汽车出海的主要市场趋势，整理核心数据与关键结论。',
    icon: Search,
  },
  {
    id: 'analysis',
    title: '文件分析',
    prompt: '请分析我附上的文件，提炼关键指标、发现异常波动，并生成清晰的数据图表。',
    icon: BarChart3,
  },
  {
    id: 'image',
    title: '图片创作',
    prompt: '请生成一张极简瑞士风格的产品海报主视觉：白色几何台面上的哑光陶瓷咖啡杯，柔和自然侧光。',
    icon: ImageIcon,
  },
] as const;

export const ChatWorkspace: React.FC = () => {
  const {
    models,
    selectedModelId,
    conversations,
    activeConversationId,
    messages,
    activeRun,
    activeRunRestoreError,
    isSendingChat,
    submittingApprovalIds,
    assets,
    chatDraftVersionIds,
    chatDraftResetSeq,
    setSelectedModelId,
    startNewConversation,
    selectConversation,
    deleteConversation,
    revokeConversationOutbound,
    sendChatMessage,
    steerActiveRun,
    stopActiveRun,
    decideApproval,
    attachVersionToChatDraft,
    removeVersionFromChatDraft,
    uploadAssetAndAttachToChatDraft,
    addAssetToActiveCanvas,
    setActiveTab,
  } = useVeyloStore();

  const [input, setInput] = useState('');
  const [steerInput, setSteerInput] = useState('');
  const [pickerOpen, setPickerOpen] = useState(false);
  const [mobileHistoryOpen, setMobileHistoryOpen] = useState(false);
  const [approveConv, setApproveConv] = useState(true);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const hasHistory = conversations.length > 0;
  const activeConv = conversations.find((c) => c.id === activeConversationId);
  const isRunning = activeRun?.status === 'queued' || activeRun?.status === 'running';
  const pendingApproval = activeRun?.approvals.find((a) => a.status === 'pending');
  const hasPendingApproval = Boolean(pendingApproval) || activeRun?.status === 'waiting_approval';
  const isApprovalSubmitting = pendingApproval
    ? submittingApprovalIds.includes(pendingApproval.id)
    : submittingApprovalIds.length > 0;
  const cannotSend = isRunning || isSendingChat || hasPendingApproval || isApprovalSubmitting;
  const visibleMessages = messages.filter((m) => m.role !== 'tool');
  const isEmptyState = visibleMessages.length === 0 && !activeRun;

  useEffect(() => {
    setInput('');
    setSteerInput('');
    setPickerOpen(false);
  }, [activeConversationId, chatDraftResetSeq]);

  useEffect(() => {
    if (!mobileHistoryOpen) return;
    if (!hasHistory) {
      setMobileHistoryOpen(false);
      return;
    }
    if (typeof window === 'undefined') return;
    const closeIfDesktop = () => {
      if (window.innerWidth >= 1024) {
        setMobileHistoryOpen(false);
      }
    };
    closeIfDesktop();
    const mq =
      typeof window.matchMedia === 'function' ? window.matchMedia('(min-width: 1024px)') : null;
    const handleMediaChange = (e: MediaQueryListEvent) => {
      if (e.matches) {
        setMobileHistoryOpen(false);
      }
    };
    mq?.addEventListener?.('change', handleMediaChange);
    window.addEventListener('resize', closeIfDesktop);
    return () => {
      mq?.removeEventListener?.('change', handleMediaChange);
      window.removeEventListener('resize', closeIfDesktop);
    };
  }, [mobileHistoryOpen, hasHistory]);

  const compactSteps = activeRun ? formatCompactRunSteps(activeRun) : [];
  const runSources = extractRunSources(activeRun);
  const runDeliverableVersionIds = extractRunDeliverableVersionIds(activeRun);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || cannotSend) return;
    const text = input;
    setInput('');
    setPickerOpen(false);
    await sendChatMessage(text);
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    const kind = file.type.startsWith('image/')
      ? 'image'
      : file.name.endsWith('.xlsx') || file.name.endsWith('.csv')
        ? 'spreadsheet'
        : 'document';
    await uploadAssetAndAttachToChatDraft(file, kind);
  };

  const resolveAssetByVersion = (versionId: string) =>
    assets.find((a) => a.selected_version_id === versionId);

  const renderComposer = (prominent: boolean) => (
    <div className="w-full">
      {isRunning && (
        <div className="mb-3 flex flex-wrap items-center gap-2 rounded-xl border border-[var(--accent)]/25 bg-[var(--accent-soft)] px-3.5 py-2.5">
          <Loader2 className="h-[18px] w-[18px] shrink-0 animate-spin text-[var(--accent)]" />
          <input
            value={steerInput}
            onChange={(e) => setSteerInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && steerInput.trim()) {
                e.preventDefault();
                void steerActiveRun(steerInput);
                setSteerInput('');
              }
            }}
            placeholder="任务执行中，输入补充说明…"
            className="min-w-[140px] flex-1 bg-transparent text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none"
          />
          <button
            type="button"
            disabled={!steerInput.trim()}
            onClick={() => {
              void steerActiveRun(steerInput);
              setSteerInput('');
            }}
            className="h-9 rounded-[10px] bg-[var(--accent)] px-3.5 text-[13px] font-medium text-white transition hover:bg-[var(--accent-hover)] disabled:opacity-40"
          >
            补充说明
          </button>
          <button
            type="button"
            onClick={() => void stopActiveRun()}
            className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-[var(--danger)]/35 bg-[var(--bg-surface)] px-3.5 text-[13px] font-medium text-[var(--danger)] transition hover:bg-[var(--danger-soft)]"
          >
            <Square className="h-3.5 w-3.5 fill-current" /> 停止
          </button>
        </div>
      )}

      {chatDraftVersionIds.length > 0 && (
        <div className="mb-2.5 flex flex-wrap gap-2">
          {chatDraftVersionIds.map((vid) => {
            const a = resolveAssetByVersion(vid);
            return (
              <span
                key={vid}
                className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-[13px] text-[var(--text-primary)]"
              >
                <FileText className="h-4 w-4 text-[var(--accent)]" />
                <span className="max-w-[180px] truncate">{a?.name ?? '已选资料'}</span>
                <button
                  type="button"
                  onClick={() => removeVersionFromChatDraft(vid)}
                  className="text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                  aria-label="移除附件"
                >
                  <X className="h-4 w-4" />
                </button>
              </span>
            );
          })}
        </div>
      )}

      {pickerOpen && (
        <div className="mb-3 rounded-[14px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 shadow-[var(--shadow-card)]">
          <div className="mb-3 flex items-center justify-between text-[13px] font-medium text-[var(--text-primary)]">
            <span>从资料空间引用文件</span>
            <button
              type="button"
              onClick={() => setPickerOpen(false)}
              className="rounded-lg p-1 text-[var(--text-muted)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
              aria-label="关闭文件选择"
            >
              <X className="h-[18px] w-[18px]" />
            </button>
          </div>
          {assets.length === 0 ? (
            <div className="flex flex-wrap items-center justify-between gap-2 py-1 text-[13px] text-[var(--text-muted)]">
              <span>资料空间暂无文件，可直接上传本地文件。</span>
              <button
                type="button"
                onClick={() => setActiveTab('space')}
                className="font-medium text-[var(--accent-text)] hover:underline"
              >
                前往资料空间
              </button>
            </div>
          ) : (
            <div className="grid max-h-52 grid-cols-1 gap-2 overflow-y-auto sm:grid-cols-2">
              {assets.map((asset) => (
                <button
                  key={asset.id}
                  type="button"
                  onClick={() => {
                    if (asset.selected_version_id) attachVersionToChatDraft(asset.selected_version_id);
                    setPickerOpen(false);
                  }}
                  className="flex h-10 items-center justify-between rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 text-left text-[13px] transition hover:border-[var(--accent)]"
                >
                  <span className="truncate font-medium text-[var(--text-primary)]">{asset.name}</span>
                  <span className="ml-2 shrink-0 text-[13px] text-[var(--accent-text)]">引用</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      <form
        onSubmit={handleSubmit}
        className={`flex flex-col rounded-[18px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] shadow-[var(--shadow-composer)] transition focus-within:border-[var(--accent)]/60 ${
          prominent ? 'px-5 pb-3.5 pt-4' : 'px-4 pb-3 pt-3.5'
        }`}
      >
        <textarea
          ref={textareaRef}
          rows={prominent ? 3 : 2}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              void handleSubmit(e);
            }
          }}
          placeholder="输入你的任务或问题…"
          className={`w-full resize-none bg-transparent text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none ${
            prominent ? 'min-h-[84px] text-base leading-relaxed' : 'max-h-40 text-[15px] leading-6'
          }`}
        />

        <div className="mt-2.5 flex items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex h-9 items-center gap-1.5 rounded-[10px] px-3 text-[13px] font-medium text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
            >
              <Upload className="h-[18px] w-[18px]" />
              <span>上传文件</span>
            </button>
            <button
              type="button"
              onClick={() => setPickerOpen((v) => !v)}
              className="inline-flex h-9 items-center gap-1.5 rounded-[10px] px-3 text-[13px] font-medium text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
            >
              <Paperclip className="h-[18px] w-[18px]" />
              <span>资料空间</span>
            </button>
          </div>

          <button
            type="submit"
            disabled={cannotSend || !input.trim()}
            aria-label="发送"
            title="发送"
            className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-[var(--accent)] text-white transition hover:bg-[var(--accent-hover)] disabled:opacity-35"
          >
            <ArrowUp className="h-5 w-5" />
          </button>
        </div>
      </form>
    </div>
  );

  const renderHistoryList = (onSelectDone?: () => void) => (
    <div className="flex h-full flex-col">
      <div className="flex h-14 shrink-0 items-center justify-between border-b border-[var(--border-subtle)] px-4">
        <span className="text-[13px] font-semibold text-[var(--text-secondary)]">
          历史对话 ({conversations.length})
        </span>
        <button
          type="button"
          onClick={() => {
            startNewConversation();
            onSelectDone?.();
          }}
          className="inline-flex h-9 items-center gap-1 rounded-[10px] bg-[var(--accent)] px-3 text-[13px] font-medium text-white transition hover:bg-[var(--accent-hover)]"
        >
          <Plus className="h-4 w-4" />
          <span>新建</span>
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-2.5">
        <div className="flex flex-col gap-1">
          {conversations.map((c) => {
            const isCurrent = activeConversationId === c.id;
            return (
              <div
                key={c.id}
                className={`group flex items-center justify-between rounded-[10px] px-3 py-2.5 text-sm transition ${
                  isCurrent
                    ? 'bg-[var(--bg-surface)] font-medium text-[var(--text-primary)] ring-1 ring-[var(--border-subtle)]'
                    : 'text-[var(--text-secondary)] hover:bg-[var(--bg-surface)]/75 hover:text-[var(--text-primary)]'
                }`}
              >
                <button
                  type="button"
                  onClick={() => {
                    void selectConversation(c.id);
                    onSelectDone?.();
                  }}
                  className="min-w-0 flex-1 truncate text-left"
                >
                  {c.title}
                </button>
                <button
                  type="button"
                  onClick={() => void deleteConversation(c.id)}
                  className="ml-2 shrink-0 rounded-lg p-1 text-[var(--text-muted)] opacity-60 transition hover:text-[var(--danger)] group-hover:opacity-100"
                  title="删除对话"
                  aria-label={`删除对话 ${c.title}`}
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex h-full min-w-0 flex-1 overflow-hidden">
      {/* 有历史时才展示桌面端固定历史栏，无历史时不占空白列 */}
      {hasHistory && (
        <aside
          aria-label="历史对话列表"
          className="hidden w-64 shrink-0 flex-col border-r border-[var(--border-subtle)] bg-[var(--bg-subtle)] lg:flex"
        >
          {renderHistoryList()}
        </aside>
      )}

      {/* 主对话区域 */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden bg-[var(--bg-app)]">
        <header className="flex min-h-14 shrink-0 flex-wrap items-center justify-between gap-2.5 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2 sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            {hasHistory && (
              <button
                type="button"
                onClick={() => setMobileHistoryOpen((v) => !v)}
                className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-[var(--border-subtle)] px-3 text-[13px] font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] lg:hidden"
              >
                <History className="h-[18px] w-[18px]" />
                <span>{mobileHistoryOpen ? '返回' : '历史'}</span>
              </button>
            )}

            <span className="shrink-0 text-base font-semibold tracking-tight text-[var(--text-primary)]">
              Veylo
            </span>

            {activeConv && !isEmptyState && (
              <>
                <span className="text-[var(--border-strong)]" aria-hidden="true">
                  /
                </span>
                <h1 className="truncate text-sm font-medium text-[var(--text-secondary)]">
                  {activeConv.title}
                </h1>
              </>
            )}

            {activeConv?.private_data_approved && (
              <div className="flex shrink-0 items-center gap-1.5 rounded-[10px] border border-[var(--success)]/30 bg-[var(--success-soft)] px-2.5 py-1 text-[13px] text-[var(--success)]">
                <span>已授权资料</span>
                <button
                  type="button"
                  onClick={() => void revokeConversationOutbound(activeConv.id)}
                  className="inline-flex items-center gap-1 font-medium underline underline-offset-2 hover:opacity-80"
                >
                  <ShieldOff className="h-3.5 w-3.5" />
                  撤销
                </button>
              </div>
            )}
          </div>

          <div className="flex shrink-0 items-center gap-2">
            {(!isEmptyState || hasHistory) && (
              <button
                type="button"
                onClick={() => {
                  startNewConversation();
                  setMobileHistoryOpen(false);
                }}
                className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-[13px] font-medium text-[var(--text-primary)] transition hover:bg-[var(--bg-subtle)]"
              >
                <Plus className="h-[18px] w-[18px]" />
                <span>新对话</span>
              </button>
            )}

            <label className="sr-only" htmlFor="model-select">
              选择模型
            </label>
            <select
              id="model-select"
              value={selectedModelId}
              onChange={(e) => setSelectedModelId(e.target.value)}
              className="h-9 max-w-[160px] rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 text-[13px] text-[var(--text-primary)] focus:border-[var(--accent)] sm:max-w-[200px]"
            >
              {models.length === 0 ? (
                <option value="auto">智能调度</option>
              ) : (
                models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                    {m.available ? '' : '（暂不可用）'}
                  </option>
                ))
              )}
            </select>
          </div>
        </header>

        <input ref={fileInputRef} type="file" className="hidden" onChange={handleFileUpload} />

        {!(mobileHistoryOpen && hasHistory) && activeRunRestoreError && activeConversationId && (
          <div className="shrink-0 border-b border-[var(--warning)]/30 bg-[var(--bg-surface)] px-4 py-2.5 sm:px-6">
            <div className="mx-auto flex w-full max-w-[740px] items-center justify-between gap-3 text-[13px] text-[var(--warning)]">
              <div className="flex min-w-0 items-center gap-2">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                <span className="truncate">{activeRunRestoreError}</span>
              </div>
              <button
                type="button"
                onClick={() => void selectConversation(activeConversationId)}
                className="shrink-0 rounded-lg border border-[var(--warning)]/40 px-3 py-1 font-medium text-[var(--text-primary)] transition hover:bg-[var(--bg-subtle)]"
              >
                重试
              </button>
            </div>
          </div>
        )}

        {/* 移动端历史页面（页内切换，无遮罩抽屉） */}
        {mobileHistoryOpen && hasHistory ? (
          <div className="flex-1 overflow-hidden bg-[var(--bg-subtle)] lg:hidden">
            {renderHistoryList(() => setMobileHistoryOpen(false))}
          </div>
        ) : isEmptyState ? (
          /* 首屏空态：740px 居中主区，左对齐 36px 标题 + 一体式 18px 圆角输入框 + 轻盈横排提示按钮 */
          <div className="flex flex-1 overflow-y-auto px-5 py-12 sm:px-8">
            <div className="mx-auto my-auto flex w-full max-w-[740px] flex-col items-start">
              <h1 className="text-[28px] font-semibold leading-tight tracking-tight text-[var(--text-primary)] sm:text-[36px]">
                今天想完成什么？
              </h1>

              <div className="mt-6 w-full">{renderComposer(true)}</div>

              <div className="mt-5 flex flex-wrap items-center gap-2.5">
                {QUICK_ACTIONS.map((item) => {
                  const Icon = item.icon;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        if (item.id === 'analysis' && assets.length === 0) {
                          setInput(item.prompt);
                          fileInputRef.current?.click();
                          return;
                        }
                        setInput(item.prompt);
                        textareaRef.current?.focus();
                      }}
                      className="inline-flex h-10 items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 text-sm font-medium text-[var(--text-secondary)] transition hover:border-[var(--border-strong)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                    >
                      <Icon className="h-[18px] w-[18px] text-[var(--accent)]" />
                      <span>{item.title}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        ) : (
          /* 对话进行态与历史态 */
          <>
            <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-8">
              <div className="mx-auto flex w-full max-w-[740px] flex-col gap-6">
                {visibleMessages.map((msg) => {
                  if (msg.role === 'user') {
                    return (
                      <div key={msg.id} className="flex flex-col items-end gap-1.5">
                        <div className="max-w-[85%] rounded-2xl bg-[var(--bg-subtle)] px-4 py-3 text-[15px] leading-relaxed text-[var(--text-primary)]">
                          <p className="whitespace-pre-wrap">{msg.content}</p>
                        </div>
                        {msg.attached_version_ids.length > 0 && (
                          <div className="flex flex-wrap justify-end gap-1.5">
                            {msg.attached_version_ids.map((vid) => {
                              const a = resolveAssetByVersion(vid);
                              return (
                                <span
                                  key={vid}
                                  className="inline-flex items-center gap-1.5 rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1 text-[13px] text-[var(--text-secondary)]"
                                >
                                  <FileText className="h-4 w-4 text-[var(--accent)]" />
                                  <span>{a?.name ?? '附件资料'}</span>
                                </span>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    );
                  }
                  return (
                    <div key={msg.id} className="flex flex-col gap-2">
                      <div className="flex items-center gap-2">
                        <BrandMark size="sm" />
                        <span className="text-sm font-semibold text-[var(--text-primary)]">Veylo</span>
                      </div>
                      <div className="whitespace-pre-wrap pl-9 text-[15px] leading-7 text-[var(--text-primary)]">
                        {msg.content}
                      </div>
                    </div>
                  );
                })}

                {/* 紧凑中文执行步骤 */}
                {activeRun && compactSteps.length > 0 && (
                  <div className="rounded-[14px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-3.5">
                    <div className="mb-2.5 flex items-center justify-between text-[13px] font-medium text-[var(--text-secondary)]">
                      <span>执行进度</span>
                      <span>
                        {isRunning
                          ? '处理中'
                          : activeRun.status === 'waiting_approval'
                            ? '等待确认'
                            : activeRun.status === 'completed'
                              ? '已完成'
                              : activeRun.status === 'cancelled'
                                ? '已停止'
                                : '未完成'}
                      </span>
                    </div>
                    <ol className="space-y-2">
                      {compactSteps.map((step) => (
                        <li
                          key={step.id}
                          className="flex items-center gap-2 text-sm text-[var(--text-primary)]"
                        >
                          {step.status === 'running' ? (
                            <Loader2 className="h-[18px] w-[18px] shrink-0 animate-spin text-[var(--accent)]" />
                          ) : step.status === 'waiting' ? (
                            <Clock className="h-[18px] w-[18px] shrink-0 text-[var(--warning)]" />
                          ) : step.status === 'failed' ? (
                            <AlertTriangle className="h-[18px] w-[18px] shrink-0 text-[var(--danger)]" />
                          ) : (
                            <CheckCircle2 className="h-[18px] w-[18px] shrink-0 text-[var(--accent)]" />
                          )}
                          <span>{step.label}</span>
                        </li>
                      ))}
                    </ol>
                  </div>
                )}

                {/* 参考来源 */}
                {runSources.length > 0 && (
                  <div className="border-t border-[var(--border-subtle)] pt-4">
                    <div className="mb-2.5 text-[13px] font-medium text-[var(--text-secondary)]">
                      参考来源 ({runSources.length})
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {runSources.map((src) => (
                        <a
                          key={src.url}
                          href={src.url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-[13px] text-[var(--text-primary)] transition hover:border-[var(--accent)] hover:text-[var(--accent-text)]"
                        >
                          <ExternalLink className="h-4 w-4 shrink-0" />
                          <span className="max-w-[220px] truncate">{src.title}</span>
                        </a>
                      ))}
                    </div>
                  </div>
                )}

                {/* 本次生成的成果预览与下载 */}
                {runDeliverableVersionIds.length > 0 && (
                  <div className="border-t border-[var(--border-subtle)] pt-4">
                    <div className="mb-3 text-[13px] font-semibold text-[var(--text-secondary)]">
                      生成成果
                    </div>
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                      {runDeliverableVersionIds.map((vid) => {
                        const matched = resolveAssetByVersion(vid);
                        const name = matched?.name ?? '生成文件';
                        return (
                          <div
                            key={vid}
                            className="flex flex-col gap-3 rounded-[14px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3.5"
                          >
                            <AssetPreview
                              versionId={vid}
                              mimeType={matched?.mime_type}
                              name={name}
                              className="h-44 w-full"
                            />
                            <div className="truncate text-sm font-medium text-[var(--text-primary)]">
                              {name}
                            </div>
                            <div className="flex flex-wrap gap-2">
                              <DownloadAssetButton versionId={vid} filename={name} />
                              {matched?.kind === 'image' && (
                                <button
                                  type="button"
                                  onClick={async () => {
                                    await addAssetToActiveCanvas(matched.id, vid, matched.name);
                                    setActiveTab('image-studio');
                                  }}
                                  className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-[var(--border-strong)] px-3 text-[13px] font-medium text-[var(--text-primary)] hover:bg-[var(--bg-subtle)]"
                                >
                                  <ImageIcon className="h-[18px] w-[18px]" />
                                  加入图片画布
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => setActiveTab('space')}
                                className="inline-flex h-9 items-center rounded-xl px-2.5 text-[13px] font-medium text-[var(--accent-text)] hover:underline"
                              >
                                查看资料
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {/* 执行失败提示 */}
                {activeRun?.status === 'failed' && activeRun.error_message && (
                  <div className="flex items-start gap-2.5 rounded-[14px] border border-[var(--danger)]/30 bg-[var(--danger-soft)] px-4 py-3.5 text-sm text-[var(--danger)]">
                    <AlertTriangle className="mt-0.5 h-[18px] w-[18px] shrink-0" />
                    <div>
                      <div className="font-semibold">任务未能完成</div>
                      <p className="mt-1 text-[13px] leading-relaxed">{activeRun.error_message}</p>
                    </div>
                  </div>
                )}

                {/* 授权确认面板 */}
                {pendingApproval && (
                  <div className="rounded-[14px] border border-[var(--warning)]/40 bg-[var(--bg-surface)] p-5">
                    <div className="flex items-start gap-3">
                      <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-[var(--warning)]" />
                      <div className="min-w-0 flex-1">
                        <div className="text-[15px] font-semibold text-[var(--text-primary)]">
                          {pendingApproval.approval_type === 'private_data_outbound'
                            ? '需要确认是否使用您的私有资料'
                            : '需要确认后继续执行'}
                        </div>
                        <p className="mt-1 text-[13px] leading-relaxed text-[var(--text-secondary)]">
                          {pendingApproval.reason}
                        </p>
                        <div className="mt-3.5 grid grid-cols-1 gap-3 border-y border-[var(--border-subtle)] py-3 text-[13px] sm:grid-cols-3">
                          <div>
                            <div className="text-[var(--text-muted)]">服务方</div>
                            <div className="mt-0.5 font-medium text-[var(--text-primary)]">
                              {pendingApproval.receiver}
                            </div>
                          </div>
                          <div>
                            <div className="text-[var(--text-muted)]">预计消耗</div>
                            <div className="mt-0.5 font-semibold tabular-nums text-[var(--text-primary)]">
                              {pendingApproval.estimated_credits} 积分
                            </div>
                          </div>
                          <div>
                            <div className="text-[var(--text-muted)]">涉及资料</div>
                            <div className="mt-0.5 font-medium text-[var(--text-primary)]">
                              {pendingApproval.involved_assets.length > 0
                                ? pendingApproval.involved_assets.join('、')
                                : '无附件'}
                            </div>
                          </div>
                        </div>

                        {pendingApproval.approval_type === 'private_data_outbound' && (
                          <label className="mt-3 flex items-center gap-2 text-[13px] text-[var(--text-secondary)]">
                            <input
                              type="checkbox"
                              checked={approveConv}
                              onChange={(e) => setApproveConv(e.target.checked)}
                            />
                            <span>本次对话后续轮次允许继续使用这些资料（可随时撤销）</span>
                          </label>
                        )}

                        <div className="mt-4 flex flex-wrap gap-2.5">
                          <button
                            type="button"
                            disabled={isApprovalSubmitting}
                            onClick={() => void decideApproval(pendingApproval.id, 'approved', approveConv)}
                            className="h-10 rounded-xl bg-[var(--accent)] px-4 text-sm font-medium text-white transition hover:bg-[var(--accent-hover)] disabled:opacity-40"
                          >
                            同意并继续
                          </button>
                          <button
                            type="button"
                            disabled={isApprovalSubmitting}
                            onClick={() => void decideApproval(pendingApproval.id, 'rejected', false)}
                            className="h-10 rounded-xl border border-[var(--border-strong)] px-4 text-sm font-medium text-[var(--text-secondary)] transition hover:text-[var(--danger)] disabled:opacity-40"
                          >
                            拒绝
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>

            <div className="shrink-0 bg-[var(--bg-app)] px-4 pb-4 pt-2 sm:px-8">
              <div className="mx-auto w-full max-w-[740px]">{renderComposer(false)}</div>
            </div>
          </>
        )}
      </div>
    </div>
  );
};
