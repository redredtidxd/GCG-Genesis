import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Info } from 'lucide-react';

/** Compact accessible help tooltip used next to options and parameters. */
export function InfoTip({
  text,
  article,
}: {
  text: string;
  article?: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <span className="relative inline-flex align-middle">
      <button
        type="button"
        aria-label={`Help: ${text}`}
        aria-expanded={open}
        onMouseEnter={() => setOpen(true)}
        onMouseLeave={() => setOpen(false)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onClick={(event) => {
          event.preventDefault();
          setOpen((current) => !current);
        }}
        className="inline-flex h-4 w-4 items-center justify-center rounded-full text-faint transition-colors hover:text-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        <Info size={12} aria-hidden="true" />
      </button>
      {open ? (
        <span
          role="tooltip"
          className="absolute left-1/2 top-[calc(100%+6px)] z-[70] w-64 -translate-x-1/2 rounded-md border border-line-strong bg-overlay px-3 py-2 text-left text-[11.5px] font-normal normal-case leading-5 tracking-normal text-subtle shadow-popover"
        >
          {text}
          {article ? (
            <>
              {' '}
              <Link
                to={`/help?article=${encodeURIComponent(article)}`}
                className="text-accent-bright underline decoration-[#3a4260] underline-offset-2 hover:text-ink"
              >
                Read more
              </Link>
            </>
          ) : null}
        </span>
      ) : null}
    </span>
  );
}
