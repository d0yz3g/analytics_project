/**
 * Колесо баланса: лепестковая диаграмма на 9 осей, шкала 0–10 (Ч10, раздел 4.2).
 * Ось без оценки («Недостаточно данных») рисуется серым пунктиром и НЕ становится нулём:
 * контур прерывается на такой оси. Вторая серия (анкета или прошлый снимок) — пунктир.
 * Каждая ось — кнопка с подсказкой; клик выбирает ось для подробностей.
 * Общего балла колеса нет (решение автора): в центре ничего не усредняется.
 */
import { formatScore } from '../../lib/format';
import { cn } from '../cn';
import { SERIES } from './palette';

export interface RadarAxis {
  id: string;
  label: string;
  score: number | null;
  compare?: number | null;
  flag?: boolean; // расхождение анкеты и данных
}

const SIZE = 520;
const C = SIZE / 2;
const R = 140;

function point(i: number, n: number, value: number): [number, number] {
  const a = -Math.PI / 2 + (i * 2 * Math.PI) / n;
  const r = (value / 10) * R;
  return [C + r * Math.cos(a), C + r * Math.sin(a)];
}

/** Отрезки контура только между соседними осями, у которых есть оценка. */
function segments(values: (number | null | undefined)[]): string {
  const n = values.length;
  const parts: string[] = [];
  for (let i = 0; i < n; i++) {
    const a = values[i];
    const b = values[(i + 1) % n];
    if (a == null || b == null) continue;
    const [x1, y1] = point(i, n, a);
    const [x2, y2] = point((i + 1) % n, n, b);
    parts.push(`M${x1.toFixed(1)},${y1.toFixed(1)} L${x2.toFixed(1)},${y2.toFixed(1)}`);
  }
  return parts.join(' ');
}

export function RadarWheel({
  axes,
  selected,
  onSelect,
  compareLabel,
  mainLabel = 'Оценка',
}: {
  axes: RadarAxis[];
  selected?: string | null;
  onSelect?: (id: string) => void;
  compareLabel?: string;
  mainLabel?: string;
}) {
  const n = axes.length;
  const allScored = axes.every((a) => a.score != null);
  const fill = allScored ? axes.map((a, i) => point(i, n, a.score as number).map((v) => v.toFixed(1)).join(',')).join(' ') : null;
  const hasCompare = axes.some((a) => a.compare != null);

  return (
    <figure className="m-0">
      <svg viewBox={`0 0 ${SIZE} ${SIZE}`} className="mx-auto block w-full max-w-[520px] overflow-visible" role="group" aria-label="Колесо баланса: оценки девяти блоков от 0 до 10">
        {/* Кольца 2, 4, 6, 8, 10 */}
        {[2, 4, 6, 8, 10].map((v) => (
          <polygon
            key={v}
            points={axes.map((_, i) => point(i, n, v).join(',')).join(' ')}
            fill={v === 10 ? 'rgba(6,182,212,0.03)' : 'none'}
            stroke="rgba(255,255,255,0.07)"
          />
        ))}
        {[2, 4, 6, 8].map((v) => {
          const [x, y] = point(0, n, v);
          return (
            <text key={v} x={x + 4} y={y + 4} fontSize="11" fill="#64748b" className="tnum">{v}</text>
          );
        })}
        {/* Лучи осей */}
        {axes.map((a, i) => {
          const [x, y] = point(i, n, 10);
          return <line key={a.id} x1={C} y1={C} x2={x} y2={y} stroke={a.score == null ? 'rgba(100,116,139,0.45)' : 'rgba(255,255,255,0.08)'} strokeDasharray={a.score == null ? '3 4' : undefined} />;
        })}
        {/* Вторая серия */}
        {hasCompare && <path d={segments(axes.map((a) => a.compare))} stroke={SERIES.compare} strokeWidth={2} strokeDasharray="5 4" fill="none" strokeLinecap="round" />}
        {/* Основной контур */}
        {fill && <polygon points={fill} fill="rgba(14,165,198,0.18)" stroke="none" />}
        <path d={segments(axes.map((a) => a.score))} stroke={SERIES.primary} strokeWidth={2} fill="none" strokeLinecap="round" strokeLinejoin="round" />

        {axes.map((a, i) => {
          const [lx, ly] = point(i, n, 12.2);
          const anchor = Math.abs(lx - C) < 12 ? 'middle' : lx > C ? 'start' : 'end';
          const isSel = selected === a.id;
          const [px, py] = a.score != null ? point(i, n, a.score) : [C, C];
          const tip = `${a.label}: ${a.score == null ? 'недостаточно данных' : `${formatScore(a.score)} из 10`}${a.compare != null ? `; ${compareLabel ?? 'сравнение'}: ${formatScore(a.compare)}` : ''}${a.flag ? '; есть расхождение анкеты и данных' : ''}`;
          return (
            <g
              key={a.id}
              role="button"
              tabIndex={onSelect ? 0 : -1}
              aria-label={tip}
              aria-pressed={onSelect ? isSel : undefined}
              onClick={() => onSelect?.(a.id)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  onSelect?.(a.id);
                }
              }}
              className={cn('outline-none', onSelect && 'cursor-pointer')}
            >
              <title>{tip}</title>
              {/* Увеличенная зона наведения */}
              <line x1={C} y1={C} x2={point(i, n, 11.5)[0]} y2={point(i, n, 11.5)[1]} stroke="transparent" strokeWidth={26} />
              {a.score != null ? (
                <circle cx={px} cy={py} r={isSel ? 7 : 5} fill={SERIES.primary} stroke="#0e1726" strokeWidth={2} />
              ) : (
                <circle cx={point(i, n, 10)[0]} cy={point(i, n, 10)[1]} r={5} fill="#0e1726" stroke="#64748b" strokeWidth={1.5} strokeDasharray="2 2" />
              )}
              <text x={lx} y={ly - 6} textAnchor={anchor} fontSize="16" fontWeight={isSel ? 700 : 500} fill={isSel ? '#22d3ee' : '#cbd5e1'}>
                {a.label}
                {a.flag ? ' ⚠' : ''}
              </text>
              <text x={lx} y={ly + 12} textAnchor={anchor} fontSize="14" fill={a.score == null ? '#64748b' : '#94a3b8'} className="tnum">
                {a.score == null ? 'нет данных' : `${formatScore(a.score)} / 10`}
              </text>
            </g>
          );
        })}

        <circle cx={C} cy={C} r={4} fill="rgba(6,182,212,0.5)" />
      </svg>
      <figcaption className="mt-2 flex flex-wrap justify-center gap-x-4 gap-y-1 text-caption text-ink-2">
        <span className="flex items-center gap-1.5">
          <svg width="18" height="6" aria-hidden><line x1="0" y1="3" x2="18" y2="3" stroke={SERIES.primary} strokeWidth="2" /></svg>
          {mainLabel}
        </span>
        {hasCompare && (
          <span className="flex items-center gap-1.5">
            <svg width="18" height="6" aria-hidden><line x1="0" y1="3" x2="18" y2="3" stroke={SERIES.compare} strokeWidth="2" strokeDasharray="4 3" /></svg>
            {compareLabel}
          </span>
        )}
        <span className="flex items-center gap-1.5">
          <svg width="12" height="12" aria-hidden><circle cx="6" cy="6" r="4.5" fill="none" stroke="#64748b" strokeDasharray="2 2" /></svg>
          Недостаточно данных
        </span>
      </figcaption>
    </figure>
  );
}
