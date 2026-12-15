/**
 * Оболочка основного приложения: боковое меню (Ч2, 1.1) на широких экранах,
 * выдвижное меню на планшете и телефоне (< 1024 px).
 */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import {
  Activity,
  Building2,
  CloudUpload,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Stethoscope,
  Target,
  UserCog,
  X,
  type LucideIcon,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { api } from '../api';
import { cn, Logo } from '../design-system';
import { DevScenarioPanel } from './DevScenarioPanel';
import { useSession } from './queries';

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
}

const NAV_MAIN: NavItem[] = [
  { to: '/dashboard', label: 'Главная', icon: LayoutDashboard },
  { to: '/monitoring', label: 'Мониторинг', icon: Activity },
  { to: '/import', label: 'Загрузка данных', icon: CloudUpload },
  { to: '/uploads', label: 'История загрузок', icon: History },
  { to: '/wheel', label: 'Колесо баланса', icon: Target },
  { to: '/diagnosis', label: 'Диагностика', icon: Stethoscope },
];

const NAV_SETTINGS: NavItem[] = [
  { to: '/settings/company', label: 'Настройки компании', icon: Building2 },
  { to: '/settings/profile', label: 'Профиль бизнеса', icon: UserCog },
];

export const ALL_NAV = [...NAV_MAIN, ...NAV_SETTINGS];

function NavGroup({ title, items }: { title: string; items: NavItem[] }) {
  return (
    <div>
      <p className="label-caps px-3 pb-2">{title}</p>
      <ul className="flex flex-col gap-0.5">
        {items.map(({ to, label, icon: Icon }) => (
          <li key={to}>
            <NavLink
              to={to}
              className={({ isActive }) =>
                cn(
                  'flex h-10 items-center gap-3 rounded-[var(--radius-md)] px-3 text-[13.5px] font-medium transition-colors',
                  isActive
                    ? 'bg-cyan-soft text-cyan-bright shadow-[inset_0_0_0_1px_rgba(6,182,212,0.35)]'
                    : 'text-ink-2 hover:bg-white/5 hover:text-ink',
                )
              }
            >
              <Icon className="size-[18px] shrink-0" aria-hidden />
              {label}
            </NavLink>
          </li>
        ))}
      </ul>
    </div>
  );
}

function SidebarContent({ onLogout, loggingOut }: { onLogout: () => void; loggingOut: boolean }) {
  const s = useSession();
  const company = s.data?.company;
  return (
    <div className="flex h-full flex-col gap-6 p-4">
      <div className="px-1 pt-1">
        <Logo />
      </div>
      <nav aria-label="Основное меню" className="flex flex-col gap-6">
        <NavGroup title="Аналитика" items={NAV_MAIN} />
        <NavGroup title="Управление" items={NAV_SETTINGS} />
      </nav>
      <div className="mt-auto rounded-[var(--radius-md)] border border-line bg-white/[0.03] p-3">
        <div className="flex items-center gap-3">
          <span className="grid size-9 shrink-0 place-items-center rounded-[8px] bg-cyan-soft text-[13px] font-bold text-cyan-bright" aria-hidden>
            {(company?.name ?? '?').slice(0, 1).toUpperCase()}
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-[13px] font-semibold text-ink">{company?.name}</p>
            <p className="truncate text-caption text-ink-3">{s.data?.user.email}</p>
          </div>
          <button
            type="button"
            onClick={onLogout}
            disabled={loggingOut}
            aria-label="Выйти"
            title="Выйти"
            className="grid size-8 place-items-center rounded-[8px] text-ink-3 hover:bg-white/5 hover:text-ink"
          >
            <LogOut className="size-4" />
          </button>
        </div>
      </div>
    </div>
  );
}

export function AppShell() {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const closeRef = useRef<HTMLButtonElement>(null);

  const logout = useMutation({
    mutationFn: () => api.auth.logout(),
    onSuccess: () => {
      qc.clear();
      navigate('/login', { replace: true });
    },
  });

  useEffect(() => setOpen(false), [location.pathname]);
  useEffect(() => {
    if (!open) return;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    window.addEventListener('keydown', onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      window.removeEventListener('keydown', onKey);
      document.body.style.overflow = prev;
    };
  }, [open]);

  const current = ALL_NAV.find((n) => location.pathname.startsWith(n.to));

  return (
    <div className="min-h-dvh lg:pl-[240px]">
      {/* Боковое меню — широкий экран */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[240px] border-r border-line bg-sidebar/90 backdrop-blur-xl lg:block">
        <SidebarContent onLogout={() => logout.mutate()} loggingOut={logout.isPending} />
      </aside>

      {/* Верхняя панель — телефон и планшет */}
      <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-line bg-canvas/80 px-4 backdrop-blur-xl lg:hidden">
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-label="Открыть меню"
          aria-expanded={open}
          aria-controls="mobile-nav"
          className="-ml-2 grid size-10 place-items-center rounded-[var(--radius-md)] text-ink-2 hover:bg-white/5 hover:text-ink"
        >
          <Menu className="size-5" />
        </button>
        <Logo compact />
        <span className="truncate text-[15px] font-semibold text-ink">{current?.label ?? 'Pulse'}</span>
      </header>

      {/* Выдвижное меню */}
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Меню" id="mobile-nav">
          <button type="button" aria-label="Закрыть меню" className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-[min(84vw,300px)] border-r border-line bg-sidebar shadow-2xl">
            <button
              ref={closeRef}
              type="button"
              onClick={() => setOpen(false)}
              aria-label="Закрыть меню"
              className="absolute top-3 right-3 grid size-9 place-items-center rounded-[var(--radius-md)] text-ink-2 hover:bg-white/5 hover:text-ink"
            >
              <X className="size-5" />
            </button>
            <SidebarContent onLogout={() => logout.mutate()} loggingOut={logout.isPending} />
          </aside>
        </div>
      )}

      <main className="mx-auto w-full max-w-[1280px] px-4 py-5 sm:px-6 sm:py-8 lg:px-8">
        <Outlet />
      </main>
      <DevScenarioPanel />
    </div>
  );
}
