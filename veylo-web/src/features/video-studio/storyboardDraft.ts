import type { BackendVideoProjectDetail } from '../../lib/apiClient';

export interface StoryboardDraftShot {
  localId: string;
  title: string;
  duration_sec: number;
  prompt: string;
  reference_asset_version_id: string;
}

export interface StoryboardDraft {
  title: string;
  script_summary: string;
  basedOnProjectTitle: string | null;
  shots: StoryboardDraftShot[];
}

let shotCounter = 0;
function nextLocalId(): string {
  shotCounter += 1;
  return `shot_draft_${shotCounter}`;
}

export function createEmptyStoryboardDraft(): StoryboardDraft {
  return {
    title: '',
    script_summary: '',
    basedOnProjectTitle: null,
    shots: [
      {
        localId: nextLocalId(),
        title: '分镜 1',
        duration_sec: 3,
        prompt: '',
        reference_asset_version_id: '',
      },
    ],
  };
}

export function draftFromExistingProject(project: BackendVideoProjectDetail): StoryboardDraft {
  return {
    title: `${project.title}（新版本）`,
    script_summary: project.script_summary ?? '',
    basedOnProjectTitle: project.title,
    shots:
      project.shots.length > 0
        ? project.shots.map((s) => ({
            localId: nextLocalId(),
            title: s.title,
            duration_sec: Math.max(1, s.duration_sec || 3),
            prompt: s.prompt ?? '',
            reference_asset_version_id: s.selected_version_id ?? s.reference_asset_version_id ?? '',
          }))
        : createEmptyStoryboardDraft().shots,
  };
}

export function addDraftShot(draft: StoryboardDraft): StoryboardDraft {
  const index = draft.shots.length + 1;
  return {
    ...draft,
    shots: [
      ...draft.shots,
      {
        localId: nextLocalId(),
        title: `分镜 ${index}`,
        duration_sec: 3,
        prompt: '',
        reference_asset_version_id: '',
      },
    ],
  };
}

export function removeDraftShot(draft: StoryboardDraft, localId: string): StoryboardDraft {
  if (draft.shots.length <= 1) return draft;
  return {
    ...draft,
    shots: draft.shots.filter((s) => s.localId !== localId),
  };
}

export function moveDraftShot(
  draft: StoryboardDraft,
  index: number,
  direction: -1 | 1
): StoryboardDraft {
  const target = index + direction;
  if (target < 0 || target >= draft.shots.length) return draft;
  const next = [...draft.shots];
  const [moved] = next.splice(index, 1);
  next.splice(target, 0, moved);
  return { ...draft, shots: next };
}

export function updateDraftShot(
  draft: StoryboardDraft,
  localId: string,
  patch: Partial<Omit<StoryboardDraftShot, 'localId'>>
): StoryboardDraft {
  return {
    ...draft,
    shots: draft.shots.map((s) => (s.localId === localId ? { ...s, ...patch } : s)),
  };
}

export function toCreateProjectPayload(draft: StoryboardDraft): {
  title: string;
  script_summary: string;
  shots: {
    title: string;
    duration_sec: number;
    prompt?: string;
    reference_asset_version_id?: string;
  }[];
} {
  return {
    title: draft.title.trim() || '未命名视频项目',
    script_summary: draft.script_summary.trim(),
    shots: draft.shots.map((s, idx) => ({
      title: s.title.trim() || `分镜 ${idx + 1}`,
      duration_sec: Math.max(1, Math.min(60, Number(s.duration_sec) || 3)),
      prompt: s.prompt.trim() || undefined,
      reference_asset_version_id: s.reference_asset_version_id.trim() || undefined,
    })),
  };
}

export function getMissingMaterialShotNumbers(
  shots: {
    selected_version_id?: string | null;
    reference_asset_version_id?: string | null;
  }[]
): number[] {
  const missing: number[] = [];
  shots.forEach((shot, idx) => {
    const selected = shot.selected_version_id?.trim() ?? '';
    const reference = shot.reference_asset_version_id?.trim() ?? '';
    if (!selected && !reference) {
      missing.push(idx + 1);
    }
  });
  return missing;
}

export function formatMissingMaterialHint(missingNumbers: number[]): string {
  if (missingNumbers.length === 0) return '';
  return `第 ${missingNumbers.join('、')} 镜尚未选择素材，选齐后即可合成导出`;
}

export function getTotalDurationSec(shots: { duration_sec: number }[]): number {
  return shots.reduce((acc, s) => acc + Math.max(0, Number(s.duration_sec) || 0), 0);
}
