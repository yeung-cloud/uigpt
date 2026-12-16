import React, { useState } from 'react';
import { Plus, Ban, Wrench } from 'lucide-react';
import { useVeyloStore } from '../../store/useVeyloStore';
import type { BackendMcpServer } from '../../lib/apiClient';

const POLICY_OPTIONS: { value: BackendMcpServer['policy']; label: string }[] = [
  { value: 'prompt', label: '每次使用前询问' },
  { value: 'writes', label: '修改操作前询问' },
  { value: 'auto', label: '按工具风险自动判断' },
  { value: 'approve', label: '始终自动允许' },
];

export const McpWorkspace: React.FC = () => {
  const { mcpServers, addMcpServer, updateMcpPolicy, revokeMcpServer } = useVeyloStore();
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [name, setName] = useState('');
  const [transport, setTransport] = useState('stdio:');
  const [desc, setDesc] = useState('');
  const [policy, setPolicy] = useState<BackendMcpServer['policy']>('prompt');

  return (
    <div className="flex h-full min-w-0 flex-col overflow-hidden bg-[var(--bg-app)]">
      <header className="flex h-14 shrink-0 items-center justify-between border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 sm:px-6">
        <h1 className="text-base font-semibold text-[var(--text-primary)]">工具扩展</h1>
        <button
          type="button"
          onClick={() => setShowCreateForm((v) => !v)}
          className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent)] px-3.5 py-1.5 text-xs font-medium text-white transition hover:bg-[var(--accent-hover)]"
        >
          <Plus className="h-3.5 w-3.5" />
          <span>{showCreateForm ? '收起表单' : '添加扩展工具'}</span>
        </button>
      </header>

      <div className="flex-1 overflow-y-auto px-4 py-8 sm:px-6">
        <div className="mx-auto max-w-4xl space-y-6">
          {showCreateForm && (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                await addMcpServer(name.trim(), transport.trim(), desc.trim(), policy);
                setName('');
                setTransport('stdio:');
                setDesc('');
                setShowCreateForm(false);
              }}
              className="space-y-4 rounded-md border border-[var(--border-strong)] bg-[var(--bg-subtle)] p-5"
            >
              <div className="text-sm font-semibold text-[var(--text-primary)]">连接自定义扩展工具</div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                    扩展名称
                  </label>
                  <input
                    required
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="例如：内部知识库查询"
                    className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                    使用前确认方式
                  </label>
                  <select
                    value={policy}
                    onChange={(e) => setPolicy(e.target.value as BackendMcpServer['policy'])}
                    className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 py-2 text-sm"
                  >
                    {POLICY_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                  连接地址或启动命令
                </label>
                <input
                  required
                  value={transport}
                  onChange={(e) => setTransport(e.target.value)}
                  placeholder="stdio:python3 /path/to/server.py"
                  className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 py-2 font-mono text-xs"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                  用途说明（可选）
                </label>
                <input
                  value={desc}
                  onChange={(e) => setDesc(e.target.value)}
                  placeholder="简述该扩展提供的能力"
                  className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 py-2 text-sm"
                />
              </div>

              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setShowCreateForm(false)}
                  className="rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 py-1.5 text-xs font-medium text-[var(--text-secondary)]"
                >
                  取消
                </button>
                <button
                  type="submit"
                  className="rounded-md bg-[var(--accent)] px-4 py-1.5 text-xs font-medium text-white transition hover:bg-[var(--accent-hover)]"
                >
                  连接扩展
                </button>
              </div>
            </form>
          )}

          {mcpServers.length === 0 ? (
            <div className="py-10 text-xs text-[var(--text-muted)]">暂无已连接的工具扩展。</div>
          ) : (
            <div className="divide-y divide-[var(--border-subtle)] rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
              {mcpServers.map((srv) => {
                const isConnected = srv.status === 'connected';
                return (
                  <div key={srv.id} className="p-5">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-base font-semibold text-[var(--text-primary)]">
                            {srv.name}
                          </span>
                          <span className="rounded bg-[var(--bg-subtle)] px-2 py-0.5 text-[11px] text-[var(--text-secondary)]">
                            {srv.kind === 'builtin' ? '内置' : '自定义'}
                          </span>
                          <span
                            className={`rounded px-2 py-0.5 text-[11px] font-medium ${
                              isConnected
                                ? 'bg-[var(--success-soft)] text-[var(--success)]'
                                : 'bg-[var(--danger-soft)] text-[var(--danger)]'
                            }`}
                          >
                            {isConnected ? '已连接' : '已停用'}
                          </span>
                        </div>
                        {srv.description && (
                          <p className="mt-1.5 text-sm text-[var(--text-secondary)]">
                            {srv.description}
                          </p>
                        )}
                      </div>

                      <div className="flex shrink-0 items-center gap-2">
                        <select
                          aria-label={`${srv.name} 授权策略`}
                          value={srv.policy}
                          onChange={(e) =>
                            void updateMcpPolicy(srv.id, e.target.value as BackendMcpServer['policy'])
                          }
                          className="rounded-md border border-[var(--border-strong)] bg-[var(--bg-subtle)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
                        >
                          {POLICY_OPTIONS.map((opt) => (
                            <option key={opt.value} value={opt.value}>
                              {opt.label}
                            </option>
                          ))}
                        </select>
                        {isConnected && srv.kind === 'custom' && (
                          <button
                            type="button"
                            onClick={() => void revokeMcpServer(srv.id)}
                            className="inline-flex items-center gap-1 rounded-md border border-[var(--danger)]/40 px-2.5 py-1.5 text-xs font-medium text-[var(--danger)] hover:bg-[var(--danger-soft)]"
                          >
                            <Ban className="h-3.5 w-3.5" /> 停用
                          </button>
                        )}
                      </div>
                    </div>

                    {srv.tools.length > 0 && (
                      <div className="mt-3.5 flex flex-wrap gap-2 border-t border-[var(--border-subtle)] pt-3.5">
                        {srv.tools.map((t) => (
                          <span
                            key={t.name}
                            title={t.description ?? t.name}
                            className="inline-flex items-center gap-1.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2.5 py-1 text-xs text-[var(--text-secondary)]"
                          >
                            <Wrench className="h-3 w-3 text-[var(--text-muted)]" />
                            <span>{t.description || t.name}</span>
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
