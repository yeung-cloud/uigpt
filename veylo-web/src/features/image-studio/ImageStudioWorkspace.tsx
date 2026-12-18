import { approvalCost, ResourceRate, RunUsage, SourcePicker, useTaskRestriction } from '../commerce/Services';
import React, { useEffect, useRef, useState } from 'react';
import {
  ZoomIn,
  ZoomOut,
  Maximize2,
  Plus,
  Upload,
  Box,
  Film,
  Sparkles,
  Loader2,
  Square,
  ShieldAlert,
  ChevronDown,
  ChevronRight,
  FolderKanban,
  MessageSquare,
  CheckCircle2,
  X,
} from 'lucide-react';
import { veyloApi, type BackendVideoProjectDetail } from '../../lib/apiClient';
import { useVeyloStore } from '../../store/useVeyloStore';
import { AssetPreview, DownloadAssetButton } from '../../components/AssetPreview';
import { formatCompactRunSteps } from '../chat/runSteps';

export const ImageStudioWorkspace: React.FC = () => {
  const {
    canvases,
    activeCanvas,
    assets,
    assetVersionsByAssetId,
    videoProjects,
    imageStudioRun,
    imageStudioResultVersionIds,
    createCanvas,
    selectCanvas,
    uploadAssetFile,
    loadAssetVersions,
    addAssetToActiveCanvas,
    persistCanvasNodePosition,
    runSculta3DModel,
    sendCanvasNodeToVideo,
    startImageGenerationInStudio,
    stopImageStudioRun,
    decideImageStudioApproval,
    clearImageStudioRun,
    selectConversation,
    setActiveTab,
  } = useVeyloStore();

  const [zoom, setZoom] = useState(0.95);
  const [pan, setPan] = useState({ x: 32, y: 24 });
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [newCanvasTitle, setNewCanvasTitle] = useState('');
  const [showNewCanvas, setShowNewCanvas] = useState(false);

  // Direct prompt generation state
  const [prompt, setPrompt] = useState('');
  const [referenceVersionId, setReferenceVersionId] = useState<string>('');
  const [approveConv, setApproveConv] = useState(true);

  // Send to video target selection
  const [targetVideoProjectId, setTargetVideoProjectId] = useState<string>('');
  const [targetVideoDetail, setTargetVideoDetail] = useState<BackendVideoProjectDetail | null>(null);
  const [targetShotId, setTargetShotId] = useState<string>('');

  // Hidden-by-default 3D parametric script panel
  const [show3DAdvanced, setShow3DAdvanced] = useState(false);
  const [scultaName, setScultaName] = useState('product_housing');
  const [scultaScript, setScultaScript] = useState(
    'body = box(36, 22, 14, z0=0) | bevel(vertical, 2, segs=2) | shell(1.5, open_top=true)'
  );
  const [scultaBusy, setScultaBusy] = useState(false);

  const fileRef = useRef<HTMLInputElement | null>(null);
  const refFileInput = useRef<HTMLInputElement | null>(null);
  const panDrag = useRef({ active: false, x: 0, y: 0 });
  const nodeDrag = useRef<{
    id: string | null;
    sx: number;
    sy: number;
    ox: number;
    oy: number;
    lx: number;
    ly: number;
  }>({
    id: null,
    sx: 0,
    sy: 0,
    ox: 0,
    oy: 0,
    lx: 0,
    ly: 0,
  });

  const nodes = activeCanvas?.nodes ?? [];
  const edges = activeCanvas?.edges ?? [];
  const selectedNode = nodes.find((n) => n.id === selectedNodeId) ?? null;
  const imageAssets = assets.filter((a) => a.kind === 'image');

  const restriction = useTaskRestriction('image');
  const scultaRestriction = useTaskRestriction('sculta');
  const [requestingImage, setRequestingImage] = useState(false);
  const studioRunning =
    imageStudioRun?.status === 'queued' || imageStudioRun?.status === 'running';
  const studioPendingApproval = imageStudioRun?.approvals.find((a) => a.status === 'pending');
  const studioSteps = imageStudioRun ? formatCompactRunSteps(imageStudioRun) : [];

  useEffect(() => {
    setSelectedNodeId(null);
  }, [activeCanvas?.id]);

  useEffect(() => {
    if (selectedNode) {
      void loadAssetVersions(selectedNode.asset_id);
    }
  }, [selectedNode?.asset_id, loadAssetVersions]);

  useEffect(() => {
    if (!targetVideoProjectId) {
      setTargetVideoDetail(null);
      setTargetShotId('');
      return;
    }
    let cancelled = false;
    veyloApi
      .getVideoProject(targetVideoProjectId)
      .then((detail) => {
        if (cancelled) return;
        setTargetVideoDetail(detail);
        setTargetShotId(detail.shots[0]?.id ?? '');
      })
      .catch(() => {
        if (!cancelled) {
          setTargetVideoDetail(null);
          setTargetShotId('');
        }
      });
    return () => {
      cancelled = true;
    };
  }, [targetVideoProjectId]);

  const handleUploadToCanvas = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const uploaded = await uploadAssetFile(file, 'image');
    if (uploaded) {
      await addAssetToActiveCanvas(uploaded.asset_id, uploaded.version_id, uploaded.name);
    }
    e.target.value = '';
  };

  const handleUploadReference = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const uploaded = await uploadAssetFile(file, 'image');
    if (uploaded) {
      setReferenceVersionId(uploaded.version_id);
    }
    e.target.value = '';
  };

  const submitGenerate = async () => {
    if (!prompt.trim() || studioRunning || requestingImage || studioPendingApproval || restriction) return;
    setRequestingImage(true);
    try {
      await startImageGenerationInStudio(prompt, referenceVersionId || null);
    } finally {
      setRequestingImage(false);
    }
  };

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    await submitGenerate();
  };

  const selectedNodeVersions = selectedNode
    ? assetVersionsByAssetId[selectedNode.asset_id] ?? []
    : [];

  return (
    <div className="image-studio">
      {/* 顶部工具栏 */}
      <header className="page-bar">
        <div className="studio-actions">
          <h1 className="text-base font-semibold text-[var(--text-primary)]">图片工作台</h1>

          <select
            aria-label="选择画布"
            value={activeCanvas?.id ?? ''}
            onChange={(e) => e.target.value && void selectCanvas(e.target.value)}
            className="h-9 min-w-0 max-w-full rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 text-[14px] text-[var(--text-primary)] sm:max-w-[200px]"
          >
            {canvases.length === 0 ? (
              <option value="">暂无画布</option>
            ) : (
              canvases.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.title}
                </option>
              ))
            )}
          </select>

          {showNewCanvas ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const title = newCanvasTitle.trim() || `画布 ${canvases.length + 1}`;
                void createCanvas(title);
                setNewCanvasTitle('');
                setShowNewCanvas(false);
              }}
              className="flex min-w-0 flex-wrap items-center gap-2"
            >
              <input
                value={newCanvasTitle}
                onChange={(e) => setNewCanvasTitle(e.target.value)}
                placeholder="画布名称"
                className="h-9 w-36 min-w-0 rounded-[10px] border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 text-[14px] text-[var(--text-primary)]"
              />
              <button
                type="submit"
                className="inline-flex h-9 items-center rounded-[10px] bg-[var(--accent)] px-3.5 text-[13px] font-medium text-white transition hover:bg-[var(--accent-hover)]"
              >
                创建
              </button>
              <button
                type="button"
                onClick={() => setShowNewCanvas(false)}
                className="inline-flex h-9 items-center rounded-[10px] px-3 text-[13px] font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]"
              >
                取消
              </button>
            </form>
          ) : (
            <button
              type="button"
              onClick={() => setShowNewCanvas(true)}
              className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 text-[13px] font-medium text-[var(--text-primary)] transition hover:bg-[var(--bg-subtle)]"
            >
              <Plus className="h-4 w-4" /> 新建画布
            </button>
          )}

          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            className="hidden"
            onChange={handleUploadToCanvas}
          />
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            aria-label="上传图片"
            className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 text-[13px] font-medium text-[var(--text-primary)] transition hover:bg-[var(--bg-subtle)]"
          >
            <Upload className="h-4 w-4" /> <span>上传图片</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab('space')}
            aria-label="资料空间"
            className="inline-flex h-9 items-center gap-1.5 rounded-[10px] px-3 text-[13px] font-medium text-[var(--accent-text)] transition hover:bg-[var(--accent-soft)]"
          >
            <FolderKanban className="h-4 w-4" /> <span>资料空间</span>
          </button>
        </div>

        <div className="canvas-zoom">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(0.5, Number((z - 0.1).toFixed(2))))}
            className="flex h-9 w-9 items-center justify-center rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
            aria-label="缩小画布"
          >
            <ZoomOut className="h-4 w-4" />
          </button>
          <span className="w-12 text-center text-[13px] font-medium tabular-nums text-[var(--text-secondary)]">
            {Math.round(zoom * 100)}%
          </span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(2, Number((z + 0.1).toFixed(2))))}
            className="flex h-9 w-9 items-center justify-center rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
            aria-label="放大画布"
          >
            <ZoomIn className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={() => {
              setZoom(0.95);
              setPan({ x: 32, y: 24 });
            }}
            className="flex h-9 w-9 items-center justify-center rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
            aria-label="重置视图"
          >
            <Maximize2 className="h-4 w-4" />
          </button>
        </div>
      </header>

      {/* 主体：无限画布 + 选中时才显示的非浮层属性区 */}
      <div className="canvas-layout">
        <div className="canvas-stage canvas-grid">
          <div
            onMouseDown={(e) => {
              if (e.target !== e.currentTarget) return;
              setSelectedNodeId(null);
              panDrag.current = { active: true, x: e.clientX, y: e.clientY };
            }}
            onMouseMove={(e) => {
              if (nodeDrag.current.id) {
                const nx = Math.round(
                  nodeDrag.current.ox + (e.clientX - nodeDrag.current.sx) / zoom
                );
                const ny = Math.round(
                  nodeDrag.current.oy + (e.clientY - nodeDrag.current.sy) / zoom
                );
                nodeDrag.current.lx = nx;
                nodeDrag.current.ly = ny;
                return;
              }
              if (panDrag.current.active) {
                const dx = e.clientX - panDrag.current.x;
                const dy = e.clientY - panDrag.current.y;
                panDrag.current = { active: true, x: e.clientX, y: e.clientY };
                setPan((p) => ({ x: p.x + dx, y: p.y + dy }));
              }
            }}
            onMouseUp={() => {
              if (nodeDrag.current.id) {
                void persistCanvasNodePosition(
                  nodeDrag.current.id,
                  nodeDrag.current.lx,
                  nodeDrag.current.ly
                );
                nodeDrag.current.id = null;
              }
              panDrag.current.active = false;
            }}
            className="canvas-viewport relative flex-1 cursor-grab overflow-hidden active:cursor-grabbing"
          >
            {nodes.length === 0 ? (
              <div className="canvas-empty">
                {/* 蓝色叠图图形 */}
                <svg
                  width="112"
                  height="88"
                  viewBox="0 0 112 88"
                  fill="none"
                  aria-hidden="true"
                  className="mb-5 shrink-0"
                >
                  <rect
                    x="10"
                    y="16"
                    width="64"
                    height="50"
                    rx="12"
                    transform="rotate(-8 10 16)"
                    fill="var(--accent-soft)"
                    stroke="var(--accent)"
                    strokeOpacity="0.35"
                    strokeWidth="1.5"
                  />
                  <rect
                    x="32"
                    y="20"
                    width="68"
                    height="52"
                    rx="12"
                    fill="var(--bg-surface)"
                    stroke="var(--accent)"
                    strokeWidth="1.75"
                  />
                  <circle cx="50" cy="37" r="5" fill="var(--accent)" fillOpacity="0.28" />
                  <path
                    d="M40 62L55 47L66 57L76 48L91 62H40Z"
                    fill="var(--accent)"
                    fillOpacity="0.2"
                  />
                  <path
                    d="M40 62L55 47L66 57L76 48L91 62"
                    stroke="var(--accent)"
                    strokeWidth="1.75"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>

                <p className="text-base font-semibold text-[var(--text-primary)]">开始创作</p>
                <p className="mt-1.5 max-w-sm text-[13px] leading-relaxed text-[var(--text-secondary)]">
                  在下方描述画面，或从已有图片开始。
                </p>

                <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
                  <button
                    type="button"
                    onClick={() => fileRef.current?.click()}
                    className="inline-flex h-10 items-center gap-2 rounded-xl bg-[var(--accent)] px-5 text-[14px] font-medium text-white transition hover:bg-[var(--accent-hover)]"
                  >
                    <Upload className="h-4 w-4" /> 上传图片
                  </button>
                  <button
                    type="button"
                    onClick={() => setActiveTab('space')}
                    className="inline-flex h-10 items-center gap-2 rounded-xl border border-[var(--border-strong)] bg-[var(--bg-surface)] px-4 text-[14px] font-medium text-[var(--text-primary)] transition hover:bg-[var(--bg-subtle)]"
                  >
                    <FolderKanban className="h-4 w-4" /> 资料空间
                  </button>
                </div>
              </div>
            ) : (
              <div
                style={{
                  transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                  transformOrigin: '0 0',
                }}
                className="pointer-events-none absolute inset-0"
              >
                <svg className="pointer-events-none absolute left-0 top-0 h-[1800px] w-[2400px] overflow-visible">
                  {edges.map((edge) => {
                    const from = nodes.find((n) => n.id === edge.from_node_id);
                    const to = nodes.find((n) => n.id === edge.to_node_id);
                    if (!from || !to) return null;
                    const x1 = from.x + 250;
                    const y1 = from.y + 110;
                    const x2 = to.x;
                    const y2 = to.y + 110;
                    const cx = (x1 + x2) / 2;
                    return (
                      <path
                        key={edge.id}
                        d={`M ${x1} ${y1} C ${cx} ${y1}, ${cx} ${y2}, ${x2} ${y2}`}
                        fill="none"
                        stroke="var(--border-strong)"
                        strokeWidth="1.5"
                      />
                    );
                  })}
                </svg>

                {nodes.map((node) => {
                  const asset = assets.find((a) => a.id === node.asset_id);
                  const isSelected = selectedNode?.id === node.id;
                  return (
                    <div
                      key={node.id}
                      style={{ left: node.x, top: node.y, width: 250 }}
                      onMouseDown={(e) => {
                        e.stopPropagation();
                        setSelectedNodeId(node.id);
                        nodeDrag.current = {
                          id: node.id,
                          sx: e.clientX,
                          sy: e.clientY,
                          ox: node.x,
                          oy: node.y,
                          lx: node.x,
                          ly: node.y,
                        };
                      }}
                      className={`pointer-events-auto absolute select-none rounded-xl border bg-[var(--bg-surface)] p-3 shadow-[var(--shadow-card)] transition ${
                        isSelected
                          ? 'border-[var(--accent)] ring-2 ring-[var(--accent-soft)]'
                          : 'border-[var(--border-strong)] hover:border-[var(--accent)]/60'
                      }`}
                    >
                      <div className="mb-2 flex items-center justify-between gap-2 text-[14px] font-medium text-[var(--text-primary)]">
                        <span className="truncate">{node.title}</span>
                      </div>
                      <AssetPreview
                        versionId={node.asset_version_id}
                        mimeType={asset?.mime_type}
                        name={asset?.name ?? node.title}
                        className="h-40 w-full"
                      />
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          <section className="image-dock" aria-label="图片创作">
            <form
              onSubmit={handleGenerate}
              className="image-prompt"
            >
              <div className="flex items-start gap-2.5">
                <Sparkles className="mt-1 h-[18px] w-[18px] shrink-0 text-[var(--accent)]" />
                <textarea
                  rows={2}
                  value={prompt}
                  onChange={(e) => setPrompt(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault();
                      void submitGenerate();
                    }
                  }}
                  aria-label="画面描述"
                  placeholder="描述想要生成的画面…"
                  className="min-h-[40px] w-full min-w-0 flex-1 resize-none bg-transparent text-[15px] leading-relaxed text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none"
                />
              </div>

              {restriction ? <p className="text-xs text-[var(--warning)]">{restriction}</p> : <ResourceRate tool="image" />}
              <div className="prompt-tools">
                <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
                  <SourcePicker />
                  <select
                    aria-label="选择参考图"
                    value={referenceVersionId}
                    onChange={(e) => setReferenceVersionId(e.target.value)}
                    className="h-9 w-full min-w-0 rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 text-[13px] text-[var(--text-primary)] sm:w-auto sm:max-w-[220px]"
                  >
                    <option value="">不选参考图</option>
                    {imageAssets.map((img) =>
                      img.selected_version_id ? (
                        <option key={img.id} value={img.selected_version_id}>
                          参考：{img.name}
                        </option>
                      ) : null
                    )}
                  </select>

                  <input
                    ref={refFileInput}
                    type="file"
                    accept="image/*"
                    className="hidden"
                    onChange={handleUploadReference}
                  />
                  <button
                    type="button"
                    onClick={() => refFileInput.current?.click()}
                    className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 text-[13px] font-medium text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                  >
                    <Upload className="h-4 w-4" /> 上传参考图
                  </button>
                </div>

                <button
                  type="submit"
                  disabled={studioRunning || !!studioPendingApproval || !!restriction || requestingImage || !prompt.trim()}
                  className="inline-flex h-10 shrink-0 items-center gap-1.5 rounded-xl bg-[var(--accent)] px-5 text-[14px] font-medium text-white transition hover:bg-[var(--accent-hover)] disabled:opacity-40"
                >
                  {studioRunning ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      生成中…
                    </>
                  ) : (
                    '生成图片'
                  )}
                </button>
              </div>
            </form>

            {/* 生图任务状态、授权确认与结果放回画布 */}
            {imageStudioRun && (
              <div className="generation-status">
                <RunUsage run={imageStudioRun} />
                <div className="flex flex-wrap items-center justify-between gap-2.5">
                  <div className="flex flex-wrap items-center gap-3 text-[13px]">
                    <span className="font-semibold text-[var(--text-primary)]">图片生成进度</span>
                    {studioSteps.map((st) => (
                      <span
                        key={st.id}
                        className="inline-flex items-center gap-1 text-[var(--text-secondary)]"
                      >
                        {st.status === 'running' ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--accent)]" />
                        ) : (
                          <CheckCircle2 className="h-3.5 w-3.5 text-[var(--accent)]" />
                        )}
                        {st.label}
                      </span>
                    ))}
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {studioRunning && (
                      <button
                        type="button"
                        onClick={() => void stopImageStudioRun()}
                        className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-[var(--danger)]/40 bg-[var(--bg-surface)] px-3 text-[13px] font-medium text-[var(--danger)] transition hover:bg-[var(--danger-soft)]"
                      >
                        <Square className="h-3.5 w-3.5 fill-current" /> 停止
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        void selectConversation(imageStudioRun.conversation_id);
                        setActiveTab('chat');
                      }}
                      className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-[13px] font-medium text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                    >
                      <MessageSquare className="h-3.5 w-3.5" /> 在对话中查看
                    </button>
                    <button
                      type="button"
                      onClick={clearImageStudioRun}
                      className="inline-flex h-9 w-9 items-center justify-center rounded-[10px] text-[var(--text-muted)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                      aria-label="收起生成状态"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </div>
                </div>

                {studioPendingApproval && (
                  <div className="mt-3 rounded-xl border border-[var(--warning)]/40 bg-[var(--warning-soft)] p-3.5 text-[13px]">
                    <div className="flex items-start gap-2.5">
                      <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-[var(--warning)]" />
                      <div className="min-w-0 flex-1">
                        <div className="text-[14px] font-semibold text-[var(--text-primary)]">
                          {studioPendingApproval.approval_type === 'private_data_outbound'
                            ? '需要确认是否使用您的参考图片'
                            : '需要您的授权确认后继续生图'}
                        </div>
                        <p className="mt-1 leading-relaxed text-[var(--text-secondary)]">
                          {studioPendingApproval.reason}（服务方：{studioPendingApproval.receiver}，{approvalCost(studioPendingApproval, imageStudioRun.source)}）
                        </p>
                        {studioPendingApproval.approval_type === 'private_data_outbound' && (
                          <label className="mt-2 flex items-center gap-2 text-[13px] text-[var(--text-secondary)]">
                            <input
                              type="checkbox"
                              checked={approveConv}
                              onChange={(e) => setApproveConv(e.target.checked)}
                            />
                            <span>本次对话允许继续使用参考图片</span>
                          </label>
                        )}
                        <div className="mt-3 flex flex-wrap gap-2">
                          <button
                            type="button"
                            onClick={() =>
                              void decideImageStudioApproval(
                                studioPendingApproval.id,
                                'approved',
                                approveConv
                              )
                            }
                            className="inline-flex h-9 items-center rounded-[10px] bg-[var(--accent)] px-4 text-[13px] font-medium text-white transition hover:bg-[var(--accent-hover)]"
                          >
                            同意并继续
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              void decideImageStudioApproval(studioPendingApproval.id, 'rejected', false)
                            }
                            className="inline-flex h-9 items-center rounded-[10px] border border-[var(--border-strong)] bg-[var(--bg-surface)] px-4 text-[13px] font-medium text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)]"
                          >
                            拒绝
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                )}

                {imageStudioRun.status === 'failed' && imageStudioRun.error_message && (
                  <div className="mt-2.5 text-[13px] text-[var(--danger)]">
                    {imageStudioRun.error_message}
                  </div>
                )}

                {imageStudioResultVersionIds.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-3 border-t border-[var(--border-subtle)] pt-3">
                    {imageStudioResultVersionIds.map((vid) => {
                      const matched = assets.find((a) => a.selected_version_id === vid);
                      return (
                        <div
                          key={vid}
                          className="flex min-w-0 items-center gap-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-2.5"
                        >
                          <AssetPreview
                            versionId={vid}
                            mimeType={matched?.mime_type ?? 'image/png'}
                            name={matched?.name ?? '生成图片'}
                            className="h-16 w-16 shrink-0"
                          />
                          <div className="min-w-0 space-y-2">
                            <div className="max-w-[160px] truncate text-[14px] font-medium text-[var(--text-primary)]">
                              {matched?.name ?? '新生成图片'}
                            </div>
                            <div className="flex flex-wrap gap-2">
                              {matched && (
                                <button
                                  type="button"
                                  onClick={() =>
                                    void addAssetToActiveCanvas(matched.id, vid, matched.name)
                                  }
                                  className="inline-flex h-9 items-center rounded-[10px] bg-[var(--accent)] px-3 text-[13px] font-medium text-white transition hover:bg-[var(--accent-hover)]"
                                >
                                  放入当前画布
                                </button>
                              )}
                              <DownloadAssetButton
                                versionId={vid}
                                filename={matched?.name ?? 'generated.png'}
                              />
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            )}
          </section>

          {/* 页内 3D 参数化建模入口（默认折叠，非抽屉） */}
          <div className="modeling-panel">
            <button
              type="button"
              onClick={() => setShow3DAdvanced((v) => !v)}
              aria-expanded={show3DAdvanced}
              className="flex h-9 w-full items-center justify-between rounded-[10px] px-1 text-left text-[13px] font-medium text-[var(--text-secondary)] transition hover:text-[var(--text-primary)]"
            >
              <span className="inline-flex items-center gap-2">
                <Box className="h-4 w-4 text-[var(--accent)]" />
                高级功能：参数化 3D 建模
              </span>
              {show3DAdvanced ? (
                <ChevronDown className="h-4 w-4 shrink-0" />
              ) : (
                <ChevronRight className="h-4 w-4 shrink-0" />
              )}
            </button>

            {show3DAdvanced && (
              <div className="mt-3 space-y-3 border-t border-[var(--border-subtle)] pb-1 pt-3">
                <p className="rounded-xl bg-[var(--bg-subtle)] px-3.5 py-2.5 text-[13px] leading-relaxed text-[var(--text-secondary)]">
                  <ResourceRate tool="sculta" />{' '}
                  当前仅支持通过参数化脚本生成 3D 模型（.glb）；图片直接转 3D 功能尚未接入。
                </p>
                <div className="grid grid-cols-1 gap-3 md:grid-cols-[220px_1fr]">
                  <input
                    value={scultaName}
                    onChange={(e) => setScultaName(e.target.value)}
                    placeholder="模型名称"
                    className="h-10 w-full min-w-0 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 text-[14px] text-[var(--text-primary)]"
                  />
                  <div className="flex flex-col gap-2.5 sm:flex-row sm:items-start">
                    <textarea
                      rows={2}
                      value={scultaScript}
                      onChange={(e) => setScultaScript(e.target.value)}
                      className="w-full min-w-0 flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-2.5 font-mono text-[13px] text-[var(--text-primary)]"
                    />
                    <button
                      type="button"
                      disabled={scultaBusy || !!scultaRestriction}
                      onClick={async () => {
                        setScultaBusy(true);
                        try {
                          await runSculta3DModel(scultaName, scultaScript);
                        } finally {
                          setScultaBusy(false);
                        }
                      }}
                      className="inline-flex h-10 shrink-0 items-center justify-center rounded-xl bg-[var(--accent)] px-4 text-[14px] font-medium text-white transition hover:bg-[var(--accent-hover)] disabled:opacity-50"
                    >
                      {scultaBusy ? '正在生成 3D 模型…' : '生成 3D 模型并加入画布'}
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* 仅在选中节点时显示的非浮层属性区 */}
        {selectedNode && (
          <aside
            aria-label="节点属性"
            className="inspector"
          >
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0 flex-1">
                <div className="text-[13px] font-medium text-[var(--text-muted)]">当前选中素材</div>
                <div className="mt-1 break-all text-[15px] font-semibold text-[var(--text-primary)]">
                  {selectedNode.title}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setSelectedNodeId(null)}
                aria-label="取消选中"
                className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] text-[var(--text-muted)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex flex-wrap gap-2">
              <DownloadAssetButton
                versionId={selectedNode.asset_version_id}
                filename={selectedNode.title}
              />
              <button
                type="button"
                onClick={() => setReferenceVersionId(selectedNode.asset_version_id)}
                className="inline-flex h-9 items-center rounded-[10px] border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 text-[13px] font-medium text-[var(--text-primary)] transition hover:bg-[var(--bg-subtle)]"
              >
                设为生图参考图
              </button>
            </div>

            {selectedNodeVersions.length > 0 && (
              <div className="border-t border-[var(--border-subtle)] pt-4">
                <div className="mb-2 text-[13px] font-medium text-[var(--text-secondary)]">
                  素材版本 ({selectedNodeVersions.length})
                </div>
                <div className="space-y-1.5">
                  {selectedNodeVersions.map((v) => (
                    <div
                      key={v.id}
                      className="flex items-center justify-between gap-2 rounded-[10px] bg-[var(--bg-subtle)] px-3 py-2 text-[13px]"
                    >
                      <span className="shrink-0 font-medium text-[var(--text-primary)]">
                        第 {v.version_number} 版
                      </span>
                      <span className="truncate text-[var(--text-muted)]">
                        {v.summary || '已保存'}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* 选版本送入视频工作台 */}
            <div className="space-y-3 border-t border-[var(--border-subtle)] pt-4">
              <div className="flex items-center gap-1.5 text-[14px] font-semibold text-[var(--text-primary)]">
                <Film className="h-4 w-4 text-[var(--accent)]" />
                <span>送入视频分镜</span>
              </div>

              {videoProjects.length === 0 ? (
                <div className="space-y-2.5 text-[13px] leading-relaxed text-[var(--text-secondary)]">
                  <p>还没有视频项目，可先前往视频工作台创建分镜后再送入。</p>
                  <button
                    type="button"
                    onClick={() => setActiveTab('video-studio')}
                    className="inline-flex h-9 items-center rounded-[10px] border border-[var(--border-strong)] px-3.5 text-[13px] font-medium text-[var(--accent-text)] transition hover:bg-[var(--accent-soft)]"
                  >
                    前往视频工作台
                  </button>
                </div>
              ) : (
                <div className="space-y-2.5">
                  <select
                    aria-label="选择目标视频项目"
                    value={targetVideoProjectId}
                    onChange={(e) => setTargetVideoProjectId(e.target.value)}
                    className="h-9 w-full min-w-0 rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 text-[13px] text-[var(--text-primary)]"
                  >
                    <option value="">请选择视频项目…</option>
                    {videoProjects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.title}
                      </option>
                    ))}
                  </select>

                  {targetVideoDetail && (
                    <select
                      aria-label="选择目标分镜"
                      value={targetShotId}
                      onChange={(e) => setTargetShotId(e.target.value)}
                      className="h-9 w-full min-w-0 rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 text-[13px] text-[var(--text-primary)]"
                    >
                      {targetVideoDetail.shots.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.title}（{s.duration_sec} 秒）
                        </option>
                      ))}
                    </select>
                  )}

                  <button
                    type="button"
                    disabled={!targetVideoProjectId || !targetShotId}
                    onClick={() =>
                      void sendCanvasNodeToVideo(
                        selectedNode.id,
                        targetVideoProjectId,
                        targetShotId
                      )
                    }
                    className="inline-flex h-10 w-full items-center justify-center rounded-xl bg-[var(--accent)] px-4 text-[14px] font-medium text-white transition hover:bg-[var(--accent-hover)] disabled:opacity-40"
                  >
                    送入所选视频分镜
                  </button>
                </div>
              )}
            </div>
          </aside>
        )}
      </div>
    </div>
  );
};
