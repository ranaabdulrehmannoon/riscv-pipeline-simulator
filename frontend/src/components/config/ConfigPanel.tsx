/** Simulation configuration form (values are validated again by the backend). */
import { useState, type ReactNode } from 'react';

import { Select } from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import {
  ADDRESS_KEY,
  PREDICTOR_OPTIONS,
  REGISTER_KEY,
  formatAssignments,
  parseAssignments,
} from '@/lib/config';
import { cn } from '@/lib/utils';
import type { WorkspaceConfig } from '@/state/workspaceModel';

function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <div className="space-y-1.5">
      <p className="text-muted text-xs font-medium">{label}</p>
      {children}
      {hint ? <p className="text-subtle text-xs">{hint}</p> : null}
    </div>
  );
}

function AssignmentInput({
  label,
  placeholder,
  values,
  keyPattern,
  onChange,
}: {
  label: string;
  placeholder: string;
  values: Record<string, number>;
  keyPattern: RegExp;
  onChange: (values: Record<string, number>) => void;
}) {
  const [text, setText] = useState(() => formatAssignments(values));
  const [error, setError] = useState<string | null>(null);
  // Show the new values when they change from outside, for example a loaded example.
  const [shownValues, setShownValues] = useState(values);
  if (values !== shownValues) {
    setShownValues(values);
    setText(formatAssignments(values));
    setError(null);
  }
  return (
    <Field label={label}>
      <textarea
        aria-label={label}
        value={text}
        placeholder={placeholder}
        rows={3}
        onChange={(event) => {
          setText(event.target.value);
        }}
        onBlur={() => {
          const parsed = parseAssignments(text, keyPattern);
          setError(parsed.error);
          if (parsed.error === null) onChange(parsed.values);
        }}
        className={cn(
          'border-border-strong bg-surface text-foreground w-full resize-y rounded-md border px-2.5 py-1.5 font-mono text-xs',
          error && 'border-danger',
        )}
      />
      {error ? <p className="text-danger text-xs">{error}</p> : null}
    </Field>
  );
}

export function ConfigPanel({
  config,
  onChange,
  disabled,
}: {
  config: WorkspaceConfig;
  onChange: (patch: Partial<WorkspaceConfig>) => void;
  disabled?: boolean;
}) {
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="text-foreground text-sm font-medium">Forwarding</p>
          <p className="text-subtle text-xs">
            Send a result straight to EX, without waiting for WB.
          </p>
        </div>
        <Switch
          label="Forwarding"
          checked={config.forwarding}
          disabled={disabled ?? false}
          onChange={(forwarding) => {
            onChange({ forwarding });
          }}
        />
      </div>

      <Field label="Branch predictor" hint="Guesses if a branch is taken or not taken.">
        <Select
          label="Branch predictor"
          value={config.predictor}
          options={PREDICTOR_OPTIONS}
          disabled={disabled ?? false}
          onChange={(predictor) => {
            onChange({ predictor });
          }}
        />
      </Field>

      <AssignmentInput
        label="Initial registers"
        placeholder={'x1 = 5\nx2 = -3'}
        values={config.initial_registers}
        keyPattern={REGISTER_KEY}
        onChange={(initial_registers) => {
          onChange({ initial_registers });
        }}
      />
      <AssignmentInput
        label="Initial data memory"
        placeholder={'0x0 = 21\n4 = 7'}
        values={config.initial_memory}
        keyPattern={ADDRESS_KEY}
        onChange={(initial_memory) => {
          onChange({ initial_memory });
        }}
      />
    </div>
  );
}
