import { Switch as SwitchPrimitive } from 'radix-ui';

import { cn } from '@/lib/utils';

export function Switch({
  label,
  checked,
  onChange,
  disabled,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <SwitchPrimitive.Root
      aria-label={label}
      checked={checked}
      onCheckedChange={onChange}
      disabled={disabled ?? false}
      className={cn(
        'border-border-strong bg-surface-sunken relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors',
        'data-[state=checked]:border-primary data-[state=checked]:bg-primary disabled:opacity-50',
      )}
    >
      <SwitchPrimitive.Thumb className="bg-muted data-[state=checked]:bg-on-accent block size-3.5 translate-x-0.5 rounded-full transition-transform data-[state=checked]:translate-x-[18px]" />
    </SwitchPrimitive.Root>
  );
}
