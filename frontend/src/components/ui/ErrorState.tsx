import { AlertTriangle, RotateCcw } from 'lucide-react';

import { Button } from '@/components/ui/Button';
import { cn } from '@/lib/cn';

export function ErrorState({
  title,
  message,
  onRetry,
  className,
}: {
  title: string;
  message: string;
  onRetry?: () => void;
  className?: string;
}) {
  return (
    <div
      role="alert"
      className={cn('panel flex flex-col items-center px-6 py-12 text-center', className)}
    >
      <div className="flex h-11 w-11 items-center justify-center rounded-lg border border-danger/25 bg-danger-soft text-danger-bright">
        <AlertTriangle size={20} strokeWidth={1.7} aria-hidden="true" />
      </div>
      <h2 className="mt-4 text-[14px] font-medium text-ink">{title}</h2>
      <p className="mt-1.5 max-w-[460px] text-[12.5px] leading-5 text-muted">{message}</p>
      {onRetry ? (
        <Button variant="secondary" size="sm" className="mt-5" onClick={onRetry}>
          <RotateCcw size={14} aria-hidden="true" />
          Try again
        </Button>
      ) : null}
    </div>
  );
}
