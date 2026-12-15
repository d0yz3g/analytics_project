import { useState } from 'react';
import { createBrowserRouter, Navigate, RouterProvider } from 'react-router-dom';
import { AppShell } from './app/AppShell';
import { RedirectIfAuthed, RequireAuth, RequireCompany, RequireProfile } from './app/guards';
import { P01Auth } from './pages/P01Auth';
import { P02CompanyCreate } from './pages/P02CompanyCreate';
import { P03Questionnaire } from './pages/P03Questionnaire';
import { P04BusinessCard } from './pages/P04BusinessCard';
import { P12CompanySettings } from './pages/P12CompanySettings';
import { P13ProfileSettings } from './pages/P13ProfileSettings';
import { P05Dashboard } from './pages/P05Dashboard';
import { P06Monitoring } from './pages/P06Monitoring';
import { P07Import } from './pages/P07Import';
import { P08Uploads } from './pages/P08Uploads';
import { P09Wheel } from './pages/P09Wheel';
import { P10Diagnosis } from './pages/P10Diagnosis';
import { P11Report } from './pages/P11Report';

export const routes = [
  { path: '/login', element: <RedirectIfAuthed><P01Auth /></RedirectIfAuthed> },
  {
    element: <RequireAuth />,
    children: [
      { path: '/onboarding/company', element: <P02CompanyCreate /> },
      {
        element: <RequireCompany />,
        children: [
          { path: '/onboarding/questionnaire', element: <P03Questionnaire /> },
          { path: '/onboarding/card', element: <P04BusinessCard /> },
          {
            element: <RequireProfile />,
            children: [
              {
                element: <AppShell />,
                children: [
                  { path: '/dashboard', element: <P05Dashboard /> },
                  { path: '/monitoring', element: <P06Monitoring /> },
                  { path: '/import', element: <P07Import /> },
                  { path: '/uploads', element: <P08Uploads /> },
                  { path: '/wheel', element: <P09Wheel /> },
                  { path: '/diagnosis', element: <P10Diagnosis /> },
                  { path: '/diagnosis/:id', element: <P11Report /> },
                  { path: '/settings/company', element: <P12CompanySettings /> },
                  { path: '/settings/profile', element: <P13ProfileSettings /> },
                ],
              },
            ],
          },
        ],
      },
    ],
  },
  { path: '/', element: <Navigate to="/dashboard" replace /> },
  { path: '*', element: <Navigate to="/dashboard" replace /> },
];

export function App() {
  const [router] = useState(() => createBrowserRouter(routes));
  return <RouterProvider router={router} />;
}
