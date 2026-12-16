import React, { useEffect } from 'react';
import {
  MessageSquare,
  Image as ImageIcon,
  Film,
  FolderKanban,
  Blocks,
  Clock,
  Sun,
  Moon,
  SlidersHorizontal,
  X,
  AlertCircle,
} from 'lucide-react';
import { useVeyloStore } from '../store/useVeyloStore';
import type { WorkspaceTab } from '../types/veylo';
import { BrandMark } from './BrandMark';

const DESKTOP_NAV_ITEMS: {
  id: WorkspaceTab;
  label: string;
  icon: React.FC<{ className?: string }>;
}[] = [
  { id: 'chat', label: '对话', icon: MessageSquare },
  { id: 'image-studio', label: '图片', icon: ImageIcon },
  { id: 'video-studio', label: '视频', icon: Film },
  { id: 'space', label: '资料', icon: FolderKanban },
  { id: 'automations', label: '定时', icon: Clock },
  { id: 'mcp', label: '扩展', icon: Blocks },
];

const MOBILE_NAV_ITEMS: {
  id: WorkspaceTab;
  label: string;
  icon: React.FC<{ className?: string }>;
}[] = [
  { id: 'chat', label: '对话', icon: MessageSquare },
  { id: 'image-studio', label: '图片', icon: ImageIcon },
  { id: 'video-studio', label: '视频', icon: Film },
  { id: 'space', label: '资料', icon: FolderKanban },
  { id: 'settings', label: '设置', icon: SlidersHorizontal },
];

export const AppShell: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const {
    activeTab,
    theme,
    toastMessage,
    errorMessage,
    setActiveTab,
    toggleTheme,
    clearToast,
    clearError,
  } = useVeyloStore();

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
  }, [theme]);

  useEffect(() => {
    if (!toastMessage) return;
    const timer = setTimeout(() => clearToast(), 3600);
    return () => clearTimeout(timer);
  }, [toastMessage, clearToast]);

  return (
    <div className="flex h-screen w-full flex-col overflow-hidden bg-[var(--bg-app)] text-[var(--text-primary)] md:flex-row">
      {/* 桌面端固定窄导航栏（历史会话仅出现在主对话区） */}
      <aside
        aria-label="主导航"
        className="hidden w-[76px] shrink-0 flex-col items-center border-r border-[var(--border-subtle)] bg-[var(--bg-surface)] py-4 md:flex"
      >
        <button
          type="button"
          onClick={() => setActiveTab('chat')}
          className="mb-6 flex flex-col items-center gap-1 rounded-xl p-1.5 transition hover:opacity-85"
          title="Veylo 首页"
          aria-label="Veylo 首页"
        >
          <BrandMark size="md" />
        </button>

        <nav className="flex w-full flex-1 flex-col items-center gap-1.5 px-2">
          {DESKTOP_NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveTab(item.id)}
                aria-current={active ? 'page' : undefined}
                className={`flex w-full flex-col items-center justify-center gap-1 rounded-xl py-2.5 text-xs font-medium transition ${
                  active
                    ? 'bg-[var(--accent-soft)] text-[var(--accent-text)]'
                    : 'text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]'
                }`}
                title={item.label}
              >
                <Icon className="h-5 w-5" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="mt-auto flex w-full flex-col items-center gap-1.5 border-t border-[var(--border-subtle)] px-2 pt-3">
          <button
            type="button"
            onClick={() => setActiveTab('settings')}
            aria-current={activeTab === 'settings' ? 'page' : undefined}
            className={`flex w-full flex-col items-center justify-center gap-1 rounded-xl py-2.5 text-xs font-medium transition ${
              activeTab === 'settings'
                ? 'bg-[var(--accent-soft)] text-[var(--accent-text)]'
                : 'text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]'
            }`}
            title="设置、记忆与积分"
          >
            <SlidersHorizontal className="h-5 w-5" />
            <span>设置</span>
          </button>

          <button
            type="button"
            onClick={toggleTheme}
            className="flex h-10 w-10 items-center justify-center rounded-xl text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
            title={theme === 'light' ? '切换深色模式' : '切换浅色模式'}
            aria-label={theme === 'light' ? '切换深色模式' : '切换浅色模式'}
          >
            {theme === 'light' ? <Moon className="h-5 w-5" /> : <Sun className="h-5 w-5" />}
          </button>
        </div>
      </aside>

      {/* 主内容区域 */}
      <main className="relative flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
        {errorMessage && (
          <div
            role="alert"
            className="flex shrink-0 items-center justify-between border-b border-[var(--danger)]/25 bg-[var(--danger-soft)] px-4 py-3 text-sm text-[var(--danger)] sm:px-6"
          >
            <div className="flex min-w-0 items-center gap-2">
              <AlertCircle className="h-[18px] w-[18px] shrink-0" />
              <span className="truncate">{errorMessage}</span>
            </div>
            <button
              type="button"
              onClick={clearError}
              className="ml-3 shrink-0 rounded-lg p-1.5 hover:bg-[var(--danger)]/10"
              aria-label="关闭提示"
            >
              <X className="h-[18px] w-[18px]" />
            </button>
          </div>
        )}

        <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">{children}</div>

        {toastMessage && (
          <div
            role="status"
            className="pointer-events-auto fixed bottom-20 right-4 z-40 flex max-w-[calc(100vw-2rem)] items-center gap-2.5 rounded-xl border border-[var(--border-strong)] bg-[var(--bg-elevated)] px-4 py-3 text-sm text-[var(--text-primary)] shadow-md md:bottom-6 md:right-6"
          >
            <span className="h-2 w-2 shrink-0 rounded-full bg-[var(--accent)]" />
            <span className="truncate">{toastMessage}</span>
            <button
              type="button"
              onClick={clearToast}
              className="ml-1 shrink-0 text-[var(--text-muted)] hover:text-[var(--text-primary)]"
              aria-label="关闭消息"
            >
              <X className="h-[18px] w-[18px]" />
            </button>
          </div>
        )}
      </main>

      {/* 移动端底部导航栏 */}
      <nav
        aria-label="移动端导航"
        className="flex h-16 shrink-0 items-center justify-around border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] px-1 md:hidden"
      >
        {MOBILE_NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = activeTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setActiveTab(item.id)}
              aria-current={active ? 'page' : undefined}
              className={`flex min-w-0 flex-1 flex-col items-center justify-center gap-1 rounded-xl py-1.5 text-xs font-medium transition ${
                active ? 'text-[var(--accent-text)]' : 'text-[var(--text-secondary)]'
              }`}
            >
              <Icon className="h-5 w-5 shrink-0" />
              <span className="truncate">{item.label}</span>
            </button>
          );
        })}
      </nav>
    </div>
  );
};
