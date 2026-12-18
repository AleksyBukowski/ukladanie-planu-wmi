import { createBrowserRouter, Navigate } from 'react-router-dom';

import { AppLayout } from './layout/AppLayout';
import { GroupsPage } from './pages/GroupsPage';
import { ImportPage } from './pages/ImportPage';
import { PlanBoardPage } from './pages/PlanBoardPage';
import { PlanGenerationPage } from './pages/PlanGenerationPage';
import { PublicPlanPage } from './pages/PublicPlanPage';
import { RoomsPage } from './pages/RoomsPage';
import { TeachersPage } from './pages/TeachersPage';
import { TimeSlotPage } from './pages/TimeSlotPage';
import { VersionsPage } from './pages/VersionsPage';

export const router = createBrowserRouter([
  {
    path: '/',
    element: <AppLayout />,
    children: [
      { index: true, element: <Navigate to="/plan" replace /> },
      {
        path: 'plan',
        element: <PlanBoardPage />,
      },
      {
        path: 'generowanie',
        element: <PlanGenerationPage />,
      },
      {
        path: 'wersje',
        element: <VersionsPage />,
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
      { path: '*', element: <Navigate to="/plan" replace /> },
    ],
  },
  {
    path: '/publiczny',
    element: <PublicPlanPage />,
  },
]);
