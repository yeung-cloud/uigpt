import { Plus, Trash2 } from 'lucide-react';
import { useVeyloStore } from '../../store/useVeyloStore';

export function ConversationHistory({ onSelectDone }: { onSelectDone?: () => void }) {
  const { conversations, activeConversationId, selectConversation, deleteConversation, startNewConversation } =
    useVeyloStore();
  if (!conversations.length) return null;

  return (
    <div className="history-list">
      <div className="history-heading">
        <span className="text-[13px] font-semibold text-[var(--text-secondary)]">
          历史对话
        </span>
        <button
          type="button"
          onClick={() => {
            startNewConversation();
            onSelectDone?.();
          }}
          className="history-new"
        >
          <Plus className="h-4 w-4" />
          <span>新建</span>
        </button>
      </div>

      <div className="history-scroll">
        <div className="flex flex-col gap-1">
          {conversations.map((c) => {
            const isCurrent = activeConversationId === c.id;
            return (
              <div
                key={c.id}
                className={`group flex items-center justify-between rounded-[10px] px-3 py-1.5 text-sm transition ${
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
}
