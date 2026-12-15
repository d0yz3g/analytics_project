/**
 * P01. Вход и регистрация (Ч2). Почта и пароль (POST /auth/login, /auth/register).
 * Состояния: начальное, загрузка, ошибка авторизации, успешный вход.
 * Восстановление пароля — вне MVP (решение автора), ссылка убрана; из макета убраны SSO и ЕСИА.
 */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ArrowRight, AtSign, KeyRound, LockKeyhole, ShieldCheck, UserPlus, Zap } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, ApiRequestError, API_MODE, loadSession, type Session } from '../api';
import { qk } from '../app/queries';
import { DevScenarioPanel } from '../app/DevScenarioPanel';
import { Button, Field, Logo, Notice, PasswordInput, Segmented, TextInput } from '../design-system';
import { DEMO_EMAIL, DEMO_PASSWORD } from '../mocks/db';

type Mode = 'login' | 'register';

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

interface Errors {
  email?: string;
  password?: string;
  password2?: string;
}

function validate(mode: Mode, email: string, password: string, password2: string): Errors {
  const e: Errors = {};
  if (!email.trim()) e.email = 'Введите почту.';
  else if (!EMAIL_RE.test(email.trim())) e.email = 'Проверьте адрес почты.';
  if (!password) e.password = 'Введите пароль.';
  else if (mode === 'register' && password.length < 8) e.password = 'Не короче 8 знаков.';
  if (mode === 'register' && password2 !== password) e.password2 = 'Пароли не совпадают.';
  return e;
}

export function P01Auth() {
  const [mode, setMode] = useState<Mode>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [password2, setPassword2] = useState('');
  const [errors, setErrors] = useState<Errors>({});
  const qc = useQueryClient();
  const navigate = useNavigate();

  const onSession = (s: Session) => {
    qc.setQueryData(qk.session, s);
    navigate(s.company ? '/dashboard' : '/onboarding/company', { replace: true });
  };

  const auth = useMutation({
    mutationFn: async (v: { mode: Mode; email: string; password: string }) => {
      if (v.mode === 'login') await api.auth.login(v.email, v.password);
      else await api.auth.register(v.email, v.password);
      return (await loadSession())!;
    },
    onSuccess: onSession,
    onError: (err) => {
      if (err instanceof ApiRequestError && (err.field === 'email' || err.field === 'password')) {
        setErrors({ [err.field]: err.message });
      }
    },
  });

  const switchMode = (m: Mode) => {
    setMode(m);
    setErrors({});
    auth.reset();
  };

  const submit = (ev: FormEvent) => {
    ev.preventDefault();
    const e = validate(mode, email, password, password2);
    setErrors(e);
    if (Object.keys(e).length) return;
    auth.mutate({ mode, email: email.trim(), password });
  };

  const formError = auth.error && !(auth.error instanceof ApiRequestError && auth.error.field) ? auth.error.message : null;

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="mx-auto flex h-16 w-full max-w-6xl items-center px-4 sm:px-6">
        <Logo />
      </header>

      <main className="flex flex-1 items-start justify-center px-4 pt-4 pb-10 sm:items-center sm:pt-0">
        <div className="w-full max-w-[440px]">
          <div className="mb-6 text-center">
            <h1 className="text-[22px] font-semibold text-ink sm:text-h1">Мониторинг и анализ бизнеса</h1>
            <p className="mt-2 text-body-lg text-ink-2">
              Показатели, отклонения и возможные причины — понятным языком, без аналитического опыта.
            </p>
          </div>

          <div className="glass rounded-[20px] p-5 sm:p-7">
            <Segmented
              label="Вход или регистрация"
              value={mode}
              onChange={switchMode}
              options={[
                { value: 'login', label: 'Вход', icon: <KeyRound className="size-4" /> },
                { value: 'register', label: 'Регистрация', icon: <UserPlus className="size-4" /> },
              ]}
            />

            <form onSubmit={submit} noValidate className="mt-5 flex flex-col gap-4">
              {formError && <Notice tone="danger" title={formError} />}

              <Field label="Электронная почта" error={errors.email}>
                {({ id, describedBy }) => (
                  <TextInput
                    id={id}
                    aria-describedby={describedBy}
                    type="email"
                    inputMode="email"
                    autoComplete="email"
                    placeholder="name@example.com"
                    leading={<AtSign className="size-4" />}
                    value={email}
                    invalid={!!errors.email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                )}
              </Field>

              <Field label="Пароль" error={errors.password} hint={mode === 'register' ? 'Не короче 8 знаков.' : undefined}>
                  {({ id, describedBy }) => (
                    <PasswordInput
                      id={id}
                      aria-describedby={describedBy}
                      autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                      leading={<LockKeyhole className="size-4" />}
                      value={password}
                      invalid={!!errors.password}
                      onChange={(e) => setPassword(e.target.value)}
                    />
                  )}
                </Field>

              {mode === 'register' && (
                <Field label="Повторите пароль" error={errors.password2}>
                  {({ id, describedBy }) => (
                    <PasswordInput
                      id={id}
                      aria-describedby={describedBy}
                      autoComplete="new-password"
                      leading={<LockKeyhole className="size-4" />}
                      value={password2}
                      invalid={!!errors.password2}
                      onChange={(e) => setPassword2(e.target.value)}
                    />
                  )}
                </Field>
              )}

              <Button
                type="submit"
                size="lg"
                block
                loading={auth.isPending}
                iconRight={<ArrowRight className="size-4" />}
                className="mt-1"
              >
                {mode === 'login' ? 'Войти' : 'Создать аккаунт'}
              </Button>
            </form>

            {mode === 'login' && API_MODE === 'mock' && import.meta.env.DEV && (
              <button
                type="button"
                onClick={() => {
                  setEmail(DEMO_EMAIL);
                  setPassword(DEMO_PASSWORD);
                  setErrors({});
                }}
                className="mt-4 flex w-full items-center gap-3 rounded-[var(--radius-md)] border border-line bg-white/[0.03] p-3 text-left hover:border-line-strong"
              >
                <span className="grid size-9 place-items-center rounded-[8px] bg-cyan-soft text-cyan-bright">
                  <Zap className="size-4" aria-hidden />
                </span>
                <span className="min-w-0">
                  <span className="block text-[13px] font-semibold text-ink">Демо-доступ (моки)</span>
                  <span className="block text-caption text-ink-3">Заполнить форму данными демо-компании</span>
                </span>
              </button>
            )}
          </div>

          <p className="mt-5 flex items-start justify-center gap-2 text-center text-caption text-ink-3">
            <ShieldCheck className="mt-px size-3.5 shrink-0" aria-hidden />
            Названия клиентов, товаров и контрагентов не передаются во внешние сервисы.
          </p>
        </div>
      </main>
      <DevScenarioPanel />
    </div>
  );
}
