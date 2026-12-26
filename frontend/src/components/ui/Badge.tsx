import type { ReactNode } from 'react';

import { cn } from '@/lib/cn';
import type { ProjectStatus } from '@/lib/types';

type BadgeTone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'outline';

const TONES: Record<BadgeTone, string> = {
  neutral: 'border-line bg-raised text-subtle',
  accent: 'border-accent/25 bg-accent-soft text-accent-bright',
  success: 'border-success/25 bg-success-soft text-success-bright',
  warning: 'border-warning/25 bg-warning-soft text-warning-bright',
  danger: 'border-danger/25 bg-danger-soft text-danger-bright',
  outline: 'border-line bg-transparent text-muted',
};

export function Badge({
  tone = 'neutral',
  dot = false,
  className,
  children,
}: {
  tone?: BadgeTone;
  dot?: boolean;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 whitespace-nowrap rounded border px-1.5 py-0.5 font-mono text-[10px] font-medium uppercase leading-4 tracking-[0.07em]',
        TONES[tone],
        className,
      )}
    >
      {dot ? <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" /> : null}
      {children}
    </span>
  );
}

export function StatusBadge({ status }: { status: ProjectStatus }) {
  return (
    <Badge tone={status === 'active' ? 'success' : 'neutral'} dot>
      {status === 'active' ? 'Active' : 'Archived'}
    </Badge>
  );
}
