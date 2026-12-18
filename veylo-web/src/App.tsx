import { veyloApi } from './lib/apiClient';
import { AdminPage } from './features/commerce/AdminPage';
import React, { useEffect } from 'react';
import { Loader2 } from 'lucide-react';
import { AppShell } from './components/AppShell';
import { AuthGate } from './features/auth/AuthGate';
import { ChatWorkspace } from './features/chat/ChatWorkspace';
import { ImageStudioWorkspace } from './features/image-studio/ImageStudioWorkspace';
import { VideoStudioWorkspace } from './features/video-studio/VideoStudioWorkspace';
import { SpaceWorkspace } from './features/space/SpaceWorkspace';
import { McpWorkspace } from './features/mcp/McpWorkspace';
import { AutomationsWorkspace } from './features/automations/AutomationsWorkspace';
import { SettingsPage } from './features/settings/WorkspaceSettingsDrawer';
import { useVeyloStore } from './store/useVeyloStore';

export const App: React.FC = () => {
  const { activeTab, user, theme, authLoading, bootstrapSession, logout } = useVeyloStore();

  useEffect(() => veyloApi.watchSession(logout), [logout]);

  useEffect(() => {
    void bootstrapSession();
  }, [bootstrapSession]);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
  }, [theme]);

  if (authLoading) {
    return (
      <div className="flex h-screen items-center justify-center gap-2.5 bg-[var(--bg-app)] text-sm text-[var(--text-secondary)]">
        <Loader2 className="h-4 w-4 animate-spin text-[var(--accent)]" />
        <span>正在恢复您的工作区…</span>
      </div>
    );
  }

  if (!user) {
    return <AuthGate />;
  }

  return (
    <AppShell key={user.id}>
      {activeTab === 'chat' && <ChatWorkspace />}
      {activeTab === 'image-studio' && <ImageStudioWorkspace />}
      {activeTab === 'video-studio' && <VideoStudioWorkspace />}
      {activeTab === 'space' && <SpaceWorkspace />}
      {activeTab === 'mcp' && <McpWorkspace />}
      {activeTab === 'automations' && <AutomationsWorkspace />}
      {activeTab === 'settings' && <SettingsPage />}
      {activeTab === 'admin' && user.role === 'admin' && user.commercial && <AdminPage />}
    </AppShell>
  );
};

export default App;
