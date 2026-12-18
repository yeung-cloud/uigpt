import React, { useEffect, useState } from 'react';
import { Download, FileText, Box, Upload } from 'lucide-react';
import { veyloApi } from '../lib/apiClient';

export const AssetPreview: React.FC<{
  versionId: string | null;
  mimeType?: string;
  name?: string;
  className?: string;
  onEmptyClick?: () => void;
  emptyLabel?: string;
}> = ({
  versionId,
  mimeType = '',
  name = '文件',
  className = 'h-36 w-full',
  onEmptyClick,
  emptyLabel = '尚未选择素材',
}) => {
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  const isImage = mimeType.startsWith('image/');
  const isVideo = mimeType.startsWith('video/');

  useEffect(() => {
    setBlobUrl(null);
    setFailed(false);
    if (!versionId || (!isImage && !isVideo)) return;
    let revoked = false;
    let url: string | null = null;
    veyloApi
      .downloadAssetBlob(versionId)
      .then((blob) => {
        if (revoked) return;
        url = URL.createObjectURL(blob);
        setBlobUrl(url);
      })
      .catch(() => {
        if (!revoked) setFailed(true);
      });

    return () => {
      revoked = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [versionId, isImage, isVideo]);

  if (!versionId) {
    if (onEmptyClick) {
      return (
        <button
          type="button"
          onClick={onEmptyClick}
          className={`flex flex-col items-center justify-center gap-1.5 rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-subtle)] text-[13px] font-medium text-[var(--text-secondary)] transition hover:border-[var(--accent)] hover:bg-[var(--accent-soft)] hover:text-[var(--accent-text)] ${className}`}
        >
          <Upload className="h-[18px] w-[18px]" />
          <span>{emptyLabel}</span>
        </button>
      );
    }
    return (
      <div
        className={`flex items-center justify-center rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-subtle)] text-[13px] text-[var(--text-muted)] ${className}`}
      >
        {emptyLabel}
      </div>
    );
  }

  if (isImage && blobUrl && !failed) {
    return (
      <img
        src={blobUrl}
        alt={name}
        className={`rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-subtle)] object-cover ${className}`}
      />
    );
  }

  if (isVideo && blobUrl && !failed) {
    return (
      <video
        src={blobUrl}
        controls
        className={`rounded-xl border border-[var(--border-subtle)] bg-black object-contain ${className}`}
      />
    );
  }

  return (
    <div
      className={`flex flex-col items-center justify-center gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-subtle)] text-[13px] text-[var(--text-secondary)] ${className}`}
    >
      {mimeType.includes('gltf') ? <Box className="h-5 w-5" /> : <FileText className="h-5 w-5" />}
      <span className="max-w-[90%] truncate px-2">{name}</span>
    </div>
  );
};

export const DownloadAssetButton: React.FC<{
  versionId: string;
  filename: string;
  label?: string;
}> = ({ versionId, filename, label = '下载' }) => {
  const [downloading, setDownloading] = useState(false);
  const [failed, setFailed] = useState(false);
  const handleDownload = async () => {
    setDownloading(true);
    setFailed(false);
    try {
      const blob = await veyloApi.downloadAssetBlob(versionId);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      setFailed(true);
    } finally {
      setDownloading(false);
    }
  };
  return (
    <button
      type="button"
      onClick={handleDownload}
      disabled={downloading}
      className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 text-[13px] font-medium text-[var(--text-primary)] transition hover:bg-[var(--bg-subtle)] disabled:opacity-50"
    >
      <Download className="h-[18px] w-[18px]" />
      <span>{downloading ? '下载中…' : failed ? '下载失败，重试' : label}</span>
    </button>
  );
};
