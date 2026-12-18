import React, { useEffect, useRef, useState } from 'react';
import { AlertCircle } from 'lucide-react';
import { useVeyloStore } from '../../store/useVeyloStore';
import { BrandMark, BrandRibbon } from '../../components/BrandMark';
import { veyloApi } from '../../lib/apiClient';

type Mode = 'login' | 'register' | 'reset';
const titles = { login: '登录 Veylo', register: '创建账号', reset: '找回密码' };
const actions = { login: '登录', register: '创建账号并进入', reset: '重置密码' };
const field = 'h-11 w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 text-[15px] focus:border-[var(--accent)]';

export const AuthGate: React.FC = () => {
  const { login, register } = useVeyloStore();
  const [options, setOptions] = useState<Awaited<ReturnType<typeof veyloApi.authOptions>>>();
  const [mode, setMode] = useState<Mode>('login');
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const emailInput = useRef<HTMLInputElement>(null);
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [err, setErr] = useState('');
  const [notice, setNotice] = useState('');
  const [remaining, setRemaining] = useState(0);

  useEffect(() => {
    let cancelled = false;
    veyloApi.authOptions().then((data) => {
      if (!cancelled) setOptions(data);
    }).catch(() => {
      if (!cancelled) setErr('无法读取注册设置，请刷新页面后重试。您仍可登录。');
    });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (remaining <= 0) return;
    const timer = setTimeout(() => setRemaining(remaining - 1), 1000);
    return () => clearTimeout(timer);
  }, [remaining]);

  function switchMode(next: Mode) {
    setMode(next);
    setErr('');
    setNotice('');
    setCode('');
    setPassword('');
    setRemaining(0);
  }

  async function submit(operation: 'send' | 'submit') {
    if (submitting) return;
    setSubmitting(true);
    setErr('');
    setNotice('');
    try {
      if (mode === 'login') {
        await login(username.trim(), password);
      } else if (operation === 'send') {
        await veyloApi.sendCode(email.trim(), mode);
        setRemaining(60);
        setNotice('验证码请求已提交，请查看邮箱。');
      } else if (options?.verification_required && (Array.from(password).length < 8 || new TextEncoder().encode(password).length > 72)) {
        setErr('密码至少 8 个字符，最多 72 字节');
      } else if (mode === 'register') {
        await register(username.trim(), email.trim(), password, code.trim() || undefined);
      } else {
        await veyloApi.resetPassword(email.trim(), code.trim(), password);
        switchMode('login');
        setUsername(email.trim());
        setNotice('密码已重置，请使用新密码登录。');
      }
    } catch (error) {
      setErr(error instanceof Error ? error.message : '请求失败，请稍后重试');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="auth-layout">
      <div className="auth-art">
        <div className="auth-brand"><BrandMark size="lg" />Veylo</div>
        {BrandRibbon}
        <p>对话、资料与创作，在同一个工作台。</p>
      </div>
      <div className="auth-panel">
        <h1>{titles[mode]}</h1>
        {mode !== 'reset' && options?.registration_open && (
          <div className="auth-switch">
            {(['login', 'register'] as const).map((value) => (
              <button key={value} type="button" aria-pressed={mode === value}
                disabled={submitting} onClick={() => switchMode(value)}>
                {value === 'login' ? '账号登录' : '创建新账号'}
              </button>
            ))}
          </div>
        )}
        {err && <div role="alert" className="mt-5 flex gap-2 rounded-xl bg-[var(--danger-soft)] p-3.5 text-[13px] text-[var(--danger)]">
          <AlertCircle size={18} className="shrink-0" />{err}
        </div>}
        {notice && <p role="status" className="mt-4 text-sm text-[var(--success)]">{notice}</p>}
        <form onSubmit={(event) => { event.preventDefault(); void submit('submit'); }}>
          <fieldset disabled={submitting} className="mt-6 grid min-w-0 gap-4 text-[13px] font-medium text-[var(--text-secondary)]">
            {mode !== 'reset' && <label className="grid gap-1.5">
              {mode === 'login' ? '用户名或邮箱' : '用户名'}
              <input required minLength={mode === 'login' ? 1 : 2} maxLength={mode === 'login' ? 128 : 64} autoComplete="username" value={username}
                onChange={(e) => setUsername(e.target.value)} placeholder={mode === 'login' ? '请输入用户名或邮箱' : '请输入用户名'} className={field} />
            </label>}
            {mode !== 'login' && <label className="grid gap-1.5">
              邮箱
              <input ref={emailInput} required type="email" maxLength={128} autoComplete="email" value={email}
                onChange={(e) => { setEmail(e.target.value); setCode(''); }} placeholder="name@company.com" className={field} />
            </label>}
            {mode !== 'login' && options?.verification_required && <div>
              <label htmlFor="auth-code">邮箱验证码</label>
              <div className="mt-1.5 flex gap-2">
                <input id="auth-code" required autoComplete="one-time-code" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} placeholder="6 位数字" value={code}
                  onChange={(e) => setCode(e.target.value)} className={field} />
                <button className="shrink-0 rounded-xl bg-[var(--accent-soft)] px-3 text-[var(--accent-text)] disabled:opacity-50"
                  type="button" disabled={remaining > 0} onClick={() => { if (emailInput.current?.reportValidity()) void submit('send'); }}>
                  {remaining ? `${remaining} 秒后重发` : '发送验证码'}
                </button>
              </div>
            </div>}
            <label className="grid gap-1.5">
              {mode === 'reset' ? '新密码' : '密码'}
              <input required type="password" minLength={mode === 'login' ? 1 : options?.verification_required ? 8 : 6} maxLength={72} value={password}
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                onChange={(e) => setPassword(e.target.value)} placeholder={mode !== 'login' && options?.verification_required ? '至少 8 个字符，最多 72 字节' : '请输入密码'} className={field} />
            </label>
            <button type="submit" className="mt-2 h-11 w-full rounded-xl bg-[var(--accent)] text-[15px] font-medium text-white hover:bg-[var(--accent-hover)] disabled:opacity-50">
              {submitting ? '正在提交…' : actions[mode]}
            </button>
            {options?.verification_required && mode !== 'register' && (
              <button type="button" className="justify-self-end text-[var(--accent-text)]" onClick={() => switchMode(mode === 'reset' ? 'login' : 'reset')}>
                {mode === 'reset' ? '返回登录' : '忘记密码？'}
              </button>
            )}
          </fieldset>
        </form>
      </div>
    </main>
  );
};
