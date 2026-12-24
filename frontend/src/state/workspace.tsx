/**
 * Workspace provider. Persisted to localStorage as a per-browser convenience;
 * every read and write is guarded so blocked storage still works.
 */
import { useCallback, useMemo, useState, type ReactNode } from 'react';

import { WorkspaceContext, type WorkspaceContextValue } from './hooks';
import { configFromExample, loadWorkspace, saveWorkspace, type Workspace } from './workspaceModel';

export function WorkspaceProvider({
  children,
  initial,
}: {
  children: ReactNode;
  initial?: Workspace;
}) {
  const [workspace, setWorkspace] = useState<Workspace>(() => initial ?? loadWorkspace());

  const update = useCallback((next: (current: Workspace) => Workspace) => {
    setWorkspace((current) => {
      const value = next(current);
      saveWorkspace(value);
      return value;
    });
  }, []);

  const value = useMemo<WorkspaceContextValue>(
    () => ({
      ...workspace,
      setSource: (source) => {
        update((current) =>
          current.source === source ? current : { ...current, source, exampleId: null },
        );
      },
      updateConfig: (patch) => {
        update((current) => ({ ...current, config: { ...current.config, ...patch } }));
      },
      loadExample: (example) => {
        update(() => ({
          source: example.source,
          config: configFromExample(example),
          exampleId: example.id,
        }));
      },
    }),
    [workspace, update],
  );

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}
