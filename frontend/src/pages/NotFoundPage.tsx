import { Link } from 'react-router-dom';
import { Compass } from 'lucide-react';

import { EmptyState } from '@/components/ui/EmptyState';

export function NotFoundPage() {
  return (
    <div className="panel mx-auto max-w-[760px]">
      <EmptyState
        icon={Compass}
        title="Page not found"
        description="This address does not match a page in GCG Genesis. Check the link or return to the overview."
        action={
          <Link
            to="/"
            className="inline-flex h-8 items-center justify-center rounded-md border border-line bg-raised px-3 text-[12px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-canvas"
          >
            Back to overview
          </Link>
        }
      />
    </div>
  );
}
