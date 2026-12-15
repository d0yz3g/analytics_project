/**
 * Горизонтальные столбики: вклад факторов (расходящаяся шкала от нуля)
 * и доли проблемных зон. Подписи — цветом текста, не цветом серии; значения подписаны всегда.
 */
import { DIVERGING, SERIES } from './palette';

export interface BarItem {
  label: string;
  sublabel?: string;
  value: number;
  valueText: string;
  extra?: string;
}

/** Вклад факторов: отрицательные влево (оранжевые), положительные вправо (голубые). */
export function DivergingBars({ items, title }: { items: BarItem[]; title: string }) {
  const max = Math.max(...items.map((i) => Math.abs(i.value)), 1);
  return (
    <figure className="m-0">
      <figcaption className="sr-only">{title}</figcaption>
      <ul className="flex flex-col gap-3">
        {items.map((it) => {
          const w = (Math.abs(it.value) / max) * 50;
          const neg = it.value < 0;
          return (
            <li key={it.label} className="grid grid-cols-1 gap-1 sm:grid-cols-[minmax(0,180px)_minmax(0,1fr)] sm:items-center sm:gap-3" title={`${it.label}: ${it.valueText}`}>
              <div className="flex items-baseline justify-between gap-2 sm:block">
                <span className="text-[13px] font-medium text-ink">{it.label}</span>
                {it.extra && <span className="text-caption text-ink-3 sm:block">{it.extra}</span>}
              </div>
              <div className="flex items-center gap-2">
                <div className="relative h-5 flex-1" aria-hidden>
                  <div className="absolute inset-y-[-3px] left-1/2 w-px" style={{ background: DIVERGING.mid }} />
                  <div
                    className="absolute top-0 h-full"
                    style={{
                      width: `${w}%`,
                      left: neg ? `${50 - w}%` : '50%',
                      background: neg ? DIVERGING.down : DIVERGING.up,
                      borderRadius: neg ? '4px 0 0 4px' : '0 4px 4px 0',
                    }}
                  />
                </div>
                <span className="tnum w-28 shrink-0 text-right text-[13px] font-semibold text-ink">{it.valueText}</span>
              </div>
            </li>
          );
        })}
      </ul>
      <div className="mt-2 flex justify-between text-caption text-ink-3 sm:ml-[192px]" aria-hidden>
        <span>← ухудшает</span>
        <span>улучшает →</span>
      </div>
    </figure>
  );
}

/** Доли (0–100%) — для проблемных зон. */
export function ShareBars({ items, title }: { items: BarItem[]; title: string }) {
  return (
    <figure className="m-0">
      <figcaption className="sr-only">{title}</figcaption>
      <ul className="flex flex-col gap-3">
        {items.map((it) => (
          <li key={`${it.sublabel}-${it.label}`} title={`${it.label}: ${it.valueText}`}>
            <div className="mb-1 flex items-baseline justify-between gap-3">
              <span className="min-w-0 text-[13px] text-ink">
                {it.sublabel && <span className="mr-1.5 text-caption text-ink-3">{it.sublabel}</span>}
                <span className="font-medium">{it.label}</span>
              </span>
              <span className="tnum shrink-0 text-[13px] text-ink-2">
                {it.extra && <span className="mr-2 text-ink-3">{it.extra}</span>}
                <span className="font-semibold text-ink">{it.valueText}</span>
              </span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-white/[0.06]" aria-hidden>
              <div className="h-full rounded-full" style={{ width: `${Math.max(2, Math.min(100, Math.abs(it.value)))}%`, background: SERIES.third }} />
            </div>
          </li>
        ))}
      </ul>
    </figure>
  );
}
