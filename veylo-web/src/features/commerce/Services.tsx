import { useState } from 'react';
import { veyloApi, type BackendApproval, type BackendLedgerItem, type BackendRun } from '../../lib/apiClient';
import { useVeyloStore } from '../../store/useVeyloStore';
import type { ServiceSource } from '../../types/commerce';

export const sourceLabels = { platform: '平台积分', personal: '个人密钥' };
export const toolRates = {
  search: '搜索 / 次', image: '生图 / 张', video: '视频 / 秒', sculta: '3D 建模 / 次', automation: '定时执行 / 次',
};
const providers = {
  openai: 'OpenAI', dashscope: '百炼 DashScope', apiyi: 'API易', bocha: '博查搜索', tavily: 'Tavily',
};
const states: Record<string, string> = {
  held: '预占中', settled: '已结算', released: '已退回', credited: '已入账', debited: '已扣减', review: '待核对',
};

export function CreditEntry({ item }: { item: BackendLedgerItem }) {
  const positive = item.state === 'credited' || item.state === 'released';
  const pending = item.state === 'held' || item.state === 'review';
  return <div className="item-row text-sm">
    <div>
      <div className="font-medium">{item.action}</div>
      <div className="mt-1 text-xs text-[var(--text-muted)]">
        {states[item.state] ?? item.state}
        {item.created_at && <span> · {new Date(item.created_at).toLocaleString()}</span>}
      </div>
    </div>
    <strong className={`tabular-nums ${positive ? 'text-[var(--success)]' : pending ? 'text-[var(--warning)]' : ''}`}>
      {pending ? '预占 ' : item.amount === 0 ? '' : positive ? '+' : '-'}{Math.abs(item.amount)}
    </strong>
  </div>;
}

export function SourcePicker() {
  const { user, services, servicesBusy, serviceUncertain, refreshServices } = useVeyloStore();
  if (!user?.commercial) return null;
  if (serviceUncertain) return <button type="button" className="minor-action" disabled={servicesBusy}
    onClick={() => void refreshServices()}>{servicesBusy ? '读取中…' : '重新确认来源'}</button>;
  const source = services?.source ?? user.source;
  return <select aria-label="新任务服务来源" title="切换仅影响新任务，个人密钥模式仍按平台资源用量扣费"
    className="source-picker" disabled={servicesBusy} value={source ?? ''}
    onChange={(event) => {
      const value = event.target.value as ServiceSource;
      void refreshServices(() => veyloApi.changeSource(value));
    }}>
    {!source && <option value="" disabled>请选择来源</option>}
    <option value="platform">{sourceLabels.platform}</option>
    <option value="personal">{sourceLabels.personal}</option>
  </select>;
}

export function useTaskRestriction(tool?: keyof typeof toolRates) {
  const { user, services, serviceUncertain, servicesBusy, models, selectedModelId } = useVeyloStore();
  if (!user?.commercial) return '';
  if (servicesBusy) return '正在读取服务设置…';
  if (serviceUncertain || !services) return '请先确认服务来源';
  const personal = services.source === 'personal';
  if (tool && (!services.tools.includes(tool) ||
    (services.prices[tool] == null && !(personal && tool === 'image')))) return '该工具未开放或未定价';
  if (!tool || tool === 'image') {
    const model = models.find(item => item.id === selectedModelId);
    if (!model?.available) return personal ? '没有可用模型，请在设置中检查个人密钥' : '暂无可用的平台模型';
  }
  return '';
}

export function approvalCost(approval: BackendApproval, source?: ServiceSource) {
  if (approval.approval_type !== 'private_data_outbound') return `预计消耗 ${approval.estimated_credits} 积分`;
  if (source === 'platform') return '授权后模型按实际用量扣除平台积分，工具另计';
  if (source === 'personal') return '授权后使用个人密钥，平台资源另计';
  return '授权后按任务所选服务的费率计费';
}

export function HistoricalUsage({ id }: { id: string }) {
  const [run, setRun] = useState<BackendRun>();
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  return run ? <RunUsage run={run} expanded /> :
    <button type="button" className="text-left text-xs text-[var(--text-muted)] hover:text-[var(--accent-text)]"
      disabled={loading} onClick={async () => {
        setLoading(true);
        try {
          const result = await veyloApi.getRun(id);
          if (result.id === id) setRun(result);
        } catch {
          setFailed(true);
        } finally {
          setLoading(false);
        }
      }}>{loading ? '正在读取…' : failed ? '读取失败，重新查看用量' : '查看本次用量'}</button>;
}

export function RunUsage({ run, expanded = false }: { run: BackendRun; expanded?: boolean }) {
  const commercial = useVeyloStore((s) => s.user?.commercial);
  if (!commercial || !run.source) return null;
  return <div className="text-xs leading-6 text-[var(--text-secondary)]">
    <span>本次任务 · {sourceLabels[run.source]}{expanded && !run.usage?.length && ' · 暂无用量记录'}</span>
    {!!run.usage?.length && <details open={expanded}>
      <summary className="cursor-pointer text-[var(--accent-text)]">用量明细（{run.usage.length}）</summary>
      {run.usage.map((entry, index) =>
        <p className="tabular-nums" key={index}>
          {entry.model} · {sourceLabels[entry.source]} · {states[entry.state] ?? entry.state}
          {entry.state === 'settled' && <>
            {!Object.hasOwn(toolRates, entry.model) && ` · 输入 ${entry.input_tokens ?? '—'} / 输出 ${entry.output_tokens ?? '—'} Token`}
            {' · '}{entry.amount} 积分
          </>}
        </p>)}
    </details>}
  </div>;
}

export function ResourceRate({ tool }: { tool: keyof typeof toolRates }) {
  const { user, services } = useVeyloStore();
  if (!user?.commercial || !services) return null;
  if (services.source === 'personal' && tool === 'image' && services.tools.includes(tool)) {
    return <span className="text-xs text-[var(--text-muted)]">生图使用个人密钥</span>;
  }
  const price = services.prices[tool];
  const enabled = services.tools.includes(tool) && price != null;
  return <span className="text-xs text-[var(--text-muted)]">
    平台 · {toolRates[tool]} {enabled ? `${price} 积分` : '未开放'}
  </span>;
}

interface KeyEditorProps {
  platform?: boolean;
  configured: string[];
  busy: boolean;
  onChange: (provider: string, key: string | null) => Promise<void>;
}

export function KeyEditor({ platform, configured, busy, onChange }: KeyEditorProps) {
  const options = platform ? { ...providers, smtp: 'SMTP 密码' } : providers;
  return <div className="item-list">
    {Object.entries(options).map(([id, name]) => {
      const saved = configured.includes(id);
      const label = (platform ? '平台' : '个人') + ' ' + name;
      return <div key={id}>
        <form className="commerce-row key-row" autoComplete="off" onSubmit={(event) => {
          event.preventDefault();
          const form = event.currentTarget;
          const value = String(new FormData(form).get('secret') ?? '').trim();
          if (!value || busy) return;
          if (saved && !window.confirm(`确认替换${label}？后续调用将使用新凭据。`)) return;
          form.reset();
          void onChange(id, value);
        }}>
          <label htmlFor={`key-${id}`}>{name}
            <span className={saved ? 'text-[var(--success)]' : 'text-[var(--text-muted)]'}>{saved ? '已配置' : '未配置'}</span>
          </label>
          <input id={`key-${id}`} aria-label={label} name="secret" required maxLength={4096} pattern="\S+" type="password" autoComplete="new-password"
            placeholder={saved ? '输入新凭据以替换' : '输入凭据'} />
          <button className="minor-action" type="submit" disabled={busy}>{saved ? '替换' : '保存'}</button>
          {saved && <button type="button" disabled={busy} className="minor-action danger" aria-label={`删除${label}`}
            onClick={() => {
              if (window.confirm(id === 'smtp' ? '确认删除 SMTP 密码并恢复部署时的默认密码？' : `确认删除${label}？依赖它的任务将无法继续。`)) void onChange(id, null);
            }}>删除</button>}
        </form>
      </div>;
    })}
  </div>;
}

export function ServiceSettings() {
  const { services, servicesBusy, refreshServices } = useVeyloStore();
  return <section className="commerce space-y-4">
    <div className="item-row"><h2>服务来源</h2><SourcePicker /></div>
    <p>选择会保存在账号中，仅影响新任务和新计划。个人密钥承担模型、搜索与生图的供应商费用，视频、建模与定时执行仍按平台费率计费。密钥失效时不会自动切换来源。</p>
    {!services ? <button className="minor-action" disabled={servicesBusy} onClick={() => void refreshServices()}>
      {servicesBusy ? '正在读取…' : '刷新服务设置'}
    </button> : <>
      <details>
        <summary>个人 API 密钥 · 已配置 {services.keys.length} 项</summary>
        <p>密钥在服务端加密保存，可用于其他设备与定时任务。已保存的密钥无法查看。</p>
        <KeyEditor configured={services.keys} busy={servicesBusy}
          onChange={(provider, key) => refreshServices(() => veyloApi.changeKey('services', provider, key))} />
      </details>
      <details>
        <summary>平台费率</summary>
        <p>模型分别按每千个输入和输出 Token 计价，单位为积分。任务按实际用量结算，结果不明时保留预占等待核对。</p>
        <div className="item-list">
          {services.models.map(model => {
            const input = services.prices[model + ':input'];
            const output = services.prices[model + ':output'];
            return <div key={model} className="item-row"><span>{model}</span>
              <span>{input == null || output == null ? '未定价' : `输入 ${input} · 输出 ${output}`}</span>
            </div>;
          })}
          {Object.entries(toolRates).map(([id, label]) => <div key={id} className="item-row">
            <span>{label}</span><span>{services.tools.includes(id) ? services.prices[id] ?? '未定价' : '未开放'}</span>
          </div>)}
        </div>
      </details>
    </>}
  </section>;
}

export function RedeemForm() {
  const { user, refreshBalance, showToast } = useVeyloStore();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  return <form autoComplete="off" onSubmit={async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const code = String(new FormData(form).get('code') ?? '').trim();
    if (!code || busy) return;
    setBusy(true);
    setError('');
    try {
      const result = await veyloApi.redeem(code);
      if (useVeyloStore.getState().user?.id !== user?.id) return;
      form.reset();
      showToast(`已兑换 ${result.amount} 积分`);
      await refreshBalance();
    } catch (err) {
      setError(err instanceof Error ? err.message : '兑换失败，请核对兑换码');
    } finally {
      setBusy(false);
    }
  }}>
    <div className="commerce-row">
      <input className="flex-1" name="code" maxLength={128} type="password" autoComplete="new-password" required aria-label="兑换码" placeholder="输入兑换码" disabled={busy} />
      <button className="main-action" type="submit" disabled={busy}>{busy ? '兑换中…' : '兑换积分'}</button>
      <button className="minor-action" type="button" disabled={busy} onClick={() => void refreshBalance()}>刷新</button>
    </div>
    {error && <p role="alert" className="mt-2 text-xs text-[var(--danger)]">{error}</p>}
  </form>;
}
