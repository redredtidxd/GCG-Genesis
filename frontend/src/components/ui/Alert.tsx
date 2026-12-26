import type { ReactNode } from 'react';
import { AlertCircle, AlertTriangle, CheckCircle2, Info } from 'lucide-react';

import { cn } from '@/lib/cn';

type AlertVariant = 'error' | 'warning' | 'success' | 'info';

const STYLES: Record<AlertVariant, { box: string; icon: string; Icon: typeof Info }> = {
  error: { box: 'border-danger/25 bg-danger-soft text-danger-bright', icon: 'text-danger-bright', Icon: AlertCircle },
  warning: { box: 'border-warning/25 bg-warning-soft text-warning-bright', icon: 'text-warning-bright', Icon: AlertTriangle },
  success: { box: 'border-success/25 bg-success-soft text-success-bright', icon: 'text-success-bright', Icon: CheckCircle2 },
  info: { box: 'border-line bg-raised text-subtle', icon: 'text-muted', Icon: Info },
};

export function Alert({
  variant = 'info',
  children,
  className,
}: {
  variant?: AlertVariant;
  children: ReactNode;
  className?: string;
}) {
  const style = STYLES[variant];
  const Icon = style.Icon;
  return (
    <div
      role={variant === 'error' || variant === 'warning' ? 'alert' : 'status'}
      className={cn('flex items-start gap-2.5 rounded-md border px-3 py-2.5 text-[12.5px] leading-5', style.box, className)}
    >
      <Icon size={15} className={cn('mt-0.5 shrink-0', style.icon)} aria-hidden="true" />
      <div className="min-w-0">{children}</div>
    </div>
  );
}
