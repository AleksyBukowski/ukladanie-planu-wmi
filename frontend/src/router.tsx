import { createBrowserRouter, Navigate } from 'react-router-dom';

import { AppLayout } from './layout/AppLayout';
import { GroupsPage } from './pages/GroupsPage';
import { ImportPage } from './pages/ImportPage';
import { PlaceholderPage } from './pages/PlaceholderPage';
import { PlanGenerationPage } from './pages/PlanGenerationPage';
import { RoomsPage } from './pages/RoomsPage';
import { TeachersPage } from './pages/TeachersPage';
import { TimeSlotPage } from './pages/TimeSlotPage';

export const router = createBrowserRouter([
  {
    path: '/',
    element: <AppLayout />,
    children: [
      { index: true, element: <Navigate to="/plan" replace /> },
      {
        path: 'plan',
        element: (
          <PlaceholderPage
            eyebrow="Plan grupy"
            title="Plan tygodniowy"
            description="Siatka tygodniowa w widoku grupy, prowadzącego i sali, z przeciąganiem zajęć i podglądem kolizji."
            requirements="FR-12, FR-13, FR-14"
          />
        ),
      },
      {
        path: 'generowanie',
        element: <PlanGenerationPage />,
      },
      {
        path: 'wersje',
        element: (
          <PlaceholderPage
            eyebrow="Historia"
            title="Wersje planu"
            description="Zapisane wersje planu z opisem; przywracanie wcześniejszej wersji."
            requirements="FR-15"
          />
        ),
      },
      {
        path: 'grupy',
        element: <GroupsPage />,
      },
      {
        path: 'prowadzacy',
        element: <TeachersPage />,
      },
      {
        path: 'sale',
        element: <RoomsPage />,
      },
      {
        path: 'import',
        element: <ImportPage />,
      },
      {
        path: 'siatka-godzin',
        element: <TimeSlotPage />,
      },
      {
        path: 'publiczny',
        element: (
          <PlaceholderPage
            eyebrow="Publikacja"
            title="Widok publiczny"
            description="Plan wybranej grupy tylko do odczytu, dostępny bez logowania, z możliwością wydruku."
            requirements="FR-18"
          />
        ),
      },
      { path: '*', element: <Navigate to="/plan" replace /> },
    ],
  },
]);
