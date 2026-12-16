import { describe, expect, it } from 'vitest';
import type { BackendRun } from '../../lib/apiClient';
import { extractRunDeliverableVersionIds, extractRunSources, formatCompactRunSteps } from './runSteps';

const baseRun: BackendRun = {
  id: 'run_12345678',
  conversation_id: 'conv_1',
  goal: '分析数据并生成图表',
  model_preference: 'auto',
  resolved_model: 'gpt-4.1',
  status: 'completed',
  final_output: '已完成分析',
  error_message: null,
  memory_polluted: false,
  last_seq: 4,
  events: [
    { seq: 1, type: 'run.started', payload: {} },
    { seq: 2, type: 'tool.call.started', payload: { tool_name: 'web_search' } },
    {
      seq: 3,
      type: 'tool.call.completed',
      payload: {
        tool_name: 'chart_generate',
        asset_version_id: 'ver_chart_1',
        sources: [{ title: '行业报告', url: 'https://example.com/report' }],
      },
    },
    { seq: 4, type: 'run.completed', payload: { content: '已完成分析' } },
  ],
  tool_calls: [
    {
      id: 'tc_1',
      call_id: 'c1',
      tool_name: 'web_search',
      status: 'completed',
      result_summary: '参考来源 https://news.example.org/2026',
      is_external_context: true,
    },
  ],
  approvals: [],
};

describe('formatCompactRunSteps', () => {
  it('将底层运行事件映射为简洁中文步骤，不暴露技术事件名与序号', () => {
    const steps = formatCompactRunSteps(baseRun);
    expect(steps.length).toBeGreaterThanOrEqual(3);
    const labels = steps.map((s) => s.label).join(' ');
    expect(labels).toContain('理解需求');
    expect(labels).toContain('检索公开资料');
    expect(labels).toContain('生成数据图表');
    expect(labels).not.toContain('run.started');
    expect(labels).not.toContain('tool.call');
    expect(labels).not.toContain('seq');
  });

  it('提取运行产生的成果版本 ID 与外部参考来源', () => {
    const versionIds = extractRunDeliverableVersionIds(baseRun);
    expect(versionIds).toContain('ver_chart_1');

    const sources = extractRunSources(baseRun);
    expect(sources.some((s) => s.url === 'https://example.com/report')).toBe(true);
    expect(sources.some((s) => s.url === 'https://news.example.org/2026')).toBe(true);
  });
});
