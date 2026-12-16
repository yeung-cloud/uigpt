import React, { useEffect, useRef, useState } from 'react';
import { Upload, MessageSquarePlus, Image as ImageIcon, Film } from 'lucide-react';
import { useVeyloStore } from '../../store/useVeyloStore';
import { AssetPreview, DownloadAssetButton } from '../../components/AssetPreview';

const KIND_LABELS: Record<string, string> = {
  all: '全部',
  image: '图片',
  video: '视频',
  document: '文档',
  spreadsheet: '表格',
  model3d: '3D 模型',
};

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export const SpaceWorkspace: React.FC = () => {
  const {
    assets,
    assetVersionsByAssetId,
    uploadAssetFile,
    loadAssetVersions,
    attachVersionToChatDraft,
    addAssetToActiveCanvas,
    setActiveTab,
  } = useVeyloStore();

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [filterKind, setFilterKind] = useState<string>('all');
  const fileRef = useRef<HTMLInputElement | null>(null);

  const filteredAssets =
    filterKind === 'all' ? assets : assets.filter((a) => a.kind === filterKind);
  const selected =
    filteredAssets.find((a) => a.id === selectedId) ?? filteredAssets[0] ?? null;

  useEffect(() => {
    if (selected) void loadAssetVersions(selected.id);
  }, [selected?.id, loadAssetVersions]);

  const versions = selected ? assetVersionsByAssetId[selected.id] ?? [] : [];

  return (
    <div className="flex h-full min-w-0 flex-col overflow-hidden bg-[var(--bg-app)]">
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-3 sm:px-6">
        <div className="flex flex-wrap items-center gap-4">
          <h1 className="text-base font-semibold text-[var(--text-primary)]">
            资料空间 ({assets.length})
          </h1>
          <div className="flex flex-wrap items-center gap-1">
            {Object.entries(KIND_LABELS).map(([k, label]) => (
              <button
                key={k}
                type="button"
                onClick={() => setFilterKind(k)}
                className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                  filterKind === k
                    ? 'bg-[var(--accent-soft)] text-[var(--accent-text)]'
                    : 'text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div>
          <input
            ref={fileRef}
            type="file"
            className="hidden"
            onChange={async (e) => {
              const f = e.target.files?.[0];
              if (!f) return;
              const kind = f.type.startsWith('image/')
                ? 'image'
                : f.type.startsWith('video/')
                  ? 'video'
                  : f.name.endsWith('.xlsx') || f.name.endsWith('.csv')
                    ? 'spreadsheet'
                    : 'document';
              await uploadAssetFile(f, kind);
              e.target.value = '';
            }}
          />
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent)] px-3.5 py-1.5 text-xs font-medium text-white transition hover:bg-[var(--accent-hover)]"
          >
            <Upload className="h-3.5 w-3.5" /> 上传文件
          </button>
        </div>
      </header>

      <div className="flex min-h-0 flex-1 flex-col overflow-hidden lg:flex-row">
        <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-6">
          {filteredAssets.length === 0 ? (
            <div className="py-16 text-left">
              <p className="text-sm font-medium text-[var(--text-primary)]">当前分类下暂无资料</p>
              <p className="mt-1 text-xs text-[var(--text-secondary)]">
                点击右上角「上传文件」，或在对话、图片、视频工作台生成的作品都会自动归档到这里。
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {filteredAssets.map((asset) => {
                const isSelected = selected?.id === asset.id;
                return (
                  <button
                    key={asset.id}
                    type="button"
                    onClick={() => setSelectedId(asset.id)}
                    className={`flex flex-col rounded-md border bg-[var(--bg-surface)] p-3 text-left transition ${
                      isSelected
                        ? 'border-[var(--accent)] ring-2 ring-[var(--accent-soft)]'
                        : 'border-[var(--border-subtle)] hover:border-[var(--border-strong)]'
                    }`}
                  >
                    <AssetPreview
                      versionId={asset.selected_version_id}
                      mimeType={asset.mime_type}
                      name={asset.name}
                      className="mb-3 h-36 w-full"
                    />
                    <div className="w-full truncate text-sm font-medium text-[var(--text-primary)]">
                      {asset.name}
                    </div>
                    <div className="mt-1 text-xs text-[var(--text-muted)]">
                      {KIND_LABELS[asset.kind] ?? asset.kind}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {selected && (
          <aside className="flex w-full shrink-0 flex-col gap-5 overflow-y-auto border-t border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-5 text-xs lg:w-80 lg:border-l lg:border-t-0">
            <div>
              <div className="text-[11px] font-medium text-[var(--text-muted)]">
                {KIND_LABELS[selected.kind] ?? selected.kind}
              </div>
              <div className="mt-1 break-all text-base font-semibold text-[var(--text-primary)]">
                {selected.name}
              </div>
            </div>

            {selected.selected_version_id && (
              <div className="flex flex-wrap gap-2">
                <DownloadAssetButton
                  versionId={selected.selected_version_id}
                  filename={selected.name}
                />
                <button
                  type="button"
                  onClick={() => {
                    attachVersionToChatDraft(selected.selected_version_id!);
                    setActiveTab('chat');
                  }}
                  className="inline-flex items-center gap-1 rounded-md bg-[var(--accent)] px-3 py-1.5 text-xs font-medium text-white transition hover:bg-[var(--accent-hover)]"
                >
                  <MessageSquarePlus className="h-3.5 w-3.5" /> 引用到对话
                </button>
                {selected.kind === 'image' && (
                  <button
                    type="button"
                    onClick={async () => {
                      await addAssetToActiveCanvas(
                        selected.id,
                        selected.selected_version_id!,
                        selected.name
                      );
                      setActiveTab('image-studio');
                    }}
                    className="inline-flex items-center gap-1 rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-app)]"
                  >
                    <ImageIcon className="h-3.5 w-3.5" /> 加入图片画布
                  </button>
                )}
                {(selected.kind === 'image' || selected.kind === 'video') && (
                  <button
                    type="button"
                    onClick={() => setActiveTab('video-studio')}
                    className="inline-flex items-center gap-1 rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-app)]"
                  >
                    <Film className="h-3.5 w-3.5" /> 前往视频工作台
                  </button>
                )}
              </div>
            )}

            <div className="border-t border-[var(--border-subtle)] pt-4">
              <div className="mb-2.5 font-semibold text-[var(--text-secondary)]">
                版本记录 ({versions.length})
              </div>
              <div className="divide-y divide-[var(--border-subtle)] rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
                {versions.map((v) => (
                  <div key={v.id} className="p-3">
                    <div className="flex justify-between font-medium text-[var(--text-primary)]">
                      <span>第 {v.version_number} 版</span>
                      <span className="tabular-nums text-[var(--text-muted)]">
                        {formatFileSize(v.size_bytes)}
                      </span>
                    </div>
                    <div className="mt-1 text-xs text-[var(--text-secondary)]">
                      {v.summary || '已保存'}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </aside>
        )}
      </div>
    </div>
  );
};
