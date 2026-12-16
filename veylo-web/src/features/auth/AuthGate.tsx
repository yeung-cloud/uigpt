import React, { useState } from 'react';
import { AlertCircle } from 'lucide-react';
import { useVeyloStore } from '../../store/useVeyloStore';
import { BrandMark } from '../../components/BrandMark';

export const AuthGate: React.FC = () => {
  const { login, register } = useVeyloStore();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setSubmitting(true);
    try {
      if (mode === 'login') {
        await login(username.trim(), password);
      } else {
        await register(username.trim(), email.trim(), password);
      }
    } catch (error) {
      setErr(error instanceof Error ? error.message : '登录失败，请稍后重试');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col justify-center bg-[var(--bg-app)] px-6 py-12 text-[var(--text-primary)]">
      <div className="mx-auto w-full max-w-md">
        <div className="flex items-center gap-3">
          <BrandMark size="lg" />
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Veylo</h1>
            <p className="text-sm text-[var(--text-secondary)]">面向办公与内容创作的智能工作台</p>
          </div>
        </div>

        <div className="mt-8 border-t border-[var(--border-subtle)] pt-8">
          <div className="flex gap-6 border-b border-[var(--border-subtle)] text-sm">
            <button
              type="button"
              onClick={() => {
                setMode('login');
                setErr(null);
              }}
              className={`border-b-2 pb-3 font-medium transition ${
                mode === 'login'
                  ? 'border-[var(--accent)] text-[var(--accent-text)]'
                  : 'border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              账号登录
            </button>
            <button
              type="button"
              onClick={() => {
                setMode('register');
                setErr(null);
              }}
              className={`border-b-2 pb-3 font-medium transition ${
                mode === 'register'
                  ? 'border-[var(--accent)] text-[var(--accent-text)]'
                  : 'border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              创建新账号
            </button>
          </div>

          {err && (
            <div
              role="alert"
              className="mt-5 flex items-start gap-2 rounded-xl border border-[var(--danger)]/30 bg-[var(--danger-soft)] p-3.5 text-[13px] text-[var(--danger)]"
            >
              <AlertCircle className="mt-0.5 h-[18px] w-[18px] shrink-0" />
              <span>{err}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
            <div>
              <label htmlFor="auth-username" className="mb-1.5 block text-[13px] font-medium text-[var(--text-secondary)]">
                用户名
              </label>
              <input
                id="auth-username"
                required
                minLength={2}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="请输入用户名"
                className="h-11 w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 text-[15px] focus:border-[var(--accent)]"
              />
            </div>

            {mode === 'register' && (
              <div>
                <label htmlFor="auth-email" className="mb-1.5 block text-[13px] font-medium text-[var(--text-secondary)]">
                  邮箱
                </label>
                <input
                  id="auth-email"
                  required
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@company.com"
                  className="h-11 w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 text-[15px] focus:border-[var(--accent)]"
                />
              </div>
            )}

            <div>
              <label htmlFor="auth-password" className="mb-1.5 block text-[13px] font-medium text-[var(--text-secondary)]">
                密码
              </label>
              <input
                id="auth-password"
                required
                type="password"
                minLength={6}
                maxLength={72}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="至少 6 位密码"
                className="h-11 w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 text-[15px] focus:border-[var(--accent)]"
              />
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="mt-2 h-11 w-full rounded-xl bg-[var(--accent)] text-[15px] font-medium text-white transition hover:bg-[var(--accent-hover)] disabled:opacity-50"
            >
              {submitting ? '正在进入工作台…' : mode === 'login' ? '登录' : '创建账号并进入'}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};
