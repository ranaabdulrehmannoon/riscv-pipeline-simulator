import { lazy, Suspense } from 'react';
import { Route, Routes } from 'react-router';

import { LoadingState } from '@/components/common/Feedback';
import { AppShell } from '@/components/layout/AppShell';
import { TooltipProvider } from '@/components/ui/tooltip';
import { DashboardPage } from '@/pages/DashboardPage';
import { NotFoundPage } from '@/pages/NotFoundPage';
import { SimulationProvider } from '@/state/simulation';
import { WorkspaceProvider } from '@/state/workspace';
import type { Workspace } from '@/state/workspaceModel';

// Heavier screens (CodeMirror, Recharts) are split into their own chunks.
const EditorPage = lazy(() =>
  import('@/pages/EditorPage').then((m) => ({ default: m.EditorPage })),
);
const SimulatorPage = lazy(() =>
  import('@/pages/SimulatorPage').then((m) => ({ default: m.SimulatorPage })),
);
const BranchLabPage = lazy(() =>
  import('@/pages/BranchLabPage').then((m) => ({ default: m.BranchLabPage })),
);
const AnalyticsPage = lazy(() =>
  import('@/pages/AnalyticsPage').then((m) => ({ default: m.AnalyticsPage })),
);
const ComparePage = lazy(() =>
  import('@/pages/ComparePage').then((m) => ({ default: m.ComparePage })),
);

export function AppRoutes() {
  return (
    <Suspense fallback={<LoadingState label="Loading…" className="mt-6" />}>
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/editor" element={<EditorPage />} />
        <Route path="/simulator" element={<SimulatorPage />} />
        <Route path="/branch-lab" element={<BranchLabPage />} />
        <Route path="/analytics" element={<AnalyticsPage />} />
        <Route path="/compare" element={<ComparePage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </Suspense>
  );
}

/** Application root without the router (tests wrap it in a MemoryRouter). */
export function App({ initialWorkspace }: { initialWorkspace?: Workspace }) {
  return (
    <TooltipProvider>
      <WorkspaceProvider {...(initialWorkspace ? { initial: initialWorkspace } : {})}>
        <SimulationProvider>
          <AppShell>
            <AppRoutes />
          </AppShell>
        </SimulationProvider>
      </WorkspaceProvider>
    </TooltipProvider>
  );
}
