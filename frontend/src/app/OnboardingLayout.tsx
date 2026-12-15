/**
 * Каркас первичной настройки: без бокового меню, с индикатором этапов
 * «Компания → Анкета → Карточка → Колесо → Данные» (Ч2, сценарий 1).
 */
import { Check } from 'lucide-react';
import type { ReactNode } from 'react';
import { cn, Logo } from '../design-system';
import { DevScenarioPanel } from './DevScenarioPanel';
import { useSession } from './queries';

export const ONBOARDING_STAGES = ['Компания', 'Анкета', 'Карточка', 'Колесо', 'Данные'] as const;

export function OnboardingLayout({ stage, children, aside }: { stage: number; children: ReactNode; aside?: ReactNode }) {
  const s = useSession();
  return (
    <div className="min-h-dvh">
      <header className="border-b border-line bg-canvas/70 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-5xl items-center gap-4 px-4 sm:px-6">
          <Logo />
          <span className="hidden truncate text-body text-ink-2 sm:inline">
            {s.data?.company?.name ? `${s.data.company.name} · ` : ''}Первичная настройка
          </span>
          <div className="ml-auto">{aside}</div>
        </div>
      </header>
      <div className="mx-auto max-w-5xl px-4 pt-5 sm:px-6 sm:pt-8">
        <ol className="flex items-center gap-1.5 sm:gap-3" aria-label="Этапы настройки">
          {ONBOARDING_STAGES.map((name, i) => {
            const n = i + 1;
            const done = n < stage;
            const current = n === stage;
            return (
              <li key={name} className="flex min-w-0 flex-1 items-center gap-2" aria-current={current ? 'step' : undefined}>
                <span
                  className={cn(
                    'grid size-6 shrink-0 place-items-center rounded-full border text-[11px] font-bold',
                    done && 'border-cyan bg-cyan text-[#00242c]',
                    current && 'border-cyan-bright text-cyan-bright shadow-[0_0_10px_rgba(34,211,238,0.5)]',
                    !done && !current && 'border-white/15 text-ink-3',
                  )}
                >
                  {done ? <Check className="size-3.5" strokeWidth={3} /> : n}
                </span>
                <span className={cn('hidden truncate text-[13px] font-medium md:inline', current ? 'text-ink' : 'text-ink-3')}>{name}</span>
                {n < ONBOARDING_STAGES.length && <span className="h-px min-w-2 flex-1 bg-white/10" aria-hidden />}
              </li>
            );
          })}
        </ol>
        <p className="mt-2 text-caption text-ink-3 md:hidden">
          Этап {stage} из {ONBOARDING_STAGES.length}: {ONBOARDING_STAGES[stage - 1]}
        </p>
      </div>
      <main className="mx-auto max-w-5xl px-4 py-6 sm:px-6 sm:py-8">{children}</main>
      <DevScenarioPanel />
    </div>
  );
}
