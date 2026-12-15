// Генерация TypeScript-типов из JSON Schema контрактов (/contracts — источник истины).
// Запуск: npm run contracts:types. Результат: src/contracts/generated.ts — вручную не править.
// Условия if/then/else, contains и dependentRequired генератор не переносит: на границе
// данные проверяет валидатор схем (src/contracts/validate.ts), как требует паспорт (раздел 8).
import { readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { compile } from 'json-schema-to-typescript';

const here = dirname(fileURLToPath(import.meta.url));
const CONTRACTS = resolve(process.env.CONTRACTS_DIR ?? join(here, '..', '..', 'contracts'));
const OUT = join(here, '..', 'src', 'contracts', 'generated.ts');
const BASE = 'https://mbiz.local/contracts/v1/';

// LlmTextRequest — внутренний контракт бэкенда (llm ↔ остальные модули), фронтенду не нужен;
// к тому же его рекурсивный fact_value генератор в общем пакете не разворачивает.
const SKIP = new Set(['llm_text_request.schema.json']);
const files = readdirSync(CONTRACTS).filter((f) => f.endsWith('.schema.json') && !SKIP.has(f)).sort();
const pascal = (k) => k.replace(/(^|_)([a-z0-9])/g, (_, __, c) => c.toUpperCase());

/**
 * Убираем условия (if/then/else, not, contains, dependentRequired): генератор переносит их
 * в типы как пересечения с индексной сигнатурой, что портит типы. Эти правила проверяет Ajv.
 * Определениям common.schema.json даём имена, чтобы они стали отдельными типами.
 */
function sanitize(node, file) {
  if (Array.isArray(node)) return node.map((n) => sanitize(n, file));
  if (!node || typeof node !== 'object') return node;
  const out = {};
  for (const [k, v] of Object.entries(node)) {
    if (['if', 'then', 'else', 'not', 'contains', 'dependentRequired'].includes(k)) continue;
    out[k] = sanitize(v, file);
  }
  if (Array.isArray(out.allOf)) {
    out.allOf = out.allOf.filter((x) => x && Object.keys(x).length > 0);
    if (out.allOf.length === 0) delete out.allOf;
  }
  if (file === 'common.schema.json' && out.$defs) {
    for (const [k, d] of Object.entries(out.$defs)) if (!d.title) d.title = pascal(k);
  }
  return out;
}
/** ColumnMapping.mapping: поля задаются в ветках if/then/else по kind — объединяем их (все необязательные). */
function liftMappingFields(raw) {
  const fields = {};
  const walk = (n) => {
    if (!n || typeof n !== 'object') return;
    const props = n.properties?.mapping?.properties;
    if (props) Object.assign(fields, props);
    for (const v of Object.values(n)) if (v && typeof v === 'object') walk(v);
  };
  walk(raw.allOf);
  raw.properties.mapping = { ...raw.properties.mapping, additionalProperties: false, properties: fields };
  return raw;
}
const read = (f) => {
  let raw = JSON.parse(readFileSync(join(CONTRACTS, f), 'utf8'));
  if (f === 'column_mapping.schema.json') raw = liftMappingFields(raw);
  return sanitize(raw, f);
};
const local = {
  order: 1,
  canRead: (f) => f.url.startsWith(BASE),
  read: (f) => JSON.stringify(read(f.url.slice(BASE.length).split('#')[0])),
};

// Корневая схема ссылается на каждый контракт и на каждое определение файлов-сборников,
// чтобы общие типы объявлялись один раз.
const props = {};
const version = read('common.schema.json').description?.match(/Версия ([\d.]+)/)?.[1];
for (const f of files) {
  const s = read(f);
  const name = f.replace('.schema.json', '');
  if (s.type || s.properties) props[name] = { $ref: BASE + f };
  if (!(s.type || s.properties)) for (const def of Object.keys(s.$defs ?? {})) props[`${name}__${def}`] = { $ref: `${BASE}${f}#/$defs/${def}` };
}
const root = { $id: BASE + '__root.json', title: 'ContractsRoot', type: 'object', additionalProperties: false, properties: props };

let ts = await compile(root, 'ContractsRoot', {
  bannerComment: '',
  cwd: CONTRACTS,
  declareExternallyReferenced: true,
  additionalProperties: false,
  unreachableDefinitions: false,
  format: false,
  ignoreMinAndMaxItems: true,
  $refOptions: { resolve: { mbiz: local, http: false, https: false } },
});
// Имена, совпадающие со встроенными типами TypeScript, переименовываем.
ts = ts.replace(/\bDate\b/g, 'IsoDate').replace(/\bDatetime\b/g, 'IsoDateTime');
ts = ts.replace(/export interface ContractsRoot \{[\s\S]*?\n\}\n/, '');
const header =
  `/* eslint-disable */\n/**\n * Сгенерировано из /contracts/*.schema.json (${files.length} файлов) скриптом scripts/gen-contract-types.mjs.\n` +
  ` * НЕ ПРАВИТЬ ВРУЧНУЮ: изменить схему в /contracts (только через Ч3) и запустить npm run contracts:types.\n */\n\n`;
const result = header + ts;
if (process.argv.includes('--check')) {
  // Проверка без записи: сгенерированные типы совпадают с текущими схемами.
  let current = '';
  try {
    current = readFileSync(OUT, 'utf8');
  } catch {
    /* файла нет */
  }
  if (current !== result) {
    console.error('src/contracts/generated.ts устарел: запустите npm run contracts:types');
    process.exit(1);
  }
  console.log('generated.ts актуален:', files.length, 'схем');
} else {
  writeFileSync(OUT, result);
  console.log('ok', files.length, 'schemas →', OUT);
}
