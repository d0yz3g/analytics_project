/**
 * Общая форма параметров компании для P02 (создание) и P12 (настройки).
 * Поля контракта Company v1.2.3: название до 80 знаков, отрасль до 40 (решение автора),
 * часовой пояс, начальный остаток (только вместе с датой). Валюта блокируется после загрузки данных.
 */
import type { Company, CompanyCreate, CompanyUpdate, Currency } from '../contracts/generated';
import { Field, Select, TextInput } from '../design-system';
import { CURRENCIES } from '../lib/format';

export const NAME_MAX = 80;
export const INDUSTRY_MAX = 40;

/** Часовые пояса IANA для выбора; по умолчанию Asia/Almaty (схема Company). */
export const TIMEZONES: { id: string; label: string }[] = [
  { id: 'Asia/Almaty', label: 'Алматы, Астана (UTC+5)' },
  { id: 'Asia/Aqtobe', label: 'Актобе (UTC+5)' },
  { id: 'Asia/Aqtau', label: 'Актау (UTC+5)' },
  { id: 'Asia/Oral', label: 'Уральск (UTC+5)' },
  { id: 'Asia/Tashkent', label: 'Ташкент (UTC+5)' },
  { id: 'Asia/Bishkek', label: 'Бишкек (UTC+6)' },
  { id: 'Europe/Moscow', label: 'Москва (UTC+3)' },
  { id: 'Europe/Minsk', label: 'Минск (UTC+3)' },
  { id: 'UTC', label: 'UTC' },
];

export const INDUSTRY_SUGGESTIONS = [
  'Розничная торговля',
  'Оптовая торговля',
  'Общепит',
  'Производство',
  'Строительство',
  'Услуги для бизнеса',
  'Услуги населению',
  'Логистика',
  'Образование',
  'Медицина',
  'ИТ',
];

export interface CompanyFormValues {
  name: string;
  industry: string;
  currency: Currency | '';
  timezone: string;
  opening_balance: string;
  opening_balance_date: string;
}

export type CompanyFormErrors = Partial<Record<keyof CompanyFormValues, string>>;

export function fromCompany(c: Company | null | undefined): CompanyFormValues {
  return {
    name: c?.name ?? '',
    industry: c?.industry ?? '',
    currency: c?.currency ?? '',
    timezone: c?.timezone ?? 'Asia/Almaty',
    opening_balance: c?.opening_balance != null ? String(c.opening_balance) : '',
    opening_balance_date: c?.opening_balance_date ?? '',
  };
}

function parseAmount(s: string): number | null {
  const t = s.replace(/\s/g, '').replace(',', '.');
  if (!t) return null;
  const n = Number(t);
  return Number.isFinite(n) ? n : NaN;
}

export function validateCompanyForm(v: CompanyFormValues, withBalance: boolean): CompanyFormErrors {
  const e: CompanyFormErrors = {};
  const name = v.name.trim();
  if (!name) e.name = 'Введите название.';
  else if (name.length > NAME_MAX) e.name = `Не длиннее ${NAME_MAX} знаков.`;
  const industry = v.industry.trim();
  if (!industry) e.industry = 'Укажите отрасль.';
  else if (industry.length > INDUSTRY_MAX) e.industry = `Не длиннее ${INDUSTRY_MAX} знаков.`;
  if (!v.currency) e.currency = 'Выберите валюту.';
  if (withBalance) {
    const amount = parseAmount(v.opening_balance);
    if (Number.isNaN(amount)) e.opening_balance = 'Введите число.';
    const hasAmount = amount !== null;
    const hasDate = !!v.opening_balance_date;
    if (hasAmount && !hasDate) e.opening_balance_date = 'Укажите дату, на которую известен остаток.';
    if (!hasAmount && hasDate) e.opening_balance = 'Укажите сумму остатка или очистите дату.';
  }
  return e;
}

export function toCompanyCreate(v: CompanyFormValues): CompanyCreate {
  return { name: v.name.trim(), industry: v.industry.trim(), currency: v.currency as Currency };
}

/** PATCH /company: только изменённые поля (CompanyUpdate, minProperties 1). Остаток очищается null. */
export function toCompanyUpdate(v: CompanyFormValues, initial: CompanyFormValues): CompanyUpdate {
  const out: CompanyUpdate = {};
  if (v.name.trim() !== initial.name) out.name = v.name.trim();
  if (v.industry.trim() !== initial.industry) out.industry = v.industry.trim();
  if (v.currency !== initial.currency && v.currency) out.currency = v.currency;
  if (v.timezone !== initial.timezone) out.timezone = v.timezone;
  if (v.opening_balance !== initial.opening_balance || v.opening_balance_date !== initial.opening_balance_date) {
    const amount = parseAmount(v.opening_balance);
    out.opening_balance = amount !== null && !Number.isNaN(amount) ? amount : null;
    out.opening_balance_date = v.opening_balance_date || null;
  }
  return out;
}

export function CompanyFields({
  values,
  errors,
  onChange,
  withBalance,
  currencyHint,
  currencyLocked = false,
}: {
  values: CompanyFormValues;
  errors: CompanyFormErrors;
  onChange: (patch: Partial<CompanyFormValues>) => void;
  withBalance: boolean;
  currencyHint?: string;
  /** Валюта заблокирована: данные уже загружены (ошибка API currency_locked). */
  currencyLocked?: boolean;
}) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label="Название компании" error={errors.name} className="sm:col-span-2" hint="Видно только вам. В тексты для языковой модели не передаётся.">
        {({ id, describedBy }) => (
          <TextInput
            id={id}
            aria-describedby={describedBy}
            autoComplete="organization"
            maxLength={NAME_MAX}
            value={values.name}
            invalid={!!errors.name}
            onChange={(e) => onChange({ name: e.target.value })}
          />
        )}
      </Field>
      <Field label="Отрасль" error={errors.industry} hint={`Выберите из списка или впишите свою, до ${INDUSTRY_MAX} знаков.`}>
        {({ id, describedBy }) => (
          <>
            <TextInput
              id={id}
              aria-describedby={describedBy}
              list={`${id}-list`}
              maxLength={INDUSTRY_MAX}
              value={values.industry}
              invalid={!!errors.industry}
              onChange={(e) => onChange({ industry: e.target.value })}
            />
            <datalist id={`${id}-list`}>
              {INDUSTRY_SUGGESTIONS.map((s) => (
                <option key={s} value={s} />
              ))}
            </datalist>
          </>
        )}
      </Field>
      <Field label="Валюта учёта" error={errors.currency} hint={currencyLocked ? 'Данные уже загружены: суммы записаны в этой валюте, сменить её нельзя.' : currencyHint}>
        {({ id, describedBy }) => (
          <Select
            id={id}
            aria-describedby={describedBy}
            disabled={currencyLocked}
            value={values.currency}
            invalid={!!errors.currency}
            onChange={(e) => onChange({ currency: e.target.value as Currency })}
          >
            <option value="" disabled>
              Выберите валюту
            </option>
            {CURRENCIES.map((c) => (
              <option key={c.code} value={c.code}>
                {c.label} ({c.code}, {c.symbol})
              </option>
            ))}
          </Select>
        )}
      </Field>
      {withBalance && (
        <>
          <Field label="Часовой пояс" error={errors.timezone} className="sm:col-span-2" hint="Для дат и времени в интерфейсе. Месяц строки определяется по её дате без пересчёта поясов.">
            {({ id, describedBy }) => (
              <Select id={id} aria-describedby={describedBy} value={values.timezone} onChange={(e) => onChange({ timezone: e.target.value })}>
                {!TIMEZONES.some((t) => t.id === values.timezone) && <option value={values.timezone}>{values.timezone}</option>}
                {TIMEZONES.map((t) => (
                  <option key={t.id} value={t.id}>{t.label}</option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Начальный остаток денег" error={errors.opening_balance} hint="Необязательно. Нужен для расчёта остатка и диагностики нехватки денег.">
            {({ id, describedBy }) => (
              <TextInput
                id={id}
                aria-describedby={describedBy}
                inputMode="decimal"
                placeholder="Например, 1 500 000"
                className="tnum"
                value={values.opening_balance}
                invalid={!!errors.opening_balance}
                onChange={(e) => onChange({ opening_balance: e.target.value })}
              />
            )}
          </Field>
          <Field label="Дата остатка" error={errors.opening_balance_date}>
            {({ id, describedBy }) => (
              <TextInput
                id={id}
                aria-describedby={describedBy}
                type="date"
                value={values.opening_balance_date}
                invalid={!!errors.opening_balance_date}
                onChange={(e) => onChange({ opening_balance_date: e.target.value })}
              />
            )}
          </Field>
        </>
      )}
    </div>
  );
}
