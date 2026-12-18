import { useEffect, useRef, useState } from 'react';
import { veyloApi, ApiError } from '../../lib/apiClient';
import { useVeyloStore } from '../../store/useVeyloStore';
import type { AdminOverview } from '../../types/commerce';
import { KeyEditor } from './Services';
import { OperatingSettings } from './OperatingSettings';

const tabs = ['账号管理', '兑换码', '待核对', '运营设置', '平台密钥', '操作审计'] as const;
const codeStates: Record<string, string> = { available: '未使用', redeemed: '已兑换', revoked: '已作废', expired: '已过期' };
const metrics = { runs: '任务数', input_tokens: '输入 Token', output_tokens: '输出 Token', spent: '已用积分' };
type Write = (action: () => Promise<unknown>) => Promise<void>;
type Issued = { batch: string; codes: string[] };

function Account({ account, write }: {account: AdminOverview['users'][number]; write: Write}) {
  const [amount, setAmount] = useState('');
  const [reason, setReason] = useState('');
  const request = useRef<{ intent: string; id: string } | null>(null);
  const { username, id, is_active: active } = account;

  function adjust(event: React.FormEvent) {
    event.preventDefault();
    const delta = Number(amount);
    if (!reason.trim() || !Number.isFinite(delta) || !delta) return;
    const signed = delta > 0 ? '+' + delta : String(delta);
    if (!window.confirm(`确认调整 ${username} 的积分 ${signed}？`)) return;
    // Preserve the idempotency key if an acknowledgement was lost.
    const intent = JSON.stringify([id, delta, reason.trim()]);
    if (request.current?.intent !== intent) request.current = { intent, id: crypto.randomUUID() };
    const requestId = request.current.id;
    void write(() => veyloApi.adjustCredits(id, delta, reason.trim(), requestId));
  }

  return <div>
    <div className="item-row"><strong>{username} · {account.role === 'admin' ? '管理员' : '用户'} · {active ? '正常' : '已停用'}</strong>
      <span>可用 {account.credits} · 预占 {account.held_credits}</span>
    </div>
    <p>{account.email} · {id}</p>
    <form className="commerce-row" onSubmit={adjust}>
      <input className="grow" required maxLength={200} aria-label="操作原因" placeholder="操作原因（必填）" value={reason} onChange={(e) => setReason(e.target.value)} />
      <input className="w-32" type="number" min="-1000000" max="1000000" step="0.000001" required aria-label="调整积分" placeholder="正增负减" value={amount} onChange={(e) => setAmount(e.target.value)} />
      <button type="submit" className="minor-action" disabled={!reason.trim() || !Number(amount)}>确认调账</button>
      <button type="button" className={active ? 'minor-action danger' : 'minor-action'} disabled={account.role === 'admin' || !reason.trim()}
        onClick={() => {
          if (window.confirm(`确认${active ? '停用' : '恢复'}账号 ${username}？`)) {
            void write(() => veyloApi.changeStatus(id, !active, reason.trim()));
          }
        }}>{active ? '停用账号' : '恢复账号'}</button>
    </form>
  </div>;
}

function Reviews({ reviews, write }: { reviews: AdminOverview['reviews']; write: Write }) {
  return <section>
    <h2>用量核对 · {reviews.length}</h2>
    <p>请依据供应商记录填写实际用量。没有证据时，输入和输出都填 0 以释放预占。</p>
    <div className="item-list">{reviews.map(row => <div key={row.id}>
      <strong>{row.model} · 预占 {row.amount} 积分</strong>
      <p>{row.user_id} · {new Date(row.created_at).toLocaleString()} · {row.id}</p>
      <form className="commerce-row" onSubmit={event => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        const input = Number(form.get('input'));
        const output = Number(form.get('output'));
        const reason = String(form.get('reason')).trim();
        if (reason && window.confirm(input || output ? `按输入 ${input}、输出 ${output} Token 结算？` : '确认无用量证据并释放预占？')) {
          void write(() => veyloApi.resolveReview(row.id, input, output, reason));
        }
      }}>
        <input className="w-32" aria-label="输入 Token" name="input" type="number" min="0" max="100000000" placeholder="输入 Token" required />
        <input className="w-32" aria-label="输出 Token" name="output" type="number" min="0" max="100000000" placeholder="输出 Token" required />
        <input className="grow" aria-label="核对说明" maxLength={200} name="reason" placeholder="核对说明（必填）" required pattern=".*\S.*" />
        <button className="minor-action" type="submit">确认核对</button>
      </form>
    </div>)}</div>
  </section>;
}

export function AdminPage() {
  const { user, setActiveTab, refreshBalance, refreshServices, showToast } = useVeyloStore();
  const [tab, setTab] = useState<typeof tabs[number]>('账号管理');
  const [data, setData] = useState<AdminOverview>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const [issued, setIssued] = useState<Issued>();
  const [query, setQuery] = useState('');
  const allowed = user?.commercial && user.role === 'admin';

  useEffect(() => {
    if (!allowed) return;
    let disposed = false;
    setBusy(true);
    veyloApi.adminOverview().then(next => {
      if (!disposed) setData(next);
    }).catch(err => {
      if (disposed) return;
      setData(undefined);
      setError(err instanceof Error ? err.message : '无法加载管理数据');
    }).finally(() => {
      if (!disposed) setBusy(false);
    });
    return () => { disposed = true; };
  }, [allowed, revision]);

  if (!allowed) return null;

  const reload = () => {
    setError('');
    setData(undefined);
    setRevision(value => value + 1);
  };

  const write: Write = async action => {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      await action();
      if (user.id !== useVeyloStore.getState().user?.id) return;
      showToast('操作已完成');
      reload();
      void refreshBalance();
      if (tab === '运营设置' || tab === '平台密钥') void refreshServices();
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) setData(undefined);
      setError(err instanceof ApiError ? err.message : '操作结果不确定，请先刷新核对');
      setBusy(false);
    }
  };

  const withReason = async (action: (reason: string) => Promise<unknown>) => {
    const reason = window.prompt('请输入操作原因（1 至 200 字，不要填写密钥或密码）');
    if (reason === null) return;
    const trimmed = reason.trim();
    if (!trimmed || Array.from(trimmed).length > 200) {
      setError('请填写 1 至 200 字的操作原因');
      return;
    }
    await write(() => action(trimmed));
  };

  return <div className="utility-page preferences commerce">
    <header className="page-bar">
      <div className="commerce-row">
        <button className="minor-action" onClick={() => setActiveTab('settings')}>返回设置</button>
        <h1 className="font-semibold">运营管理</h1>
      </div>
      <button className="minor-action" disabled={busy} onClick={reload}>{busy ? '处理中…' : '刷新概览'}</button>
    </header>
    {error && <p className="px-5 py-3" role="alert">{error}</p>}
    <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-6">
      <div className="preference-groups">
        {issued && <section>
          <h2>兑换码仅显示一次 · {issued.batch}</h2>
          <p>请立即复制并安全保存。离开管理页后无法重新获取。</p>
          <textarea aria-label="本次生成的兑换码" rows={5} className="w-full font-mono" readOnly
            onFocus={event => event.currentTarget.select()} value={issued.codes.join('\n')} />
          <button className="minor-action" onClick={() => setIssued(undefined)}>已保存，隐藏兑换码</button>
        </section>}
        {data && <>
          <dl className="operating-stats">
            {Object.entries(metrics).map(([id, label]) => <div key={id}>
              <dt>{label}</dt><dd>{data.stats[id as keyof typeof metrics].toLocaleString(undefined, { maximumFractionDigits: 6 })}</dd>
            </div>)}
          </dl>
          <nav className="admin-tabs" aria-label="运营模块">
            {tabs.map(name => <button key={name} disabled={busy} aria-pressed={tab === name}
              onClick={() => setTab(name)}>{name}{name === '待核对' && data.reviews.length ? ` (${data.reviews.length})` : ''}</button>)}
          </nav>
          <fieldset className="min-w-0" disabled={busy}>
            {tab === '账号管理' && <section>
              <div className="item-row">
                <h2>账号 · {data.users.length}</h2>
                <input type="search" aria-label="搜索账号" placeholder="用户名、邮箱或账号 ID" value={query} onChange={e => setQuery(e.target.value)} />
              </div>
              <div className="item-list">{data.users.filter(item =>
                [item.id, item.username, item.email].some(value => value.toLowerCase().includes(query.trim().toLowerCase()))
              ).map(item => <Account key={item.id} account={item} write={write} />)}</div>
            </section>}
            {tab === '兑换码' && <section>
              <h2>批量生成兑换码</h2>
              <p>明文只返回一次，请生成后及时保存。仅未使用且有效的兑换码可以作废。</p>
              <form className="commerce-row mb-4" onSubmit={event => {
                event.preventDefault();
                if (issued) return;
                const form = new FormData(event.currentTarget);
                const amount = Number(form.get('amount'));
                const count = Number(form.get('count'));
                const days = Number(form.get('days'));
                if (window.confirm(`确认生成 ${count} 个面额 ${amount} 积分、有效期 ${days} 天的兑换码？`)) {
                  void withReason(async reason => setIssued(await veyloApi.issueCodes(count, amount, days, reason)));
                }
              }}>
                <label>面额（积分）<input type="number" name="amount" min="0.000001" max="1000000" step="0.000001" className="block w-32" required /></label>
                <label>数量<input type="number" name="count" min="1" max="500" className="block w-24" required /></label>
                <label>有效天数<input type="number" name="days" min="1" max="3650" className="block w-24" required /></label>
                <button className="main-action self-end" disabled={!!issued} type="submit">生成兑换码</button>
              </form>
              <div className="item-list">{data.codes.map(item => <div key={item.id} className="item-row">
                <div><strong>{item.amount} 积分 · {codeStates[item.state] ?? item.state}</strong>
                  <p>批次 {item.batch} · 编号 {item.id}<br/>到期 {new Date(item.expires_at).toLocaleString()}
                    {item.redeemed_by && ` · 兑换人 ${item.redeemed_by}`}</p>
                </div>
                {item.state === 'available' && <button className="minor-action danger" onClick={() => {
                  if (window.confirm('作废后不可恢复，确认作废该兑换码？')) void withReason(reason => veyloApi.revokeCode(item.id, reason));
                }}>作废</button>}
              </div>)}</div>
            </section>}
            {tab === '待核对' && <Reviews reviews={data.reviews} write={write} />}
            {tab === '运营设置' && <OperatingSettings data={data} save={config => withReason(reason => veyloApi.saveConfig(config, reason))} />}
            {tab === '平台密钥' && <section>
              <h2>平台密钥</h2>
              <p>仅用于平台服务和邮件通道。替换或删除后，所有依赖该凭据的任务都会受到影响。删除 SMTP 密码后恢复部署默认密码。</p>
              <KeyEditor platform configured={data.keys} busy={busy}
                onChange={(id, key) => withReason(reason => veyloApi.changeKey('admin', id, key, reason))} />
            </section>}
            {tab === '操作审计' && <section>
              <h2>审计记录 · {data.audit.length}</h2>
              <div className="item-list">{data.audit.map((row,index) => <div key={index}>
                <strong>{row.action}</strong>
                <p>{new Date(row.created_at).toLocaleString()} · 操作人 {row.actor_id}</p>
                <pre className="whitespace-pre-wrap text-xs">{typeof row.detail === 'string' ? row.detail : JSON.stringify(row.detail,null,2)}</pre>
              </div>)}</div>
            </section>}
          </fieldset>
        </>}
      </div>
    </div>
  </div>;
}
