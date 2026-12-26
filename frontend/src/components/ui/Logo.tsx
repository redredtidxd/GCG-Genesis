import { cn } from '@/lib/cn';

export function LogoMark({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      className={cn('shrink-0', className)}
    >
      <rect x="1" y="1" width="30" height="30" rx="7" fill="#151922" stroke="#343c4b" />
      <path
        d="M21.6 10.9A7.4 7.4 0 1 0 23.4 16.8H17"
        stroke="#9aa7fb"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path d="M16.9 16.8H23.4" stroke="#9aa7fb" strokeWidth="2.4" strokeLinecap="round" />
      <circle cx="23.5" cy="10.9" r="1.7" fill="#eaedf2" />
    </svg>
  );
}

export function Logo({ className }: { className?: string }) {
  return (
    <div className={cn('flex items-center gap-2.5', className)}>
      <LogoMark className="h-8 w-8" />
      <div className="min-w-0">
        <div className="flex items-baseline gap-1.5 leading-none">
          <span className="text-[15px] font-semibold tracking-[0.01em] text-ink">GCG</span>
          <span className="font-mono text-[12px] font-medium uppercase tracking-[0.16em] text-subtle">
            Genesis
          </span>
        </div>
        <p className="mt-1.5 font-mono text-[8.5px] uppercase leading-none tracking-[0.19em] text-faint">
          Build · Train · Evolve
        </p>
      </div>
    </div>
  );
}
