import { formatLoss } from '@/lib/training';
import type { TrainingMetric } from '@/lib/types';

const WIDTH = 640;
const HEIGHT = 240;
const PAD = { left: 48, right: 18, top: 16, bottom: 30 };
const PLOT_WIDTH = WIDTH - PAD.left - PAD.right;
const PLOT_HEIGHT = HEIGHT - PAD.top - PAD.bottom;

function pointsPath(points: Array<{ x: number; y: number }>): string {
  return points.map((point) => `${point.x.toFixed(1)},${point.y.toFixed(1)}`).join(' ');
}

export function LossChart({ metrics }: { metrics: TrainingMetric[] }) {
  const train = metrics.filter((metric) => metric.kind === 'train');
  const validation = metrics.filter((metric) => metric.kind === 'validation');
  const all = [...train, ...validation];

  if (all.length === 0) {
    return (
      <div className="flex h-[200px] items-center justify-center rounded-md border border-dashed border-line bg-canvas px-4 text-center text-[12px] leading-5 text-faint">
        No loss metrics recorded yet. Points appear here only after the worker reports real
        training or validation steps.
      </div>
    );
  }

  const maxStep = Math.max(...all.map((metric) => metric.step));
  const minStep = Math.min(...all.map((metric) => metric.step));
  const xSpan = Math.max(maxStep - minStep, 1);
  const losses = all.map((metric) => metric.loss).filter((loss) => Number.isFinite(loss));
  let yMin = Math.min(...losses);
  let yMax = Math.max(...losses);
  if (yMin === yMax) {
    const delta = Math.max(Math.abs(yMin) * 0.05, 0.1);
    yMin -= delta;
    yMax += delta;
  } else {
    const pad = (yMax - yMin) * 0.08;
    yMin -= pad;
    yMax += pad;
  }
  yMin = Math.max(0, yMin);
  const ySpan = Math.max(yMax - yMin, 1e-9);

  const xFor = (step: number) =>
    PAD.left + ((step - minStep) / xSpan) * PLOT_WIDTH;
  const yFor = (loss: number) =>
    PAD.top + (1 - (loss - yMin) / ySpan) * PLOT_HEIGHT;

  const toPoints = (items: TrainingMetric[]) =>
    [...items]
      .sort((a, b) => a.step - b.step)
      .map((metric) => ({ x: xFor(metric.step), y: yFor(metric.loss) }));

  const trainPoints = toPoints(train);
  const validationPoints = toPoints(validation);
  const yTicks = [0, 0.5, 1].map((fraction) => ({
    value: yMin + (yMax - yMin) * (1 - fraction),
    y: PAD.top + fraction * PLOT_HEIGHT,
  }));

  return (
    <div className="space-y-2">
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className="h-auto w-full"
        role="img"
        aria-label={`Loss chart with ${train.length} training points and ${validation.length} validation points from step ${minStep} to ${maxStep}. Training loss ${formatLoss(train.length ? train[train.length - 1].loss : null)}, validation loss ${formatLoss(validation.length ? validation[validation.length - 1].loss : null)}.`}
      >
        {yTicks.map((tick) => (
          <g key={tick.y}>
            <line
              x1={PAD.left}
              x2={WIDTH - PAD.right}
              y1={tick.y}
              y2={tick.y}
              stroke="rgba(255,255,255,0.07)"
              strokeWidth={1}
            />
            <text
              x={PAD.left - 8}
              y={tick.y + 3.5}
              textAnchor="end"
              fontSize={10}
              fill="#7f8897"
              fontFamily="JetBrains Mono Variable, ui-monospace, monospace"
            >
              {tick.value.toFixed(3)}
            </text>
          </g>
        ))}
        <line
          x1={PAD.left}
          x2={PAD.left}
          y1={PAD.top}
          y2={HEIGHT - PAD.bottom}
          stroke="rgba(255,255,255,0.12)"
          strokeWidth={1}
        />
        <line
          x1={PAD.left}
          x2={WIDTH - PAD.right}
          y1={HEIGHT - PAD.bottom}
          y2={HEIGHT - PAD.bottom}
          stroke="rgba(255,255,255,0.12)"
          strokeWidth={1}
        />
        <text
          x={PAD.left}
          y={HEIGHT - 9}
          textAnchor="start"
          fontSize={10}
          fill="#7f8897"
          fontFamily="JetBrains Mono Variable, ui-monospace, monospace"
        >
          step {minStep}
        </text>
        <text
          x={WIDTH - PAD.right}
          y={HEIGHT - 9}
          textAnchor="end"
          fontSize={10}
          fill="#7f8897"
          fontFamily="JetBrains Mono Variable, ui-monospace, monospace"
        >
          step {maxStep}
        </text>
        {trainPoints.length > 1 ? (
          <polyline
            points={pointsPath(trainPoints)}
            fill="none"
            stroke="#8492f7"
            strokeWidth={2}
            strokeLinejoin="round"
            strokeLinecap="round"
          />
        ) : null}
        {validationPoints.length > 1 ? (
          <polyline
            points={pointsPath(validationPoints)}
            fill="none"
            stroke="#5fd4b0"
            strokeWidth={2}
            strokeDasharray="5 4"
            strokeLinejoin="round"
            strokeLinecap="round"
          />
        ) : null}
        {trainPoints.map((point, index) => (
          <circle key={`train-${train[index]?.id ?? index}`} cx={point.x} cy={point.y} r={2.6} fill="#8492f7">
            <title>Train step {train[index]?.step}: loss {formatLoss(train[index]?.loss ?? null)}</title>
          </circle>
        ))}
        {validationPoints.map((point, index) => (
          <circle
            key={`validation-${validation[index]?.id ?? index}`}
            cx={point.x}
            cy={point.y}
            r={2.8}
            fill="#12151a"
            stroke="#5fd4b0"
            strokeWidth={1.8}
          >
            <title>
              Validation step {validation[index]?.step}: loss {formatLoss(validation[index]?.loss ?? null)}
            </title>
          </circle>
        ))}
      </svg>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1 font-mono text-[10.5px] text-muted">
        <span className="inline-flex items-center gap-2">
          <span className="inline-block h-0.5 w-5 bg-[#8492f7]" aria-hidden="true" />
          Train loss ({train.length})
        </span>
        <span className="inline-flex items-center gap-2">
          <span
            className="inline-block h-0.5 w-5 border-t-2 border-dashed border-[#5fd4b0]"
            aria-hidden="true"
          />
          Validation loss ({validation.length})
        </span>
        <span className="ml-auto text-faint">Loss = token-weighted mean cross-entropy</span>
      </div>
    </div>
  );
}
