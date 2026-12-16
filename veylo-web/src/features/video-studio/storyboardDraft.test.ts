import { describe, expect, it } from 'vitest';
import type { BackendVideoProjectDetail } from '../../lib/apiClient';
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
} from './storyboardDraft';

describe('视频分镜草稿与另存新版本逻辑', () => {
  it('新建空白草稿不擅自选择素材，也不固定两个 2 秒镜头', () => {
    const draft = createEmptyStoryboardDraft();
    expect(draft.shots).toHaveLength(1);
    expect(draft.shots[0].reference_asset_version_id).toBe('');
    expect(draft.shots[0].duration_sec).toBeGreaterThan(0);
  });

  it('支持添加、删除、排序、修改时长和说明', () => {
    let draft = createEmptyStoryboardDraft();
    draft = addDraftShot(draft);
    draft = updateDraftShot(draft, draft.shots[0].localId, {
      title: '开场远景',
      duration_sec: 4,
      prompt: '清晨城市天际线',
      reference_asset_version_id: 'ver_img_1',
    });
    draft = updateDraftShot(draft, draft.shots[1].localId, {
      title: '产品特写',
      duration_sec: 3,
      prompt: '桌面材质微距',
      reference_asset_version_id: 'ver_img_2',
    });

    // Move second shot up
    draft = moveDraftShot(draft, 1, -1);
    expect(draft.shots[0].title).toBe('产品特写');
    expect(draft.shots[1].title).toBe('开场远景');

    // Remove second shot
    draft = removeDraftShot(draft, draft.shots[1].localId);
    expect(draft.shots).toHaveLength(1);
    expect(draft.shots[0].duration_sec).toBe(3);

    const payload = toCreateProjectPayload(draft);
    expect(payload.shots[0]).toEqual({
      title: '产品特写',
      duration_sec: 3,
      prompt: '桌面材质微距',
      reference_asset_version_id: 'ver_img_2',
    });
  });

  it('从已有项目创建修订草稿不会修改原项目对象', () => {
    const existing: BackendVideoProjectDetail = {
      id: 'proj_1',
      title: '春季发布会预告',
      script_summary: '三镜头节奏',
      rendered_asset_version_id: 'ver_mp4_1',
      shots: [
        {
          id: 's1',
          order_index: 0,
          title: '镜头一',
          duration_sec: 5,
          prompt: '主视觉亮相',
          reference_asset_version_id: 'ver_1',
          selected_version_id: 'ver_1_locked',
          locked_by_user: true,
          current_request_seq: 1,
          candidates: [],
        },
      ],
    };

    const draft = draftFromExistingProject(existing);
    expect(draft.title).toContain('春季发布会预告');
    expect(draft.shots[0].reference_asset_version_id).toBe('ver_1_locked');
    expect(draft.shots[0].duration_sec).toBe(5);
    // Original remains untouched
    expect(existing.title).toBe('春季发布会预告');
  });

  it('未选齐素材时返回缺失镜号并生成中文提示，同时准确计算总时长', () => {
    const shots = [
      { duration_sec: 4, selected_version_id: 'ver_1', reference_asset_version_id: null },
      { duration_sec: 3, selected_version_id: null, reference_asset_version_id: null },
      { duration_sec: 5, selected_version_id: null, reference_asset_version_id: 'ver_3' },
      { duration_sec: 2, selected_version_id: '', reference_asset_version_id: '  ' },
    ];

    const missing = getMissingMaterialShotNumbers(shots);
    expect(missing).toEqual([2, 4]);
    expect(formatMissingMaterialHint(missing)).toContain('第 2、4 镜');
    expect(getTotalDurationSec(shots)).toBe(14);

    const completeShots = [
      { duration_sec: 4, selected_version_id: 'ver_1', reference_asset_version_id: null },
      { duration_sec: 6, selected_version_id: null, reference_asset_version_id: 'ver_2' },
    ];
    expect(getMissingMaterialShotNumbers(completeShots)).toEqual([]);
    expect(formatMissingMaterialHint([])).toBe('');
    expect(getTotalDurationSec(completeShots)).toBe(10);
  });
});
