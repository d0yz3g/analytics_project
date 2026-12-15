import '@testing-library/jest-dom/vitest';
import { afterEach } from 'vitest';
import { cleanup } from '@testing-library/react';

afterEach(() => {
  cleanup();
  try { localStorage.clear(); } catch { /* недоступно */ }
});

// Recharts (ResponsiveContainer) требует ResizeObserver, которого нет в jsdom.
class RO {
  observe() {}
  unobserve() {}
  disconnect() {}
}
const g = globalThis as unknown as { ResizeObserver?: typeof RO };
if (!g.ResizeObserver) g.ResizeObserver = RO;

// Моки считают показатели и сверяют каждый ответ со схемами (Ajv): первый ответ может занять больше секунды.
import { configure } from '@testing-library/react';
configure({ asyncUtilTimeout: 5000 });
