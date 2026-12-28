import { Route, Routes, useLocation } from 'react-router-dom';
import { AlertTriangle, Loader2, RotateCcw } from 'lucide-react';

import { AppShell } from '@/components/layout/AppShell';
import { Button } from '@/components/ui/Button';
import { LogoMark } from '@/components/ui/Logo';
import { useAuth } from '@/context/AuthContext';
import { AuthPage } from '@/features/auth/AuthPage';
import { ForcedCredentialChange } from '@/features/auth/ForcedCredentialChange';
import { AdminApp } from '@/features/admin/AdminApp';
import { CheckpointsPage } from '@/pages/CheckpointsPage';
import { ComputePage } from '@/pages/ComputePage';
import { HelpCenterPage } from '@/pages/HelpCenterPage';
import { GoogleDrivePage } from '@/pages/GoogleDrivePage';
import { LegalPage } from '@/pages/LegalPage';
import { SystemPage } from '@/pages/SystemPage';
import { TutorialPage } from '@/pages/TutorialPage';
import { TutorialLessonPage } from '@/pages/TutorialLessonPage';
import { ImportsPage } from '@/pages/ImportsPage';
import { UnexusProjectPage } from '@/pages/UnexusProjectPage';
import { DatasetDetailPage } from '@/pages/DatasetDetailPage';
import { DatasetsPage } from '@/pages/DatasetsPage';
import { DownloadPage } from '@/pages/DownloadPage';
import { ModelDetailPage } from '@/pages/ModelDetailPage';
import { ModelsPage } from '@/pages/ModelsPage';
import { NotFoundPage } from '@/pages/NotFoundPage';
import { NotificationsPage } from '@/pages/NotificationsPage';
import { OverviewPage } from '@/pages/OverviewPage';
import { ProjectDetailPage } from '@/pages/ProjectDetailPage';
import { ProjectsPage } from '@/pages/ProjectsPage';
import { SettingsPage } from '@/pages/SettingsPage';
import { TokenizerDetailPage } from '@/pages/TokenizerDetailPage';
import { TokenizersPage } from '@/pages/TokenizersPage';
import { TrainingPage } from '@/pages/TrainingPage';
import WorkersPage from '@/pages/WorkersPage';
import SchedulerPage from '@/pages/SchedulerPage';
import ExperimentsPage from '@/pages/ExperimentsPage';
import EvaluationsPage from '@/pages/EvaluationsPage';

function BootScreen() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-canvas px-6 text-center">
      <LogoMark className="h-10 w-10" />
      <p className="mt-4 font-mono text-[10px] font-medium uppercase tracking-[0.2em] text-faint">
        GCG Genesis
      </p>
      <p className="mt-5 flex items-center gap-2 text-[12.5px] text-muted" role="status">
        <Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
        Loading workspace…
      </p>
    </div>
  );
}

function BootErrorScreen({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <main className="flex min-h-screen items-center justify-center bg-canvas px-5 py-10">
      <div className="w-full max-w-[460px]">
        <LogoMark className="h-9 w-9" />
        <p className="eyebrow mt-6">Connection problem</p>
        <h1 className="mt-2 text-[22px] font-semibold leading-tight tracking-[-0.02em] text-ink">
          Cannot reach the GCG Genesis API
        </h1>
        <p className="mt-2.5 text-[13px] leading-5 text-muted">{message}</p>
        <div className="mt-5 flex items-start gap-2.5 rounded-md border border-line bg-surface px-3.5 py-3 text-[12px] leading-5 text-muted">
          <AlertTriangle size={15} className="mt-0.5 shrink-0 text-warning" aria-hidden="true" />
          <p>
            Check that the API is running and reachable from this browser. No local workspace data
            was changed.
          </p>
        </div>
        <Button className="mt-5" onClick={onRetry}>
          <RotateCcw size={14} aria-hidden="true" />
          Try again
        </Button>
      </div>
    </main>
  );
}

function UserApp() {
  const { status, bootError, retry, forceCredentialChange } = useAuth();

  if (status === 'loading' && !bootError) {
    return <BootScreen />;
  }
  if (bootError) {
    return <BootErrorScreen message={bootError} onRetry={retry} />;
  }
  if (status === 'unauthenticated') {
    return <AuthPage />;
  }
  if (forceCredentialChange) {
    return <ForcedCredentialChange />;
  }

  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route path="/" element={<OverviewPage />} />
        <Route path="/projects" element={<ProjectsPage />} />
        <Route path="/projects/:projectId" element={<ProjectDetailPage />} />
        <Route path="/model-studio" element={<ModelsPage />} />
        <Route path="/model-studio/:modelId" element={<ModelDetailPage />} />
        <Route path="/datasets" element={<DatasetsPage />} />
        <Route path="/datasets/:datasetId" element={<DatasetDetailPage />} />
        <Route path="/tokenizers" element={<TokenizersPage />} />
        <Route path="/tokenizers/:tokenizerId" element={<TokenizerDetailPage />} />
        <Route path="/training" element={<TrainingPage />} />
        <Route path="/imports" element={<ImportsPage />} />
        <Route path="/google-drive" element={<GoogleDrivePage />} />
        <Route path="/unexus" element={<UnexusProjectPage />} />
        <Route path="/workers" element={<WorkersPage />} />
        <Route path="/download" element={<DownloadPage />} />
        <Route path="/scheduler" element={<SchedulerPage />} />
        <Route path="/evaluations" element={<EvaluationsPage />} />
        <Route path="/experiments" element={<ExperimentsPage />} />
        <Route path="/checkpoints" element={<CheckpointsPage />} />
        <Route path="/compute" element={<ComputePage />} />
        <Route path="/system" element={<SystemPage />} />
        <Route path="/onboarding" element={<SystemPage />} />
        <Route path="/help" element={<HelpCenterPage />} />
        <Route path="/notifications" element={<NotificationsPage />} />
        <Route path="/tutorial" element={<TutorialPage />} />
        <Route path="/tutorial/:lessonId" element={<TutorialLessonPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  const location = useLocation();
  if (location.pathname === '/privacy') {
    return <LegalPage kind="privacy" />;
  }
  if (location.pathname === '/terms') {
    return <LegalPage kind="terms" />;
  }
  if (location.pathname === '/admin' || location.pathname.startsWith('/admin/')) {
    return <AdminApp />;
  }
  return <UserApp />;
}
