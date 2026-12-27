import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  ChevronLeft,
  ChevronRight,
  Clock,
  ExternalLink,
  Lock,
  MousePointerClick,
  Play,
  Rocket,
  Sparkles,
} from 'lucide-react';

import { InteractiveGuide, buildGuideSteps } from '@/components/tutorial/InteractiveGuide';
import { TutorialVisual } from '@/components/tutorial/TutorialVisual';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { Skeleton } from '@/components/ui/Skeleton';
import { ApiError, tutorialApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import { formatDateTime } from '@/lib/format';
import {
  DIFFICULTY_LABELS,
  REQUIREMENT_LABELS,
  TUTORIAL_LESSONS,
  estimateReadingMinutes,
  getTutorialCategory,
  getTutorialLesson,
  type TutorialLesson,
} from '@/lib/tutorial';
import type { TutorialProgressResponse } from '@/lib/types';

function LessonSkeleton() {
  return (
    <div className="space-y-5" role="status" aria-label="Loading lesson">
      <Skeleton className="h-4 w-24" />
      <div className="space-y-3">
        <Skeleton className="h-3 w-32" />
        <Skeleton className="h-7 w-2/3" />
        <Skeleton className="h-4 w-full max-w-[620px]" />
      </div>
      <div className="grid grid-cols-12 gap-4">
        <div className="panel col-span-12 space-y-4 p-5 xl:col-span-8">
          <Skeleton className="h-4 w-1/3" />
          <Skeleton className="h-3 w-full" />
          <Skeleton className="h-3 w-5/6" />
          <Skeleton className="h-4 w-1/4" />
          <Skeleton className="h-3 w-full" />
        </div>
        <div className="panel col-span-12 space-y-3 p-5 xl:col-span-4">
          <Skeleton className="h-4 w-24" />
          <Skeleton className="h-8 w-full" />
        </div>
      </div>
    </div>
  );
}

function LessonSections({ lesson }: { lesson: TutorialLesson }) {
  return (
    <article className="panel divide-y divide-line overflow-hidden">
      {lesson.sections.map((section) => (
        <section key={section.heading} className="px-5 py-5 sm:px-6">
          <h2 className="text-[14px] font-medium leading-5 text-ink">{section.heading}</h2>
          {section.body ? (
            <div className="mt-2.5 space-y-2.5">
              {section.body.map((paragraph) => (
                <p key={paragraph} className="text-[13px] leading-6 text-subtle">
                  {paragraph}
                </p>
              ))}
            </div>
          ) : null}
          {section.steps ? (
            <ol className="mt-3 space-y-2.5">
              {section.steps.map((step, index) => (
                <li key={step} className="flex items-start gap-3 text-[13px] leading-6 text-subtle">
                  <span
                    className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-line bg-raised font-mono text-[10px] text-muted"
                    aria-hidden="true"
                  >
                    {index + 1}
                  </span>
                  <span>{step}</span>
                </li>
              ))}
            </ol>
          ) : null}
          {section.visual ? (
            <div className="mt-4">
              <TutorialVisual visual={section.visual} />
            </div>
          ) : null}
          {section.note ? (
            <Alert variant="info" className="mt-4">
              {section.note}
            </Alert>
          ) : null}
        </section>
      ))}
    </article>
  );
}

export function TutorialLessonPage() {
  const { lessonId } = useParams<{ lessonId: string }>();
  const lesson = getTutorialLesson(lessonId);
  const category = lesson ? getTutorialCategory(lesson.category) : null;

  const [progress, setProgress] = useState<TutorialProgressResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [updating, setUpdating] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [searchParams] = useSearchParams();
  const wantsGuide = searchParams.get('guide') === '1';
  const [guideOpen, setGuideOpen] = useState(false);
  const syncingRef = useRef(false);
  const guideSteps = useMemo(() => (lesson ? buildGuideSteps(lesson) : []), [lesson]);
  const guidePractice = useMemo(
    () => ({
      fields: guideSteps.reduce((total, step) => total + (step.inputs?.length ?? 0), 0),
      clicks: guideSteps.reduce((total, step) => total + (step.clickTarget ? 1 : 0), 0),
    }),
    [guideSteps],
  );

  useEffect(() => {
    if (lesson && lesson.status === 'available' && (wantsGuide || lesson.onboarding)) {
      setGuideOpen(true);
      return;
    }
    setGuideOpen(false);
  }, [lesson, wantsGuide]);

  useEffect(() => {
    if (!lesson) {
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    setActionError(null);
    tutorialApi
      .progress(controller.signal)
      .then((response) => {
        if (!controller.signal.aborted) {
          setProgress(response);
          setLoading(false);
        }
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        if (!controller.signal.aborted) {
          setError(
            caught instanceof ApiError
              ? caught.message
              : 'Tutorial progress could not be loaded. Try again.',
          );
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [lesson, reloadKey]);

  const completedItem = progress?.items.find((item) => item.lesson_id === lesson?.id);
  const requirementMet =
    lesson?.requirement !== undefined
      ? Boolean(progress?.requirements[lesson.requirement])
      : true;

  // Auto-complete only when the real workspace requirement is met.
  useEffect(() => {
    if (
      !lesson ||
      lesson.status !== 'available' ||
      !lesson.requirement ||
      !progress ||
      syncingRef.current ||
      completedItem ||
      !progress.requirements[lesson.requirement]
    ) {
      return;
    }
    syncingRef.current = true;
    setUpdating(true);
    tutorialApi
      .setLesson(lesson.id, true)
      .then((response) => {
        setProgress(response);
        setActionError(null);
      })
      .catch(() => {
        // Keep the loaded state. The explicit action shows any error.
      })
      .finally(() => {
        syncingRef.current = false;
        setUpdating(false);
      });
  }, [lesson, progress, completedItem]);

  const handleToggle = async (nextCompleted: boolean) => {
    if (!lesson) return;
    setUpdating(true);
    setActionError(null);
    try {
      const response = await tutorialApi.setLesson(lesson.id, nextCompleted);
      setProgress(response);
    } catch (caught) {
      setActionError(
        caught instanceof ApiError ? caught.message : 'Progress could not be saved. Try again.',
      );
    } finally {
      setUpdating(false);
    }
  };

  if (!lesson) {
    return (
      <div className="space-y-6">
        <Link
          to="/tutorial"
          className="inline-flex items-center gap-1.5 rounded px-0.5 py-0.5 text-[12.5px] text-muted transition-colors hover:text-ink"
        >
          <ArrowLeft size={14} aria-hidden="true" />
          Tutorial
        </Link>
        <div className="panel">
          <EmptyState
            icon={BookOpen}
            title="Lesson not found"
            description="This tutorial lesson does not exist. Browse the Tutorial to find a lesson and its interactive guide."
            action={
              <Link
                to="/tutorial"
                className="inline-flex h-8 items-center justify-center gap-1.5 rounded-md border border-line bg-raised px-3 text-[12px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay"
              >
                Back to Tutorial
              </Link>
            }
          />
        </div>
      </div>
    );
  }

  const lessonIndex = TUTORIAL_LESSONS.findIndex((item) => item.id === lesson.id);
  const previousLesson = lessonIndex > 0 ? TUTORIAL_LESSONS[lessonIndex - 1] : null;
  const nextLesson =
    lessonIndex >= 0 && lessonIndex < TUTORIAL_LESSONS.length - 1
      ? TUTORIAL_LESSONS[lessonIndex + 1]
      : null;
  const planned = lesson.status === 'planned';
  const completed = Boolean(completedItem);
  const lockedByRequirement = !planned && Boolean(lesson.requirement) && !requirementMet;

  return (
    <div className="space-y-6">
      <Link
        to="/tutorial"
        className="inline-flex items-center gap-1.5 rounded px-0.5 py-0.5 text-[12.5px] text-muted transition-colors hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        <ArrowLeft size={14} aria-hidden="true" />
        Tutorial
      </Link>

      {loading && !progress ? (
        <LessonSkeleton />
      ) : error && !progress ? (
        <ErrorState
          title="Tutorial progress could not be loaded"
          message={error}
          onRetry={() => setReloadKey((key) => key + 1)}
        />
      ) : (
        <>
          <header className="min-w-0">
            <p className="eyebrow">{category?.label}</p>
            <h1 className="mt-1.5 break-words text-[24px] font-semibold leading-[1.2] tracking-[-0.022em] text-ink">
              {lesson.title}
            </h1>
            <p className="mt-2 max-w-[760px] text-[13px] leading-5 text-muted">{lesson.summary}</p>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Badge tone="outline">{DIFFICULTY_LABELS[lesson.difficulty]}</Badge>
              <span className="inline-flex items-center gap-1.5 text-[11.5px] text-faint">
                <Clock size={13} aria-hidden="true" />
                {estimateReadingMinutes(lesson)} min read
              </span>
              {lesson.onboarding ? (
                <Badge tone="accent">
                  <Rocket size={10} aria-hidden="true" />
                  Start here
                </Badge>
              ) : null}
              {planned ? (
                <Badge tone="outline">Planned · Phase {lesson.phase}</Badge>
              ) : completed ? (
                <Badge tone="success">
                  <Check size={11} aria-hidden="true" />
                  Completed
                </Badge>
              ) : (
                <Badge tone="accent">Available</Badge>
              )}
              {!planned && guideSteps.length > 0 ? (
                <Badge tone="outline">
                  <Play size={10} aria-hidden="true" />
                  Interactive guide
                </Badge>
              ) : null}
              {!planned && guidePractice.fields > 0 ? (
                <Badge tone="success">
                  <MousePointerClick size={10} aria-hidden="true" />
                  {guidePractice.fields} practice {guidePractice.fields === 1 ? 'field' : 'fields'}
                </Badge>
              ) : null}
            </div>
          </header>

          {planned ? (
            <Alert variant="info">
              <strong className="font-medium text-ink">This feature is not enabled yet.</strong>{' '}
              This lesson describes the planned Phase {lesson.phase} design. It cannot be marked
              complete, and nothing described here runs in this build.
            </Alert>
          ) : lockedByRequirement && lesson.requirement ? (
            <Alert variant="warning">
              <strong className="font-medium text-ink">Workspace requirement not met.</strong>{' '}
              {REQUIREMENT_LABELS[lesson.requirement]} This lesson completes automatically when the
              requirement is met.
            </Alert>
          ) : null}

          <div className="grid grid-cols-12 gap-4">
            <div className="col-span-12 space-y-4 xl:col-span-8">
              {!planned && guideOpen ? (
                <InteractiveGuide
                  lesson={lesson}
                  steps={guideSteps}
                  onExit={() => setGuideOpen(false)}
                />
              ) : (
                <>
                  {!planned && guideSteps.length > 0 ? (
                    <section
                      className="panel flex flex-col gap-3 border-accent/30 bg-accent-soft/25 p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5"
                      aria-label="Interactive guided tutorial"
                    >
                      <div className="flex items-start gap-3">
                        <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-accent/40 bg-accent-soft text-accent-bright">
                          <Sparkles size={16} aria-hidden="true" />
                        </span>
                        <div>
                          <p className="text-[13px] font-medium text-ink">
                            {lesson.onboarding
                              ? 'Interactive onboarding: build your first model'
                              : 'Interactive guided mode'}
                          </p>
                          <p className="mt-0.5 max-w-xl text-[12px] leading-5 text-muted">
                            Step through the lesson with validated practice fields, pulsing click
                            targets that show exactly what to press in the app, visual maps, and
                            short text blocks. Jump to any step at any time.
                          </p>
                          <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[10px] uppercase tracking-[0.1em] text-faint">
                            <span>
                              {guideSteps.length} guided {guideSteps.length === 1 ? 'step' : 'steps'}
                            </span>
                            {guidePractice.fields > 0 ? (
                              <span className="text-success-bright">
                                {guidePractice.fields} practice{' '}
                                {guidePractice.fields === 1 ? 'field' : 'fields'}
                              </span>
                            ) : null}
                            {guidePractice.clicks > 0 ? (
                              <span className="text-accent-bright">
                                {guidePractice.clicks} click{' '}
                                {guidePractice.clicks === 1 ? 'target' : 'targets'}
                              </span>
                            ) : null}
                          </p>
                        </div>
                      </div>
                      <Button onClick={() => setGuideOpen(true)} className="shrink-0">
                        <Play size={14} aria-hidden="true" />
                        {lesson.onboarding ? 'Start guided onboarding' : 'Start interactive guide'}
                      </Button>
                    </section>
                  ) : null}
                  <LessonSections lesson={lesson} />
                </>
              )}

              <nav
                aria-label="Previous and next lessons"
                className="flex flex-col gap-3 sm:flex-row sm:items-stretch sm:justify-between"
              >
                {previousLesson ? (
                  <Link
                    to={`/tutorial/${previousLesson.id}`}
                    className="panel group flex min-w-0 flex-1 items-center gap-3 p-3.5 transition-colors hover:border-line-strong hover:bg-raised/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  >
                    <ChevronLeft
                      size={16}
                      className="shrink-0 text-faint transition-colors group-hover:text-ink"
                      aria-hidden="true"
                    />
                    <span className="min-w-0">
                      <span className="block font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">
                        Previous
                      </span>
                      <span className="mt-0.5 block truncate text-[12.5px] font-medium text-subtle transition-colors group-hover:text-ink">
                        {previousLesson.title}
                      </span>
                    </span>
                  </Link>
                ) : (
                  <span className="hidden flex-1 sm:block" />
                )}
                {nextLesson ? (
                  <Link
                    to={`/tutorial/${nextLesson.id}`}
                    className="panel group flex min-w-0 flex-1 items-center justify-end gap-3 p-3.5 text-right transition-colors hover:border-line-strong hover:bg-raised/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  >
                    <span className="min-w-0">
                      <span className="block font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">
                        Next
                      </span>
                      <span className="mt-0.5 block truncate text-[12.5px] font-medium text-subtle transition-colors group-hover:text-ink">
                        {nextLesson.title}
                      </span>
                    </span>
                    <ChevronRight
                      size={16}
                      className="shrink-0 text-faint transition-colors group-hover:text-ink"
                      aria-hidden="true"
                    />
                  </Link>
                ) : null}
              </nav>
            </div>

            <aside className="col-span-12 space-y-4 xl:col-span-4">
              <section className="panel overflow-hidden" aria-labelledby="lesson-progress-heading">
                <div className="flex h-[46px] items-center justify-between gap-3 border-b border-line px-5">
                  <h2 id="lesson-progress-heading" className="text-[13px] font-medium text-ink">
                    Lesson progress
                  </h2>
                  {completed && !planned ? (
                    <Badge tone="success">Completed</Badge>
                  ) : planned ? (
                    <Badge tone="outline">Locked</Badge>
                  ) : (
                    <Badge tone="outline">Incomplete</Badge>
                  )}
                </div>
                <div className="space-y-3 px-5 py-4">
                  {actionError ? <Alert variant="error">{actionError}</Alert> : null}

                  {planned ? (
                    <>
                      <p className="flex items-start gap-2.5 text-[12.5px] leading-5 text-muted">
                        <Lock size={14} className="mt-0.5 shrink-0 text-faint" aria-hidden="true" />
                        Planned for Phase {lesson.phase}. This lesson stays locked until the feature
                        exists and can be verified.
                      </p>
                      {lesson.appPath ? (
                        <Link
                          to={lesson.appPath}
                          className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line bg-raised px-3 text-[12px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay"
                        >
                          {lesson.appLabel ?? 'View module plan'}
                          <ArrowRight size={13} aria-hidden="true" />
                        </Link>
                      ) : null}
                    </>
                  ) : lesson.requirement ? (
                    <>
                      <div
                        className={cn(
                          'flex items-start gap-2.5 rounded-md border px-3 py-2.5 text-[12px] leading-5',
                          requirementMet
                            ? 'border-success/25 bg-success-soft text-success-bright'
                            : 'border-warning/25 bg-warning-soft text-warning-bright',
                        )}
                      >
                        {requirementMet ? (
                          <Check size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
                        ) : (
                          <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
                        )}
                        <span>
                          {requirementMet
                            ? 'Requirement met in this workspace. The lesson is verified and completes automatically.'
                            : REQUIREMENT_LABELS[lesson.requirement]}
                        </span>
                      </div>

                      {requirementMet ? (
                        <>
                          <p className="text-[11.5px] leading-5 text-faint">
                            Verified by real workspace data. It stays complete while the requirement
                            remains met and can be reviewed at any time.
                          </p>
                          {lesson.appPath ? (
                            <Link
                              to={lesson.appPath}
                              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line bg-raised px-3 text-[12px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay"
                            >
                              {lesson.appLabel ?? 'Open section'}
                              <ExternalLink size={12} aria-hidden="true" />
                            </Link>
                          ) : null}
                        </>
                      ) : (
                        <>
                          <Button
                            onClick={() => void handleToggle(true)}
                            loading={updating}
                            disabled
                            className="w-full"
                          >
                            <Lock size={13} aria-hidden="true" />
                            Mark as complete
                          </Button>
                          {lesson.appPath ? (
                            <Link
                              to={lesson.appPath}
                              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line bg-raised px-3 text-[12px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay"
                            >
                              {lesson.appLabel ?? 'Open section'}
                              <ArrowRight size={13} aria-hidden="true" />
                            </Link>
                          ) : null}
                        </>
                      )}
                    </>
                  ) : (
                    <>
                      {completed && completedItem ? (
                        <p className="text-[11.5px] leading-5 text-faint">
                          Completed {formatDateTime(completedItem.completed_at)}.
                        </p>
                      ) : (
                        <p className="text-[12.5px] leading-5 text-muted">
                          Mark this lesson complete after you finish reading it.
                        </p>
                      )}
                      {completed ? (
                        <Button
                          variant="secondary"
                          onClick={() => void handleToggle(false)}
                          loading={updating}
                        >
                          Mark as incomplete
                        </Button>
                      ) : (
                        <Button
                          onClick={() => void handleToggle(true)}
                          loading={updating}
                          className="w-full"
                        >
                          <Check size={14} aria-hidden="true" />
                          Mark as complete
                        </Button>
                      )}
                    </>
                  )}
                </div>
              </section>

              {!planned && lesson.appPath && !lesson.requirement ? (
                <section className="panel overflow-hidden" aria-labelledby="lesson-section-heading">
                  <div className="flex h-[46px] items-center border-b border-line px-5">
                    <h2 id="lesson-section-heading" className="text-[13px] font-medium text-ink">
                      Open in Genesis
                    </h2>
                  </div>
                  <div className="px-5 py-4">
                    <p className="text-[12px] leading-5 text-muted">
                      Open the module this lesson describes and try the steps.
                    </p>
                    <Link
                      to={lesson.appPath}
                      className="mt-3 inline-flex h-8 items-center gap-1.5 rounded-md border border-line bg-raised px-3 text-[12px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay"
                    >
                      {lesson.appLabel ?? 'Open section'}
                      <ExternalLink size={12} aria-hidden="true" />
                    </Link>
                  </div>
                </section>
              ) : null}

              <section className="panel overflow-hidden" aria-labelledby="lesson-related-heading">
                <div className="flex h-[46px] items-center border-b border-line px-5">
                  <h2 id="lesson-related-heading" className="text-[13px] font-medium text-ink">
                    More in {category?.label}
                  </h2>
                </div>
                <div className="divide-y divide-line">
                  {TUTORIAL_LESSONS.filter(
                    (item) => item.category === lesson.category && item.id !== lesson.id,
                  )
                    .slice(0, 4)
                    .map((item) => (
                      <Link
                        key={item.id}
                        to={`/tutorial/${item.id}`}
                        className="group flex items-center justify-between gap-3 px-5 py-2.5 text-[12.5px] text-subtle transition-colors hover:bg-raised/40 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
                      >
                        <span className="min-w-0 truncate">{item.title}</span>
                        {item.status === 'planned' ? (
                          <span className="shrink-0 font-mono text-[9.5px] uppercase tracking-[0.08em] text-faint">
                            Planned
                          </span>
                        ) : (
                          <ChevronRight
                            size={13}
                            className="shrink-0 text-faint"
                            aria-hidden="true"
                          />
                        )}
                      </Link>
                    ))}
                </div>
              </section>

              <Link
                to="/tutorial"
                className="inline-flex items-center gap-1.5 rounded px-0.5 py-0.5 text-[12px] text-muted transition-colors hover:text-ink"
              >
                <BookOpen size={13} aria-hidden="true" />
                Browse all lessons
              </Link>
            </aside>
          </div>
        </>
      )}
    </div>
  );
}
