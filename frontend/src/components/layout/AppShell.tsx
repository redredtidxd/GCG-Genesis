import { useEffect, useState } from 'react';
import { Link, Outlet, useLocation } from 'react-router-dom';
import { ArrowRight, Sparkles } from 'lucide-react';

import { Sidebar, type ApiStatus } from '@/components/layout/Sidebar';
import { Topbar } from '@/components/layout/Topbar';
import { systemApi } from '@/lib/api';

export function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [apiStatus, setApiStatus] = useState<ApiStatus>('checking');
  const location = useLocation();
  const [setupComplete, setSetupComplete] = useState(
    () => window.localStorage.getItem('genesis.setup.v09.complete') === 'true',
  );

  useEffect(() => {
    setMobileOpen(false);
    setSetupComplete(window.localStorage.getItem('genesis.setup.v09.complete') === 'true');
  }, [location.pathname]);

  useEffect(() => {
    if (!mobileOpen) {
      return;
    }
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMobileOpen(false);
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
      document.body.style.overflow = previousOverflow;
    };
  }, [mobileOpen]);

  useEffect(() => {
    let active = true;

    const checkHealth = async () => {
      try {
        const health = await systemApi.health();
        if (active) {
          setApiStatus(health.status === 'ok' ? 'online' : 'offline');
        }
      } catch {
        if (active) {
          setApiStatus('offline');
        }
      }
    };

    void checkHealth();
    const timer = window.setInterval(() => void checkHealth(), 45_000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  return (
    <div className="min-h-screen bg-canvas">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[80] focus:rounded-md focus:bg-accent focus:px-3 focus:py-2 focus:text-[13px] focus:font-semibold focus:text-accent-ink"
      >
        Skip to main content
      </a>

      <Sidebar mobileOpen={mobileOpen} onClose={() => setMobileOpen(false)} apiStatus={apiStatus} />

      <div className="min-h-screen lg:pl-[252px]">
        <Topbar onOpenMenu={() => setMobileOpen(true)} />
        {!setupComplete && location.pathname !== '/onboarding' && location.pathname !== '/system' ? (
          <div className="border-b border-accent/20 bg-accent-soft/40">
            <div className="mx-auto flex w-full max-w-[1480px] flex-wrap items-center justify-between gap-2 px-5 py-2.5 sm:px-7 lg:px-8">
              <p className="flex items-center gap-2 text-[12px] text-subtle">
                <Sparkles size={14} className="text-accent" aria-hidden="true" />
                First access: review your device, connected compute, and setup checks in Setup &amp; System.
              </p>
              <Link
                to="/onboarding"
                className="inline-flex items-center gap-1 rounded text-[12px] font-medium text-accent-bright hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                Open setup checklist
                <ArrowRight size={12} aria-hidden="true" />
              </Link>
            </div>
          </div>
        ) : null}
        <main
          id="main-content"
          className="mx-auto w-full max-w-[1480px] px-5 py-6 sm:px-7 lg:px-8 lg:py-7"
        >
          <Outlet />
        </main>
      </div>
    </div>
  );
}
