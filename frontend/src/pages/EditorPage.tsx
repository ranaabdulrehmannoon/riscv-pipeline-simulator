import { CheckCircle2, ChevronDown, FileCode2, Play, ShieldCheck, Wand2 } from 'lucide-react';
import { DropdownMenu } from 'radix-ui';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router';

import { errorMessage } from '@/api/client';
import type { Diagnostic, Program } from '@/api/schemas';
import { simulationsApi } from '@/api/simulations';
import { ErrorBanner } from '@/components/common/Feedback';
import { AssemblyEditor, type AssemblyEditorHandle } from '@/components/editor/AssemblyEditor';
import { ConfigPanel } from '@/components/config/ConfigPanel';
import { PageHeader } from '@/components/layout/AppShell';
import { Button } from '@/components/ui/button';
import { Panel, PanelHeader } from '@/components/ui/panel';
import { EXAMPLES } from '@/lib/examples';
import { formatAssembly } from '@/lib/riscv';
import { useSimulation } from '@/state/hooks';
import { useWorkspace } from '@/state/hooks';
import { toConfigInput } from '@/state/workspaceModel';

/** Delay before the source is re-validated while typing. */
export const VALIDATE_DEBOUNCE_MS = 600;

type Validation =
  | { status: 'idle' }
  | { status: 'checking' }
  | { status: 'valid'; program: Program }
  | { status: 'invalid'; diagnostics: Diagnostic[] }
  | { status: 'error'; message: string };

export function EditorPage() {
  const workspace = useWorkspace();
  const simulation = useSimulation();
  const navigate = useNavigate();
  const editor = useRef<AssemblyEditorHandle>(null);
  const [validation, setValidation] = useState<Validation>({ status: 'idle' });
  const [runError, setRunError] = useState<string | null>(null);
  const requestId = useRef(0);

  const validate = useCallback(async (source: string) => {
    const id = ++requestId.current;
    setValidation({ status: 'checking' });
    try {
      const result = await simulationsApi.validate(source);
      if (id !== requestId.current) return;
      setValidation(
        result.valid && result.program
          ? { status: 'valid', program: result.program }
          : { status: 'invalid', diagnostics: result.diagnostics },
      );
    } catch (error) {
      if (id === requestId.current)
        setValidation({ status: 'error', message: errorMessage(error) });
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void validate(workspace.source);
    }, VALIDATE_DEBOUNCE_MS);
    return () => {
      window.clearTimeout(timer);
    };
  }, [workspace.source, validate]);

  const run = async () => {
    setRunError(null);
    const error = await simulation.start(workspace.source, toConfigInput(workspace.config));
    if (error === null) {
      void navigate('/simulator');
    } else if (error.code === 'assembly_error') {
      // Assembly errors from Run are shown inline, exactly like validation errors.
      setValidation({ status: 'invalid', diagnostics: error.diagnostics });
      simulation.clearError();
    } else {
      setRunError(error.message);
    }
  };

  const diagnostics = validation.status === 'invalid' ? validation.diagnostics : [];
  const creating = simulation.session.busy === 'create';

  return (
    <>
      <PageHeader
        title="Assembly Editor"
        description="Write your program here. You can use: add, sub, and, or, xor, slt, addi, lw, sw, beq, bne, blt, bge."
        actions={
          <>
            <DropdownMenu.Root>
              <DropdownMenu.Trigger asChild>
                <Button>
                  <FileCode2 aria-hidden /> Load example <ChevronDown aria-hidden />
                </Button>
              </DropdownMenu.Trigger>
              <DropdownMenu.Portal>
                <DropdownMenu.Content
                  align="end"
                  sideOffset={4}
                  className="border-border-strong bg-surface scrollbar-thin z-50 max-h-(--radix-dropdown-menu-content-available-height) w-80 overflow-y-auto rounded-md border p-1 shadow-xl"
                >
                  {EXAMPLES.map((example) => (
                    <DropdownMenu.Item
                      key={example.id}
                      onSelect={() => {
                        workspace.loadExample(example);
                      }}
                      className="data-[highlighted]:bg-primary/20 cursor-default rounded px-2.5 py-2 outline-none"
                    >
                      <p className="text-foreground text-sm">{example.title}</p>
                      <p className="text-muted text-xs">{example.summary}</p>
                    </DropdownMenu.Item>
                  ))}
                </DropdownMenu.Content>
              </DropdownMenu.Portal>
            </DropdownMenu.Root>
            <Button
              onClick={() => {
                workspace.setSource(formatAssembly(workspace.source));
              }}
            >
              <Wand2 aria-hidden /> Tidy up
            </Button>
            <Button onClick={() => void validate(workspace.source)}>
              <ShieldCheck aria-hidden /> Check
            </Button>
            <Button variant="primary" onClick={() => void run()} disabled={creating}>
              <Play aria-hidden /> {creating ? 'Starting…' : 'Run'}
            </Button>
          </>
        }
      />

      {runError ? (
        <div className="mb-4">
          <ErrorBanner
            title="Could not start the simulation"
            message={runError}
            onDismiss={() => {
              setRunError(null);
              simulation.clearError();
            }}
          />
        </div>
      ) : null}

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="flex min-w-0 flex-col gap-4">
          <Panel className="flex h-[calc(100svh-7.25rem)] min-h-[30rem] flex-col overflow-hidden">
            <PanelHeader
              title="Your program"
              description={
                workspace.exampleId
                  ? `Example: ${EXAMPLES.find((e) => e.id === workspace.exampleId)?.title ?? ''}`
                  : 'Your own code'
              }
              actions={<ValidationBadge validation={validation} />}
            />
            <div className="min-h-0 flex-1">
              <AssemblyEditor
                ref={editor}
                value={workspace.source}
                onChange={workspace.setSource}
                diagnostics={diagnostics}
              />
            </div>
          </Panel>
          <DiagnosticsPanel
            validation={validation}
            onSelect={(d) => editor.current?.focusLine(d.line, d.column)}
          />
        </div>
        <Panel>
          <PanelHeader title="Settings" description="Used when you press Run." />
          <div className="p-4">
            <ConfigPanel config={workspace.config} onChange={workspace.updateConfig} />
          </div>
        </Panel>
      </div>
    </>
  );
}

function ValidationBadge({ validation }: { validation: Validation }) {
  switch (validation.status) {
    case 'checking':
      return <span className="text-muted text-xs">Checking…</span>;
    case 'valid':
      return (
        <span className="text-success flex items-center gap-1 text-xs">
          <CheckCircle2 className="size-3.5" aria-hidden /> No errors ·{' '}
          {validation.program.instructions.length} instructions
        </span>
      );
    case 'invalid':
      return (
        <span className="text-danger text-xs">
          {validation.diagnostics.length} error{validation.diagnostics.length === 1 ? '' : 's'}
        </span>
      );
    case 'error':
      return <span className="text-danger text-xs">Check not possible</span>;
    case 'idle':
      return null;
  }
}

function DiagnosticsPanel({
  validation,
  onSelect,
}: {
  validation: Validation;
  onSelect: (diagnostic: Diagnostic) => void;
}) {
  if (validation.status === 'error') {
    return <ErrorBanner title="Could not check the program" message={validation.message} />;
  }
  if (validation.status !== 'invalid') return null;
  return (
    <Panel>
      <PanelHeader title="Errors" description="Click an error to go to that line." />
      <ul className="divide-border divide-y" aria-label="Assembly errors">
        {validation.diagnostics.map((d, index) => (
          <li key={`${d.line}-${d.column}-${index}`}>
            <button
              type="button"
              onClick={() => {
                onSelect(d);
              }}
              className="hover:bg-surface-raised flex w-full items-start gap-3 px-4 py-2.5 text-left"
            >
              <span className="text-danger w-20 shrink-0 font-mono text-xs">line {d.line}</span>
              <span className="text-foreground text-sm">{d.message}</span>
            </button>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
