import { useState } from 'react';
import type { AdminOverview, OperatingConfig } from '../../types/commerce';
import { toolRates } from './Services';

const limits = {
  gift: ['注册赠送积分', 1000000],
  max_upload_mb: ['单次上传上限（MB）', 64],
  max_storage_mb: ['每人存储上限（MB）', 102400],
  max_parallel: ['最大并发数', 8],
  max_output_tokens: ['最大输出 Token', 32768],

} as const;
const mailFields = { mail_host: 'SMTP 主机', mail_user: 'SMTP 用户名', mail_from: '发件地址' } as const;

interface Props {
  data: AdminOverview;
  save: (config: OperatingConfig) => Promise<void>;
}

export function OperatingSettings({ data: { config, catalog }, save }: Props) {
  const [models, setModels] = useState(config.models);
  const [tools, setTools] = useState(config.tools);
  const [defaultModel, setDefault] = useState(config.default_model);
  const [error, setError] = useState('');
  const priceField = (key: string, label: string) => <input type="number" step="0.000001" min="0" max="1000000"
    name={'price:' + key} defaultValue={config.prices[key] ?? ''} placeholder="未定价" aria-label={label} />;

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError('');
    const form = new FormData(event.currentTarget);
    const prices = { ...config.prices };
    for (const [key, value] of form) {
      if (!key.startsWith('price:')) continue;
      const name = key.slice(6);
      if (value === '') delete prices[name];
      else prices[name] = Number(value);
    }
    const next = { ...config, prices, tools, models, default_model: defaultModel, registration_open: form.has('registration_open') };
    next.mail_port = Number(form.get('mail_port'));
    for (const key of Object.keys(limits) as (keyof typeof limits)[]) next[key] = Number(form.get(key));
    for (const key of Object.keys(mailFields) as (keyof typeof mailFields)[]) next[key] = String(form.get(key)).trim();
    if (models.length && !models.includes(defaultModel)) {
      setError('请从已开启的模型中选择默认模型。');
      return;
    }
    if (window.confirm('确认更新平台设置？新的价格和限制将用于后续任务。')) void save(next);
  }

  return <form className="space-y-5" onSubmit={submit}>
    <section>
      <div className="item-row">
        <h2>注册与资源限制</h2>
        <label className="commerce-row"><input name="registration_open" type="checkbox" defaultChecked={config.registration_open} />开放注册</label>
      </div>
      <p>赠送金额仅对新注册账号生效。</p>
      <div className="setting-fields">
        {Object.entries(limits).map(([key, [title, maximum]]) =>
          <label key={key}>{title}<input type="number" min={key === 'gift' ? 0 : 1} step={key === 'gift' ? 0.000001 : 1} max={maximum} required name={key} defaultValue={config[key as keyof typeof limits]} /></label>)}
      </div>
    </section>
    <section>
      <div className="item-row">
        <h2>模型与费率</h2>
        <label className="commerce-row">默认模型
          <select value={defaultModel} onChange={(e) => setDefault(e.target.value)} required={!!models.length}>
            <option value="">未选择</option>
            {models.map(id => <option key={id} value={id}>{id}</option>)}
          </select>
        </label>
      </div>
      <p>每千 Token 的积分价格，最多 6 位小数。留空为未定价，填 0 表示免费。平台仅开放已启用、定价完整且可用的服务。</p>
      <div className="price-row"><span>启用模型</span><span>输入单价</span><span>输出单价</span></div>
      {catalog.map(id => <div key={id} className="price-row">
        <label className="commerce-row">
          <input type="checkbox" checked={models.includes(id)} onChange={(event) => {
            const enabled = event.target.checked;
            setModels(enabled ? [...models, id] : models.filter((item) => item !== id));
            if (!enabled && id === defaultModel) setDefault('');
          }} />{id}
        </label>
        {priceField(id + ':input', id + ' 输入单价')}
        {priceField(id + ':output', id + ' 输出单价')}
      </div>)}
    </section>
    <section>
      <h2>工具与平台资源</h2>
      <p>按成功交付的数量计价。开启后仍需满足运行环境和凭据要求。</p>
      {Object.entries(toolRates).map(([id, label]) => <div key={id} className="price-row tool">
        <label className="commerce-row">
          <input type="checkbox" checked={tools.includes(id)} aria-label={'开启' + label} onChange={(event) =>
            setTools(event.target.checked ? [...tools, id] : tools.filter((item) => item !== id))} />{label}
        </label>
        {priceField(id, label + ' 单价')}
      </div>)}
    </section>
    <section>
      <h2>邮件服务</h2>
      <p>验证码邮件仅通过部署时批准的 SMTP 主机发送。SMTP 密码在「平台密钥」中单独设置。</p>
      <div className="setting-fields">
        {Object.entries(mailFields).map(([key, title]) => <label key={key}>{title}
          <input name={key} maxLength={128} readOnly={key === 'mail_host'} defaultValue={config[key as keyof typeof mailFields]} autoComplete="off" />
        </label>)}
        <label>SMTP 端口<select name="mail_port" defaultValue={config.mail_port}><option>465</option><option>587</option></select></label>
      </div>
    </section>
    <div className="commerce-row justify-end">
      {error && <p role="alert">{error}</p>}
      <button type="submit" className="main-action">保存设置</button>
    </div>
  </form>;
}
