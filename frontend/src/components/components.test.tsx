/** Visual components rendered from snapshots recorded from the real backend. */
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import type { Snapshot } from '@/api/schemas';
import { fixtures } from '@/test/fakeBackend';

import { MemoryTable, PipelineRegisterList, RegisterTable } from './inspector/Inspector';
import { PipelineTimeline } from './pipeline/PipelineTimeline';
import { StageDiagram } from './pipeline/StageDiagram';

const at = (cycle: number): Snapshot => fixtures.history.snapshots[cycle]!;

describe('StageDiagram', () => {
  it('shows each stage occupant from the snapshot', () => {
    const { container } = render(<StageDiagram snapshot={at(3)} />);

    for (const view of at(3).stages) {
      const stage = container.querySelector(`[data-testid="stage-${view.stage}"]`);
      expect(stage).toHaveAttribute('data-kind', view.kind);
      if (view.kind === 'instruction' && view.text) expect(stage).toHaveTextContent(view.text);
    }
  });

  it('marks stalled stages and the held registers during a load-use stall', () => {
    const { container } = render(<StageDiagram snapshot={at(4)} />);

    expect(container.querySelector('[data-testid="stage-ID"]')).toHaveAttribute(
      'data-status',
      'stalled',
    );
    expect(screen.getByText('STALL: waits for x2')).toBeInTheDocument();
    expect(screen.getByText('PC and IF/ID do not change')).toBeInTheDocument();
    expect(screen.getByText('nop')).toBeInTheDocument();
    expect(screen.getByTestId('hazard-unit')).toHaveAttribute('data-active', 'true');
  });

  it('draws a forwarding arrow labelled with the forwarded value', () => {
    const forward = at(6).events.find((e) => e.type === 'forward');
    if (forward?.type !== 'forward') throw new Error('fixture cycle 6 has a forward event');
    const { container } = render(<StageDiagram snapshot={at(6)} />);

    const arrow = container.querySelector(`[data-path="${forward.path}"]`);
    expect(arrow).not.toBeNull();
    expect(arrow).toHaveTextContent(`x${forward.register} = ${forward.value}`);
    expect(arrow).toHaveTextContent(/forward from (MEM|WB) to EX/);
    expect(screen.getByTestId('forwarding-unit')).toHaveAttribute('data-active', 'true');
  });

  it('draws the main parts, and no forwarding unit when forwarding is off', () => {
    const { rerender } = render(<StageDiagram snapshot={at(3)} />);
    for (const part of [
      'PC',
      'Registers',
      'Control',
      'ALU',
      'Hazard detection unit',
      'Forwarding unit',
      'Branch predictor',
      'IF/ID',
      'ID/EX',
      'EX/MEM',
      'MEM/WB',
    ]) {
      expect(screen.getByText(part)).toBeInTheDocument();
    }

    rerender(<StageDiagram snapshot={at(3)} forwarding={false} />);
    expect(screen.queryByText('Forwarding unit')).toBeNull();
  });

  it('shows the value written back to the registers', () => {
    const write = at(5).events.find((e) => e.type === 'register_write');
    if (write?.type !== 'register_write') throw new Error('fixture cycle 5 writes a register');
    render(<StageDiagram snapshot={at(5)} />);

    expect(screen.getByText(`write back x${write.register} = ${write.new}`)).toBeInTheDocument();
  });

  it('shows the flush bracket, squashed stages and the misprediction', () => {
    const { container } = render(<StageDiagram snapshot={at(8)} />);

    expect(screen.getByTestId('flush-bracket')).toHaveTextContent(
      /FLUSH: next fetch from 0x0008 in cycle 9/,
    );
    expect(container.querySelectorAll('[data-status="squashed"]').length).toBeGreaterThan(0);
    expect(screen.getByText('prediction wrong')).toBeInTheDocument();
  });

  it('animates the lines in use, and replays the animation in the next cycle', () => {
    const { container, rerender } = render(<StageDiagram snapshot={at(3)} />);
    const before = container.querySelector('.signal-line');
    expect(before).not.toBeNull();

    rerender(<StageDiagram snapshot={at(4)} />);
    const next = container.querySelector('.signal-line');
    expect(next).not.toBe(before);

    rerender(<StageDiagram snapshot={at(4)} replay={1} />);
    expect(container.querySelector('.signal-line')).not.toBe(next);
  });

  it('has no forwarding arrows when nothing is forwarded', () => {
    render(<StageDiagram snapshot={at(1)} />);

    expect(screen.queryAllByTestId('forward-arrow')).toHaveLength(0);
    expect(screen.getByRole('img', { name: /Pipeline at cycle 1/ })).toBeInTheDocument();
  });
});

describe('PipelineTimeline', () => {
  it('renders instructions, ghost rows and stage cells', () => {
    render(
      <PipelineTimeline
        timeline={fixtures.timeline}
        currentCycle={16}
        lastCycle={16}
        onSelectCycle={vi.fn()}
      />,
    );

    const table = screen.getByRole('table', { name: 'Pipeline diagram' });
    expect(within(table).getAllByTestId('ghost-row')).toHaveLength(fixtures.timeline.ghosts.length);
    expect(within(table).getByText('ghost (flushed)')).toBeInTheDocument();
    expect(within(table).getByRole('button', { name: 'View cycle 16' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
  });

  it('selects a cycle from the header', async () => {
    const onSelect = vi.fn();
    render(
      <PipelineTimeline
        timeline={fixtures.timeline}
        currentCycle={16}
        lastCycle={16}
        onSelectCycle={onSelect}
      />,
    );

    await userEvent.click(screen.getByRole('button', { name: 'View cycle 4' }));

    expect(onSelect).toHaveBeenCalledWith(4);
  });

  it('asks for steps before the first cycle', () => {
    render(
      <PipelineTimeline
        timeline={fixtures.timeline}
        currentCycle={0}
        lastCycle={0}
        onSelectCycle={vi.fn()}
      />,
    );

    expect(screen.getByText(/start the diagram/)).toBeInTheDocument();
  });
});

describe('Inspector', () => {
  it('lists all 32 registers with decimal and hex values', () => {
    render(<RegisterTable snapshot={at(16)} />);

    const rows = screen.getAllByTestId(/^register-x\d+$/);
    expect(rows).toHaveLength(32);
    const x3 = screen.getByTestId('register-x3');
    const value = at(16).registers[3] ?? 0;
    expect(x3).toHaveTextContent(String(value));
    expect(x3).toHaveTextContent(`0x${value.toString(16).toUpperCase().padStart(8, '0')}`);
  });

  it('highlights registers written in the displayed cycle', () => {
    const write = at(5).events.find((e) => e.type === 'register_write');
    if (write?.type !== 'register_write') throw new Error('fixture cycle 5 writes a register');
    render(<RegisterTable snapshot={at(5)} />);

    expect(screen.getByTestId(`register-x${write.register}`)).toHaveAttribute(
      'data-changed',
      'true',
    );
    expect(screen.getByTestId('register-x0')).toHaveAttribute('data-changed', 'false');
  });

  it('shows data memory and highlights the stored word', () => {
    const store = at(15).events.find((e) => e.type === 'memory_write');
    if (store?.type !== 'memory_write') throw new Error('fixture cycle 15 stores');
    render(<MemoryTable snapshot={at(15)} />);

    expect(screen.getByTestId(`memory-${store.address}`)).toHaveAttribute('data-changed', 'true');
    expect(screen.getByTestId('memory-0')).toHaveTextContent('5');
  });

  it('lists the four pipeline registers', () => {
    render(<PipelineRegisterList snapshot={at(4)} />);

    for (const name of ['IF/ID', 'ID/EX', 'EX/MEM', 'MEM/WB']) {
      expect(screen.getByText(name)).toBeInTheDocument();
    }
    expect(screen.getByText('nop (stall)')).toBeInTheDocument();
  });
});
