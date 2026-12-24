/**
 * Register file, data memory and pipeline registers for the displayed cycle.
 * Changed values are highlighted from the cycle's own write events.
 */
import type { EventOf, Snapshot } from '@/api/schemas';
import { PredictorTable } from '@/components/prediction/PredictorTable';
import { Panel } from '@/components/ui/panel';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { hex32, humanize, toSigned32 } from '@/lib/format';
import { cn } from '@/lib/utils';

export function RegisterTable({ snapshot }: { snapshot: Snapshot }) {
  const writes = new Map(
    snapshot.events
      .filter((e): e is EventOf<'register_write'> => e.type === 'register_write' && !e.discarded)
      .map((e) => [e.register, e]),
  );
  return (
    <table className="w-full text-xs" aria-label="Registers">
      <thead className="text-subtle">
        <tr>
          <th className="px-3 py-1.5 text-left font-medium">Register</th>
          <th className="px-2 py-1.5 text-right font-medium">Decimal</th>
          <th className="px-3 py-1.5 text-right font-medium">Hex</th>
        </tr>
      </thead>
      <tbody className="font-mono">
        {snapshot.registers.map((value, index) => {
          const write = writes.get(index);
          return (
            <tr
              key={index}
              data-testid={`register-x${index}`}
              data-changed={write ? 'true' : 'false'}
              className={cn(
                'border-border/40 border-t',
                write && 'bg-primary/10 text-primary',
                !write && value === 0 && 'text-subtle',
              )}
              title={
                write
                  ? `Written in this cycle: ${toSigned32(write.old)} → ${toSigned32(write.new)}`
                  : undefined
              }
            >
              <td className="px-3 py-1">x{index}</td>
              <td className="px-2 py-1 text-right">{toSigned32(value)}</td>
              <td className="px-3 py-1 text-right">{hex32(value)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function MemoryTable({ snapshot }: { snapshot: Snapshot }) {
  const writes = new Set(
    snapshot.events.filter((e) => e.type === 'memory_write').map((e) => e.address),
  );
  const reads = new Set(
    snapshot.events.filter((e) => e.type === 'memory_read').map((e) => e.address),
  );
  const touched = [...writes].filter((a) => !snapshot.memory.some((w) => w.address === a));
  const rows = [...snapshot.memory, ...touched.map((address) => ({ address, value: 0 }))].sort(
    (a, b) => a.address - b.address,
  );

  if (rows.length === 0) {
    return <p className="text-muted px-3 py-4 text-xs">Every place in data memory is 0.</p>;
  }
  return (
    <table className="w-full text-xs" aria-label="Data memory">
      <thead className="text-subtle">
        <tr>
          <th className="px-3 py-1.5 text-left font-medium">Address</th>
          <th className="px-2 py-1.5 text-right font-medium">Decimal</th>
          <th className="px-3 py-1.5 text-right font-medium">Hex</th>
        </tr>
      </thead>
      <tbody className="font-mono">
        {rows.map(({ address, value }) => (
          <tr
            key={address}
            data-testid={`memory-${address}`}
            data-changed={writes.has(address) ? 'true' : 'false'}
            className={cn(
              'border-border/40 border-t',
              writes.has(address) && 'bg-primary/10 text-primary',
              reads.has(address) && !writes.has(address) && 'text-primary',
            )}
          >
            <td className="px-3 py-1">{hex32(address)}</td>
            <td className="px-2 py-1 text-right">{toSigned32(value)}</td>
            <td className="px-3 py-1 text-right">{hex32(value)}</td>
          </tr>
        ))}
      </tbody>
      <caption className="text-subtle caption-bottom px-3 py-2 text-left text-xs">
        Only values that are not 0. Highlighted: written or read in this cycle.
      </caption>
    </table>
  );
}

export function PipelineRegisterList({ snapshot }: { snapshot: Snapshot }) {
  const latches = [
    ['IF/ID', snapshot.pipeline_registers.if_id],
    ['ID/EX', snapshot.pipeline_registers.id_ex],
    ['EX/MEM', snapshot.pipeline_registers.ex_mem],
    ['MEM/WB', snapshot.pipeline_registers.mem_wb],
  ] as const;
  return (
    <div className="space-y-2 p-3">
      <p className="text-subtle text-xs">Values saved at the end of cycle {snapshot.cycle}.</p>
      {latches.map(([name, latch]) => (
        <div key={name} className="border-border rounded-md border px-3 py-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-foreground font-mono text-xs font-semibold">{name}</span>
            <span className="text-muted font-mono text-xs">
              {latch.kind === 'instruction'
                ? (latch.text ?? '')
                : latch.kind === 'bubble'
                  ? `nop (${latch.bubble_reason ?? ''})`
                  : 'empty'}
            </span>
          </div>
          {Object.keys(latch.fields).length > 0 ? (
            <dl className="mt-1.5 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 font-mono text-xs">
              {Object.entries(latch.fields).map(([field, value]) => (
                <div key={field} className="contents">
                  <dt className="text-subtle">{humanize(field)}</dt>
                  <dd className="text-foreground text-right">
                    {typeof value === 'number'
                      ? field.includes('pc') || field.includes('address') || field === 'alu_result'
                        ? `${hex32(value)} (${toSigned32(value)})`
                        : `${toSigned32(value)}`
                      : value === null
                        ? '—'
                        : String(value)}
                  </dd>
                </div>
              ))}
            </dl>
          ) : null}
        </div>
      ))}
    </div>
  );
}

export function InspectorPanel({ snapshot }: { snapshot: Snapshot }) {
  return (
    <Panel className="flex min-h-0 min-w-0 flex-col">
      <Tabs defaultValue="registers" className="flex min-h-0 flex-col">
        <TabsList aria-label="Registers and memory">
          <TabsTrigger value="registers">Registers</TabsTrigger>
          <TabsTrigger value="memory">Memory</TabsTrigger>
          <TabsTrigger value="latches">Pipeline registers</TabsTrigger>
          <TabsTrigger value="predictor">Predictor</TabsTrigger>
        </TabsList>
        <div className="scrollbar-thin max-h-[30rem] overflow-y-auto">
          <TabsContent value="registers">
            <RegisterTable snapshot={snapshot} />
          </TabsContent>
          <TabsContent value="memory">
            <MemoryTable snapshot={snapshot} />
          </TabsContent>
          <TabsContent value="latches">
            <PipelineRegisterList snapshot={snapshot} />
          </TabsContent>
          <TabsContent value="predictor">
            <PredictorTable predictor={snapshot.predictor} />
          </TabsContent>
        </div>
      </Tabs>
    </Panel>
  );
}
