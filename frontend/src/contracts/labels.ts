/**
 * Подписи интерфейса для кодов из контрактов. Сами коды берутся из сгенерированных типов,
 * имена и формулы показателей — из GET /indicators/registry (здесь их нет).
 * Коды уровня файла — из реестра enums.json (/contracts), не копируются.
 */
import enums from '@contracts/registries/enums.json';
import type {
  AssessmentStatus,
  Block,
  CostClass,
  Diagnosis,
  HotSpotDimension,
  HotSpotMeasure,
  IndicatorRegistryItem,
  ProblemType,
} from './generated';

export type IndicatorModule = IndicatorRegistryItem['module'];
export type Factor = Diagnosis['decomposition'][number]['factor'];

export const MODULES: { id: IndicatorModule; label: string; depth: string }[] = [
  { id: 'finance', label: 'Финансы', depth: 'углублённый анализ' },
  { id: 'sales', label: 'Продажи', depth: 'базовые показатели' },
  { id: 'customers', label: 'Клиенты и маркетинг', depth: 'базовые показатели' },
  { id: 'operations', label: 'Операции и запасы', depth: 'базовые показатели' },
];

export const BLOCKS: { id: Block; name: string; short: string }[] = [
  { id: 'customer_segments', name: 'Потребительские сегменты', short: 'Сегменты' },
  { id: 'value_propositions', name: 'Ценностные предложения', short: 'Ценность' },
  { id: 'channels', name: 'Каналы сбыта', short: 'Каналы' },
  { id: 'customer_relationships', name: 'Взаимоотношения с клиентами', short: 'Отношения' },
  { id: 'revenue_streams', name: 'Потоки поступления доходов', short: 'Доходы' },
  { id: 'key_resources', name: 'Ключевые ресурсы', short: 'Ресурсы' },
  { id: 'key_activities', name: 'Ключевые виды деятельности', short: 'Деятельность' },
  { id: 'key_partners', name: 'Ключевые партнёры', short: 'Партнёры' },
  { id: 'cost_structure', name: 'Структура издержек', short: 'Издержки' },
];

export function blockName(id: Block): string {
  return BLOCKS.find((b) => b.id === id)?.name ?? id;
}

/**
 * Диагностики и нужные данные. Доступность выводится из DataCoverage (решение координатора):
 * sales_drop — есть продажи; profit_drop — продажи и деньги; cash_gap — деньги и начальный остаток; cost_growth — деньги.
 */
export const PROBLEMS: { id: ProblemType; title: string; question: string; needs: string }[] = [
  { id: 'sales_drop', title: 'Падение продаж', question: 'Выручка снизилась — где и за счёт чего?', needs: 'продажи' },
  { id: 'profit_drop', title: 'Падение прибыли', question: 'Прибыль снизилась — что её съело?', needs: 'продажи и движение денег' },
  { id: 'cash_gap', title: 'Нехватка денег', question: 'Денег не хватает — откуда разрыв?', needs: 'движение денег и начальный остаток' },
  { id: 'cost_growth', title: 'Рост расходов', question: 'Расходы растут — какие и насколько?', needs: 'движение денег' },
];

export function problemTitle(id: ProblemType): string {
  return PROBLEMS.find((p) => p.id === id)?.title ?? id;
}

export const FACTOR_LABELS: Record<Factor, string> = {
  volume: 'Объём продаж',
  avg_check: 'Цены',
  mix: 'Структура продаж',
  revenue: 'Выручка',
  cogs: 'Себестоимость',
  opex: 'Операционные расходы',
  tax: 'Налоги',
  inflow: 'Поступления',
  outflow: 'Обычные платежи',
  large_payments: 'Крупные платежи',
  category_growth: 'Рост статей расходов',
};

export const DIMENSION_LABELS: Record<HotSpotDimension, string> = {
  product: 'Товар',
  customer: 'Клиент',
  channel: 'Канал',
  category: 'Статья',
  counterparty: 'Контрагент',
};

export const MEASURE_LABELS: Record<HotSpotMeasure, string> = {
  revenue: 'выручка',
  gross_profit: 'валовая прибыль',
  cost: 'выплаты',
  inflow: 'поступления',
  unpaid: 'недополучено',
};

export const CONFIDENCE_LABELS: Record<'low' | 'medium' | 'high', string> = { low: 'низкая', medium: 'средняя', high: 'высокая' };

export const SEVERITY_LABELS: Record<'low' | 'medium' | 'high', string> = { low: 'Низкая', medium: 'Средняя', high: 'Высокая' };

export const ASSESSMENT_LABELS: Record<AssessmentStatus, string> = {
  confirmed: 'Ухудшение подтверждено',
  expected_change: 'Изменение ожидаемое',
  not_significant: 'В пределах обычных колебаний',
  no_deterioration: 'Ухудшения нет',
  insufficient_history: 'Мало истории для оценки',
};

export const COST_CLASS_LABELS: Record<CostClass, string> = {
  revenue: 'Выручка',
  other_income: 'Прочий доход',
  financing: 'Финансирование',
  cogs: 'Себестоимость',
  opex: 'Операционные расходы',
  tax: 'Налоги',
  capex: 'Вложения (capex)',
};

export const COST_CLASS_IN = enums.cost_class_in as CostClass[];
export const COST_CLASS_OUT = enums.cost_class_out as CostClass[];

/** Коды проблем импорта уровня файла (R9): column = null, показываются отдельно от построчных. */
export const FILE_LEVEL_CODES = new Set<string>(enums.upload_issue_file_level);


const METHOD_LABELS: Record<string, string> = {
  naive: 'как в прошлом месяце',
  seasonal_naive: 'как год назад (сезонность)',
  seasonal_adj: 'с поправкой на сезон',
  holt_damped: 'тренд с затуханием',
  holt_winters: 'тренд и сезонность',
};

/** Метод прогноза простыми словами; derived:<м> — ряд получен из прогноза другого ряда (R10). */
export function methodLabel(m: string): string {
  if (m.startsWith('derived:')) return `из прогноза денежного потока (${METHOD_LABELS[m.slice(8)] ?? m.slice(8)})`;
  return METHOD_LABELS[m] ?? m;
}

/** Подпись decomposition_target для cash_gap — как в отчётах Ч9 (key_numbers.label_ru); v1.2.5: так же в списке отчётов. */
export const CASH_TARGET_LABEL = 'Движение денег: отклонение от ожидаемого';
