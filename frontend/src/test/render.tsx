/** Общие помощники тестов страниц: рендер маршрута, клиент API на моках, вход под демо-набором. */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { createClient } from '../api/client';
import { routes } from '../App';
import type { DatasetId } from '../mocks/datasets';
import { DEMO_EMAIL, DEMO_PASSWORD, resetDb, setDatasetId } from '../mocks/db';
import { mockTransport } from '../mocks/server';

export const testApi = createClient(mockTransport);

export function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return router;
}

export async function loginDemo(dataset: DatasetId = 'coffee') {
  setDatasetId(dataset);
  resetDb();
  await testApi.auth.login(DEMO_EMAIL, DEMO_PASSWORD);
}

export async function userWithCompany() {
  resetDb();
  await testApi.auth.register('owner@pulse.test', 'test-pass-123');
  await testApi.company.create({ name: 'Тестовая фирма', industry: 'Торговля', currency: 'KZT' });
}

export const FULL_ANSWERS = {
  q01_customer_type: 'b2c',
  q02_value_drivers: ['price', 'speed'],
  q03_channels: ['offline', 'marketplace'],
  q04_relationship: 'repeat',
  q05_revenue_model: ['sale'],
  q06_key_resources: ['stock'],
  q07_core_activity: 'trade',
  q08_supplier_dependency: 'one',
  q09_top_costs: ['purchase', 'rent'],
} as const;
