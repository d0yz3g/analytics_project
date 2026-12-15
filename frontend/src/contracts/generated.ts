/* eslint-disable */
/**
 * Сгенерировано из /contracts/*.schema.json (23 файлов) скриптом scripts/gen-contract-types.mjs.
 * НЕ ПРАВИТЬ ВРУЧНУЮ: изменить схему в /contracts (только через Ч3) и запустить npm run contracts:types.
 */

export type IndicatorKey = ("revenue" | "cogs" | "gross_profit" | "gross_margin_pct" | "opex" | "tax" | "profit" | "profit_margin_pct" | "cost_to_revenue_pct" | "fixed_cost_share_pct" | "cash_in" | "cash_out" | "net_cash_flow" | "cash_balance" | "months_of_cash" | "revenue_volatility_pct" | "units_sold" | "sales_count" | "avg_check" | "top_product_share_pct" | "top_channel_share_pct" | "active_customers" | "new_customers" | "churned_customers" | "repeat_customer_share_pct" | "top_customer_share_pct" | "top3_customer_share_pct" | "top_supplier_share_pct" | "cogs_share_pct")
export type PeriodYm = string
export type Uuid = string
export type IsoDateTime = string
export type Currency = ("KZT" | "RUB" | "USD" | "EUR")
export type IsoDate = string
export type DirectionIo = ("in" | "out")
export type CostClass = ("revenue" | "other_income" | "financing" | "cogs" | "opex" | "tax" | "capex")
export type ProblemType = ("sales_drop" | "profit_drop" | "cash_gap" | "cost_growth")
export type BaselineKind = ("prev_period" | "same_period_last_year")
/**
 * Отклонение, из которого запущена диагностика (v1.2.4). Если передано, Diagnosis.anomaly_id заполняется им, trigger остаётся manual.
 */
export type Uuid1 = string
export type AssessmentStatus = ("confirmed" | "expected_change" | "not_significant" | "no_deterioration" | "insufficient_history")
export type UploadKind = ("sales" | "money")
export type Block = ("customer_segments" | "value_propositions" | "channels" | "customer_relationships" | "revenue_streams" | "key_resources" | "key_activities" | "key_partners" | "cost_structure")
export type CostClassIn = ("revenue" | "other_income" | "financing")
export type CostClassOut = ("cogs" | "opex" | "tax" | "capex" | "financing")
export type Confidence3 = ("low" | "medium" | "high")
export type Score = number
export type Severity3 = ("low" | "medium" | "high")
export type HotSpotDimension = ("product" | "customer" | "channel" | "category" | "counterparty")
export type HotSpotMeasure = ("revenue" | "gross_profit" | "cost" | "inflow" | "unpaid")
export type ForecastBaseMethod = ("naive" | "seasonal_naive" | "seasonal_adj" | "holt_damped" | "holt_winters")
/**
 * Метод прогноза. derived:<метод> — ряд получен из прогноза другого ряда этим методом (cash_balance = последний остаток + накопленный прогноз net_cash_flow).
 */
export type ForecastMethod = (ForecastBaseMethod | string)
export type ExpectedScale = ("log" | "diff")
export type BetterDirection = (("up" | "down") | null)
/**
 * Что означает contribution_abs в этом разрезе (v1.1): revenue — изменение выручки; gross_profit — валовой прибыли; cost — выплат или расходов; inflow — поступлений; unpaid — недополученной оплаты (отрицательная сумма = недоплата).
 */
export type HotSpotMeasure1 = ("revenue" | "gross_profit" | "cost" | "inflow" | "unpaid")
/**
 * Шкала модели (v1.2): log — sigma и z в логарифмах (положительные ряды), diff — в единицах показателя (прибыль, поток)
 */
export type ExpectedScale1 = ("log" | "diff")
/**
 * Какое направление изменения хорошее (v1.2): up, down или null — нейтрально. По нему интерфейс отделяет отклонения «лучше ожидаемого» от тревог.
 */
export type BetterDirection1 = (("up" | "down") | null)
export type FactIds = string[]

/**
 * Отклонение показателя за пределы ожидаемого диапазона. anomaly_id, detected_at, seen_at заполняет слой хранения и API. Владелец модуля: monitoring.
 */
export interface Anomaly {
indicator_key: IndicatorKey
period: PeriodYm
direction: ("up" | "down")
severity: ("low" | "medium" | "high")
expected_low: number
expected_high: number
actual: number
anomaly_id?: Uuid
detected_at?: IsoDateTime
seen_at?: (IsoDateTime | null)
/**
 * Центр ожидания (v1.1). Для логарифмической шкалы не равен середине expected_low и expected_high.
 */
expected?: number
}
/**
 * Единый формат ошибки API. Владелец модуля: api.
 */
export interface ApiError {
error: {
code: ("validation_error" | "unauthorized" | "not_found" | "conflict" | "email_taken" | "company_exists" | "profile_incomplete" | "not_enough_data" | "file_too_large" | "unsupported_file_type" | "file_unreadable" | "mapping_invalid" | "currency_locked" | "internal_error")
message_ru: string
/**
 * Подробности ошибки; набор ключей свободный, кроме описанных ниже.
 */
details?: {
/**
 * Поле формы с ошибкой (v1.2.4): имя поля из тела запроса, для вложенных — через точку, например mapping.amount
 */
field?: string
}
}
}
export interface RegisterRequest {
email: string
password: string
}
export interface LoginRequest {
email: string
password: string
}
export interface CompanyCreate {
name: string
industry: string
currency: Currency
timezone?: string
opening_balance?: number
opening_balance_date?: IsoDate
}
export interface CompanyUpdate {
name?: string
industry?: string
currency?: Currency
timezone?: string
opening_balance?: (number | null)
opening_balance_date?: (IsoDate | null)
}
export interface ProfileAnswersUpdate {
/**
 * Ключ отсутствует: «ещё не отвечал». Значение null: «Затрудняюсь ответить».
 */
answers: {
q01_customer_type?: (("b2c" | "b2b" | "both") | null)
q02_value_drivers?: (("price" | "quality" | "speed" | "uniqueness" | "custom" | "service")[] | null)
q03_channels?: (("offline" | "site" | "marketplace" | "social" | "partners" | "direct")[] | null)
q04_relationship?: (("one_time" | "repeat" | "contract") | null)
q05_revenue_model?: (("sale" | "fees" | "subscription" | "rent" | "commission" | "ads")[] | null)
q06_key_resources?: (("staff" | "equipment" | "stock" | "brand_tech" | "capital")[] | null)
q07_core_activity?: (("production" | "trade" | "services" | "platform") | null)
q08_supplier_dependency?: (("none" | "several" | "one") | null)
q09_top_costs?: (("purchase" | "payroll" | "rent" | "marketing" | "logistics" | "taxes_other")[] | null)
}
}
export interface ProfileCardUpdate {
card_text: string
card_source: ("template" | "llm" | "user")
}
export interface CategoryMapUpdate {
entries: CategoryMapEntry[]
}
/**
 * Соответствие категории денежных строк классу. is_default=true: сопоставление не задано владельцем, действует класс по умолчанию (in→revenue, out→opex) [допущение]; поле только для чтения. Владелец модуля: importer.
 */
export interface CategoryMapEntry {
direction: DirectionIo
category: string
cost_class: CostClass
is_default?: boolean
}
export interface DiagnosisRequest {
problem_type: ProblemType
period: PeriodYm
baseline_kind?: BaselineKind
use_profile?: boolean
anomaly_id?: Uuid1
}
export interface ProfileVersionSummary {
version: number
card_source: ("template" | "llm" | "user")
is_complete: boolean
updated_at: IsoDateTime
}
export interface CardProposal {
card_text: string
card_source: ("template" | "llm")
}
export interface DiagnosisSummary {
diagnosis_id: Uuid
problem_type: ProblemType
period: PeriodYm
baseline_kind: BaselineKind
trigger: ("auto" | "manual")
headline: Headline
/**
 * Сумма, к которой сводится разложение (v1.2.5), как Diagnosis.decomposition_target. Для cash_gap в списке отчётов показывается она, а не headline (R4).
 */
decomposition_target?: number
created_at: IsoDateTime
status?: (AssessmentStatus | null)
}
export interface Headline {
metric: IndicatorKey
change_abs: number
change_pct: (number | null)
}
export interface WheelSnapshotSummary {
snapshot_id: Uuid
kind: ("preliminary" | "full")
period: (PeriodYm | null)
created_at: IsoDateTime
}
/**
 * Профиль бизнеса: ответы анкеты и карточка. is_complete = все девять ключей answers присутствуют (значение может быть null). Название, отрасль и валюта копируются из Company. Владелец модуля: profile.
 */
export interface BusinessProfile {
company_id: Uuid
/**
 * До 80 знаков (v1.2.3): карточка профиля не длиннее 800
 */
name: string
/**
 * До 40 знаков (v1.2.3)
 */
industry: string
currency: Currency
/**
 * Ключ отсутствует: «ещё не отвечал». Значение null: «Затрудняюсь ответить».
 */
answers: {
q01_customer_type?: (("b2c" | "b2b" | "both") | null)
q02_value_drivers?: (("price" | "quality" | "speed" | "uniqueness" | "custom" | "service")[] | null)
q03_channels?: (("offline" | "site" | "marketplace" | "social" | "partners" | "direct")[] | null)
q04_relationship?: (("one_time" | "repeat" | "contract") | null)
q05_revenue_model?: (("sale" | "fees" | "subscription" | "rent" | "commission" | "ads")[] | null)
q06_key_resources?: (("staff" | "equipment" | "stock" | "brand_tech" | "capital")[] | null)
q07_core_activity?: (("production" | "trade" | "services" | "platform") | null)
q08_supplier_dependency?: (("none" | "several" | "one") | null)
q09_top_costs?: (("purchase" | "payroll" | "rent" | "marketing" | "logistics" | "taxes_other")[] | null)
}
card_text: string
card_source: ("template" | "llm" | "user")
version: number
updated_at: IsoDateTime
is_complete: boolean
}
/**
 * Сопоставление столбцов файла с полями системы: ключ — поле контракта, значение — имя столбца в файле. v1.2.3: продажи — date и product обязательны, плюс amount или unit_price (amount = unit_price × quantity), quantity необязательное (по умолчанию 1); деньги — date обязательна, плюс один из трёх способов направления: amount + direction, amount_in + amount_out или amount + direction_from_sign = true; category необязательная (иначе категория по умолчанию). currency — только для проверки currency_mismatch. Правило R21. Владелец модуля: importer.
 */
export interface ColumnMapping {
kind: UploadKind
mapping: {
date?: string
product?: string
quantity?: string
amount?: string
unit_price?: string
customer?: string
channel?: string
unit_cost?: string
order_id?: string
currency?: string
direction?: string
amount_in?: string
amount_out?: string
category?: string
counterparty?: string
}
sheet?: string
/**
 * Номер строки заголовка в файле или на листе, с 1 (v1.2); если не задан, определяется автоматически
 */
header_row?: number
/**
 * Формат strptime, например %d.%m.%Y; если не задан, определяется автоматически
 */
date_format?: string
decimal_separator?: ("." | ",")
/**
 * Значения столбца направления, которые считать приходом и расходом
 */
direction_values?: {
/**
 * @minItems 1
 */
in: string[]
/**
 * @minItems 1
 */
out: string[]
}
/**
 * Только money (v1.2.3): направление по знаку суммы (> 0 — приход, < 0 — расход), сумма берётся по модулю; mapping.direction, amount_in, amount_out не задаются
 */
direction_from_sign?: boolean
}
/**
 * Компания пользователя (одна на пользователя в MVP). Владелец модуля: api.
 */
export interface Company {
company_id: Uuid
/**
 * До 80 знаков (v1.2.3): карточка профиля не длиннее 800
 */
name: string
/**
 * До 40 знаков (v1.2.3)
 */
industry: string
currency: Currency
/**
 * Имя часового пояса IANA, по умолчанию Asia/Almaty
 */
timezone: string
/**
 * Начальный остаток денег на opening_balance_date; поле опускается, если не задано
 */
opening_balance?: number
opening_balance_date?: IsoDate
}
/**
 * Сводка по загруженным данным. seasonality_available=true при history_months ≥ 12. Новый контракт v1.0. Владелец модуля: monitoring.
 */
export interface DataCoverage {
sales: ({
rows: number
period_from: PeriodYm
period_to: PeriodYm
} | null)
money: ({
rows: number
period_from: PeriodYm
period_to: PeriodYm
} | null)
history_months: number
seasonality_available: boolean
has_opening_balance: boolean
}
/**
 * Результат диагностики: где и насколько ухудшился показатель и какие есть гипотезы причин. Система не утверждает причину. Названия в member реальные (внутренний контракт), псевдонимы подставляет только слой llm. v1.1: assessment, hot_spots.measure, фактор tax; v1.2: decomposition_target, assessment.expected.scale; v1.2.4: описание hot_spots_detail. Владелец модуля: diagnosis.
 */
export interface Diagnosis {
diagnosis_id: Uuid
problem_type: ProblemType
period: PeriodYm
baseline_period: PeriodYm
baseline_kind: BaselineKind
trigger: ("auto" | "manual")
anomaly_id: (Uuid | null)
profile_version: (number | null)
headline: Headline
decomposition: {
factor: ("volume" | "avg_check" | "mix" | "revenue" | "cogs" | "opex" | "tax" | "inflow" | "outflow" | "large_payments" | "category_growth")
contribution_abs: number
contribution_pct: (number | null)
}[]
/**
 * Сумма, к которой сводится decomposition (v1.2, R4): headline.change_abs для sales_drop, profit_drop и cost_growth; отклонение чистого потока окна от ожидаемого для cash_gap
 */
decomposition_target: number
hot_spots: {
dimension: HotSpotDimension
member: string
contribution_abs: number
share_pct: number
measure: HotSpotMeasure1
}[]
hypotheses: {
code: string
text_ru: string
/**
 * @minItems 1
 */
evidence: string[]
confidence: Confidence3
}[]
data_quality: {
rows_used: number
rows_dropped: number
notes: string[]
}
summary_ru: (string | null)
llm_used_fallback: (boolean | null)
llm_numbers_verified: (boolean | null)
created_at: IsoDateTime
/**
 * Оценка значимости ухудшения (v1.1). null: оценка не строилась.
 */
assessment: (Assessment | null)
}
export interface Assessment {
status: AssessmentStatus
severity: (Severity3 | null)
headline_value: number
headline_baseline_value: number
expected: (Expected | null)
/**
 * Разрезы, добавленные профилем (анкетой)
 */
profile_dimensions: HotSpotDimension[]
/**
 * Значения участника, из которых получен contribution_abs (v1.2.4): contribution_abs = value − baseline_value. Смысл по hot_spots[].measure того же участника: revenue — выручка в периоде и в базе; gross_profit — валовая прибыль в периоде и в базе; cost — выплаты или расходы в периоде и в базе; inflow — поступления от контрагента в периоде и в базе; unpaid — value: фактическая оплата клиента, baseline_value: ожидаемая оплата (продажи клиенту × его обычная доля оплаты). Для cash_gap с окном 12 месяцев (same_period_last_year) это суммы за окно и за такое же окно годом раньше.
 */
hot_spots_detail: {
dimension: HotSpotDimension
member: string
/**
 * В периоде (окне); для unpaid — фактическая оплата
 */
value: number
/**
 * В базе; для unpaid — ожидаемая оплата
 */
baseline_value: number
}[]
}
export interface Expected {
expected: number
sigma: (number | null)
z: (number | null)
method: string
scale: ExpectedScale1
dev_abs: number
dev_pct: (number | null)
}
/**
 * Простой прогноз показателя на ближайшие месяцы (FR-15). Контракт v1.0, дополнен в v1.1 (backtest, методы Ч7). Не хранится, считается по запросу. Владелец модуля: monitoring.
 */
export interface Forecast {
key: IndicatorKey
base_period: PeriodYm
method: ForecastMethod
interval_level: number
history_months: number
/**
 * @minItems 1
 * @maxItems 12
 */
points: {
period: PeriodYm
value: number
low: number
high: number
}[]
/**
 * Проверка скользящим началом прогноза на истории (v1.1). Для derived:<метод> это проверка ряда-источника.
 */
backtest?: {
method: ForecastMethod
mae: number
mae_naive: number
/**
 * sMAPE в процентах 0..200
 */
smape: number
}
/**
 * backtest.mae < backtest.mae_naive (v1.1)
 */
beats_naive?: boolean
}
/**
 * Значение показателя за месяц и сравнение с предыдущим месяцем и тем же месяцем прошлого года. Проценты хранятся числом 0..100. Владелец модуля: monitoring.
 */
export interface Indicator {
key: IndicatorKey
period: PeriodYm
value: number
prev_value: (number | null)
change_abs: (number | null)
change_pct: (number | null)
yoy_value: (number | null)
yoy_change_pct: (number | null)
/**
 * false: месяц неполный (данные обрываются раньше конца месяца больше чем на 2 дня); значение есть, но сравнивать его с прошлым месяцем нельзя (v1.1).
 */
period_complete: boolean
}
/**
 * Строка реестра показателей. Полный список: registries/indicator_registry.json. Владелец реестра: Часть Ч3.
 */
export interface IndicatorRegistryItem {
key: IndicatorKey
module: ("finance" | "sales" | "customers" | "operations")
name_ru: string
unit: ("money" | "pct" | "count" | "ratio" | "months")
better: BetterDirection1
/**
 * Формула расчёта по-русски (v1.1). Если показатель не рассчитывается, он не выдаётся.
 */
formula_ru: string
}
/**
 * Ответ фасада языковой модели. used_fallback=true: текст из шаблона; false: текст модели (в интерфейсе помечается «подготовлено ИИ»). Фасад не отдаёт numbers_verified=false: при расхождении чисел подставляет шаблон. Владелец модуля: llm.
 */
export interface LlmTextResult {
text_ru: string
used_fallback: boolean
numbers_verified: boolean
}
/**
 * Очищенная строка движения денег. Направление хранится полем direction, сумма всегда положительная. cost_class ставит импорт по таблице категорий. Владелец модуля: importer.
 */
export interface MoneyRow {
date: IsoDate
amount: number
direction: DirectionIo
category: string
counterparty?: string
cost_class: CostClass
}
/**
 * Отчёт по результату диагностики (контракт v1, перенесён из backend/reporting Ч9 в v1.1). Каждое число в текстах прослеживается к факту из trace; каждый факт указывает путь во входе (Diagnosis или Diagnosis.assessment). Не хранится, строится по запросу. Владелец модуля: reporting.
 */
export interface Report {
schema_version: "1.0"
report_id: Uuid
diagnosis_id: (Uuid | null)
problem_type: ProblemType
period: PeriodYm
baseline_period: PeriodYm
baseline_kind?: (BaselineKind | null)
currency: Currency
generator: {
mode: ("template" | "llm")
version: string
used_assessment: boolean
}
title_ru: string
summary_ru: string
summary_fact_ids: FactIds
status: (null | {
code: AssessmentStatus
label_ru: string
severity: (Severity3 | null)
})
key_numbers: {
id: string
label_ru: string
value: number
unit: ("money" | "pct")
display_ru: string
fact_id: string
}[]
/**
 * @minItems 1
 */
sections: {
id: string
kind: ("conclusion" | "status" | "breakdown" | "hot_spots" | "data_notes")
title_ru: string
paragraphs: Paragraph[]
}[]
hypotheses: {
code: string
title_ru: string
text_ru: string
member: (string | null)
evidence_ru: string[]
confidence: Confidence3
confidence_ru: string
confidence_hint_ru: string
checks_ru: string[]
fact_ids: FactIds
source: string
}[]
/**
 * @minItems 1
 */
checks: {
text_ru: string
hypothesis_code: (string | null)
fact_ids: FactIds
}[]
charts: {
id: string
kind: ("bar" | "waterfall" | "bar_horizontal")
title_ru: string
unit: ("money" | "pct")
currency: Currency
/**
 * @minItems 1
 */
points: {
label_ru: string
value: number
fact_id: string
}[]
}[]
glossary: string[]
disclaimer_ru: string
profile_card?: (string | null)
trace: {
fact_id: string
source: string
value: number
kind: ("money" | "pct" | "count" | "year" | "number" | "text_number")
displays: string[]
used_in: string[]
}[]
verification: {
ok: boolean
numbers_total: number
numbers_verified: number
unverified: {

}[]
}
created_at: IsoDateTime
}
export interface Paragraph {
id: string
text_ru: string
fact_ids: FactIds
}
/**
 * Очищенная строка продаж на выходе импорта. Необязательные поля опускаются, если значения нет. company_id и upload_id добавляет слой БД. Владелец модуля: importer.
 */
export interface SaleRow {
date: IsoDate
product: string
/**
 * Отрицательное значение допустимо (возврат) [допущение]
 */
quantity: number
/**
 * Сумма продажи в валюте компании; отрицательная для возврата
 */
amount: number
customer?: string
channel?: string
unit_cost?: number
/**
 * Номер чека или заказа (v1.1). Нужен для sales_count и avg_check.
 */
order_id?: string
}
/**
 * ТРИЗ-гипотеза по паре осей колеса. Это предположение, а не утверждение причины. В БД id хранится в колонке triz_id. Владелец модуля: triz.
 */
export interface TrizHypothesis {
id: Uuid
snapshot_id: Uuid
pair_code: string
/**
 * @minItems 2
 * @maxItems 2
 */
axes: Block[]
contradiction_ru: string
/**
 * @minItems 1
 * @maxItems 5
 */
principles: {
number: number
name_ru: string
}[]
idea_ru: string
check_ru: string
confidence: ("low" | "medium")
llm_used_fallback: boolean
llm_numbers_verified: boolean
created_at: IsoDateTime
}
/**
 * Предпросмотр файла перед загрузкой: столбцы, первые строки, предложенное сопоставление. Ничего не сохраняет. Владелец модуля: importer.
 */
export interface UploadPreview {
sheets: string[]
sheet: (string | null)
/**
 * @minItems 1
 */
columns: string[]
/**
 * @maxItems 10
 */
sample_rows: (string | null)[][]
rows_estimate: number
suggested_mapping: (ColumnMapping | null)
}
/**
 * Итог проверки и загрузки файла. issues сгруппированы по коду и столбцу. severity: error — строка отброшена, warning — строка загружена, но её стоит проверить, info — сведения (например, строки уже были в базе). status needs_mapping существует только в ответе API: запись в таблице upload не создаётся, upload_id = null. Владелец модуля: importer. v1.2: коды проверок Ч6.
 */
export interface UploadReport {
upload_id: (Uuid | null)
/**
 * null допустим только при status = needs_mapping или failed (тип файла не определён), v1.2.3
 */
kind: (UploadKind | null)
filename: string
status: ("processing" | "done" | "failed" | "needs_mapping")
column_mapping: (ColumnMapping | null)
rows_total: number
rows_loaded: number
rows_dropped: number
issues: Issue[]
period_from: (PeriodYm | null)
period_to: (PeriodYm | null)
error_message_ru: (string | null)
created_at: IsoDateTime
finished_at: (IsoDateTime | null)
/**
 * Итог загрузки одним абзацем (v1.1)
 */
summary_ru?: string
/**
 * Точные дубли внутри файла: строки загружены с dup_idx > 0 (v1.1)
 */
exact_duplicate_rows?: number
/**
 * Категории денег без класса в category_map: получили класс по умолчанию (v1.1)
 */
unmapped_categories?: {
direction: DirectionIo
category: string
rows: number
suggested_cost_class?: CostClass
}[]
}
export interface Issue {
code: ("empty_date" | "bad_date" | "date_future" | "date_out_of_range" | "empty_product" | "empty_quantity" | "bad_quantity" | "zero_quantity" | "empty_amount" | "bad_amount" | "amount_not_positive" | "both_directions" | "unknown_direction" | "empty_direction" | "total_row" | "zero_row" | "huge_number" | "no_amount" | "blank_rows" | "empty_optional" | "exact_duplicates" | "unmapped_categories" | "outlier_quantity" | "outlier_amount" | "outlier_price" | "ambiguous_date_order" | "ambiguous_number" | "amount_computed" | "bad_unit_cost" | "category_defaulted" | "currency_mismatch" | "direction_from_columns" | "direction_from_sign" | "merged_spellings" | "mixed_date_format" | "month_gaps" | "quantity_defaulted" | "returns" | "sign_mismatch" | "zero_amount" | "too_many_dropped" | "duplicate_existing")
severity: ("error" | "warning" | "info")
column: (string | null)
count: number
/**
 * @maxItems 5
 */
example_rows: number[]
message_ru: string
}
/**
 * Пользователь. Пароль и его хеш в контракты не входят. Владелец модуля: api.
 */
export interface User {
user_id: Uuid
email: string
created_at: IsoDateTime
has_company: boolean
}
/**
 * Снимок колеса баланса за период: девять осей Остервальдера, шкала 0..10. kind=preliminary: period=null, оценка только по анкете; kind=full: period обязателен. Владелец модуля: wheel. Коды драйверов — registries/drivers.json (v1.2.3).
 */
export interface WheelSnapshot {
snapshot_id: Uuid
company_id: Uuid
period: (PeriodYm | null)
kind: ("preliminary" | "full")
profile_version: number
/**
 * @minItems 9
 * @maxItems 9
 */
axes: Axis[]
created_at: IsoDateTime
}
export interface Axis {
block: Block
score: (Score | null)
source: ("data" | "profile" | "both" | "none")
data_score: (Score | null)
profile_score: (Score | null)
drivers: {
code: string
text_ru: string
effect: ("up" | "down")
/**
 * Показатель драйвера из registries/drivers.json (поле metric); null — признак из анкеты (v1.2.3)
 */
metric?: (string | null)
/**
 * Значение показателя, подставленное в text_ru вместо {value}; null — у признака из анкеты (v1.2.3)
 */
value?: (number | null)
}[]
mismatch: ({
profile_says: string
data_says: string
} | null)
/**
 * Почему ось не оценена («недостаточно данных»); не null только при source = none (v1.2.3)
 */
none_reason_ru?: (string | null)
}
