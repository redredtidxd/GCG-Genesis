import type { ReactNode } from 'react';
import type { LucideIcon } from 'lucide-react';

import { cn } from '@/lib/cn';

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  compact = false,
  className,
}: {
  icon: LucideIcon;
  title: string;
  description: string;
  action?: ReactNode;
  compact?: boolean;
  className?: string;
}) {
  return (
    <div
      className={cn(
        'flex flex-col items-center px-6 text-center',
        compact ? 'py-9' : 'py-14',
        className,
      )}
    >
      <div
        className={cn(
          'flex items-center justify-center rounded-lg border border-line bg-raised text-faint',
          compact ? 'h-9 w-9' : 'h-11 w-11',
        )}
      >
        <Icon size={compact ? 17 : 20} strokeWidth={1.65} aria-hidden="true" />
      </div>
      <h3 className="mt-3.5 text-[13.5px] font-medium leading-5 text-ink">{title}</h3>
      <p className="mt-1.5 max-w-[420px] text-[12.5px] leading-5 text-muted">{description}</p>
      {action ? <div className="mt-5 flex flex-wrap items-center justify-center gap-2">{action}</div> : null}
    </div>
  );
}
