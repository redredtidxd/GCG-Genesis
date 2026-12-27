import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  BookOpen,
  Check,
  Circle,
  Clock,
  Cloud,
  Compass,
  Database,
  FlaskConical,
  Lock,
  Play,
  Search,
  SearchX,
  Sparkles,
  Workflow,
  type LucideIcon,
} from 'lucide-react';

import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { PageHeader } from '@/components/ui/PageHeader';
import { Skeleton } from '@/components/ui/Skeleton';
import { ApiError, tutorialApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import {
  AVAILABLE_LESSON_COUNT,
  DIFFICULTY_LABELS,
  LEARNING_PATH,
  PLANNED_LESSON_COUNT,
  REQUIREMENT_SHORT_LABELS,
  TUTORIAL_CATEGORIES,
  TUTORIAL_LESSONS,
  estimateReadingMinutes,
  getTutorialCategory,
  getTutorialLesson,
  searchTutorialLessons,
  sortLessonsByCategory,
  type TutorialCategoryId,
  type TutorialDifficulty,
  type TutorialLesson,
} from '@/lib/tutorial';
import type {
  TutorialProgressResponse,
  TutorialRequirementKey,
} from '@/lib/types';

const CATEGORY_ICONS: Record<TutorialCategoryId, LucideIcon> = {
  'getting-started': Compass,
  'model-development': BookOpen,
  datasets: Database,
  training: Workflow,
  compute: FlaskConical,
  integrations: Cloud,
  'experiments-checkpoints': FlaskConical,
};

type DifficultyFilter = 'all' | TutorialDifficulty;
type StatusFilter = 'all' | 'available' | 'planned';
type CategoryFilter = 'all' | TutorialCategoryId;

const DIFFICULTY_FILTERS: TutorialDifficulty[] = ['beginner', 'intermediate', 'advanced'];

function ListSkeleton() {
  return (
    <div className="grid gap-3 md:grid-cols-2" role="status" aria-label="Loading tutorial lessons">
      {[0, 1, 2, 3].map((item) => (
        <div key={item} className="panel space-y-3 p-5">
          <Skeleton className="h-3 w-24" />
          <Skeleton className="h-4 w-2/3" />
          <Skeleton className="h-3 w-full" />
          <Skeleton className="h-3 w-4/5" />
        </div>
      ))}
    </div>
  );
}

function LessonCard({
  lesson,
  completed,
  requirementMet,
}: {
  lesson: TutorialLesson;
  completed: boolean;
  requirementMet: boolean;
}) {
  const category = getTutorialCategory(lesson.category);
  const planned = lesson.status === 'planned';
  const locked = !planned && Boolean(lesson.requirement) && !requirementMet;

  return (
    <Link
      to={`/tutorial/${lesson.id}`}
      className="panel group flex flex-col p-5 transition-colors hover:border-line-strong hover:bg-raised/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-[10px] font-medium uppercase tracking-[0.12em] text-faint">
          {category.label}
        </span>
        <Badge tone="outline">{DIFFICULTY_LABELS[lesson.difficulty]}</Badge>
        {planned ? (
          <Badge tone="outline">Planned · Phase {lesson.phase}</Badge>
        ) : locked ? (
          <Badge tone="warning">Requirement</Badge>
        ) : null}
        {lesson.guide && lesson.guide.length > 0 ? (
          <Badge tone="accent">
            <Play size={10} aria-hidden="true" />
            Interactive
          </Badge>
        ) : null}
        {completed && !planned ? (
          <Badge tone="success">
            <Check size={11} aria-hidden="true" />
            Completed
          </Badge>
        ) : null}
      </div>

      <h3 className="mt-2.5 text-[14px] font-medium leading-5 text-ink transition-colors group-hover:text-accent-bright">
        {lesson.title}
      </h3>
      <p className="mt-1.5 flex-1 text-[12.5px] leading-5 text-muted">{lesson.summary}</p>

      <div className="mt-4 flex items-center justify-between gap-3 border-t border-line pt-3 text-[11.5px] text-faint">
        <span className="inline-flex items-center gap-1.5">
          <Clock size={13} aria-hidden="true" />
          {estimateReadingMinutes(lesson)} min read
        </span>
        <span className="inline-flex items-center gap-1 text-muted transition-colors group-hover:text-accent-bright">
          {planned ? 'Read the plan' : locked ? 'View requirement' : 'Open lesson'}
          <ArrowRight size={13} aria-hidden="true" />
        </span>
      </div>
    </Link>
  );
}

export function TutorialPage() {
  const [progress, setProgress] = useState<TutorialProgressResponse | null>(null);
  const [loadingProgress, setLoadingProgress] = useState(true);
  const [progressError, setProgressError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const syncingRef = useRef(false);

  const [searchInput, setSearchInput] = useState('');
  const [query, setQuery] = useState('');
  const [categoryFilter, setCategoryFilter] = useState<CategoryFilter>('all');
  const [difficultyFilter, setDifficultyFilter] = useState<DifficultyFilter>('all');
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');

  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(searchInput.trim()), 200);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    const controller = new AbortController();
    setLoadingProgress(true);
    setProgressError(null);
    tutorialApi
      .progress(controller.signal)
      .then((response) => {
        if (!controller.signal.aborted) {
          setProgress(response);
          setLoadingProgress(false);
        }
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        if (!controller.signal.aborted) {
          setProgressError(
            caught instanceof ApiError
              ? caught.message
              : 'Tutorial progress could not be loaded. Try again.',
          );
          setLoadingProgress(false);
        }
      });
    return () => controller.abort();
  }, [reloadKey]);

  // Auto-complete only lessons whose real workspace requirement is met.
  useEffect(() => {
    if (!progress || syncingRef.current) {
      return;
    }
    const completedIds = new Set(progress.items.map((item) => item.lesson_id));
    const ready = TUTORIAL_LESSONS.filter(
      (lesson) =>
        lesson.status === 'available' &&
        lesson.requirement &&
        progress.requirements[lesson.requirement as TutorialRequirementKey] &&
        !completedIds.has(lesson.id),
    );
    if (ready.length === 0) {
      return;
    }
    syncingRef.current = true;
    void (async () => {
      let latest: TutorialProgressResponse | null = null;
      try {
        for (const lesson of ready) {
          latest = await tutorialApi.setLesson(lesson.id, true);
        }
        if (latest) {
          setProgress(latest);
        }
      } catch {
        // The workspace state can change between read and write. Keep the loaded state.
      } finally {
        syncingRef.current = false;
      }
    })();
  }, [progress]);

  const completedIds = useMemo(
    () => new Set(progress?.items.map((item) => item.lesson_id) ?? []),
    [progress],
  );

  const availableCompleted = TUTORIAL_LESSONS.filter(
    (lesson) => lesson.status === 'available' && completedIds.has(lesson.id),
  ).length;
  const progressPercent =
    AVAILABLE_LESSON_COUNT === 0 ? 0 : Math.round((availableCompleted / AVAILABLE_LESSON_COUNT) * 100);

  const filteredLessons = useMemo(() => {
    let result = searchTutorialLessons(TUTORIAL_LESSONS, query);
    if (categoryFilter !== 'all') {
      result = result.filter((lesson) => lesson.category === categoryFilter);
    }
    if (difficultyFilter !== 'all') {
      result = result.filter((lesson) => lesson.difficulty === difficultyFilter);
    }
    if (statusFilter !== 'all') {
      result = result.filter((lesson) => lesson.status === statusFilter);
    }
    return sortLessonsByCategory(result);
  }, [query, categoryFilter, difficultyFilter, statusFilter]);

  const clearFilters = () => {
    setSearchInput('');
    setQuery('');
    setCategoryFilter('all');
    setDifficultyFilter('all');
    setStatusFilter('all');
  };

  const nextLesson = useMemo(() => {
    const firstAvailable = TUTORIAL_LESSONS.find(
      (lesson) => lesson.status === 'available' && !completedIds.has(lesson.id),
    );
    if (firstAvailable) {
      return firstAvailable;
    }
    const firstRequirementLesson = TUTORIAL_LESSONS.find(
      (lesson) =>
        lesson.status === 'available' &&
        lesson.requirement &&
        !progress?.requirements[lesson.requirement as TutorialRequirementKey],
    );
    return firstRequirementLesson ?? TUTORIAL_LESSONS[0];
  }, [completedIds, progress]);

  const groupedByCategory = categoryFilter === 'all';

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Learn"
        title="Tutorial"
        description="Practical lessons for GCG Genesis, from the first project to real model training. Lessons marked Planned describe features that are not enabled in this build."
        actions={
          nextLesson ? (
            <Link
              to={`/tutorial/${nextLesson.id}`}
              className="inline-flex h-9 items-center justify-center gap-1.5 rounded-md bg-accent px-3.5 text-[13px] font-medium text-accent-ink transition-colors hover:bg-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-canvas"
            >
              {availableCompleted === 0 ? 'Start learning' : 'Continue learning'}
              <ArrowRight size={14} aria-hidden="true" />
            </Link>
          ) : undefined
        }
      />

      {progressError ? (
        <ErrorState
          title="Tutorial progress could not be loaded"
          message={progressError}
          onRetry={() => setReloadKey((key) => key + 1)}
        />
      ) : (
        <>
          <section className="panel grid md:grid-cols-[232px_minmax(0,1fr)]" aria-labelledby="tutorial-progress-heading">
            <div className="border-b border-line p-5 md:border-b-0 md:border-r">
              <h2 id="tutorial-progress-heading" className="text-[13px] font-medium text-ink">
                Your progress
              </h2>
              <p className="mt-1.5 text-[12px] leading-5 text-muted">
                Saved to this workspace owner account. Practical lessons complete only when their
                real workspace requirement is met.
              </p>
            </div>
            <div className="p-5">
              {loadingProgress || !progress ? (
                <div className="space-y-3" role="status" aria-label="Loading tutorial progress">
                  <Skeleton className="h-4 w-48" />
                  <Skeleton className="h-2 w-full" />
                  <Skeleton className="h-3 w-64" />
                </div>
              ) : (
                <>
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <p className="font-mono text-[12.5px] text-subtle">
                      {availableCompleted} of {AVAILABLE_LESSON_COUNT} available lessons complete
                    </p>
                    <span className="font-mono text-[11px] text-faint">{progressPercent}%</span>
                  </div>
                  <div
                    className="mt-3 h-2 overflow-hidden rounded-full border border-line bg-canvas"
                    role="progressbar"
                    aria-label="Available tutorial lessons completed"
                    aria-valuemin={0}
                    aria-valuemax={AVAILABLE_LESSON_COUNT}
                    aria-valuenow={availableCompleted}
                  >
                    <div
                      className="h-full rounded-full bg-accent transition-[width] duration-300 motion-reduce:transition-none"
                      style={{ width: `${progressPercent}%` }}
                    />
                  </div>
                  <p className="mt-3 text-[11.5px] leading-5 text-faint">
                    {PLANNED_LESSON_COUNT} planned lessons stay locked until their feature exists
                    in Genesis. They never count as completed.
                  </p>
                </>
              )}
            </div>
          </section>

          <section
            className="panel flex flex-col gap-4 border-accent/30 bg-accent-soft/25 p-5 lg:flex-row lg:items-center lg:justify-between"
            aria-labelledby="featured-guide-heading"
          >
            <div className="flex items-start gap-3.5">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-accent/40 bg-accent-soft text-accent-bright">
                <Sparkles size={18} aria-hidden="true" />
              </span>
              <div>
                <p className="eyebrow">Featured interactive tutorial</p>
                <h2
                  id="featured-guide-heading"
                  className="mt-1 text-[15px] font-semibold tracking-[-0.01em] text-ink"
                >
                  Connect Your Computer to Genesis
                </h2>
                <p className="mt-1 max-w-2xl text-[12.5px] leading-5 text-muted">
                  Step through installing Genesis Compute Agent on your own computer, pairing it with
                  a single-use code, verifying real GPU and CUDA values, sending isolated jobs, and
                  disconnecting or revoking access safely.
                </p>
              </div>
            </div>
            <Link
              to="/tutorial/connect-your-computer-to-genesis"
              className="inline-flex h-9 shrink-0 items-center justify-center gap-2 self-start rounded-md bg-accent px-3.5 text-[13px] font-semibold text-accent-ink transition-colors hover:bg-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-canvas lg:self-auto"
            >
              <Play size={14} aria-hidden="true" />
              Open interactive guide
            </Link>
          </section>

          <section className="panel overflow-hidden" aria-labelledby="learning-path-heading">
            <div className="flex flex-col gap-1 border-b border-line px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 id="learning-path-heading" className="text-[13px] font-medium text-ink">
                  Beginner learning path
                </h2>
                <p className="mt-1 text-[12px] leading-5 text-muted">
                  {LEARNING_PATH.length} steps from an empty workspace to preserved checkpoints.
                  Steps after the current build are marked Planned.
                </p>
              </div>
              <Badge tone="outline" className="h-6 self-start sm:self-auto">
                {LEARNING_PATH.length} steps
              </Badge>
            </div>
            <ol className="divide-y divide-line">
              {LEARNING_PATH.map((step) => {
                const lesson = getTutorialLesson(step.lessonId);
                const planned = step.plannedPhase !== undefined;
                const requirementMet = step.requirement
                  ? Boolean(progress?.requirements[step.requirement])
                  : false;
                const stepCompleted =
                  !planned &&
                  (step.requirement ? requirementMet : Boolean(lesson && completedIds.has(lesson.id)));
                const locked = !planned && Boolean(step.requirement) && !requirementMet;

                return (
                  <li
                    key={step.step}
                    className="flex flex-col gap-2 px-5 py-3 sm:flex-row sm:items-center sm:gap-4"
                  >
                    <span
                      className={cn(
                        'flex h-7 w-7 shrink-0 items-center justify-center rounded-full border font-mono text-[11px]',
                        stepCompleted
                          ? 'border-success/35 bg-success-soft text-success-bright'
                          : planned || locked
                            ? 'border-line bg-canvas text-faint'
                            : 'border-accent/35 bg-accent-soft text-accent-bright',
                      )}
                      aria-hidden="true"
                    >
                      {stepCompleted ? (
                        <Check size={14} />
                      ) : planned || locked ? (
                        <Lock size={12} />
                      ) : (
                        step.step
                      )}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Link
                          to={`/tutorial/${step.lessonId}`}
                          className="rounded text-[13px] font-medium text-ink transition-colors hover:text-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                        >
                          {step.step}. {step.title}
                        </Link>
                        {stepCompleted ? (
                          <Badge tone="success">Done</Badge>
                        ) : planned ? (
                          <Badge tone="outline">Planned · Phase {step.plannedPhase}</Badge>
                        ) : locked && step.requirement ? (
                          <Badge tone="warning">Locked · {REQUIREMENT_SHORT_LABELS[step.requirement]}</Badge>
                        ) : (
                          <Badge tone="accent">Ready</Badge>
                        )}
                      </div>
                      <p className="mt-0.5 text-[12px] leading-5 text-muted">{step.description}</p>
                    </div>
                    {!planned && step.appPath ? (
                      <Link
                        to={step.appPath}
                        className="inline-flex shrink-0 items-center gap-1 self-start rounded px-1 py-0.5 text-[11.5px] text-muted transition-colors hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent sm:self-auto"
                      >
                        Open section
                        <ArrowRight size={12} aria-hidden="true" />
                      </Link>
                    ) : null}
                  </li>
                );
              })}
            </ol>
          </section>

          <section aria-label="Tutorial lessons">
            <div className="panel overflow-hidden">
              <div className="flex flex-col gap-3 border-b border-line p-4 xl:flex-row xl:items-center xl:justify-between">
                <div className="relative w-full xl:max-w-[320px]">
                  <Search
                    size={15}
                    className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-faint"
                    aria-hidden="true"
                  />
                  <input
                    type="search"
                    value={searchInput}
                    onChange={(event) => setSearchInput(event.target.value)}
                    placeholder="Search lessons, topics, keywords…"
                    aria-label="Search tutorial lessons"
                    className="control h-9 pl-9"
                  />
                </div>
                <div className="flex flex-wrap items-center gap-2.5">
                  <select
                    value={categoryFilter}
                    onChange={(event) => setCategoryFilter(event.target.value as CategoryFilter)}
                    aria-label="Filter by category"
                    className="control select-control h-8 w-auto max-w-[210px] text-[12px]"
                  >
                    <option value="all">All categories</option>
                    {TUTORIAL_CATEGORIES.map((category) => (
                      <option key={category.id} value={category.id}>
                        {category.label}
                      </option>
                    ))}
                  </select>
                  <select
                    value={difficultyFilter}
                    onChange={(event) =>
                      setDifficultyFilter(event.target.value as DifficultyFilter)
                    }
                    aria-label="Filter by difficulty"
                    className="control select-control h-8 w-auto text-[12px]"
                  >
                    <option value="all">All difficulty levels</option>
                    {DIFFICULTY_FILTERS.map((difficulty) => (
                      <option key={difficulty} value={difficulty}>
                        {DIFFICULTY_LABELS[difficulty]}
                      </option>
                    ))}
                  </select>
                  <div
                    role="group"
                    aria-label="Filter by lesson status"
                    className="flex items-center gap-0.5 rounded-md border border-line bg-canvas p-0.5"
                  >
                    {(
                      [
                        { value: 'all', label: 'All' },
                        { value: 'available', label: 'Available' },
                        { value: 'planned', label: 'Planned' },
                      ] as Array<{ value: StatusFilter; label: string }>
                    ).map((filter) => (
                      <button
                        key={filter.value}
                        type="button"
                        aria-pressed={statusFilter === filter.value}
                        onClick={() => setStatusFilter(filter.value)}
                        className={cn(
                          'h-7 rounded px-2.5 text-[12px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
                          statusFilter === filter.value
                            ? 'bg-raised text-ink'
                            : 'text-muted hover:text-ink',
                        )}
                      >
                        {filter.label}
                      </button>
                    ))}
                  </div>
                  <span className="font-mono text-[10.5px] uppercase tracking-[0.08em] text-faint">
                    {filteredLessons.length} {filteredLessons.length === 1 ? 'lesson' : 'lessons'}
                  </span>
                </div>
              </div>

              <div className="p-4">
                {loadingProgress && !progress ? (
                  <ListSkeleton />
                ) : filteredLessons.length === 0 ? (
                  <EmptyState
                    icon={SearchX}
                    title="No lessons match these filters"
                    description="Try a different search term, category, difficulty, or status filter."
                    action={
                      <Button variant="secondary" size="sm" onClick={clearFilters}>
                        Clear filters
                      </Button>
                    }
                  />
                ) : groupedByCategory ? (
                  <div className="space-y-7">
                    {TUTORIAL_CATEGORIES.map((category) => {
                      const lessons = filteredLessons.filter(
                        (lesson) => lesson.category === category.id,
                      );
                      if (lessons.length === 0) {
                        return null;
                      }
                      const Icon = CATEGORY_ICONS[category.id];
                      return (
                        <div key={category.id}>
                          <div className="mb-3 flex items-start gap-2.5">
                            <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-line bg-raised text-subtle">
                              <Icon size={14} strokeWidth={1.8} aria-hidden="true" />
                            </span>
                            <div className="min-w-0">
                              <h2 className="text-[13px] font-medium text-ink">{category.label}</h2>
                              <p className="mt-0.5 text-[12px] leading-5 text-muted">
                                {category.description}
                              </p>
                            </div>
                          </div>
                          <div className="grid gap-3 md:grid-cols-2">
                            {lessons.map((lesson) => (
                              <LessonCard
                                key={lesson.id}
                                lesson={lesson}
                                completed={completedIds.has(lesson.id)}
                                requirementMet={
                                  lesson.requirement
                                    ? Boolean(progress?.requirements[lesson.requirement])
                                    : true
                                }
                              />
                            ))}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <div className="grid gap-3 md:grid-cols-2">
                    {filteredLessons.map((lesson) => (
                      <LessonCard
                        key={lesson.id}
                        lesson={lesson}
                        completed={completedIds.has(lesson.id)}
                        requirementMet={
                          lesson.requirement
                            ? Boolean(progress?.requirements[lesson.requirement])
                            : true
                        }
                      />
                    ))}
                  </div>
                )}
              </div>
            </div>
          </section>
        </>
      )}

      {!progress && !loadingProgress && !progressError ? (
        <p className="flex items-center gap-2 text-[12px] text-faint">
          <Circle size={8} aria-hidden="true" />
          Progress is unavailable.
        </p>
      ) : null}
    </div>
  );
}
