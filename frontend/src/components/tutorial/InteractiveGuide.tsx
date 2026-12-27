import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  ExternalLink,
  Lightbulb,
  ListChecks,
  MousePointerClick,
  Play,
  Sparkles,
  Square,
} from 'lucide-react';

import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { TutorialVisual } from '@/components/tutorial/TutorialVisual';
import { cn } from '@/lib/cn';
import type { TutorialGuideInput, TutorialGuideStep, TutorialLesson } from '@/lib/tutorial';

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
    route: lesson.appPath,
    routeLabel: lesson.appLabel,
  }));
}

function validateInput(input: TutorialGuideInput, raw: string | undefined): string | null {
  const value = (raw ?? '').trim();
  if (!value) {
    return input.optional ? null : 'Fill in this field to continue.';
  }
  if (!input.pattern) {
    return null;
  }
  try {
    const expression = new RegExp(input.pattern, input.patternFlags);
    return expression.test(value) ? null : input.message ?? 'Check this value and try again.';
  } catch {
    return null;
  }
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
  const [values, setValues] = useState<Record<string, string>>({});
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const [attempted, setAttempted] = useState<Record<number, boolean>>({});
  const [clickedTargets, setClickedTargets] = useState<Record<number, boolean>>({});
  const [visitedSteps, setVisitedSteps] = useState<Record<number, boolean>>({ 0: true });
  const topRef = useRef<HTMLDivElement>(null);
  const safeIndex = Math.min(Math.max(stepIndex, 0), Math.max(steps.length - 1, 0));
  const step = steps[safeIndex];
  const isFirst = safeIndex === 0;
  const isLast = safeIndex >= steps.length - 1;

  useEffect(() => {
    setStepIndex(0);
    setValues({});
    setTouched({});
    setAttempted({});
    setClickedTargets({});
    setVisitedSteps({ 0: true });
  }, [lesson.id]);

  useEffect(() => {
    topRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, [safeIndex]);

  const stepList = useMemo(
    () =>
      steps.map((item, index) => ({
        index,
        title: item.title,
        hasInputs: Boolean(item.inputs && item.inputs.length > 0),
        hasClickTarget: Boolean(item.clickTarget),
      })),
    [steps],
  );

  if (!step) return null;

  const keyFor = (index: number, inputId: string) => `${index}:${inputId}`;
  const stepInputs = step.inputs ?? [];
  const stepErrors = Object.fromEntries(
    stepInputs.map((input) => [
      input.id,
      validateInput(input, values[keyFor(safeIndex, input.id)]),
    ]),
  );
  const stepValid = stepInputs.every((input) => !stepErrors[input.id]);
  const stepDone = (index: number) => {
    if (!visitedSteps[index]) return false;
    const inputs = steps[index]?.inputs ?? [];
    if (inputs.length === 0) return true;
    return inputs.every((input) => !validateInput(input, values[keyFor(index, input.id)]));
  };
  const visitedCount = stepList.filter((item) => visitedSteps[item.index]).length;
  const targetRoute = step.route ?? step.clickTarget?.route;
  const targetRouteLabel = step.routeLabel ?? 'Try it in Genesis';

  const goTo = (index: number) => {
    const next = Math.min(Math.max(index, 0), steps.length - 1);
    setStepIndex(next);
    setVisitedSteps((current) => ({ ...current, [next]: true }));
  };

  const goNext = () => {
    if (!stepValid) {
      setAttempted((current) => ({ ...current, [safeIndex]: true }));
      return;
    }
    if (isLast) {
      onExit();
      return;
    }
    goTo(safeIndex + 1);
  };

  const setValue = (inputId: string, value: string) => {
    const key = keyFor(safeIndex, inputId);
    setValues((current) => ({ ...current, [key]: value }));
    setTouched((current) => ({ ...current, [key]: true }));
  };

  const useExample = (input: TutorialGuideInput) => {
    if (!input.example) return;
    setValue(input.id, input.example);
    setAttempted((current) => ({ ...current, [safeIndex]: true }));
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
              <span className="font-mono text-[10.5px] uppercase tracking-[0.08em] text-faint">
                {visitedCount} visited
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
            {stepList.map((item) => {
              const done = stepDone(item.index);
              const current = item.index === safeIndex;
              return (
                <button
                  key={item.index}
                  type="button"
                  onClick={() => goTo(item.index)}
                  aria-current={current ? 'step' : undefined}
                  aria-label={`Step ${item.index + 1}: ${item.title}${done ? ' (done)' : ''}`}
                  title={`${item.title}${item.hasInputs ? ' · practice fields' : ''}${item.hasClickTarget ? ' · click target' : ''}`}
                  className={cn(
                    'flex h-7 min-w-7 items-center justify-center gap-1 rounded-md border px-2 font-mono text-[11px] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
                    current
                      ? 'border-accent/60 bg-accent-soft text-accent-bright'
                      : done
                        ? 'border-success/30 bg-success-soft/60 text-success-bright hover:border-success/50'
                        : 'border-line bg-canvas text-muted hover:border-line-strong hover:text-ink',
                  )}
                >
                  {done && !current ? <Check size={11} aria-hidden="true" /> : null}
                  {item.index + 1}
                  {item.hasInputs || item.hasClickTarget ? (
                    <span
                      className={cn(
                        'h-1.5 w-1.5 rounded-full',
                        done ? 'bg-success' : current ? 'bg-accent' : 'bg-faint',
                      )}
                      aria-hidden="true"
                    />
                  ) : null}
                </button>
              );
            })}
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

          {step.inputs && step.inputs.length > 0 ? (
            <div className="rounded-lg border border-accent/25 bg-canvas px-4 py-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-mono text-[9.5px] uppercase tracking-[0.12em] text-accent-bright">
                  Practice fields
                </p>
                <span className="font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">
                  Validated in your browser
                </span>
              </div>
              <div className="mt-3 space-y-3.5">
                {stepInputs.map((input) => {
                  const key = keyFor(safeIndex, input.id);
                  const value = values[key] ?? '';
                  const error = stepErrors[input.id];
                  const showError = Boolean(error) && (Boolean(touched[key]) || Boolean(attempted[safeIndex]));
                  const isValid = !error && value.trim().length > 0 && Boolean(touched[key]);
                  const inputId = `guide-${lesson.id}-${safeIndex}-${input.id}`;
                  return (
                    <div key={input.id}>
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <label
                          htmlFor={inputId}
                          className="text-[12px] font-medium leading-5 text-ink"
                        >
                          {input.label}
                          {input.optional ? (
                            <span className="ml-1.5 font-normal text-faint">optional</span>
                          ) : null}
                        </label>
                        {input.example ? (
                          <button
                            type="button"
                            onClick={() => useExample(input)}
                            className="rounded border border-line bg-raised px-2 py-0.5 font-mono text-[9.5px] uppercase tracking-[0.08em] text-muted transition-colors hover:border-line-strong hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                          >
                            Use example
                          </button>
                        ) : null}
                      </div>
                      {input.multiline ? (
                        <textarea
                          id={inputId}
                          rows={3}
                          value={value}
                          placeholder={input.placeholder}
                          onChange={(event) => setValue(input.id, event.target.value)}
                          aria-invalid={showError ? true : undefined}
                          aria-describedby={`${inputId}-help`}
                          className="control mt-1.5 h-auto min-h-[76px] resize-y py-2"
                        />
                      ) : (
                        <input
                          id={inputId}
                          type="text"
                          value={value}
                          placeholder={input.placeholder}
                          onChange={(event) => setValue(input.id, event.target.value)}
                          aria-invalid={showError ? true : undefined}
                          aria-describedby={`${inputId}-help`}
                          className="control mt-1.5"
                        />
                      )}
                      <div id={`${inputId}-help`} className="mt-1 min-h-4">
                        {showError ? (
                          <p role="alert" className="text-[11.5px] leading-4 text-danger-bright">
                            {error}
                          </p>
                        ) : isValid ? (
                          <p className="flex items-center gap-1.5 text-[11.5px] leading-4 text-success-bright">
                            <Check size={12} aria-hidden="true" />
                            Looks good.
                          </p>
                        ) : input.hint ? (
                          <p className="text-[11.5px] leading-4 text-faint">{input.hint}</p>
                        ) : null}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ) : null}

          {step.clickTarget ? (
            <div className="relative overflow-visible rounded-lg border border-accent/45 bg-accent-soft/30 px-4 py-3.5">
              <span
                className="tutorial-pulse-ring pointer-events-none absolute -inset-px rounded-lg border-2 border-accent"
                aria-hidden="true"
              />
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="flex items-center gap-1.5 font-mono text-[9.5px] uppercase tracking-[0.12em] text-accent-bright">
                    <MousePointerClick size={12} aria-hidden="true" />
                    Click target
                  </p>
                  <div className="mt-2 flex items-center gap-2.5">
                    <span className="relative flex h-3 w-3 shrink-0" aria-hidden="true">
                      <span className="tutorial-ping absolute inline-flex h-full w-full rounded-full bg-accent opacity-70" />
                      <span className="relative inline-flex h-3 w-3 rounded-full bg-accent" />
                    </span>
                    <span className="rounded-md border border-accent/60 bg-surface px-3 py-1.5 text-[13px] font-semibold text-ink shadow-[0_0_0_3px_rgba(132,146,247,0.18)]">
                      {step.clickTarget.label}
                    </span>
                  </div>
                  {step.clickTarget.where ? (
                    <p className="mt-2 text-[11.5px] leading-4 text-muted">
                      <span className="font-mono text-[9.5px] uppercase tracking-[0.1em] text-faint">
                        Where:{' '}
                      </span>
                      {step.clickTarget.where}
                    </p>
                  ) : null}
                  {step.clickTarget.note ? (
                    <p className="mt-1 text-[11.5px] leading-4 text-muted">{step.clickTarget.note}</p>
                  ) : null}
                </div>
                <div className="flex shrink-0 flex-wrap items-center gap-2">
                  {step.clickTarget.route ? (
                    <Link
                      to={step.clickTarget.route}
                      className="inline-flex h-8 items-center gap-1.5 rounded-md bg-accent px-3 text-[11.5px] font-semibold text-accent-ink transition-colors hover:bg-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-canvas"
                    >
                      Go to {step.clickTarget.label}
                      <ExternalLink size={11} aria-hidden="true" />
                    </Link>
                  ) : null}
                  <button
                    type="button"
                    onClick={() =>
                      setClickedTargets((current) => ({
                        ...current,
                        [safeIndex]: !current[safeIndex],
                      }))
                    }
                    aria-pressed={Boolean(clickedTargets[safeIndex])}
                    className={cn(
                      'inline-flex h-8 items-center gap-1.5 rounded-md border px-2.5 text-[11.5px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
                      clickedTargets[safeIndex]
                        ? 'border-success/40 bg-success-soft text-success-bright'
                        : 'border-line bg-raised text-muted hover:border-line-strong hover:text-ink',
                    )}
                  >
                    {clickedTargets[safeIndex] ? (
                      <>
                        <Check size={12} aria-hidden="true" />
                        Marked as clicked
                      </>
                    ) : (
                      'I clicked it'
                    )}
                  </button>
                </div>
              </div>
            </div>
          ) : null}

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
              <Button
                onClick={goNext}
                disabled={!stepValid}
                title={!stepValid ? 'Complete the practice fields to finish.' : undefined}
              >
                <CheckCircle2 size={14} aria-hidden="true" />
                Finish guide
              </Button>
            ) : (
              <Button
                onClick={goNext}
                disabled={!stepValid}
                title={!stepValid ? 'Complete the practice fields to continue.' : undefined}
                aria-label="Next guide step"
              >
                Next step
                <ArrowRight size={14} aria-hidden="true" />
              </Button>
            )}
            {targetRoute ? (
              <Link
                to={targetRoute}
                className="inline-flex h-9 items-center gap-1.5 rounded-md border border-line bg-raised px-3 text-[12px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay"
              >
                {targetRouteLabel}
                <ExternalLink size={12} aria-hidden="true" />
              </Link>
            ) : lesson.appPath ? (
              <Link
                to={lesson.appPath}
                className="inline-flex h-9 items-center gap-1.5 rounded-md border border-line bg-raised px-3 text-[12px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay"
              >
                {lesson.appLabel ?? 'Open in Genesis'}
                <ExternalLink size={12} aria-hidden="true" />
              </Link>
            ) : null}
          </div>
          {!stepValid ? (
            <p className="text-[11.5px] leading-4 text-faint">
              Fill in the practice fields on this step to continue. Use the example button if you
              want a valid value instantly.
            </p>
          ) : null}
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
