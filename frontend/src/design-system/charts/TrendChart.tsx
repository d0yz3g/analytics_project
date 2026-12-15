/**
 * Линейный график динамики показателя: факт, тот же месяц прошлого года, прогноз с коридором
 * и ожидаемый коридор отклонения. Одна ось Y. Палитра проверена валидатором dataviz для тёмного фона.
 * Есть перекрестие с подсказкой и табличный вид для доступности.
 */
import { useId, useState } from 'react';
import { Area, CartesianGrid, ComposedChart, Line, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { cn } from '../cn';
import { SERIES } from './palette';

export interface TrendPoint {
  period: string;
  value?: number | null;
  compare?: number | null;
  forecast?: number | null;
  band?: [number, number] | null;
}

interface Props {
  points: TrendPoint[];
  format: (v: number) => string;
  formatAxis: (v: number) => string;
  formatPeriod: (p: string) => string;
  labels?: { value?: string; compare?: string; forecast?: string };
  highlight?: { period: string; low: number; high: number } | null;
  height?: number;
  title: string;
}

export function TrendChart({ points, format, formatAxis, formatPeriod, labels = {}, highlight, height = 280, title }: Props) {
  const [table, setTable] = useState(false);
  const tableId = useId();
  const hasCompare = points.some((p) => p.compare != null);
  // Коридор на одном месяце имеет нулевую ширину на категориальной оси: тянем его от предыдущего месяца.
  const hIdx = highlight ? points.findIndex((p) => p.period === highlight.period) : -1;
  const corridorFrom = hIdx > 0 ? points[hIdx - 1].period : null;
  const hasForecast = points.some((p) => p.forecast != null);
  const series = [
    { key: 'value', label: labels.value ?? 'Факт', color: SERIES.primary, dash: false, show: true },
    { key: 'compare', label: labels.compare ?? 'Год назад', color: SERIES.compare, dash: true, show: hasCompare },
    { key: 'forecast', label: labels.forecast ?? 'Прогноз', color: SERIES.primary, dash: true, show: hasForecast },
  ].filter((s) => s.show);

  return (
    <figure className="m-0">
      <figcaption className="sr-only">{title}</figcaption>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        {series.length > 1 ? (
          <ul className="flex flex-wrap gap-x-4 gap-y-1 text-caption text-ink-2" aria-label="Легенда">
            {series.map((s) => (
              <li key={s.key} className="flex items-center gap-1.5">
                <svg width="18" height="6" aria-hidden>
                  <line x1="0" y1="3" x2="18" y2="3" stroke={s.color} strokeWidth="2" strokeDasharray={s.dash ? '4 3' : undefined} strokeLinecap="round" />
                </svg>
                {s.label}
              </li>
            ))}
            {highlight && (
              <li className="flex items-center gap-1.5">
                <span className="inline-block h-2.5 w-4 rounded-sm border border-dashed border-warning/70 bg-warning/10" aria-hidden />
                Ожидаемый коридор
              </li>
            )}
          </ul>
        ) : (
          <span />
        )}
        <button
          type="button"
          onClick={() => setTable((t) => !t)}
          aria-expanded={table}
          aria-controls={tableId}
          className="rounded-[6px] px-2 py-1 text-caption font-medium text-ink-accent hover:bg-white/5"
        >
          {table ? 'Скрыть таблицу' : 'Таблица'}
        </button>
      </div>

      <div style={{ height }} className={cn(table && 'hidden')} aria-hidden={table}>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
            <XAxis
              dataKey="period"
              tickFormatter={formatPeriod}
              tick={{ fill: '#94a3b8', fontSize: 11 }}
              axisLine={{ stroke: 'rgba(255,255,255,0.12)' }}
              tickLine={false}
              minTickGap={18}
            />
            <YAxis tickFormatter={formatAxis} tick={{ fill: '#94a3b8', fontSize: 11 }} axisLine={false} tickLine={false} width={64} domain={['auto', 'auto']} />
            {highlight && (
              <ReferenceArea
                x1={corridorFrom ?? highlight.period}
                x2={highlight.period}
                y1={highlight.low}
                y2={highlight.high}
                fill="rgba(245,158,11,0.12)"
                stroke="rgba(245,158,11,0.6)"
                strokeDasharray="3 3"
                ifOverflow="extendDomain"
              />
            )}
            {hasForecast && <Area dataKey="band" stroke="none" fill={SERIES.primary} fillOpacity={0.12} isAnimationActive={false} connectNulls={false} />}
            {hasCompare && (
              <Line dataKey="compare" stroke={SERIES.compare} strokeWidth={2} strokeDasharray="4 3" dot={false} isAnimationActive={false} connectNulls />
            )}
            <Line
              dataKey="value"
              stroke={SERIES.primary}
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 5, stroke: '#0e1726', strokeWidth: 2 }}
              isAnimationActive={false}
              connectNulls={false}
            />
            {hasForecast && (
              <Line dataKey="forecast" stroke={SERIES.primary} strokeWidth={2} strokeDasharray="5 4" dot={{ r: 3, fill: SERIES.primary, strokeWidth: 0 }} isAnimationActive={false} connectNulls />
            )}
            <Tooltip
              cursor={{ stroke: 'rgba(255,255,255,0.25)', strokeWidth: 1 }}
              content={({ active, payload, label }) => {
                if (!active || !payload?.length) return null;
                const p = payload[0].payload as TrendPoint;
                return (
                  <div className="rounded-[8px] border border-line-strong bg-[#101a2b]/95 px-3 py-2 text-caption shadow-xl backdrop-blur">
                    <p className="mb-1 font-semibold text-ink">{formatPeriod(String(label))}</p>
                    {p.value != null && <Row color={SERIES.primary} label={labels.value ?? 'Факт'} value={format(p.value)} />}
                    {p.compare != null && <Row color={SERIES.compare} label={labels.compare ?? 'Год назад'} value={format(p.compare)} dash />}
                    {p.forecast != null && <Row color={SERIES.primary} label={labels.forecast ?? 'Прогноз'} value={format(p.forecast)} dash />}
                    {p.band && <p className="mt-0.5 text-ink-3">Коридор прогноза: {format(p.band[0])} — {format(p.band[1])}</p>}
                    {highlight && highlight.period === p.period && (
                      <p className="mt-0.5 text-warning">Ожидалось: {format(highlight.low)} — {format(highlight.high)}</p>
                    )}
                  </div>
                );
              }}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      {table && (
        <div id={tableId} className="max-h-80 overflow-auto rounded-[var(--radius-md)] border border-line">
          <table className="w-full text-left text-body">
            <thead className="sticky top-0 bg-[#0e1726] text-caption text-ink-2">
              <tr>
                <th className="px-3 py-2 font-medium">Период</th>
                {series.map((s) => (
                  <th key={s.key} className="px-3 py-2 text-right font-medium">{s.label}</th>
                ))}
              </tr>
            </thead>
            <tbody className="tnum">
              {points.map((p) => (
                <tr key={p.period} className="border-t border-line">
                  <td className="px-3 py-1.5 text-ink-2">{formatPeriod(p.period)}</td>
                  {series.map((s) => {
                    const v = p[s.key as 'value' | 'compare' | 'forecast'];
                    return (
                      <td key={s.key} className="px-3 py-1.5 text-right text-ink">
                        {v == null ? '—' : format(v)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </figure>
  );
}

function Row({ color, label, value, dash }: { color: string; label: string; value: string; dash?: boolean }) {
  return (
    <p className="flex items-center gap-2 text-ink-2">
      <svg width="12" height="4" aria-hidden>
        <line x1="0" y1="2" x2="12" y2="2" stroke={color} strokeWidth="2" strokeDasharray={dash ? '3 2' : undefined} />
      </svg>
      {label}: <span className="tnum font-semibold text-ink">{value}</span>
    </p>
  );
}
