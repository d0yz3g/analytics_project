/**
 * Порядок первичной настройки (Ч2, 1.2): вход → компания → анкета → карточка → колесо → импорт.
 * Охранники перенаправляют на первый незавершённый шаг.
 */
import type { ReactNode } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { ErrorState, LoadingState } from '../design-system';
import { useProfile, useSession } from './queries';

function FullScreen({ children }: { children: ReactNode }) {
  return <div className="grid min-h-dvh place-items-center px-4">{children}</div>;
}

export function RequireAuth() {
  const s = useSession();
  const location = useLocation();
  if (s.isPending) return <FullScreen><LoadingState label="Проверяем вход…" /></FullScreen>;
  if (s.isError) return <FullScreen><ErrorState message={s.error.message} onRetry={() => s.refetch()} /></FullScreen>;
  if (!s.data) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return <Outlet />;
}

export function RequireCompany() {
  const s = useSession();
  if (!s.data?.company) return <Navigate to="/onboarding/company" replace />;
  return <Outlet />;
}

/**
 * Основное приложение доступно после завершённой анкеты и подтверждённой карточки.
 * Незавершённая версия профиля (R13) правится на месте — пока она не завершена, ведём в анкету.
 */
export function RequireProfile() {
  const p = useProfile();
  if (p.isPending) return <FullScreen><LoadingState label="Загружаем профиль бизнеса…" /></FullScreen>;
  if (p.isError) return <FullScreen><ErrorState message={p.error.message} onRetry={() => p.refetch()} /></FullScreen>;
  if (!p.data || !p.data.is_complete) return <Navigate to="/onboarding/questionnaire" replace />;
  if (!p.data.card_text.trim()) return <Navigate to="/onboarding/card" replace />;
  return <Outlet />;
}

/** Профиль готов: анкета завершена и карточка подтверждена. */
export function profileReady(p: { is_complete: boolean; card_text: string } | null | undefined): boolean {
  return !!p && p.is_complete && p.card_text.trim().length > 0;
}

/** Уже вошедшего пользователя страница входа отправляет дальше. */
export function RedirectIfAuthed({ children }: { children: ReactNode }) {
  const s = useSession();
  if (s.isPending) return <FullScreen><LoadingState /></FullScreen>;
  if (s.data) return <Navigate to={s.data.company ? '/dashboard' : '/onboarding/company'} replace />;
  return <>{children}</>;
}
