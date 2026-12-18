import { ResourceRate, SourcePicker, sourceLabels, useTaskRestriction } from '../commerce/Services';
import React, { useState } from 'react';
import { Play, Pause, Trash2, Zap, Plus } from 'lucide-react';
import { useVeyloStore } from '../../store/useVeyloStore';

const SCHEDULE_PRESETS = [
  { label: '每周一上午 9:00', cron: '0 9 * * 1' },
  { label: '每天上午 9:00', cron: '0 9 * * *' },
  { label: '每工作日早 8:30', cron: '30 8 * * 1-5' },
  { label: '每周五下午 17:00', cron: '0 17 * * 5' },
];

export const AutomationsWorkspace: React.FC = () => {
  const { automations, createAutomation, toggleAutomation, deleteAutomation, triggerAutomationNow } =
    useVeyloStore();

  const restriction = useTaskRestriction('automation');
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState('');
  const [instruction, setInstruction] = useState('');
  const [cron, setCron] = useState('0 9 * * 1');

  return (
    <div className="utility-page schedules">
      <header className="page-bar">
        <h1 className="text-base font-semibold text-[var(--text-primary)]">定时任务</h1>
      </header>

      <div className="flex-1 overflow-y-auto px-4 py-8 sm:px-6">
        <div className="mx-auto max-w-4xl space-y-8">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!name.trim() || !instruction.trim()) return;
              if (busy || restriction) return;
              setBusy(true);
              try {
                await createAutomation(name.trim(), instruction.trim(), cron.trim());
                setName('');
                setInstruction('');
              } catch (err) {
                useVeyloStore.setState({ errorMessage: err instanceof Error ? err.message : '创建计划失败' });
              } finally {
                setBusy(false);
              }
            }}
            className="create-panel space-y-4"
          >
            <div>
              <h2 className="text-lg font-semibold text-[var(--text-primary)]">新建定时计划</h2>
              <p className="mt-1 text-xs text-[var(--text-secondary)]">
                设定固定周期，让 Veylo 按时整理资料并把结果归档到资料空间。
              </p>
            </div>

            <div className="schedule-fields">
              <div>
                <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">
                  任务名称
                </label>
                <input
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="例如：每周行业动态简报"
                  className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">
                  执行周期
                </label>
                <div className="flex gap-2">
                  <select
                    aria-label="选择常用周期"
                    value={SCHEDULE_PRESETS.some((p) => p.cron === cron) ? cron : 'custom'}
                    onChange={(e) => {
                      if (e.target.value !== 'custom') setCron(e.target.value);
                    }}
                    className="flex-1 rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-2.5 py-2 text-xs"
                  >
                    {SCHEDULE_PRESETS.map((p) => (
                      <option key={p.cron} value={p.cron}>
                        {p.label}
                      </option>
                    ))}
                    <option value="custom">自定义表达式</option>
                  </select>
                  <input
                    value={cron}
                    onChange={(e) => setCron(e.target.value)}
                    placeholder="0 9 * * 1"
                    className="w-28 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2.5 py-2 font-mono text-xs"
                  />
                </div>
              </div>
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">
                执行内容
              </label>
              <textarea
                required
                rows={2}
                value={instruction}
                onChange={(e) => setInstruction(e.target.value)}
                placeholder="描述每次执行需要完成的工作，例如：汇总本周核心指标并生成一页摘要文档"
                className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 py-2 text-sm"
              />
            </div>

            <div className="flex flex-wrap items-center justify-end gap-3">
              <ResourceRate tool="automation" />
              <SourcePicker />
              <button
                disabled={busy || !!restriction}
                type="submit"
                className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent)] px-4 py-2 text-xs font-medium text-white transition hover:bg-[var(--accent-hover)]"
              >
                <Plus className="h-3.5 w-3.5" /> 创建定时计划
              </button>
            </div>
          </form>

          <section className="space-y-3">
            <h2 className="text-sm font-semibold text-[var(--text-primary)]">
              已有计划 ({automations.length})
            </h2>

            {automations.length === 0 ? (
              <div className="empty-collection">
                还没有定时任务，可以在上方创建第一个计划。
              </div>
            ) : (
              <div className="item-list">
                {automations.map((task) => (
                  <div
                    key={task.id}
                    className="item-row"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold text-[var(--text-primary)]">
                          {task.name}
                        </span>
                        <span
                          className={`rounded px-2 py-0.5 text-[11px] font-medium ${
                            task.enabled
                              ? 'bg-[var(--success-soft)] text-[var(--success)]'
                              : 'bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                          }`}
                        >
                          {task.enabled ? '运行中' : '已暂停'}
                        </span>
                      </div>
                      <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">
                        {task.instruction}
                      </p>
                      <div className="mt-2 flex flex-wrap gap-3 text-xs text-[var(--text-muted)]">
                        {task.source && <span>{sourceLabels[task.source]}</span>}
                        <span>周期：{task.cron_or_label}</span>
                        <span>时区：{task.timezone}</span>
                        {task.next_run_utc && <span>下次执行：{task.next_run_utc}</span>}
                      </div>
                    </div>

                    <div className="item-actions">
                      {task.enabled && (
                        <button
                          type="button"
                          disabled={!!restriction}
                          onClick={() => void triggerAutomationNow(task.id)}
                          className="inline-flex items-center gap-1 rounded-md bg-[var(--accent-soft)] px-3 py-1.5 text-xs font-medium text-[var(--accent-text)] hover:opacity-85"
                        >
                          <Zap className="h-3.5 w-3.5" /> 立即执行
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => void toggleAutomation(task.id, !task.enabled)}
                        className="inline-flex items-center gap-1 rounded-md border border-[var(--border-strong)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-subtle)]"
                      >
                        {task.enabled ? (
                          <>
                            <Pause className="h-3.5 w-3.5" /> 暂停
                          </>
                        ) : (
                          <>
                            <Play className="h-3.5 w-3.5" /> 恢复
                          </>
                        )}
                      </button>
                      <button
                        type="button"
                        onClick={() => void deleteAutomation(task.id)}
                        className="rounded-md border border-[var(--border-subtle)] p-1.5 text-[var(--text-muted)] hover:text-[var(--danger)]"
                        aria-label={`删除定时任务 ${task.name}`}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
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
