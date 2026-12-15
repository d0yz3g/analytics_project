/**
 * Справочник анкеты: 9 вопросов по блокам Остервальдера (паспорт, раздел 7; Ч2, P03).
 * Коды и ограничения выбора — строго по контракту. Подписи и пояснения — тексты интерфейса.
 */
import type { Block, BusinessProfile } from './generated';

/** Ответы анкеты: ключ отсутствует — «ещё не отвечал», null — «Затрудняюсь ответить». */
export type ProfileAnswers = BusinessProfile['answers'];
export type QuestionKey = keyof ProfileAnswers;

export interface QuestionOption {
  code: string;
  label: string;
  hint: string;
}

export interface Question {
  key: QuestionKey;
  step: number;
  block: Block;
  blockName: string;
  title: string;
  description: string;
  kind: 'single' | 'multi';
  max: number;
  options: QuestionOption[];
}

export const QUESTIONS: Question[] = [
  {
    key: 'q01_customer_type',
    step: 1,
    block: 'customer_segments',
    blockName: 'Потребительские сегменты',
    title: 'Кто ваши клиенты?',
    description: 'Частные лица, компании или и те и другие.',
    kind: 'single',
    max: 1,
    options: [
      { code: 'b2c', label: 'Частные лица', hint: 'Продажи людям: розница, услуги населению.' },
      { code: 'b2b', label: 'Компании', hint: 'Организации и ИП: опт, контракты, заказы.' },
      { code: 'both', label: 'И те и другие', hint: 'Есть заметные продажи и людям, и компаниям.' },
    ],
  },
  {
    key: 'q02_value_drivers',
    step: 2,
    block: 'value_propositions',
    blockName: 'Ценностные предложения',
    title: 'Почему клиенты выбирают вас?',
    description: 'Выберите до трёх главных причин.',
    kind: 'multi',
    max: 3,
    options: [
      { code: 'price', label: 'Цена', hint: 'Дешевле или выгоднее, чем у других.' },
      { code: 'quality', label: 'Качество', hint: 'Надёжность, гарантия, хорошие материалы.' },
      { code: 'speed', label: 'Скорость', hint: 'Быстро делаем, доставляем, отвечаем.' },
      { code: 'uniqueness', label: 'Уникальность', hint: 'Такого почти ни у кого нет.' },
      { code: 'custom', label: 'Индивидуальный подход', hint: 'Делаем под задачу конкретного клиента.' },
      { code: 'service', label: 'Сервис', hint: 'Сопровождение, поддержка, удобство.' },
    ],
  },
  {
    key: 'q03_channels',
    step: 3,
    block: 'channels',
    blockName: 'Каналы сбыта',
    title: 'Где клиенты вас находят и покупают?',
    description: 'Отметьте все действующие каналы.',
    kind: 'multi',
    max: 6,
    options: [
      { code: 'offline', label: 'Офлайн-точки', hint: 'Магазин, офис, шоурум, точка продаж.' },
      { code: 'site', label: 'Свой сайт', hint: 'Заявки и оплата через собственный сайт.' },
      { code: 'marketplace', label: 'Маркетплейсы', hint: 'Торговые площадки и агрегаторы.' },
      { code: 'social', label: 'Соцсети и мессенджеры', hint: 'Продажи через страницы и чаты.' },
      { code: 'partners', label: 'Партнёры и дилеры', hint: 'Продают ваш товар или услугу за вас.' },
      { code: 'direct', label: 'Прямые продажи', hint: 'Встречи, звонки, тендеры, менеджеры.' },
    ],
  },
  {
    key: 'q04_relationship',
    step: 4,
    block: 'customer_relationships',
    blockName: 'Взаимоотношения с клиентами',
    title: 'Как клиенты покупают?',
    description: 'Выберите вариант, который описывает большинство продаж.',
    kind: 'single',
    max: 1,
    options: [
      { code: 'one_time', label: 'Разово', hint: 'Чаще всего купили один раз и ушли.' },
      { code: 'repeat', label: 'Возвращаются', hint: 'Покупают снова без договора.' },
      { code: 'contract', label: 'По договору', hint: 'Постоянные поставки или обслуживание.' },
    ],
  },
  {
    key: 'q05_revenue_model',
    step: 5,
    block: 'revenue_streams',
    blockName: 'Потоки поступления доходов',
    title: 'Как вы зарабатываете?',
    description: 'Отметьте все источники дохода.',
    kind: 'multi',
    max: 6,
    options: [
      { code: 'sale', label: 'Продажа товаров', hint: 'Клиент платит за товар.' },
      { code: 'fees', label: 'Оплата услуг', hint: 'Клиент платит за работу или услугу.' },
      { code: 'subscription', label: 'Подписка', hint: 'Регулярный платёж за доступ.' },
      { code: 'rent', label: 'Аренда', hint: 'Плата за временное пользование.' },
      { code: 'commission', label: 'Комиссия', hint: 'Процент за посредничество.' },
      { code: 'ads', label: 'Реклама', hint: 'Платят рекламодатели.' },
    ],
  },
  {
    key: 'q06_key_resources',
    step: 6,
    block: 'key_resources',
    blockName: 'Ключевые ресурсы',
    title: 'Что критично для работы?',
    description: 'Выберите до трёх ресурсов, без которых бизнес остановится.',
    kind: 'multi',
    max: 3,
    options: [
      { code: 'staff', label: 'Люди', hint: 'Опытные сотрудники и специалисты.' },
      { code: 'equipment', label: 'Оборудование', hint: 'Станки, техника, транспорт, помещения.' },
      { code: 'stock', label: 'Запасы', hint: 'Товар на складе, сырьё, материалы.' },
      { code: 'brand_tech', label: 'Бренд и технологии', hint: 'Известность, ПО, ноу-хау, рецептуры.' },
      { code: 'capital', label: 'Деньги', hint: 'Оборотные средства, кредитные линии.' },
    ],
  },
  {
    key: 'q07_core_activity',
    step: 7,
    block: 'key_activities',
    blockName: 'Ключевые виды деятельности',
    title: 'Чем вы в основном занимаетесь?',
    description: 'Выберите основной вид деятельности.',
    kind: 'single',
    max: 1,
    options: [
      { code: 'production', label: 'Производство', hint: 'Делаем продукцию сами.' },
      { code: 'trade', label: 'Торговля', hint: 'Покупаем и перепродаём.' },
      { code: 'services', label: 'Услуги', hint: 'Выполняем работу для клиентов.' },
      { code: 'platform', label: 'Площадка', hint: 'Сводим продавцов и покупателей.' },
    ],
  },
  {
    key: 'q08_supplier_dependency',
    step: 8,
    block: 'key_partners',
    blockName: 'Ключевые партнёры',
    title: 'Зависите ли вы от поставщиков?',
    description: 'Насколько бизнес зависит от конкретных поставщиков.',
    kind: 'single',
    max: 1,
    options: [
      { code: 'none', label: 'Не зависим', hint: 'Поставщика легко заменить.' },
      { code: 'several', label: 'От нескольких', hint: 'Есть несколько важных поставщиков.' },
      { code: 'one', label: 'От одного', hint: 'Без одного поставщика работа встанет.' },
    ],
  },
  {
    key: 'q09_top_costs',
    step: 9,
    block: 'cost_structure',
    blockName: 'Структура издержек',
    title: 'Какие расходы самые большие?',
    description: 'Выберите до трёх крупнейших статей.',
    kind: 'multi',
    max: 3,
    options: [
      { code: 'purchase', label: 'Закупки', hint: 'Товар, сырьё, материалы.' },
      { code: 'payroll', label: 'Зарплата', hint: 'Оплата труда и отчисления.' },
      { code: 'rent', label: 'Аренда', hint: 'Помещения, склады, коммунальные.' },
      { code: 'marketing', label: 'Маркетинг', hint: 'Реклама и привлечение клиентов.' },
      { code: 'logistics', label: 'Логистика', hint: 'Доставка, перевозка, хранение.' },
      { code: 'taxes_other', label: 'Налоги и прочее', hint: 'Налоги, сборы, прочие расходы.' },
    ],
  },
];

export const QUESTION_KEYS: QuestionKey[] = QUESTIONS.map((q) => q.key);

export function getQuestion(key: QuestionKey): Question {
  const q = QUESTIONS.find((x) => x.key === key);
  if (!q) throw new Error(`Неизвестный вопрос: ${key}`);
  return q;
}

/** Ключ присутствует (включая null) — на вопрос ответили или явно пропустили. */
export function isAnswered(answers: ProfileAnswers, key: QuestionKey): boolean {
  return Object.prototype.hasOwnProperty.call(answers, key);
}

export function countAnswered(answers: ProfileAnswers): number {
  return QUESTION_KEYS.filter((k) => isAnswered(answers, k)).length;
}

export function isProfileComplete(answers: ProfileAnswers): boolean {
  return countAnswered(answers) === QUESTION_KEYS.length;
}

/** Первый вопрос без ответа (номер шага 1..9) или null, если всё заполнено. */
export function firstUnansweredStep(answers: ProfileAnswers): number | null {
  const q = QUESTIONS.find((x) => !isAnswered(answers, x.key));
  return q ? q.step : null;
}

/** Проверка значения на соответствие контракту (коды и ограничение количества). */
export function validateAnswer(question: Question, value: unknown): string | null {
  if (value === null) return null; // «Затрудняюсь ответить»
  const codes = new Set(question.options.map((o) => o.code));
  if (question.kind === 'single') {
    if (typeof value !== 'string' || !codes.has(value)) return 'Выберите один из вариантов.';
    return null;
  }
  if (!Array.isArray(value) || value.length === 0) return 'Выберите хотя бы один вариант.';
  if (value.length > question.max) return `Можно выбрать не больше ${question.max}.`;
  if (new Set(value).size !== value.length) return 'Варианты не должны повторяться.';
  if (!value.every((v) => typeof v === 'string' && codes.has(v))) return 'Недопустимый вариант.';
  return null;
}

/** Человекочитаемое значение ответа для просмотра (P13). */
export function describeAnswer(question: Question, value: unknown, answered: boolean): string {
  if (!answered) return 'Нет ответа';
  if (value === null) return 'Затрудняюсь ответить';
  const label = (code: string) => question.options.find((o) => o.code === code)?.label ?? code;
  if (Array.isArray(value)) return value.map(label).join(', ');
  return label(String(value));
}

export const CARD_MAX_LENGTH = 800;
