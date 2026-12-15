/**
 * Проверка данных валидатором JSON Schema на границе (паспорт, раздел 8): сгенерированные типы
 * не переносят if/then/else, contains и dependentRequired, поэтому ответы API сверяются со схемами
 * /contracts через Ajv 2020 — так же, как это делает координатор.
 */
import Ajv2020, { type ErrorObject, type ValidateFunction } from 'ajv/dist/2020';
import addFormats from 'ajv-formats';

export const SCHEMA_BASE = 'https://mbiz.local/contracts/v1/';

const files = import.meta.glob<{ default: object }>('@contracts/*.schema.json', { eager: true });

let ajv: Ajv2020 | null = null;

function instance(): Ajv2020 {
  if (ajv) return ajv;
  ajv = new Ajv2020({ strict: false, allErrors: true });
  addFormats(ajv);
  for (const mod of Object.values(files)) ajv.addSchema(mod.default);
  return ajv;
}

/** Все файлы схем (имя → схема). */
export function schemaFiles(): string[] {
  return Object.keys(files).map((p) => p.split('/').pop()!);
}

const cache = new Map<string, ValidateFunction>();

/** ref: «company.schema.json» или «api_summaries.schema.json#/$defs/CardProposal». */
export function validator(ref: string): ValidateFunction {
  let fn = cache.get(ref);
  if (!fn) {
    const found = instance().getSchema(SCHEMA_BASE + ref);
    if (!found) throw new Error(`Схема не найдена: ${ref}`);
    fn = found;
    cache.set(ref, fn);
  }
  return fn;
}

function describe(errors: ErrorObject[] | null | undefined, prefix = ''): string[] {
  return (errors ?? []).map((e) => `${prefix}${e.instancePath || '/'} ${e.message ?? ''}${e.params ? ' ' + JSON.stringify(e.params) : ''}`);
}

/** Список ошибок (пустой — данные проходят схему). array=true: каждый элемент массива проверяется схемой ref. */
export function validate(ref: string, data: unknown, array = false): string[] {
  const fn = validator(ref);
  if (array) {
    if (!Array.isArray(data)) return ['/ ожидался массив'];
    return data.flatMap((item, i) => (fn(item) ? [] : describe(fn.errors, `[${i}]`)));
  }
  return fn(data) ? [] : describe(fn.errors);
}
