import React, { useEffect, useState } from 'react';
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
  PanelLeftClose,
  PanelLeftOpen,
  X,
  AlertCircle,
} from 'lucide-react';
import { useVeyloStore } from '../store/useVeyloStore';
import type { WorkspaceTab } from '../types/veylo';
import { ConversationHistory } from '../features/chat/ConversationHistory';
import { BrandMark } from './BrandMark';

const DESKTOP_NAV_ITEMS: {
  id: WorkspaceTab;
  label: string;
  icon: React.FC<{ className?: string }>;
}[] = [
  { id: 'chat', label: '对话', icon: MessageSquare },
  { id: 'image-studio', label: '图片工作台', icon: ImageIcon },
  { id: 'video-studio', label: '视频工作台', icon: Film },
  { id: 'space', label: '资料空间', icon: FolderKanban },
  { id: 'automations', label: '定时任务', icon: Clock },
  { id: 'mcp', label: '工具扩展', icon: Blocks },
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

  const [collapsed, setCollapsed] = useState(false);
  const collapseLabel = collapsed ? '展开侧边栏' : '收起侧边栏';
  const themeLabel = theme === 'light' ? '切换深色模式' : '切换浅色模式';

  useEffect(() => {
    if (!toastMessage) return;
    const timer = setTimeout(() => clearToast(), 3600);
    return () => clearTimeout(timer);
  }, [toastMessage, clearToast]);

  return (
    <div className="workspace">
      <aside aria-label="主导航" className="sidebar" data-collapsed={collapsed}>
        <div className="sidebar-brand">
          <button type="button" onClick={() => setActiveTab('chat')} aria-label="Veylo 首页">
            <BrandMark />
            <span>Veylo</span>
          </button>
          <button
            type="button"
            aria-label={collapseLabel}
            title={collapseLabel}
            aria-expanded={!collapsed}
            onClick={() => setCollapsed(!collapsed)}
          >
            {collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
          </button>
        </div>
        <div className="sidebar-body">
          <nav>
            {DESKTOP_NAV_ITEMS.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                title={label}
                aria-label={label}
                aria-current={activeTab === id ? 'page' : undefined}
                onClick={() => setActiveTab(id)}
              >
                <Icon className="nav-icon" />
                <span>{label}</span>
              </button>
            ))}
          </nav>
          {activeTab === 'chat' && !collapsed && <ConversationHistory />}
        </div>
        <div className="sidebar-footer">
          <button
            type="button"
            title="设置、记忆与积分"
            aria-label="设置"
            aria-current={activeTab === 'settings' ? 'page' : undefined}
            onClick={() => setActiveTab('settings')}
          >
            <SlidersHorizontal size={18} />
            <span>设置</span>
          </button>
          <button type="button" onClick={toggleTheme} title={themeLabel} aria-label={themeLabel}>
            {theme === 'light' ? <Moon size={18} /> : <Sun size={18} />}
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
        className="mobile-nav"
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
