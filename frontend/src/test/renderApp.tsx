import { render } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';

import { App } from '@/App';
import type { Workspace } from '@/state/workspaceModel';

import { fixtures } from './fakeBackend';

/** The fixture program, so the fake backend's recorded responses match the editor content. */
export const fixtureWorkspace: Workspace = {
  source: fixtures.source,
  config: {
    forwarding: true,
    predictor: 'always_not_taken',
    initial_registers: {},
    initial_memory: { '0': 5 },
  },
  exampleId: null,
};

export function renderApp(route = '/', workspace: Workspace = fixtureWorkspace) {
  const user = userEvent.setup();
  const utils = render(
    <MemoryRouter initialEntries={[route]}>
      <App initialWorkspace={workspace} />
    </MemoryRouter>,
  );
  return { user, ...utils };
}
