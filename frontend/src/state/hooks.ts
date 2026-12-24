/** Context objects and their hooks (kept apart from the provider components). */
import { createContext, useContext } from 'react';

import type { ApiError } from '@/api/client';
import type { Snapshot } from '@/api/schemas';
import type { ConfigInput } from '@/api/simulations';
import type { ExampleProgram } from '@/lib/examples';

import type { SimulationSession } from './simulationReducer';
import type { Workspace, WorkspaceConfig } from './workspaceModel';

export interface WorkspaceContextValue extends Workspace {
  setSource: (source: string) => void;
  updateConfig: (patch: Partial<WorkspaceConfig>) => void;
  loadExample: (example: ExampleProgram) => void;
}

export interface SimulationActions {
  /** Create a simulation; resolves to the error, or `null` on success. */
  start: (source: string, config: ConfigInput) => Promise<ApiError | null>;
  stepCycle: () => Promise<void>;
  stepInstruction: () => Promise<void>;
  runToEnd: () => Promise<void>;
  play: () => void;
  pause: () => void;
  reset: () => Promise<void>;
  rewind: () => Promise<void>;
  viewCycle: (cycle: number | null) => Promise<void>;
  setSpeed: (speedMs: number) => void;
  clearError: () => void;
  close: () => Promise<void>;
}

export interface SimulationContextValue extends SimulationActions {
  session: SimulationSession;
  displayedCycle: number | null;
  displayedSnapshot: Snapshot | null;
  isHistory: boolean;
}

export const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);
export const SimulationContext = createContext<SimulationContextValue | null>(null);

export function useWorkspace(): WorkspaceContextValue {
  const context = useContext(WorkspaceContext);
  if (context === null) throw new Error('useWorkspace must be used inside WorkspaceProvider');
  return context;
}

export function useSimulation(): SimulationContextValue {
  const context = useContext(SimulationContext);
  if (context === null) throw new Error('useSimulation must be used inside SimulationProvider');
  return context;
}
