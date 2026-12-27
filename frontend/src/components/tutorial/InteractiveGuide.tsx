import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ExternalLink,
  Lightbulb,
  ListChecks,
  Play,
  Sparkles,
  Square,
} from 'lucide-react';

import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { TutorialVisual } from '@/components/tutorial/TutorialVisual';
import { cn } from '@/lib/cn';
import type { TutorialGuideStep, TutorialLesson } from '@/lib/tutorial';

export function buildGuideSteps(lesson: TutorialLesson): TutorialGuideStep[] {
  if (lesson.guide && lesson.guide.length > 0) {
    return lesson.guide;
  }
  return lesson.sections.map((section) => ({
    title: section.heading,
    text: section.body?.join(' ') ?? section.steps?.[0] ?? section.heading,
    bullets: section.body && section.steps ? section.steps : !section.body ? section.steps : undefined,
    tip: section.note,
    visual: section.visual,
  }));
}

export function InteractiveGuide({
  lesson,
  steps,
  onExit,
}: {
  lesson: TutorialLesson;
  steps: TutorialGuideStep[];
  onExit: () => void;
}) {
  const [stepIndex, setStepIndex] = useState(0);
  const topRef = useRef<HTMLDivElement>(null);
  const safeIndex = Math.min(Math.max(stepIndex, 0), Math.max(steps.length - 1, 0));
  const step = steps[safeIndex];
  const isFirst = safeIndex === 0;
  const isLast = safeIndex >= steps.length - 1;

  useEffect(() => {
    setStepIndex(0);
  }, [lesson.id]);

  useEffect(() => {
    topRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, [safeIndex]);

  const stepList = useMemo(
    () =>
      steps.map((item, index) => ({
        index,
        title: item.title,
      })),
    [steps],
  );

  if (!step) return null;

  const goTo = (index: number) => {
    setStepIndex(Math.min(Math.max(index, 0), steps.length - 1));
  };

  return (
    <section
      ref={topRef}
      className="panel overflow-hidden scroll-mt-4"
      aria-label={`Interactive guide for ${lesson.title}`}
    >
      <div className="border-b border-line bg-canvas/60 px-5 py-4 sm:px-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="accent">
                <Sparkles size={11} aria-hidden="true" />
                Interactive guide
              </Badge>
              <span className="font-mono text-[10.5px] uppercase tracking-[0.08em] text-faint">
                Step {safeIndex + 1} of {steps.length}
              </span>
            </div>
            <h2 className="mt-2 text-[15px] font-semibold leading-5 tracking-[-0.01em] text-ink">
              {lesson.title}
            </h2>
          </div>
          <Button variant="secondary" size="sm" onClick={onExit}>
            <Square size={11} aria-hidden="true" />
            Exit guide
          </Button>
        </div>
        <div
          className="mt-3 h-1.5 overflow-hidden rounded-full border border-line bg-surface"
          role="progressbar"
          aria-label="Interactive guide progress"
          aria-valuemin={1}
          aria-valuemax={steps.length}
          aria-valuenow={safeIndex + 1}
        >
          <div
            className="h-full rounded-full bg-accent transition-[width] duration-300 motion-reduce:transition-none"
            style={{ width: `${((safeIndex + 1) / steps.length) * 100}%` }}
          />
        </div>
      </div>

      <div className="border-b border-line px-5 py-3 sm:px-6">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 font-mono text-[9.5px] uppercase tracking-[0.12em] text-faint">
            <ListChecks size={12} aria-hidden="true" />
            Jump to step
          </span>
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Jump to a guide step">
            {stepList.map((item) => (
              <button
                key={item.index}
                type="button"
                onClick={() => goTo(item.index)}
                aria-current={item.index === safeIndex ? 'step' : undefined}
                aria-label={`Step ${item.index + 1}: ${item.title}`}
                title={item.title}
                className={cn(
                  'flex h-7 min-w-7 items-center justify-center rounded-md border px-2 font-mono text-[11px] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
                  item.index === safeIndex
                    ? 'border-accent/60 bg-accent-soft text-accent-bright'
                    : item.index < safeIndex
                      ? 'border-success/30 bg-success-soft/60 text-success-bright hover:border-success/50'
                      : 'border-line bg-canvas text-muted hover:border-line-strong hover:text-ink',
                )}
              >
                {item.index + 1}
              </button>
            ))}
          </div>
          <label className="ml-auto flex items-center gap-1.5 text-[11px] text-faint">
            <span className="sr-only">Jump to step</span>
            <select
              value={safeIndex}
              onChange={(event) => goTo(Number(event.target.value))}
              className="control select-control h-7 w-auto max-w-[230px] text-[11.5px]"
              aria-label="Jump directly to a guide step"
            >
              {stepList.map((item) => (
                <option key={item.index} value={item.index}>
                  {item.index + 1}. {item.title}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      <div className="grid gap-0 lg:grid-cols-[minmax(0,1fr)_minmax(0,460px)]">
        <div className="space-y-4 px-5 py-5 sm:px-6 lg:border-r lg:border-line">
          <div>
            <p className="font-mono text-[10px] uppercase tracking-[0.12em] text-accent-bright">
              Step {safeIndex + 1}
            </p>
            <h3 className="mt-1 text-[18px] font-semibold leading-6 tracking-[-0.015em] text-ink">
              {step.title}
            </h3>
          </div>

          <div className="rounded-lg border border-line bg-canvas px-4 py-3.5">
            <p className="text-[13px] leading-6 text-subtle">{step.text}</p>
            {step.bullets && step.bullets.length > 0 ? (
              <ul className="mt-3 space-y-2 border-t border-line pt-3">
                {step.bullets.map((bullet) => (
                  <li
                    key={bullet}
                    className="flex items-start gap-2 text-[12.5px] leading-5 text-subtle"
                  >
                    <ArrowRight
                      size={13}
                      className="mt-0.5 shrink-0 text-accent"
                      aria-hidden="true"
                    />
                    <span>{bullet}</span>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>

          {step.tip ? (
            <div className="flex items-start gap-2.5 rounded-lg border border-warning/30 bg-warning-soft/50 px-4 py-3">
              <Lightbulb
                size={15}
                className="mt-0.5 shrink-0 text-warning-bright"
                aria-hidden="true"
              />
              <p className="text-[12.5px] leading-5 text-subtle">{step.tip}</p>
            </div>
          ) : null}

          <div className="flex flex-wrap items-center gap-2 pt-1">
            <Button
              variant="secondary"
              onClick={() => goTo(safeIndex - 1)}
              disabled={isFirst}
              aria-label="Previous guide step"
            >
              <ArrowLeft size={14} aria-hidden="true" />
              Previous
            </Button>
            {isLast ? (
              <Button onClick={onExit}>
                <CheckCircle2 size={14} aria-hidden="true" />
                Finish guide
              </Button>
            ) : (
              <Button onClick={() => goTo(safeIndex + 1)} aria-label="Next guide step">
                Next step
                <ArrowRight size={14} aria-hidden="true" />
              </Button>
            )}
            {lesson.appPath ? (
              <Link
                to={lesson.appPath}
                className="inline-flex h-9 items-center gap-1.5 rounded-md border border-line bg-raised px-3 text-[12px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay"
              >
                {lesson.appLabel ?? 'Open in Genesis'}
                <ExternalLink size={12} aria-hidden="true" />
              </Link>
            ) : null}
          </div>
        </div>

        <div className="bg-canvas/40 px-5 py-5 sm:px-6">
          {step.visual ? (
            <TutorialVisual visual={step.visual} />
          ) : (
            <div className="flex h-full min-h-[180px] flex-col items-start justify-center rounded-lg border border-dashed border-line bg-canvas px-4 py-5">
              <span className="flex h-9 w-9 items-center justify-center rounded-md border border-accent/40 bg-accent-soft text-accent-bright">
                <Play size={15} aria-hidden="true" />
              </span>
              <p className="mt-3 text-[12.5px] font-medium text-ink">{step.title}</p>
              <p className="mt-1 text-[11.5px] leading-5 text-muted">
                Follow the step on the left, then continue with the Next step arrow. Use the
                numbered step buttons above to jump to any point in this lesson.
              </p>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
