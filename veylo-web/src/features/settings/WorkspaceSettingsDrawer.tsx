import React, { useState } from 'react';
import {
  ArrowLeft,
  Brain,
  ShieldAlert,
  Trash2,
  Edit3,
  Check,
  Wallet,
  Plus,
  LogOut,
  Sun,
  Moon,
  Clock,
  Blocks,
} from 'lucide-react';
import { useVeyloStore } from '../../store/useVeyloStore';

const LEDGER_STATE_LABELS: Record<'held' | 'settled' | 'released', string> = {
  held: '预占中',
  settled: '已结算',
  released: '已退回',
};

export const SettingsPage: React.FC = () => {
  const {
    user,
    theme,
    memories,
    creditLedger,
    leaveSettings,
    setActiveTab,
    toggleTheme,
    logout,
    toggleMemoryEnabled,
    addMemory,
    updateMemory,
    deleteMemory,
  } = useVeyloStore();

  const [newMem, setNewMem] = useState('');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState('');

  return (
    <div className="flex h-full min-w-0 flex-col overflow-hidden bg-[var(--bg-app)]">
      <header className="flex h-14 shrink-0 items-center justify-between border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 sm:px-6">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={leaveSettings}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>返回</span>
          </button>
          <h1 className="text-base font-semibold text-[var(--text-primary)]">设置、记忆与积分</h1>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={toggleTheme}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
          >
            {theme === 'light' ? <Moon className="h-3.5 w-3.5" /> : <Sun className="h-3.5 w-3.5" />}
            <span>{theme === 'light' ? '深色模式' : '浅色模式'}</span>
          </button>
          <button
            type="button"
            onClick={logout}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:border-[var(--danger)]/40 hover:text-[var(--danger)]"
          >
            <LogOut className="h-3.5 w-3.5" />
            <span>退出登录</span>
          </button>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto px-4 py-8 sm:px-6">
        <div className="mx-auto max-w-3xl space-y-10">
          {/* 账号概览与移动端快捷入口 */}
          <section className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--border-subtle)] pb-6">
            <div>
              <div className="text-xs text-[var(--text-muted)]">当前账号</div>
              <div className="mt-1 text-lg font-semibold text-[var(--text-primary)]">
                {user?.username ?? '未登录'}
              </div>
              {user?.email && (
                <div className="mt-0.5 text-xs text-[var(--text-secondary)]">{user.email}</div>
              )}
            </div>

            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => setActiveTab('automations')}
                className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 py-2 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)]"
              >
                <Clock className="h-3.5 w-3.5 text-[var(--accent)]" />
                定时任务
              </button>
              <button
                type="button"
                onClick={() => setActiveTab('mcp')}
                className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 py-2 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)]"
              >
                <Blocks className="h-3.5 w-3.5 text-[var(--accent)]" />
                工具扩展
              </button>
            </div>
          </section>

          {/* 长期记忆 */}
          <section className="space-y-4 border-b border-[var(--border-subtle)] pb-8">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-2 text-base font-semibold text-[var(--text-primary)]">
                  <Brain className="h-4 w-4 text-[var(--accent)]" />
                  <span>长期记忆</span>
                </div>
                <p className="mt-1 text-xs text-[var(--text-secondary)]">
                  记录您的常用表达风格、行业背景与协作偏好，敏感信息会自动保护。
                </p>
              </div>
              <button
                type="button"
                onClick={() => void toggleMemoryEnabled()}
                className={`rounded-md border px-3 py-1.5 text-xs font-medium transition ${
                  user?.memory_enabled
                    ? 'border-[var(--success)]/30 bg-[var(--success-soft)] text-[var(--success)]'
                    : 'border-[var(--border-subtle)] bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                }`}
              >
                {user?.memory_enabled ? '已开启' : '已关闭'}
              </button>
            </div>

            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!newMem.trim()) return;
                await addMemory(newMem);
                setNewMem('');
              }}
              className="flex flex-col gap-2 sm:flex-row"
            >
              <input
                value={newMem}
                onChange={(e) => setNewMem(e.target.value)}
                placeholder="添加个人偏好，例如：汇报文档默认使用简明要点与表格对比…"
                className="flex-1 rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 py-2 text-sm"
              />
              <button
                type="submit"
                disabled={!newMem.trim()}
                className="inline-flex items-center justify-center gap-1.5 rounded-md bg-[var(--accent)] px-4 py-2 text-xs font-medium text-white transition hover:bg-[var(--accent-hover)] disabled:opacity-40"
              >
                <Plus className="h-3.5 w-3.5" /> 添加记忆
              </button>
            </form>

            {memories.length === 0 ? (
              <div className="py-4 text-xs text-[var(--text-muted)]">暂无保存的个人记忆。</div>
            ) : (
              <div className="divide-y divide-[var(--border-subtle)] rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
                {memories.map((mem) => (
                  <div
                    key={mem.id}
                    className={`p-4 text-sm ${
                      mem.external_pollution_blocked ? 'bg-[var(--warning-soft)]' : ''
                    }`}
                  >
                    {editingId === mem.id ? (
                      <div className="space-y-2.5">
                        <textarea
                          rows={2}
                          value={editDraft}
                          onChange={(e) => setEditDraft(e.target.value)}
                          className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] p-2 text-sm"
                        />
                        <div className="flex justify-end gap-2 text-xs">
                          <button
                            type="button"
                            onClick={() => setEditingId(null)}
                            className="rounded-md border border-[var(--border-subtle)] px-3 py-1"
                          >
                            取消
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              await updateMemory(mem.id, editDraft);
                              setEditingId(null);
                            }}
                            className="inline-flex items-center gap-1 rounded-md bg-[var(--accent)] px-3 py-1 font-medium text-white"
                          >
                            <Check className="h-3 w-3" /> 保存
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex min-w-0 flex-1 items-start gap-2">
                          {mem.external_pollution_blocked && (
                            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-[var(--warning)]" />
                          )}
                          <div>
                            <p className="leading-relaxed text-[var(--text-primary)]">{mem.content}</p>
                            <div className="mt-1 text-xs text-[var(--text-muted)]">
                              {mem.external_pollution_blocked
                                ? '已拦截外部内容写入，仅作提醒'
                                : mem.source_run_id
                                  ? '来自对话提炼'
                                  : '手动添加'}
                            </div>
                          </div>
                        </div>

                        <div className="flex shrink-0 items-center gap-1.5">
                          {!mem.external_pollution_blocked && (
                            <button
                              type="button"
                              onClick={() => {
                                setEditingId(mem.id);
                                setEditDraft(mem.content);
                              }}
                              className="rounded p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                              aria-label="编辑记忆"
                            >
                              <Edit3 className="h-3.5 w-3.5" />
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => void deleteMemory(mem.id)}
                            className="rounded p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-subtle)] hover:text-[var(--danger)]"
                            aria-label="删除记忆"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* 积分余额与用量明细 */}
          <section className="space-y-4">
            <div className="flex flex-wrap items-baseline justify-between gap-3">
              <div className="flex items-center gap-2 text-base font-semibold text-[var(--text-primary)]">
                <Wallet className="h-4 w-4 text-[var(--accent)]" />
                <span>积分与用量明细</span>
              </div>
              <div className="flex items-baseline gap-4 text-sm">
                <span>
                  可用积分{' '}
                  <strong className="text-lg font-semibold tabular-nums text-[var(--accent-text)]">
                    {user?.credits ?? 0}
                  </strong>
                </span>
                <span className="text-xs text-[var(--text-muted)] tabular-nums">
                  预占中 {user?.held_credits ?? 0}
                </span>
              </div>
            </div>

            {creditLedger.length === 0 ? (
              <div className="py-4 text-xs text-[var(--text-muted)]">暂无积分使用记录。</div>
            ) : (
              <div className="divide-y divide-[var(--border-subtle)] rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
                {creditLedger.map((item) => (
                  <div
                    key={item.id}
                    className="flex items-center justify-between gap-3 px-4 py-3 text-sm"
                  >
                    <div className="min-w-0">
                      <div className="truncate font-medium text-[var(--text-primary)]">
                        {item.action}
                      </div>
                      <div className="mt-0.5 text-xs text-[var(--text-muted)]">
                        {LEDGER_STATE_LABELS[item.state] ?? item.state}
                      </div>
                    </div>
                    <div className="shrink-0 text-right font-semibold tabular-nums text-[var(--text-primary)]">
                      -{item.amount}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
};
