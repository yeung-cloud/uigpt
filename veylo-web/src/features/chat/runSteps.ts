import type { BackendRun } from '../../lib/apiClient';

export interface CompactRunStep {
  id: string;
  label: string;
  status: 'done' | 'running' | 'waiting' | 'failed';
}

export interface RunSourceItem {
  title: string;
  url: string;
  domain: string;
}

const TOOL_LABELS: Record<string, string> = {
  spreadsheet_analyze: '分析表格数据',
  math_compute: '执行数值计算',
  chart_generate: '生成数据图表',
  document_generate: '生成文档文件',
  web_search: '检索公开资料',
  image_generate: '生成图片作品',
  real_image_generate: '生成图片作品',
};

function friendlyToolLabel(rawName: unknown): string {
  const name = typeof rawName === 'string' ? rawName.trim() : '';
  if (!name) return '调用工具处理';
  if (TOOL_LABELS[name]) return TOOL_LABELS[name];
  if (name.includes('image')) return '生成图片作品';
  if (name.includes('search')) return '检索公开资料';
  if (name.includes('chart')) return '生成数据图表';
  if (name.includes('doc')) return '生成文档文件';
  if (name.includes('sheet') || name.includes('excel')) return '分析表格数据';
  return '使用扩展工具处理';
}

export function formatCompactRunSteps(run: BackendRun): CompactRunStep[] {
  const steps: CompactRunStep[] = [];
  const seenKeys = new Set<string>();

  const pushStep = (key: string, label: string, status: CompactRunStep['status']) => {
    const existingIdx = steps.findIndex((s) => s.id === key);
    if (existingIdx >= 0) {
      steps[existingIdx] = { id: key, label, status };
      return;
    }
    if (seenKeys.has(key)) return;
    seenKeys.add(key);
    steps.push({ id: key, label, status });
  };

  const isTerminal =
    run.status === 'completed' || run.status === 'failed' || run.status === 'cancelled';

  for (const ev of run.events) {
    const toolName = ev.payload?.tool_name;
    switch (ev.type) {
      case 'run.started':
      case 'run.queued':
        pushStep('understand', '理解需求并规划步骤', isTerminal || run.events.length > 1 ? 'done' : 'running');
        break;
      case 'tool.call.started': {
        const label = friendlyToolLabel(toolName);
        pushStep(`tool:${String(toolName ?? ev.seq)}`, label, isTerminal ? 'done' : 'running');
        break;
      }
      case 'tool.call.completed': {
        const label = friendlyToolLabel(toolName);
        pushStep(`tool:${String(toolName ?? ev.seq)}`, label, 'done');
        break;
      }
      case 'tool.call.failed': {
        const label = friendlyToolLabel(toolName);
        pushStep(`tool:${String(toolName ?? ev.seq)}`, `${label}未成功`, 'failed');
        break;
      }
      case 'approval.required':
        pushStep(
          `approval:${ev.seq}`,
          '等待您的授权确认',
          run.status === 'waiting_approval' ? 'waiting' : 'done'
        );
        break;
      case 'steer.received':
        pushStep(`steer:${ev.seq}`, '已收到补充说明，正在调整', isTerminal ? 'done' : 'running');
        break;
      case 'run.completed':
        pushStep('finish', '已完成并整理结果', 'done');
        break;
      case 'run.failed':
        pushStep('finish', '执行未完成', 'failed');
        break;
      case 'run.cancelled':
        pushStep('finish', '已停止执行', 'failed');
        break;
      default:
        break;
    }
  }

  // Fallback from tool_calls if events are sparse
  for (const tc of run.tool_calls) {
    const key = `tool:${tc.tool_name}`;
    if (!seenKeys.has(key)) {
      const st: CompactRunStep['status'] =
        tc.status === 'completed' ? 'done' : tc.status === 'failed' ? 'failed' : 'running';
      pushStep(key, friendlyToolLabel(tc.tool_name), st);
    }
  }

  if (steps.length === 0) {
    if (run.status === 'queued' || run.status === 'running') {
      steps.push({ id: 'working', label: '正在处理您的请求', status: 'running' });
    } else if (run.status === 'waiting_approval') {
      steps.push({ id: 'waiting', label: '等待您的授权确认', status: 'waiting' });
    }
  }

  return steps;
}

export function extractRunDeliverableVersionIds(run: BackendRun | null): string[] {
  if (!run) return [];
  const ids = new Set<string>();
  const keys = ['asset_version_id', 'version_id', 'created_asset_version_id', 'output_version_id'];

  for (const ev of run.events) {
    const p = ev.payload ?? {};
    for (const k of keys) {
      const val = p[k];
      if (typeof val === 'string' && val.trim()) {
        ids.add(val.trim());
      }
    }
    const list = p.asset_version_ids;
    if (Array.isArray(list)) {
      for (const item of list) {
        if (typeof item === 'string' && item.trim()) ids.add(item.trim());
      }
    }
  }
  return Array.from(ids);
}

function parseDomain(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return url;
  }
}

export function extractRunSources(run: BackendRun | null): RunSourceItem[] {
  if (!run) return [];
  const byUrl = new Map<string, RunSourceItem>();

  for (const ev of run.events) {
    const rawSources = ev.payload?.sources;
    if (Array.isArray(rawSources)) {
      for (const item of rawSources) {
        if (item && typeof item === 'object' && typeof (item as { url?: unknown }).url === 'string') {
          const url = (item as { url: string }).url;
          const title =
            typeof (item as { title?: unknown }).title === 'string' && (item as { title: string }).title.trim()
              ? (item as { title: string }).title.trim()
              : parseDomain(url);
          if (!byUrl.has(url)) {
            byUrl.set(url, { title, url, domain: parseDomain(url) });
          }
        }
      }
    }
  }

  const urlRegex = /https?:\/\/[^\s)）\]"'>]+/g;
  for (const tc of run.tool_calls) {
    if (!tc.result_summary) continue;
    const matches = tc.result_summary.match(urlRegex) ?? [];
    for (const url of matches) {
      if (!byUrl.has(url)) {
        const domain = parseDomain(url);
        byUrl.set(url, { title: domain, url, domain });
      }
    }
  }

  return Array.from(byUrl.values());
}
