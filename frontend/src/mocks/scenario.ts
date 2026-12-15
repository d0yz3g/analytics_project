/**
 * Сценарии моков: позволяют показать состояния интерфейса из Ч2 (раздел 3)
 * без сервера. Переключаются панелью разработчика или параметром ?mock=<сценарий>.
 */
export type MockScenario = 'normal' | 'slow' | 'error' | 'llm_down' | 'report_error';

export const SCENARIOS: { id: MockScenario; label: string }[] = [
  { id: 'normal', label: 'Обычный' },
  { id: 'slow', label: 'Медленная сеть' },
  { id: 'error', label: 'Ошибка сервера' },
  { id: 'llm_down', label: 'Модель недоступна' },
  { id: 'report_error', label: 'Отчёт не сверился (500)' },
];

const KEY = 'pulse.mock.scenario';

export function getScenario(): MockScenario {
  try {
    const fromUrl = new URLSearchParams(window.location.search).get('mock');
    if (fromUrl && SCENARIOS.some((s) => s.id === fromUrl)) return fromUrl as MockScenario;
    const saved = localStorage.getItem(KEY);
    if (saved && SCENARIOS.some((s) => s.id === saved)) return saved as MockScenario;
  } catch {
    /* хранилище недоступно */
  }
  return 'normal';
}

export function setScenario(s: MockScenario): void {
  try {
    localStorage.setItem(KEY, s);
  } catch {
    /* хранилище недоступно */
  }
}
