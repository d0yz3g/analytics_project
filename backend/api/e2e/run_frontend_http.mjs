// Фронтенд Ч11 в режиме http против бэкенда Ч12: основные экраны в Chrome (playwright-core, без скачивания браузера).
// Запуск (из backend/api/e2e): npm i && node run_frontend_http.mjs ../../../data/sets/agency ./shots
// Нужно: бэкенд на :8000, фронтенд Ч11 в режиме http на :5173, Chrome (CHROME=путь, по умолчанию /usr/bin/google-chrome).
// E2E_SLOW=<множитель> (по умолчанию 1) растягивает все ожидания: опрос загрузки, запросы API, ожидание экранов
// (на 0,1 CPU, Render Free, — E2E_SLOW=10: PUT /category-map с пересчётом идёт около 55 с).
import { chromium } from 'playwright-core';
import fs from 'node:fs';
import path from 'node:path';

const SET = process.argv[2];
const OUT = process.argv[3];
const SLOW = Math.max(1, Number(process.env.E2E_SLOW || 1) || 1);
const T = (ms) => Math.round(ms * SLOW);
const FE = process.env.FE_URL || 'http://localhost:5173';
const API = (process.env.API_URL || 'http://localhost:8000') + '/api/v1';
fs.mkdirSync(OUT, { recursive: true });

const log = { steps: [], apiErrors: [], consoleErrors: [], pageErrors: [] };
const step = (name, ok, note = '') => { log.steps.push({ name, ok, note }); console.log(ok ? 'OK  ' : 'FAIL', name, note); };
console.log(`E2E_SLOW = ${SLOW}`);

const browser = await chromium.launch({ executablePath: process.env.CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 }, locale: 'ru-RU' });
ctx.setDefaultTimeout(T(30000));
ctx.setDefaultNavigationTimeout(T(30000));
const page = await ctx.newPage();
page.on('console', (m) => { if (m.type() === 'error') log.consoleErrors.push(m.text().slice(0, 300)); });
page.on('pageerror', (e) => log.pageErrors.push(String(e).slice(0, 300)));
page.on('response', (r) => {
  if (r.url().startsWith(API) && r.status() >= 400) log.apiErrors.push(`${r.request().method()} ${r.url().slice(API.length)} → ${r.status()}`);
});

const shot = async (name) => {
  await page.waitForLoadState('networkidle').catch(() => {});
  await page.waitForTimeout(700);
  await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: false });
};
const api = (method, p, opts = {}) => page.request.fetch(API + p, { method, timeout: T(30000), ...opts });
const email = `e2e${Date.now()}@pulse.test`;

async function run(name, fn) {
  try { await fn(); step(name, true); } catch (e) { step(name, false, String(e).split('\n')[0].slice(0, 200)); await shot(`fail_${name}`); }
}

const company = JSON.parse(fs.readFileSync(path.join(SET, 'company.json'), 'utf8'));
const profile = JSON.parse(fs.readFileSync(path.join(SET, 'profile.json'), 'utf8'));
const cmap = JSON.parse(fs.readFileSync(path.join(SET, 'category_map.json'), 'utf8'));

await run('01_регистрация', async () => {
  await page.goto(`${FE}/login`);
  await shot('01_login');
  await page.getByRole('radio', { name: 'Регистрация' }).or(page.getByRole('tab', { name: 'Регистрация' })).or(page.getByRole('button', { name: 'Регистрация' })).first().click();
  await page.getByLabel('Электронная почта').fill(email);
  await page.getByLabel('Пароль', { exact: true }).fill('test-pass-123');
  await page.getByLabel('Повторите пароль').fill('test-pass-123');
  await page.getByRole('button', { name: 'Создать аккаунт' }).click();
  await page.waitForURL('**/onboarding/company', { timeout: T(15000) });
});

await run('02_компания', async () => {
  await shot('02_company');
  await page.getByLabel('Название компании').fill(company.name);
  await page.getByLabel('Отрасль').fill(company.industry);
  const cur = page.getByLabel('Валюта учёта');
  if ((await cur.evaluate((el) => el.tagName)) === 'SELECT') await cur.selectOption(company.currency);
  await page.locator('form button[type=submit]').click();
  await page.waitForURL('**/onboarding/questionnaire', { timeout: T(15000) });
  await shot('03_questionnaire');
});

await run('03_анкета_и_карточка', async () => {
  const r = await api('PUT', '/profile/answers', { data: { answers: profile.answers } });
  if (r.status() !== 200) throw new Error(`answers ${r.status()}`);
  await page.goto(`${FE}/onboarding/card`);
  await shot('04_card');
});

await run('04_загрузка_продаж_через_интерфейс', async () => {
  await page.goto(`${FE}/import`);
  await page.getByRole('radio', { name: /Продажи/ }).click();
  await page.getByLabel('Файл с данными').setInputFiles(path.join(SET, 'upload', 'sales_all.csv'));
  await page.getByRole('button', { name: 'Открыть файл' }).click();
  await page.getByRole('button', { name: 'К сопоставлению столбцов' }).click({ timeout: T(20000) });
  await shot('05_import_mapping');
  await page.getByRole('button', { name: 'Загрузить и проверить' }).click();
  await page.getByText('Загружено', { exact: true }).waitFor({ timeout: T(60000) });
  await page.getByRole('button', { name: 'На главную' }).waitFor({ timeout: T(60000) });
  await shot('06_import_done');
});

await run('05_деньги_карта_остаток_через_API', async () => {
  const buf = fs.readFileSync(path.join(SET, 'upload', 'money_all.csv'));
  const pv = await api('POST', '/uploads/preview', { multipart: { file: { name: 'money_all.csv', mimeType: 'text/csv', buffer: buf }, kind: 'money' } });
  const mapping = (await pv.json()).suggested_mapping;
  const up = await api('POST', '/uploads', { multipart: { file: { name: 'money_all.csv', mimeType: 'text/csv', buffer: buf }, column_mapping: JSON.stringify(mapping) } });
  const id = (await up.json()).upload_id;
  for (let i = 0; i < T(120); i++) {   // опрос до 60 с × E2E_SLOW
    const s = await (await api('GET', `/uploads/${id}`)).json();
    if (s.status !== 'processing') { if (s.status !== 'done') throw new Error(s.status); break; }
    await page.waitForTimeout(500);
  }
  await api('PUT', '/category-map', { data: { entries: cmap } });
  if (company.opening_balance != null) {
    await api('PATCH', '/company', { data: { opening_balance: company.opening_balance, opening_balance_date: company.opening_balance_date } });
  }
});

const screens = [
  ['06_главная', '/dashboard', '07_dashboard'],
  ['07_мониторинг', '/monitoring', '08_monitoring'],
  ['08_история_загрузок', '/uploads', '09_uploads'],
  ['09_колесо', '/wheel', '10_wheel'],
  ['10_диагностика', '/diagnosis', '11_diagnosis'],
];
for (const [name, url, file] of screens) {
  await run(name, async () => { await page.goto(FE + url); await shot(file); });
}

await run('11_запуск_диагностики_из_интерфейса', async () => {
  await page.goto(`${FE}/diagnosis`);
  const before = (await (await api('GET', '/diagnoses')).json()).length;
  await page.getByRole('button', { name: 'Запустить диагностику' }).click();
  await page.waitForURL(/\/diagnosis\/[0-9a-f-]{36}/, { timeout: T(30000) });
  const after = (await (await api('GET', '/diagnoses')).json()).length;
  if (after !== before + 1) throw new Error(`диагностик было ${before}, стало ${after}`);
  await shot('12_report_manual');
});

await run('12_отчёт_авто_диагностики', async () => {
  const list = await (await api('GET', '/diagnoses')).json();
  const auto = list.find((d) => d.trigger === 'auto');
  if (!auto) throw new Error('нет авто-диагностики');
  await page.goto(`${FE}/diagnosis/${auto.diagnosis_id}`);
  await shot('13_report_auto');
});

for (const [name, url, file] of [['13_настройки_компании', '/settings/company', '14_settings_company'], ['14_настройки_профиля', '/settings/profile', '15_settings_profile']]) {
  await run(name, async () => { await page.goto(FE + url); await shot(file); });
}

await run('15_выход', async () => {
  const r = await api('POST', '/auth/logout');
  await page.goto(`${FE}/dashboard`);
  await page.waitForURL('**/login', { timeout: T(15000) });
});

fs.writeFileSync(path.join(OUT, 'e2e_log.json'), JSON.stringify(log, null, 2));
console.log(JSON.stringify({ apiErrors: log.apiErrors, consoleErrors: log.consoleErrors.slice(0, 10), pageErrors: log.pageErrors }, null, 1));
await browser.close();
