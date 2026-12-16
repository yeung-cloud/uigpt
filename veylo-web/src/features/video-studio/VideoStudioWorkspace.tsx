import React, { useRef, useState } from 'react';
import {
  Lock,
  Play,
  Plus,
  Trash2,
  ArrowUp,
  ArrowDown,
  Edit3,
  Upload,
  Image as ImageIcon,
  FolderKanban,
  Info,
  AlertTriangle,
  Clock,
} from 'lucide-react';
import { useVeyloStore } from '../../store/useVeyloStore';
import { AssetPreview, DownloadAssetButton } from '../../components/AssetPreview';
import {
  addDraftShot,
  createEmptyStoryboardDraft,
  draftFromExistingProject,
  formatMissingMaterialHint,
  getMissingMaterialShotNumbers,
  getTotalDurationSec,
  moveDraftShot,
  removeDraftShot,
  toCreateProjectPayload,
  updateDraftShot,
  type StoryboardDraft,
} from './storyboardDraft';

export const VideoStudioWorkspace: React.FC = () => {
  const {
    videoProjects,
    activeVideoProject,
    assets,
    createVideoProject,
    selectVideoProject,
    selectShotVersion,
    renderActiveVideoProject,
    uploadAssetFile,
    setActiveTab,
  } = useVeyloStore();

  const [editorMode, setEditorMode] = useState<'view' | 'create' | 'revise'>('view');
  const [draft, setDraft] = useState<StoryboardDraft>(() => createEmptyStoryboardDraft());
  const [saving, setSaving] = useState(false);
  const [rendering, setRendering] = useState(false);
  const [uploadTargetLocalId, setUploadTargetLocalId] = useState<string | null>(null);
  const [uploadTargetShotId, setUploadTargetShotId] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const mediaAssets = assets.filter((a) => a.kind === 'image' || a.kind === 'video');

  const draftTotalDuration = getTotalDurationSec(draft.shots);
  const draftMissingShotNumbers = getMissingMaterialShotNumbers(draft.shots);
  const draftMissingHint = formatMissingMaterialHint(draftMissingShotNumbers);

  const activeTotalDuration = activeVideoProject
    ? getTotalDurationSec(activeVideoProject.shots)
    : 0;
  const activeMissingShotNumbers = activeVideoProject
    ? getMissingMaterialShotNumbers(activeVideoProject.shots)
    : [];
  const activeMissingHint = formatMissingMaterialHint(activeMissingShotNumbers);
  const canRenderActiveProject =
    Boolean(activeVideoProject) && activeMissingShotNumbers.length === 0;

  const openCreateMode = () => {
    setDraft(createEmptyStoryboardDraft());
    setEditorMode('create');
  };

  const openReviseMode = () => {
    if (!activeVideoProject) return;
    setDraft(draftFromExistingProject(activeVideoProject));
    setEditorMode('revise');
  };

  const triggerUploadForDraftShot = (localId: string) => {
    setUploadTargetShotId(null);
    setUploadTargetLocalId(localId);
    fileInputRef.current?.click();
  };

  const triggerUploadForProjectShot = (shotId: string) => {
    setUploadTargetLocalId(null);
    setUploadTargetShotId(shotId);
    fileInputRef.current?.click();
  };

  const handleSaveDraft = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draft.title.trim()) return;
    setSaving(true);
    try {
      const payload = toCreateProjectPayload(draft);
      await createVideoProject(payload.title, payload.script_summary, payload.shots);
      setEditorMode('view');
    } finally {
      setSaving(false);
    }
  };

  const handleUploadMaterial = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const kind = file.type.startsWith('video/') ? 'video' : 'image';
    const uploaded = await uploadAssetFile(file, kind);
    if (uploaded) {
      if (uploadTargetLocalId) {
        setDraft((prev) =>
          updateDraftShot(prev, uploadTargetLocalId, {
            reference_asset_version_id: uploaded.version_id,
          })
        );
      } else if (uploadTargetShotId) {
        await selectShotVersion(uploadTargetShotId, uploaded.version_id);
      }
    }
    setUploadTargetLocalId(null);
    setUploadTargetShotId(null);
    e.target.value = '';
  };

  const showEditor = editorMode !== 'view' || !activeVideoProject;

  return (
    <div className="flex h-full min-w-0 flex-col overflow-hidden bg-[var(--bg-app)]">
      {/* 顶部栏 */}
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-3 sm:px-6">
        <div className="flex min-w-0 flex-wrap items-center gap-2.5">
          <h1 className="text-base font-semibold text-[var(--text-primary)]">视频工作台</h1>

          {videoProjects.length > 0 && (
            <select
              aria-label="切换视频项目"
              value={activeVideoProject?.id ?? ''}
              onChange={(e) => {
                if (e.target.value) {
                  void selectVideoProject(e.target.value);
                  setEditorMode('view');
                }
              }}
              className="h-9 min-w-0 max-w-full rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 text-[14px] text-[var(--text-primary)] sm:max-w-[240px]"
            >
              {videoProjects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.title}
                </option>
              ))}
            </select>
          )}

          <button
            type="button"
            onClick={openCreateMode}
            className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 text-[13px] font-medium text-[var(--text-primary)] transition hover:bg-[var(--bg-subtle)]"
          >
            <Plus className="h-4 w-4" /> 新建分镜项目
          </button>

          {activeVideoProject && editorMode === 'view' && (
            <button
              type="button"
              onClick={openReviseMode}
              className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 text-[13px] font-medium text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
            >
              <Edit3 className="h-4 w-4" /> 编辑分镜（另存新版本）
            </button>
          )}
        </div>

        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setActiveTab('image-studio')}
            className="inline-flex h-9 items-center gap-1.5 rounded-[10px] px-3 text-[13px] font-medium text-[var(--accent-text)] transition hover:bg-[var(--accent-soft)]"
          >
            <ImageIcon className="h-4 w-4" /> 图片工作台
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('space')}
            className="inline-flex h-9 items-center gap-1.5 rounded-[10px] px-3 text-[13px] font-medium text-[var(--accent-text)] transition hover:bg-[var(--accent-soft)]"
          >
            <FolderKanban className="h-4 w-4" /> 资料空间
          </button>
          {activeVideoProject && editorMode === 'view' && (
            <button
              type="button"
              disabled={rendering || !canRenderActiveProject}
              title={activeMissingHint || undefined}
              onClick={async () => {
                if (!canRenderActiveProject) return;
                setRendering(true);
                try {
                  await renderActiveVideoProject();
                } finally {
                  setRendering(false);
                }
              }}
              className="inline-flex h-10 items-center gap-1.5 rounded-xl bg-[var(--accent)] px-4 text-[14px] font-medium text-white transition hover:bg-[var(--accent-hover)] disabled:cursor-not-allowed disabled:opacity-45"
            >
              <Play className="h-4 w-4" />
              {rendering ? '正在合成视频…' : '合成导出视频'}
            </button>
          )}
        </div>
      </header>

      <input
        ref={fileInputRef}
        type="file"
        accept="image/*,video/*"
        className="hidden"
        onChange={handleUploadMaterial}
      />

      <div className="min-w-0 flex-1 overflow-y-auto px-4 py-6 sm:px-6">
        <div className="mx-auto min-w-0 max-w-5xl">
          {showEditor ? (
            /* 新建项目 或 另存新版本编辑器 */
            <form onSubmit={handleSaveDraft} className="space-y-6">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border-subtle)] pb-4">
                <div className="min-w-0 flex-1">
                  <h2 className="text-lg font-semibold text-[var(--text-primary)] sm:text-xl">
                    {editorMode === 'revise' ? '编辑分镜并另存为新版本' : '新建视频分镜项目'}
                  </h2>
                  <p className="mt-1.5 text-[13px] leading-relaxed text-[var(--text-secondary)]">
                    {editorMode === 'revise' && draft.basedOnProjectTitle
                      ? `基于「${draft.basedOnProjectTitle}」进行调整，保存后将创建新版本项目，原项目保持不变。`
                      : '编写整体脚本与分镜说明，编排镜头顺序与时长，点击空素材格即可上传或选择画面素材。'}
                  </p>
                </div>
                {activeVideoProject && (
                  <button
                    type="button"
                    onClick={() => setEditorMode('view')}
                    className="inline-flex h-9 shrink-0 items-center rounded-[10px] border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 text-[13px] font-medium text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                  >
                    返回当前项目
                  </button>
                )}
              </div>

              <div className="space-y-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 shadow-[var(--shadow-card)] sm:p-5">
                <div>
                  <label className="mb-1.5 block text-[13px] font-medium text-[var(--text-secondary)]">
                    项目名称
                  </label>
                  <input
                    required
                    value={draft.title}
                    onChange={(e) => setDraft((d) => ({ ...d, title: e.target.value }))}
                    placeholder="例如：春季新品发布会预告片"
                    className="h-10 w-full min-w-0 rounded-xl border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 text-[15px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
                  />
                </div>
                <div>
                  <label className="mb-1.5 block text-[13px] font-medium text-[var(--text-secondary)]">
                    整体脚本说明
                  </label>
                  <textarea
                    rows={3}
                    value={draft.script_summary}
                    onChange={(e) => setDraft((d) => ({ ...d, script_summary: e.target.value }))}
                    placeholder="描述视频节奏、受众定位、旁白主线与核心表达…"
                    className="w-full min-w-0 resize-y rounded-xl border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 py-2.5 text-[14px] leading-relaxed text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
                  />
                </div>
              </div>

              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2.5">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <h3 className="text-[15px] font-semibold text-[var(--text-primary)]">
                      分镜列表 ({draft.shots.length})
                    </h3>
                    <span className="inline-flex items-center gap-1 rounded-[10px] bg-[var(--bg-subtle)] px-2.5 py-1 text-[13px] font-medium tabular-nums text-[var(--text-secondary)]">
                      <Clock className="h-3.5 w-3.5" />
                      总时长 {draftTotalDuration} 秒
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setDraft((d) => addDraftShot(d))}
                    className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 text-[13px] font-medium text-[var(--text-primary)] transition hover:bg-[var(--bg-subtle)]"
                  >
                    <Plus className="h-4 w-4" /> 添加分镜
                  </button>
                </div>

                {draftMissingHint && (
                  <div
                    role="status"
                    className="flex items-start gap-2 rounded-xl border border-[var(--warning)]/35 bg-[var(--warning-soft)] px-3.5 py-2.5 text-[13px] text-[var(--warning)]"
                  >
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                    <span>{draftMissingHint}</span>
                  </div>
                )}

                <div className="divide-y divide-[var(--border-subtle)] rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] shadow-[var(--shadow-card)]">
                  {draft.shots.map((shot, idx) => {
                    const matchedAsset = mediaAssets.find(
                      (a) => a.selected_version_id === shot.reference_asset_version_id
                    );
                    const isMissing = !shot.reference_asset_version_id.trim();
                    return (
                      <div
                        key={shot.localId}
                        className="grid min-w-0 grid-cols-1 gap-4 p-4 md:grid-cols-[200px_1fr]"
                      >
                        <AssetPreview
                          versionId={shot.reference_asset_version_id || null}
                          mimeType={matchedAsset?.mime_type ?? 'image/png'}
                          name={matchedAsset?.name ?? shot.title}
                          className="h-36 w-full md:h-full md:min-h-[140px]"
                          onEmptyClick={() => triggerUploadForDraftShot(shot.localId)}
                          emptyLabel="点击上传画面素材"
                        />

                        <div className="min-w-0 space-y-3">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="inline-flex h-7 items-center rounded-lg bg-[var(--bg-subtle)] px-2 text-[13px] font-semibold tabular-nums text-[var(--text-secondary)]">
                              #{idx + 1}
                            </span>
                            <input
                              value={shot.title}
                              onChange={(e) =>
                                setDraft((d) =>
                                  updateDraftShot(d, shot.localId, { title: e.target.value })
                                )
                              }
                              placeholder="分镜名称"
                              className="h-9 min-w-0 flex-1 rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 text-[14px] font-medium text-[var(--text-primary)]"
                            />
                            <label className="flex shrink-0 items-center gap-1.5 text-[13px] text-[var(--text-secondary)]">
                              <span>时长</span>
                              <input
                                type="number"
                                min={1}
                                max={60}
                                value={shot.duration_sec}
                                onChange={(e) =>
                                  setDraft((d) =>
                                    updateDraftShot(d, shot.localId, {
                                      duration_sec: Math.max(1, Number(e.target.value) || 1),
                                    })
                                  )
                                }
                                className="h-9 w-16 rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2 text-center text-[14px] tabular-nums text-[var(--text-primary)]"
                              />
                              <span>秒</span>
                            </label>

                            <div className="flex items-center gap-1">
                              <button
                                type="button"
                                disabled={idx === 0}
                                onClick={() => setDraft((d) => moveDraftShot(d, idx, -1))}
                                className="inline-flex h-9 w-9 items-center justify-center rounded-[10px] border border-[var(--border-subtle)] text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)] disabled:opacity-30"
                                title="上移"
                                aria-label="上移分镜"
                              >
                                <ArrowUp className="h-4 w-4" />
                              </button>
                              <button
                                type="button"
                                disabled={idx === draft.shots.length - 1}
                                onClick={() => setDraft((d) => moveDraftShot(d, idx, 1))}
                                className="inline-flex h-9 w-9 items-center justify-center rounded-[10px] border border-[var(--border-subtle)] text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)] disabled:opacity-30"
                                title="下移"
                                aria-label="下移分镜"
                              >
                                <ArrowDown className="h-4 w-4" />
                              </button>
                              <button
                                type="button"
                                disabled={draft.shots.length <= 1}
                                onClick={() => setDraft((d) => removeDraftShot(d, shot.localId))}
                                className="inline-flex h-9 w-9 items-center justify-center rounded-[10px] border border-[var(--border-subtle)] text-[var(--text-muted)] transition hover:border-[var(--danger)]/35 hover:bg-[var(--danger-soft)] hover:text-[var(--danger)] disabled:opacity-30"
                                title="删除分镜"
                                aria-label="删除分镜"
                              >
                                <Trash2 className="h-4 w-4" />
                              </button>
                            </div>
                          </div>

                          <textarea
                            rows={2}
                            value={shot.prompt}
                            onChange={(e) =>
                              setDraft((d) =>
                                updateDraftShot(d, shot.localId, { prompt: e.target.value })
                              )
                            }
                            placeholder="分镜画面说明、运镜或旁白备注…"
                            className="w-full min-w-0 resize-y rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 py-2 text-[14px] leading-relaxed text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
                          />

                          <div className="flex flex-wrap items-center gap-2">
                            <select
                              aria-label="选择分镜素材"
                              value={shot.reference_asset_version_id}
                              onChange={(e) =>
                                setDraft((d) =>
                                  updateDraftShot(d, shot.localId, {
                                    reference_asset_version_id: e.target.value,
                                  })
                                )
                              }
                              className="h-9 w-full min-w-0 rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 text-[13px] text-[var(--text-primary)] sm:flex-1"
                            >
                              <option value="">从资料空间选择画面素材…</option>
                              {mediaAssets.map((a) =>
                                a.selected_version_id ? (
                                  <option key={a.id} value={a.selected_version_id}>
                                    {a.name}
                                  </option>
                                ) : null
                              )}
                            </select>

                            <button
                              type="button"
                              onClick={() => triggerUploadForDraftShot(shot.localId)}
                              className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 text-[13px] font-medium text-[var(--text-primary)] transition hover:bg-[var(--bg-subtle)]"
                            >
                              <Upload className="h-4 w-4" /> 上传素材
                            </button>

                            {isMissing && (
                              <span className="text-[13px] font-medium text-[var(--warning)]">
                                尚未选素材
                              </span>
                            )}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border-subtle)] pt-4">
                <span className="text-[13px] tabular-nums text-[var(--text-secondary)]">
                  共 {draft.shots.length} 个分镜 · 总时长 {draftTotalDuration} 秒
                </span>
                <div className="flex flex-wrap items-center gap-2.5">
                  {activeVideoProject && (
                    <button
                      type="button"
                      onClick={() => setEditorMode('view')}
                      className="inline-flex h-10 items-center rounded-xl border border-[var(--border-strong)] bg-[var(--bg-surface)] px-4 text-[14px] font-medium text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                    >
                      取消
                    </button>
                  )}
                  <button
                    type="submit"
                    disabled={saving || !draft.title.trim()}
                    className="inline-flex h-10 items-center rounded-xl bg-[var(--accent)] px-5 text-[14px] font-medium text-white transition hover:bg-[var(--accent-hover)] disabled:opacity-40"
                  >
                    {saving
                      ? '正在保存…'
                      : editorMode === 'revise'
                        ? '保存为新版本项目'
                        : '创建视频项目'}
                  </button>
                </div>
              </div>
            </form>
          ) : (
            /* 当前项目预览与分镜管理视图 */
            <div className="space-y-6">
              <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[var(--border-subtle)] pb-5">
                <div className="min-w-0 flex-1">
                  <h2 className="break-words text-lg font-semibold text-[var(--text-primary)] sm:text-xl">
                    {activeVideoProject.title}
                  </h2>
                  {activeVideoProject.script_summary && (
                    <p className="mt-2 whitespace-pre-wrap break-words text-[14px] leading-relaxed text-[var(--text-secondary)]">
                      {activeVideoProject.script_summary}
                    </p>
                  )}
                </div>
                <div className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-[var(--bg-subtle)] px-3 py-1.5 text-[13px] font-medium tabular-nums text-[var(--text-secondary)]">
                  <Clock className="h-4 w-4" />
                  共 {activeVideoProject.shots.length} 个分镜 · 总时长 {activeTotalDuration} 秒
                </div>
              </div>

              {activeMissingHint && (
                <div
                  role="alert"
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--warning)]/40 bg-[var(--warning-soft)] px-4 py-3 text-[13px] text-[var(--warning)]"
                >
                  <div className="flex min-w-0 items-start gap-2">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                    <span className="font-medium">{activeMissingHint}</span>
                  </div>
                  <span className="text-[13px] opacity-85">点击空素材格可直接上传补齐</span>
                </div>
              )}

              {activeVideoProject.rendered_asset_version_id && (
                <section className="space-y-3 border-b border-[var(--border-subtle)] pb-6">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-[15px] font-semibold text-[var(--text-primary)]">成片预览</h3>
                    <DownloadAssetButton
                      versionId={activeVideoProject.rendered_asset_version_id}
                      filename={`${activeVideoProject.title}.mp4`}
                      label="导出 MP4 成片"
                    />
                  </div>
                  <AssetPreview
                    versionId={activeVideoProject.rendered_asset_version_id}
                    mimeType="video/mp4"
                    name={activeVideoProject.title}
                    className="h-64 w-full"
                  />
                </section>
              )}

              <section className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-[15px] font-semibold text-[var(--text-primary)]">分镜轨道</h3>
                  <span className="inline-flex items-center gap-1.5 text-[13px] text-[var(--text-secondary)]">
                    <Info className="h-4 w-4 shrink-0 text-[var(--text-muted)]" />
                    单镜重做暂未接入，可直接更换或上传素材，或编辑分镜另存新版本后重新合成。
                  </span>
                </div>

                <div className="divide-y divide-[var(--border-subtle)] rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] shadow-[var(--shadow-card)]">
                  {activeVideoProject.shots.map((shot, idx) => {
                    const activeVid = shot.selected_version_id ?? shot.reference_asset_version_id;
                    const matchedAsset = assets.find((a) => a.selected_version_id === activeVid);
                    const isMissing = !activeVid?.trim();
                    return (
                      <div
                        key={shot.id}
                        className="grid min-w-0 grid-cols-1 gap-4 p-4 md:grid-cols-[210px_1fr]"
                      >
                        <AssetPreview
                          versionId={activeVid}
                          mimeType={matchedAsset?.mime_type ?? 'image/png'}
                          name={shot.title}
                          className="h-36 w-full"
                          onEmptyClick={() => triggerUploadForProjectShot(shot.id)}
                          emptyLabel="点击上传画面素材"
                        />

                        <div className="flex min-w-0 flex-col justify-between gap-3">
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex min-w-0 flex-wrap items-center gap-2">
                                <span className="inline-flex h-6 items-center rounded-lg bg-[var(--bg-subtle)] px-2 text-[13px] font-semibold tabular-nums text-[var(--text-secondary)]">
                                  #{idx + 1}
                                </span>
                                <span className="break-words text-[15px] font-semibold text-[var(--text-primary)]">
                                  {shot.title}
                                </span>
                                {shot.locked_by_user && (
                                  <span className="inline-flex items-center gap-1 rounded-lg bg-[var(--success-soft)] px-2 py-0.5 text-[13px] text-[var(--success)]">
                                    <Lock className="h-3.5 w-3.5" /> 已选定素材
                                  </span>
                                )}
                                {isMissing && (
                                  <span className="inline-flex items-center gap-1 rounded-lg bg-[var(--warning-soft)] px-2 py-0.5 text-[13px] font-medium text-[var(--warning)]">
                                    待选素材
                                  </span>
                                )}
                              </div>
                              <span className="shrink-0 text-[13px] font-medium tabular-nums text-[var(--text-secondary)]">
                                {shot.duration_sec} 秒
                              </span>
                            </div>

                            {shot.prompt && (
                              <p className="mt-2 whitespace-pre-wrap break-words text-[14px] leading-relaxed text-[var(--text-secondary)]">
                                {shot.prompt}
                              </p>
                            )}
                          </div>

                          <div className="flex flex-wrap items-center gap-2">
                            <select
                              aria-label={`更换 ${shot.title} 的素材`}
                              value={activeVid ?? ''}
                              onChange={(e) =>
                                e.target.value && void selectShotVersion(shot.id, e.target.value)
                              }
                              className="h-9 w-full min-w-0 rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 text-[13px] text-[var(--text-primary)] sm:flex-1"
                            >
                              <option value="">选择资料空间素材…</option>
                              {mediaAssets.map((a) =>
                                a.selected_version_id ? (
                                  <option key={a.id} value={a.selected_version_id}>
                                    {a.name}
                                  </option>
                                ) : null
                              )}
                            </select>

                            <button
                              type="button"
                              onClick={() => triggerUploadForProjectShot(shot.id)}
                              className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 text-[13px] font-medium text-[var(--text-primary)] transition hover:bg-[var(--bg-subtle)]"
                            >
                              <Upload className="h-4 w-4" /> 上传素材
                            </button>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </section>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
