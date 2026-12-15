/** Периоды «YYYY-MM»: сдвиг и диапазон (без часовых поясов — месяц по дате как есть, R15). */
export function addMonthsP(p: string, n: number): string {
  const [y, m] = p.split('-').map(Number);
  const idx = y * 12 + (m - 1) + n;
  return `${Math.floor(idx / 12)}-${String((idx % 12) + 1).padStart(2, '0')}`;
}

export function monthsRange(from: string, to: string): string[] {
  const out: string[] = [];
  for (let p = from; p <= to; p = addMonthsP(p, 1)) out.push(p);
  return out;
}
