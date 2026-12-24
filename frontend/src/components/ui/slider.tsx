import { Slider as SliderPrimitive } from 'radix-ui';

import { cn } from '@/lib/utils';

export function Slider({
  label,
  value,
  min,
  max,
  step = 1,
  onChange,
  onCommit,
  disabled,
  className,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  onChange: (value: number) => void;
  onCommit?: (value: number) => void;
  disabled?: boolean;
  className?: string;
}) {
  return (
    <SliderPrimitive.Root
      aria-label={label}
      className={cn('relative flex h-5 w-full touch-none items-center select-none', className)}
      value={[value]}
      min={min}
      max={Math.max(max, min)}
      step={step}
      disabled={disabled ?? false}
      onValueChange={(values) => {
        onChange(values[0] ?? min);
      }}
      onValueCommit={(values) => onCommit?.(values[0] ?? min)}
    >
      <SliderPrimitive.Track className="bg-background ring-border-strong relative h-1.5 grow overflow-hidden rounded-full ring-1">
        <SliderPrimitive.Range className="bg-primary absolute h-full" />
      </SliderPrimitive.Track>
      <SliderPrimitive.Thumb
        aria-label={label}
        className="border-primary bg-surface block size-4 rounded-full border-2 disabled:opacity-50"
      />
    </SliderPrimitive.Root>
  );
}
